"""Synchronisation du carnet avec un depot GitHub prive.

Le depot contient des fichiers texte, pour que chaque modification reste
lisible dans son historique:

    carnet.json                  ce que le plongeur saisit: notes, sites, positions
    plongees/<date>_<uid>.json   un enregistrement de l'ordinateur par fichier

Chaque appareil garde, dans sa base, l'etat de sa derniere synchronisation.
Comparer cet etat, le carnet local et le depot dit qui a change quoi: deux
appareils peuvent donc travailler sans reseau, puis se retrouver.

`synchronize` ne parle pas au reseau. C'est un generateur qui rend des
`Request` et attend des `Response`: le programme de bureau, l'application
Android et la page web envoient les requetes chacun a leur facon.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import re
import sqlite3
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from typing import Any

from . import places
from .i18n import T
from .simulator import SIMULATED_SERIAL
from .storage import Database

log = logging.getLogger(__name__)

API = "https://api.github.com"
DEFAULT_REPOSITORY = "thermocline-carnet"
"""Le nom que la mise en route prepare sur GitHub, et cherche ensuite."""
BRANCH = "main"
LOGBOOK = "carnet.json"
DIVES = "plongees/"
FORMAT = 1
ATTEMPTS = 4
"""Essais quand un autre appareil ecrit dans le depot au meme moment."""

BASE_KEY = "sync_base"

README = """# Carnet de plongée

Ce dépôt est écrit par Thermocline, qui y garde le carnet à jour entre les
appareils. `carnet.json` contient les notes, `plongees/` les profils.

**Il doit rester privé** : il contient des noms, des notes et des positions.
"""

#: Champs saisis par le plongeur, et leur valeur tant qu'il n'a rien saisi.
FIELDS: dict[str, Any] = {
    "site": "",
    "buddy": "",
    "notes": "",
    "rating": 0,
    "dive_number": None,
    "training": 0,
    "joined_to": None,
    "visibility": None,
    "weight": None,
    "suit": "",
    "drift": "",
    "species": "",
    "exercises": "",
}
OLD_FIELDS = ("site", "buddy", "notes", "rating", "dive_number", "training", "joined_to")
"""Champs des versions qui ne notaient pas encore lesquels elles connaissaient."""
#: Le bloc forme un tout: melanger deux saisies donnerait une consommation fausse.
TANK = ("tank_volume", "pressure_start", "pressure_end", "tank_edited", "tank_source")

#: Colonnes qui viennent de l'ordinateur de plongee.
RECORD = (
    "uid", "device_serial", "fingerprint", "started_at", "mode", "duration",
    "max_depth", "avg_depth", "temp_min", "temp_max", "atmospheric", "salinity",
    "units_metric", "sample_interval", "settings", "gasmixes",
)
SAMPLE = ("time", "depth", "temperature", "gasmix", "pressure")
HIDDEN = ("started_at", "max_depth", "duration", "site", "hidden_at")
DEVICE = ("model", "memory_size", "first_seen", "last_seen")

Key = tuple[str, ...]
Entries = dict[Key, Any]
"""Le carnet mis a plat: `("plongees", uid, "site")` -> valeur."""


class SyncError(RuntimeError):
    """La synchronisation n'a pas pu aboutir; le carnet local est intact."""


@dataclass(frozen=True)
class Request:
    """Une requete a envoyer a l'API de GitHub."""

    method: str
    path: str
    body: dict[str, Any] | None = None


@dataclass(frozen=True)
class Response:
    status: int
    body: Any = None


@dataclass
class SyncResult:
    """Bilan d'une synchronisation."""

    received: int = 0
    """Plongees arrivees d'un autre appareil."""
    sent: int = 0
    removed: int = 0
    updated: int = 0
    """Saisies reprises d'un autre appareil."""
    pushed: bool = False
    conflicts: list[str] = field(default_factory=list)
    """Plongees ou les deux appareils avaient change la meme chose."""

    @property
    def changed(self) -> bool:
        """Vrai si le carnet local a bouge: il faut le reafficher."""
        return bool(self.received or self.removed or self.updated)

    @property
    def message(self) -> str:
        parts = []
        if self.received:
            parts.append(T("plongées reçues : {count}").format(count=self.received))
        if self.sent:
            parts.append(T("plongées envoyées : {count}").format(count=self.sent))
        if self.updated:
            parts.append(T("notes reçues : {count}").format(count=self.updated))
        if self.removed:
            parts.append(T("plongées retirées : {count}").format(count=self.removed))
        if not parts:
            return T("Modifications envoyées.") if self.pushed else T("Carnet déjà à jour.")
        return T("Carnet synchronisé") + " · " + ", ".join(parts)


Exchange = Generator[Request, Response, SyncResult]


# -- lecture du carnet local --------------------------------------------------


def _dump(content: object) -> str:
    return json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def blob_sha(text: str) -> str:
    """Empreinte que git donne a ce contenu: evite de telecharger ce qu'on a deja."""
    data = text.encode("utf-8")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _number(value: Any) -> Any:
    """`12.0` et `12` sont le meme nombre, mais pas le meme texte."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _rows(db: Database, query: str, *values: object) -> list[sqlite3.Row]:
    return db.conn.execute(query, values).fetchall()


def dive_file(db: Database, row: sqlite3.Row) -> str:
    """Contenu du fichier d'une plongee, toujours identique pour les memes donnees."""
    content: dict[str, Any] = {name: _number(row[name]) for name in RECORD}
    content["gasmixes"] = json.loads(row["gasmixes"] or "[]")
    content["raw"] = base64.b64encode(row["raw"] or b"").decode("ascii")
    content["samples"] = [
        [_number(sample[name]) for name in SAMPLE]
        for sample in _rows(
            db, "SELECT * FROM samples WHERE dive_uid = ? ORDER BY time", row["uid"]
        )
    ]
    return _dump(content)


def dive_path(row: sqlite3.Row) -> str:
    return f"{DIVES}{row['started_at'][:10]}_{row['uid']}.json"


def _real_dives(db: Database) -> list[sqlite3.Row]:
    """Les plongees du mode demonstration ne quittent pas l'appareil."""
    return _rows(
        db, "SELECT * FROM dives WHERE device_serial <> ? ORDER BY started_at",
        SIMULATED_SERIAL,
    )


def local_entries(db: Database) -> Entries:
    """Tout ce qui n'est pas un profil: saisies, positions, plongees masquees."""
    entries: Entries = {}
    for row in _real_dives(db):
        for name, default in FIELDS.items():
            value = row[name]
            entries["plongees", row["uid"], name] = default if value is None else _number(value)
        entries["plongees", row["uid"], "bloc"] = [_number(row[name]) for name in TANK]
    for site, spot in places.positions().items():
        entries["lieux", site] = [_number(value) for value in spot]
    for row in _rows(db, "SELECT * FROM ignored WHERE device_serial <> ?", SIMULATED_SERIAL):
        entries["masquees", f"{row['device_serial']}:{row['fingerprint']}"] = [
            _number(row[name]) for name in HIDDEN
        ]
    for row in _rows(db, "SELECT * FROM devices WHERE serial <> ?", SIMULATED_SERIAL):
        entries["ordinateurs", row["serial"]] = [_number(row[name]) for name in DEVICE]
    for name, value in db.diver().items():
        entries["plongeur", name] = value
    return entries


def _nest(entries: Entries) -> dict[str, Any]:
    tree: dict[str, Any] = {}
    for key, value in entries.items():
        node = tree
        for part in key[:-1]:
            node = node.setdefault(part, {})
        node[key[-1]] = value
    return tree


def _flatten(tree: dict[str, Any]) -> Entries:
    entries: Entries = {}
    for section in ("lieux", "masquees", "ordinateurs", "plongeur"):
        for name, value in tree.get(section, {}).items():
            entries[section, name] = value
    for uid, fields in tree.get("plongees", {}).items():
        for name, value in fields.items():
            entries["plongees", uid, name] = value
    return entries


def logbook_file(entries: Entries) -> str:
    content = {"version": FORMAT, **_nest(entries)}
    return json.dumps(content, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


# -- comparaison --------------------------------------------------------------

_ABSENT = object()


def _is_blank(key: Key, value: Any) -> bool:
    """Vrai si personne n'a rien saisi: ca ne doit jamais effacer une saisie."""
    if key[0] == "plongeur":
        return not value
    if key[0] != "plongees":
        return False
    return not value[TANK.index("tank_edited")] if key[2] == "bloc" else value == FIELDS.get(key[2])


def _settle(key: Key, mine: Any, theirs: Any, first_time: bool) -> tuple[Any, bool]:
    """Choisit entre deux valeurs; le second resultat signale un vrai conflit."""
    if first_time and _is_blank(key, mine):
        return theirs, False
    if first_time and _is_blank(key, theirs):
        return mine, False
    if key[0] == "ordinateurs":
        return max(mine, theirs, key=lambda device: str(device[-1])), False
    if key[-1] == "notes" and mine and theirs:
        # Deux textes: on garde les deux plutot que d'en perdre un.
        if theirs in mine:
            return mine, False
        return (theirs, False) if mine in theirs else (f"{mine}\n{theirs}", True)
    return mine, True


def merge(base: Entries, mine: Entries, theirs: Entries) -> tuple[Entries, list[Key]]:
    """Reunit deux versions parties du meme etat `base`."""
    merged: Entries = {}
    conflicts: list[Key] = []
    for key in sorted({*base, *mine, *theirs}):
        before = base.get(key, _ABSENT)
        here, there = mine.get(key, _ABSENT), theirs.get(key, _ABSENT)
        if here == there or there == before:
            value = here
        elif here == before:
            value = there
        elif here is _ABSENT or there is _ABSENT:
            # Supprime d'un cote, modifie de l'autre: la modification l'emporte.
            value = there if here is _ABSENT else here
        else:
            value, clash = _settle(key, here, there, before is _ABSENT)
            if clash:
                conflicts.append(key)
        if value is not _ABSENT:
            merged[key] = value
    return merged, conflicts


def _load_base(db: Database) -> tuple[Entries, dict[str, str]]:
    rows = _rows(db, "SELECT value FROM meta WHERE key = ?", BASE_KEY)
    if not rows:
        return {}, {}
    content = json.loads(rows[0]["value"])
    base = _flatten(content["carnet"])
    # Un champ que cet appareil ne connaissait pas encore n'a pas pu y etre
    # efface: sans cela, sa valeur vide effacerait celle des autres appareils.
    known = {*content.get("champs", OLD_FIELDS), "bloc"}
    return {
        key: value for key, value in base.items()
        if key[0] != "plongees" or key[2] in known or key[2] not in FIELDS
    }, content["fichiers"]


def forget(db: Database) -> None:
    """Oublie la derniere synchronisation, par exemple en changeant de depot."""
    with db.conn:
        db.conn.execute("DELETE FROM meta WHERE key = ?", (BASE_KEY,))


# -- ecriture du carnet local -------------------------------------------------


def _uid_of(path: str) -> str:
    return path.removesuffix(".json").rsplit("_", 1)[-1]


def _write_dive(db: Database, text: str) -> None:
    content = json.loads(text)
    values = {name: content[name] for name in RECORD}
    values["gasmixes"] = json.dumps(values["gasmixes"])
    values["raw"] = base64.b64decode(content["raw"])
    names = list(values)
    updates = ", ".join(f"{name} = excluded.{name}" for name in names if name != "uid")
    db.conn.execute(
        f"INSERT INTO dives ({', '.join(names)}, imported_at) "
        f"VALUES ({', '.join('?' * len(names))}, datetime('now', 'localtime')) "
        f"ON CONFLICT (uid) DO UPDATE SET {updates}",
        tuple(values.values()),
    )
    db.conn.execute("DELETE FROM samples WHERE dive_uid = ?", (values["uid"],))
    db.conn.executemany(
        f"INSERT INTO samples (dive_uid, {', '.join(SAMPLE)}) VALUES (?, ?, ?, ?, ?, ?)",
        [(values["uid"], *sample) for sample in content["samples"]],
    )


def _write_entry(db: Database, key: Key, value: Any) -> None:
    section, name = key[0], key[1]
    if section == "plongees":
        columns = TANK if key[2] == "bloc" else (key[2],)
        if key[2] != "bloc" and key[2] not in FIELDS:
            return  # champ d'une version plus recente: garde dans le depot, ignore ici
        cells = value if key[2] == "bloc" else [value]
        db.conn.execute(
            f"UPDATE dives SET {', '.join(f'{column} = ?' for column in columns)} WHERE uid = ?",
            (*cells, name),
        )
    elif section == "masquees":
        serial, fingerprint = name.split(":", 1)
        db.conn.execute(
            f"INSERT OR REPLACE INTO ignored (device_serial, fingerprint, {', '.join(HIDDEN)}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (serial, fingerprint, *value),
        )
    elif section == "ordinateurs":
        db.conn.execute(
            f"INSERT OR REPLACE INTO devices (serial, {', '.join(DEVICE)}) VALUES (?, ?, ?, ?, ?)",
            (name, *value),
        )
    elif section == "lieux":
        places.remember(name, *value)
    elif section == "plongeur":
        db.write_diver({name: value})


def _remove_entry(db: Database, key: Key) -> None:
    if key[0] == "masquees":
        db.conn.execute(
            "DELETE FROM ignored WHERE device_serial = ? AND fingerprint = ?",
            tuple(key[1].split(":", 1)),
        )


# -- echange avec GitHub ------------------------------------------------------


def _explain(response: Response) -> str:
    if response.status == 0:
        return T("Pas de connexion à GitHub. Le carnet sera synchronisé plus tard.")
    if response.status == 401:
        return T("La clé d'accès GitHub est refusée : elle a peut-être expiré.")
    if response.status == 404:
        return T("Dépôt du carnet introuvable : vérifiez son nom et les droits de la clé.")
    if response.status in (403, 429):
        return T(
            "GitHub refuse l'accès : la clé doit avoir le droit « Contents : Read and "
            "write » sur le dépôt du carnet."
        )
    detail = response.body.get("message", "") if isinstance(response.body, dict) else ""
    return T("GitHub a répondu {status}. {detail}").format(
        status=response.status, detail=detail
    ).strip()


def _ask(request: Request) -> Generator[Request, Response, Any]:
    response = yield request
    if not 200 <= response.status < 300:
        raise SyncError(_explain(response))
    return response.body


def _check_repository(repository: str) -> None:
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
        raise SyncError(T("Indiquez le dépôt sous la forme « compte/nom »."))


def check_access(repository: str) -> Generator[Request, Response, str]:
    """Verifie le depot et les droits de la cle; leve `SyncError` sinon."""
    _check_repository(repository)
    about = yield from _ask(Request("GET", f"/repos/{repository}"))
    if not about.get("private"):
        raise SyncError(
            T("Ce dépôt est public : vos plongées y seraient visibles de tous. "
              "Choisissez un dépôt privé.")
        )
    # GitHub ne dit pas si la cle peut ecrire. Un contenu qu'aucun fichier ne
    # designe le prouve sans rien changer au depot; un depot vide repond 409.
    answer = yield Request("POST", f"/repos/{repository}/git/blobs", {"content": "Thermocline"})
    if answer.status not in (201, 409):
        raise SyncError(_explain(answer))
    return repository


def find_repository() -> Generator[Request, Response, str]:
    """Trouve le depot du carnet avec la cle seule, et le verifie.

    Un depot d'un autre nom n'est pris que s'il contient deja un carnet: une cle
    peut ouvrir tous les depots du compte, et rien ne doit s'ecrire au hasard.
    """
    listed = yield from _ask(
        Request("GET", "/user/repos?visibility=private&affiliation=owner&per_page=100")
    )
    names = [item["full_name"] for item in listed if item.get("private")]
    for name in names:
        if name.split("/")[-1].lower() == DEFAULT_REPOSITORY:
            return (yield from check_access(name))
    if len(names) == 1:
        found = yield Request("GET", f"/repos/{names[0]}/contents/{LOGBOOK}")
        if found.status == 200:
            return (yield from check_access(names[0]))
    raise SyncError(
        T("Cette clé n'ouvre pas le dépôt « {name} ». Sur GitHub, sous « Repository "
          "access », choisissez « Only select repositories » puis « {name} ».").format(
            name=DEFAULT_REPOSITORY)
    )


def _read_blob(root: str, sha: str) -> Generator[Request, Response, str]:
    blob = yield from _ask(Request("GET", f"{root}/git/blobs/{sha}"))
    return base64.b64decode(blob["content"]).decode("utf-8")


def synchronize(db: Database, repository: str) -> Exchange:
    """Reunit le carnet local et celui du depot, puis ecrit le resultat des deux cotes."""
    _check_repository(repository)
    root = f"/repos/{repository}"
    about = yield from _ask(Request("GET", root))
    if not about.get("private"):
        raise SyncError(
            T("Ce dépôt est public : vos plongées y seraient visibles de tous. "
              "Choisissez un dépôt privé.")
        )
    try:
        for _ in range(ATTEMPTS):
            result = yield from _attempt(db, root)
            if result is not None:
                return result
    except (KeyError, TypeError, ValueError, IndexError, binascii.Error, sqlite3.Error) as exc:
        log.exception("Synchronisation impossible")
        raise SyncError(
            T("Le contenu du dépôt est illisible ({error}).").format(error=exc)
        ) from exc
    raise SyncError(T("Un autre appareil écrit dans le dépôt. Réessayez dans un instant."))


def _attempt(db: Database, root: str) -> Generator[Request, Response, SyncResult | None]:
    """Un essai complet; None si le depot a change pendant ce temps."""
    reference = f"{root}/git/ref/heads/{BRANCH}"
    response = yield Request("GET", reference)
    if response.status in (404, 409):
        # Depot tout neuf: l'API des arbres demande qu'un premier fichier existe.
        yield from _ask(Request("PUT", f"{root}/contents/README.md", {
            "message": "Premier carnet",
            "content": base64.b64encode(README.encode("utf-8")).decode("ascii"),
            "branch": BRANCH,
        }))
        response = yield Request("GET", reference)
    if response.status != 200:
        raise SyncError(_explain(response))
    head = response.body["object"]["sha"]
    tree = yield from _ask(Request("GET", f"{root}/git/trees/{head}?recursive=1"))
    remote = {item["path"]: item["sha"] for item in tree["tree"] if item["type"] == "blob"}

    theirs: Entries = {}
    if LOGBOOK in remote:
        content = json.loads((yield from _read_blob(root, remote[LOGBOOK])))
        if content.get("version", 0) > FORMAT:
            raise SyncError(T("Ce carnet vient d'une version plus récente : mettez Thermocline à jour."))
        theirs = _flatten(content)
    base, base_files = _load_base(db)
    if not any(key[0] == "plongeur" for key in theirs):
        # Une version anterieure reecrit le carnet sans cette partie: ce n'est
        # pas une suppression.
        theirs.update({key: value for key, value in base.items() if key[0] == "plongeur"})
    their_files = {
        path: sha for path, sha in remote.items()
        if path.startswith(DIVES) and path.endswith(".json")
    }

    mine = local_entries(db)
    texts = {dive_path(row): dive_file(db, row) for row in _real_dives(db)}
    my_files = {path: blob_sha(text) for path, text in texts.items()}
    if not my_files:
        base_files = {}  # une base neuve ou videe ne doit pas vider le depot

    hidden = {key[1] for key in (*mine, *theirs) if key[0] == "masquees"}
    files: dict[str, str] = {}
    for path in {*my_files, *their_files}:
        before, here, there = base_files.get(path), my_files.get(path), their_files.get(path)
        if here is None or there is None:
            # Present d'un seul cote: nouveau, ou supprime de l'autre.
            kept = here or there
            if before is None or kept != before:
                files[path] = kept or ""
        else:
            files[path] = here if there == before else there

    downloaded = {}
    for path in sorted(files):
        if files[path] != my_files.get(path):
            downloaded[path] = yield from _read_blob(root, files[path])

    merged, clashes = merge(base, mine, theirs)
    masked = {key[1] for key in merged if key[0] == "masquees"}
    for path in list(files):
        # Masquee sur un appareil, la plongee disparait de tous.
        if hidden and _identity(downloaded.get(path) or texts[path]) in masked:
            del files[path]
            downloaded.pop(path, None)
    kept_uids = {_uid_of(path) for path in files}
    merged = {
        key: value for key, value in merged.items()
        if key[0] != "plongees" or key[1] in kept_uids
    }

    result = SyncResult(
        received=sum(path not in my_files for path in files),
        sent=sum(path not in their_files for path in files),
        removed=sum(path not in files for path in my_files),
        updated=len({
            key[:2] for key, value in merged.items()
            if mine.get(key, _ABSENT) != value
            and (key[0] in ("lieux", "plongeur") or (key[0] == "plongees" and key in mine))
        }),
        conflicts=sorted({key[1] for key in clashes if key[1] in kept_uids or key[0] == "lieux"}),
    )

    changes: list[dict[str, Any]] = []
    for path in sorted({*files, *their_files}):
        if path not in files:
            changes.append(_change(path, sha=None))
        elif files[path] != their_files.get(path):
            changes.append(_change(path, content=texts[path]))
    logbook = logbook_file(merged)
    if remote.get(LOGBOOK) != blob_sha(logbook):
        changes.append(_change(LOGBOOK, content=logbook))
    if changes:
        new_tree = yield from _ask(Request(
            "POST", f"{root}/git/trees", {"base_tree": tree["sha"], "tree": changes}
        ))
        commit = yield from _ask(Request("POST", f"{root}/git/commits", {
            "message": _commit_message(result), "tree": new_tree["sha"], "parents": [head],
        }))
        moved = yield Request(
            "PATCH", f"{root}/git/refs/heads/{BRANCH}", {"sha": commit["sha"], "force": False}
        )
        if moved.status in (409, 422):
            return None
        if moved.status != 200:
            raise SyncError(_explain(moved))
        result.pushed = True

    _apply(db, mine, merged, my_files, files, downloaded)
    return result


def _identity(text: str) -> str:
    content = json.loads(text)
    return f"{content['device_serial']}:{content['fingerprint']}"


def _change(path: str, **content: str | None) -> dict[str, Any]:
    return {"path": path, "mode": "100644", "type": "blob", **content}


def _commit_message(result: SyncResult) -> str:
    return f"Ajoute {result.sent} plongée(s)" if result.sent else "Met à jour le carnet"


def _apply(
    db: Database,
    mine: Entries,
    merged: Entries,
    my_files: dict[str, str],
    files: dict[str, str],
    downloaded: dict[str, str],
) -> None:
    """Ecrit ici ce qui vient d'ailleurs, et seulement cela.

    Une saisie faite pendant l'echange n'est donc pas ecrasee: elle partira a
    la synchronisation suivante. On retient alors l'ancienne valeur, pour que
    celle de l'autre appareil soit comparee a son tour au lieu d'etre perdue.
    """
    base = dict(merged)
    with db.conn:
        db.conn.execute("BEGIN IMMEDIATE")
        now = local_entries(db)
        touched = {
            key for key in {*mine, *now} if mine.get(key, _ABSENT) != now.get(key, _ABSENT)
        }
        for key in touched:
            base.pop(key, None)
            if key in mine:
                base[key] = mine[key]
        rewritten = set()
        for path in my_files:
            if path not in files:
                uid = _uid_of(path)
                rewritten.add(uid)
                db.conn.execute("DELETE FROM samples WHERE dive_uid = ?", (uid,))
                db.conn.execute("DELETE FROM dives WHERE uid = ?", (uid,))
        for text in downloaded.values():
            _write_dive(db, text)
        for key, value in merged.items():
            # Une plongee dont la date a ete corrigee change de fichier: la
            # ligne est refaite, ses saisies aussi.
            redone = key[0] == "plongees" and key[1] in rewritten
            if redone or (key not in touched and mine.get(key, _ABSENT) != value):
                _write_entry(db, key, now.get(key, value) if key in touched else value)
        for key in mine:
            if key not in merged and key not in touched:
                _remove_entry(db, key)
        db.conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            (BASE_KEY, _dump({"carnet": _nest(base), "fichiers": files, "champs": list(FIELDS)})),
        )


def run(exchange: Exchange, send: Callable[[Request], Response]) -> SyncResult:
    """Mene l'echange avec une fonction d'envoi qui bloque."""
    response: Response | None = None
    while True:
        try:
            request = exchange.send(response)  # type: ignore[arg-type]
        except StopIteration as stop:
            return stop.value
        response = send(request)


def http_sender(token: str, timeout: float = 30.0) -> Callable[[Request], Response]:
    """Envoi par la bibliotheque standard, pour le bureau et Android."""
    import http.client
    import urllib.error
    import urllib.request

    def send(request: Request) -> Response:
        data = None if request.body is None else json.dumps(request.body).encode("utf-8")
        call = urllib.request.Request(
            API + request.path, data=data, method=request.method,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "dive-logbook/1.1",
            },
        )
        try:
            with urllib.request.urlopen(call, timeout=timeout) as answer:
                return Response(answer.status, json.loads(answer.read() or b"null"))
        except urllib.error.HTTPError as exc:
            try:
                return Response(exc.code, json.loads(exc.read() or b"null"))
            except ValueError:
                return Response(exc.code)
        except (OSError, http.client.HTTPException) as exc:
            log.warning("GitHub injoignable (%s).", exc)
            return Response(0)
        except ValueError as exc:
            # Son texte peut citer l'en-tete refuse, donc la cle.
            log.warning("Échange avec GitHub impossible (%s).", type(exc).__name__)
            return Response(0)

    return send
