"""Ce que demandent les interfaces ecrites en HTML: telephone, tablette, navigateur.

Une seule porte, `call`: un nom de commande et du JSON entrent, du JSON sort.
Android (par Chaquopy) et le navigateur (par Pyodide) l'appellent pareil, et la
meme page sert partout. Le contrat complet est decrit dans `web/API.md`.

Rien ici ne parle au reseau ni au cable: la page envoie les requetes de
synchronisation, et la machine fournit une `Link` vers l'ordinateur de plongee.

Toutes les commandes doivent venir du meme fil: la connexion SQLite l'exige.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from . import (
    __version__,
    analytics,
    config,
    dates,
    history,
    places,
    report,
    sheet,
    sheets,
    sync,
    updates,
)
from .analytics import pretty_duration
from .csv_import import CsvFormatError, annotate_known, import_rows, parse_csv_file
from .device import MaresDevice, ProtocolError
from .i18n import T, count_label, language
from .importer import import_dives
from .sheets.canvas import H, W
from .sheets.vector import VectorCanvas, Widths
from .simulator import SIMULATED_SERIAL, SimulatedDevice
from .storage import Database, DiveSummary, ImportResult
from .transport import TransportError

log = logging.getLogger(__name__)

#: Reglages que le telephone affiche; les autres ne concernent que le bureau.
SETTINGS = (
    "language", "theme", "tank_volume", "pressure_start", "pressure_end",
    "gradient_factor", "ascent_limit", "ppo2_warn", "ppo2_max", "timeout",
    "print_design", "print_speed", "print_map",
)
EDITABLE = (
    "site", "buddy", "notes", "rating", "tank_volume", "pressure_start",
    "pressure_end", "dive_number", "training", "visibility", "weight", "suit",
    "drift", "species", "exercises",
)
MEASURES = ("started_at", "max_depth", "duration", "temp_min")
"""Corrigeables seulement pour une plongee saisie a la main."""


class Link(Protocol):
    """Liaison serie fournie par la machine, reglee en 115200 8E1."""

    def open(self) -> None: ...
    def close(self) -> None: ...
    def purge(self) -> None: ...
    def write(self, data: bytes) -> None: ...

    def read(self, size: int, timeout_ms: int) -> bytes:
        """Rend au plus `size` octets; rien si le delai est passe."""
        ...


class LinkTransport:
    """Donne a une `Link` la forme qu'attend `MaresDevice`."""

    def __init__(self, link: Link, timeout: float) -> None:
        self.link = link
        self.timeout = timeout

    def _do(self, action: Callable[..., Any], *values: object) -> Any:
        try:
            return action(*values)
        except Exception as exc:  # noqa: BLE001 - erreurs Java ou JavaScript
            raise TransportError(
                T("Liaison avec l'ordinateur interrompue : {error}").format(error=exc)
            ) from exc

    def open(self) -> None:
        self._do(self.link.open)
        time.sleep(0.1)
        self.purge()

    def close(self) -> None:
        self._do(self.link.close)

    def purge(self) -> None:
        self._do(self.link.purge)

    def write(self, data: bytes) -> None:
        self._do(self.link.write, bytes(data))

    def read(self, size: int) -> bytes:
        received = bytearray()
        while len(received) < size:
            chunk = bytes(self._do(
                self.link.read, size - len(received), int(self.timeout * 1000)))
            if not chunk:
                raise TimeoutError(
                    T("Délai dépassé : {got}/{size} octets reçus.").format(
                        got=len(received), size=size))
            received += chunk
        return bytes(received)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class Session:
    """Le carnet ouvert, et la synchronisation en cours s'il y en a une."""

    def __init__(self) -> None:
        config.apply()
        self.db = Database(config.settings().database)
        self._exchange: sync.Exchange | None = None

    def close(self) -> None:
        self.db.close()

    # -- plongees -----------------------------------------------------------

    def info(self) -> dict[str, Any]:
        return {"version": __version__, "language": language(), "dives": len(self.db.list_dives())}

    def _row(self, row: DiveSummary) -> dict[str, Any]:
        return {
            "uid": row.uid,
            "number": row.number_text,
            "title": sheet.title(row),
            "site": row.site,
            "buddy": row.buddy,
            "notes": row.notes,
            "rating": row.rating,
            "training": row.training,
            "started_at": row.started_at.isoformat(timespec="minutes"),
            "date": dates.long_datetime(row.started_at),
            "short_date": f"{row.started_at:%d/%m/%Y}",
            "time": f"{row.started_at:%H:%M}",
            "duration": row.duration,
            "duration_text": pretty_duration(row.duration) if row.duration else "-",
            "max_depth": row.max_depth,
            "depth_text": row.depth_label,
            "temp_min": row.temp_min,
            "gas": " / ".join(mix.label for mix in row.gasmixes),
            "parts": row.parts,
            "demo": row.device_serial == SIMULATED_SERIAL,
            "manual": row.manual,
        }

    def dives(self) -> list[dict[str, Any]]:
        """Les plongees, de la plus recente a la plus ancienne."""
        return [self._row(row) for row in self.db.list_dives()]

    def _summary(self, uid: str) -> DiveSummary:
        for row in self.db.list_dives():
            if row.uid == uid:
                return row
        raise LookupError(T("Cette plongée n'est plus dans le carnet."))

    def dive(self, uid: str) -> dict[str, Any]:
        """Une plongee complete: valeurs, tableaux et courbes."""
        row = self._summary(uid)
        dive = self.db.load_dive(uid)
        if dive is None:
            raise LookupError(T("Cette plongée n'est plus dans le carnet."))
        settings = config.settings()
        conditions = report.conditions_rows(row)
        stats = analytics.compute(
            dive, row.tank_volume, row.pressure_start, row.pressure_end, settings.gradient
        )
        samples = analytics.effective_samples(dive)
        limits = analytics.LIMITS
        return {
            **self._row(row),
            "subtitle": f"{dive.mode.label} · "
            + (T("eau douce") if dive.salinity == "fresh" else T("eau de mer")),
            "form": {
                "site": row.site, "buddy": row.buddy, "notes": row.notes,
                "rating": row.rating, "training": row.training,
                "dive_number": row.dive_number or 0,
                "tank_volume": row.tank_volume,
                "pressure_start": row.pressure_start, "pressure_end": row.pressure_end,
                "tank_source": row.tank_source,
                "visibility": row.visibility, "weight": row.weight, "suit": row.suit,
                "drift": row.drift, "species": row.species, "exercises": row.exercises,
                "started_at": row.started_at.isoformat(timespec="minutes"),
                "max_depth": row.max_depth, "duration": row.duration, "temp_min": row.temp_min,
            },
            "usual": [settings.pressure_start, settings.pressure_end],
            "weight_hint": history.weight_hint(self.db.list_dives(), row),
            "position": self.position(row.site),
            "cards": [vars(card) for card in report.cards(row, dive, stats)],
            "tables": [
                {"title": title, "rows": rows}
                for title, rows in (
                    *([(T("Conditions"), conditions)] if conditions else []),
                    (T("Profil"), report.profile_rows(dive, stats)),
                    (T("Gaz et décompression"),
                     report.gas_rows(row, dive, stats, settings.gradient_factor)),
                    (T("Ordinateur"), report.device_rows(row, dive)),
                )
            ],
            "profile": {
                "time": [sample.time for sample in samples],
                "depth": [sample.depth for sample in samples],
                "temperature": [sample.temperature for sample in samples],
            },
            "series": {
                "ascent": stats.ascent_series,
                "pressure": stats.pressure_series,
                "ppo2": stats.ppo2_series,
                "cns": stats.cns_series,
                "otu": stats.otu_series,
                "loading": stats.deco.loading_series,
                "ceiling": stats.deco.ceiling_series,
            },
            "tissues": stats.deco.final_loadings,
            "time_at_depth": stats.time_at_depth,
            "limits": {
                "ascent": limits.ascent_limit, "ppo2_warn": limits.ppo2_warn,
                "ppo2_max": limits.ppo2_max, "safety_stop": limits.safety_stop_band,
            },
        }

    # -- fiche en image -----------------------------------------------------

    def designs(self) -> list[list[str]]:
        """Designs en couleur: `[nom, titre]`."""
        return [[name, title] for name, title in sheets.labels().items()]

    def draw_sheet(
        self, uid: str, design: str, speed: bool, map: bool, widths: Widths
    ) -> dict[str, Any]:
        """Traces de la fiche, que la page dessine; en mm.

        `zone` donne la question a poser a OpenStreetMap quand les alentours du
        site ne sont pas encore ranges ici; la fiche est alors rendue sans carte.
        """
        row = self._summary(uid)
        dive = self.db.load_dive(uid)
        if dive is None:
            raise LookupError(T("Cette plongée n'est plus dans le carnet."))
        stats = analytics.compute(
            dive, row.tank_volume, row.pressure_start, row.pressure_end,
            config.settings().gradient,
        )
        position = places.position(row.site)
        place = places.find(row.site) if map else None
        canvas = VectorCanvas(widths)
        sheets.draw(canvas, design, row, dive, stats, speed, place)
        missing = position if map and place is None else None
        return {
            "width": W, "height": H, "marks": canvas.marks, "placed": position is not None,
            "zone": missing and {
                "lat": missing[0], "lon": missing[1], "query": places.zone_query(*missing)},
        }

    def save_zone(self, lat: float, lon: float, content: str) -> None:
        """Range la reponse d'OpenStreetMap a la question de `draw_sheet`."""
        places.save_zone(lat, lon, content.encode())

    def save(self, uid: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Enregistre les champs donnes; les autres restent comme ils sont."""
        before = vars(self._summary(uid))
        changed = {
            name: value for name, value in fields.items()
            if name in EDITABLE and (
                value != before[name] if name in ("visibility", "weight")
                else value != (before[name] or type(value)()))
        }
        self.db.update_annotations(uid, **changed)
        measures = {name: value for name, value in fields.items() if name in MEASURES}
        if "started_at" in measures:
            measures["started_at"] = _dt.datetime.fromisoformat(measures["started_at"])
        self.db.update_record(uid, **measures)
        return self.dive(uid)

    def save_many(self, uids: list[str], fields: dict[str, Any]) -> dict[str, Any]:
        """Applique les memes valeurs a plusieurs plongees."""
        values = {name: value for name, value in fields.items() if name in EDITABLE}
        for uid in uids:
            self.db.update_annotations(uid, **values)
        return {"message": count_label(
            len(uids), "{count} plongée modifiée", "{count} plongées modifiées")}

    def add_dive(
        self, started_at: str, max_depth: float = 0, duration: int = 0,
        temp_min: float | None = None, salinity: str = "salt", site: str = "", buddy: str = "",
        training: bool = False,
    ) -> str:
        """Ajoute une plongee faite sans ordinateur; rend son identifiant."""
        uid = self.db.create_dive(
            _dt.datetime.fromisoformat(started_at), max_depth, duration, temp_min, salinity, site)
        self.db.update_annotations(uid, buddy=buddy, training=training)
        return uid

    def hide(self, uid: str) -> None:
        self.db.hide_dive(uid)

    def hidden(self) -> list[dict[str, Any]]:
        return [
            {
                "serial": row.device_serial, "fingerprint": row.fingerprint, "site": row.site,
                "date": dates.long_datetime(row.started_at) if row.started_at else "-",
                "max_depth": row.max_depth, "duration_text": pretty_duration(row.duration or 0),
            }
            for row in self.db.hidden_dives()
        ]

    def restore(self, serial: str, fingerprint: str) -> None:
        self.db.restore_hidden(serial, fingerprint)

    def join(self, uids: list[str]) -> str:
        joined = self.db.join_dives(uids)
        if joined is None:
            raise ValueError(
                T("Ces plongées ne peuvent pas être réunies : plus d'une heure les sépare."))
        return joined

    def separate(self, uid: str) -> None:
        self.db.separate_dive(uid)

    def suggestions(self) -> dict[str, list[str]]:
        """Noms deja saisis, pour completer la frappe."""
        rows = self.db.list_dives()
        return {
            name: sorted({getattr(row, name) for row in rows} - {""}, key=str.casefold)
            for name in ("site", "suit")
        } | {"buddy": sorted(
            {row.buddy for row in rows if row.buddy}
            | {group.name for group in history.companions(rows)}, key=str.casefold)}

    # -- sites --------------------------------------------------------------

    def position(self, site: str) -> dict[str, Any] | None:
        found = places.position(site)
        if found is None:
            return None
        return {"lat": found[0], "lon": found[1], "text": places.coordinates(*found)}

    def sites(self) -> list[dict[str, Any]]:
        """Les sites places, avec le nombre de plongees de chacun."""
        found: dict[str, dict[str, Any]] = {}
        for row in self.db.list_dives("asc"):
            spot = self.position(row.site)
            if spot:
                key = f"{spot['lat']},{spot['lon']}"
                found.setdefault(key, {"site": row.site, "dives": 0, **spot})["dives"] += 1
        return list(found.values())

    def set_position(self, site: str, lat: float, lon: float) -> dict[str, Any] | None:
        if not site.strip():
            raise ValueError(T("Donnez d'abord un nom au site."))
        if abs(lat) > places.MAX_LATITUDE or abs(lon) > 180:
            raise ValueError(T("Cette position est hors de la carte."))
        places.remember(site, round(lat, 4), round(lon, 4))
        return self.position(site)

    # -- statistiques -------------------------------------------------------

    def overview(self) -> dict[str, Any]:
        # Fosses et piscines restent dans la liste, pas dans les statistiques.
        rows = [row for row in self.db.list_dives() if not row.training]
        overview = analytics.compute_overview(rows)
        return {
            "total": overview.total_dives,
            "time": overview.total_duration_label,
            "max_depth": overview.max_depth,
            "avg_depth": overview.avg_max_depth,
            "avg_duration_text": pretty_duration(overview.avg_duration),
            "records": report.records_rows(overview, rows) if overview.total_dives else [],
            "per_month": [[dates.month_label(key), count] for key, count in overview.per_month],
            "per_year": overview.per_year,
            "per_site": overview.per_site,
            "depth_buckets": overview.depth_buckets,
            "duration_buckets": overview.duration_buckets,
            "depth_histogram": self.db.depth_histogram(),
            "sac": [
                [moment.isoformat(timespec="minutes"), value]
                for moment, value in overview.sac_progression
            ],
            "cumulative": [
                [moment.isoformat(timespec="minutes"), value]
                for moment, value in overview.cumulative_dives
            ],
        }

    # -- historique ---------------------------------------------------------

    def history(self) -> dict[str, Any]:
        """Souvenirs du jour, echeances, caps et annees a raconter."""
        rows, today = self.db.list_dives(), _dt.date.today()
        return {
            "memories": [{"text": item.text, "uid": item.row.uid, "date": dates.long_date(
                item.row.started_at)} for item in history.memories(rows, today)],
            "reminders": [vars(item) for item in history.reminders(self.db.diver(), today)],
            "next": history.next_text(rows),
            "milestones": [
                {"title": item.title, "uid": item.row.uid, "site": item.row.site,
                 "date": dates.short_date(item.row.started_at)}
                for item in history.milestones(rows)
            ],
            "years": history.years(rows),
        }

    def review(self, year: int) -> dict[str, Any]:
        found = history.review(self.db.list_dives(), year)
        return {
            "facts": found.facts(), "places": found.places, "people": found.people,
            "months": [[dates.short_month(index + 1), count]
                       for index, count in enumerate(found.months)],
        }

    def draw_year(self, year: int, widths: Widths) -> dict[str, Any]:
        """Bilan de l'annee en traces, comme `draw_sheet`."""
        canvas = VectorCanvas(widths)
        sheets.year.draw(canvas, history.review(self.db.list_dives(), year))
        return {"width": W, "height": H, "marks": canvas.marks}

    @staticmethod
    def _groups(groups: list[history.Group]) -> list[dict[str, Any]]:
        return [
            {"name": group.name, "count": len(group.rows), "count_text": group.count_text,
             "last": dates.short_date(group.last.started_at)}
            for group in groups
        ]

    def groups(self) -> dict[str, Any]:
        """Listes des binomes et des sites, les plus frequents d'abord."""
        rows = self.db.list_dives()
        return {"buddies": self._groups(history.companions(rows)),
                "sites": self._groups(history.sites(rows))}

    def group(self, kind: str, label: str) -> dict[str, Any]:
        """Page d'un binome (`buddy`) ou d'un site (`site`)."""
        rows = self.db.list_dives()
        found = history.find(
            history.companions(rows) if kind == "buddy" else history.sites(rows), label)
        if found is None:
            raise LookupError(T("Plus aucune plongée sous ce nom."))
        return {
            "name": found.name, "facts": history.group_facts(found),
            "months": history.month_rows(found) if kind == "site" else [],
            "others": found.places() if kind == "buddy" else found.people(),
            "position": self.position(found.name) if kind == "site" else None,
            "dives": [self._row(row) for row in found.rows],
        }

    # -- formation ----------------------------------------------------------

    def diver(self) -> dict[str, Any]:
        """Niveau, echeances et exercices valides."""
        values, today = self.db.diver(), _dt.date.today()
        days = {key: history.parse_day(values[key]) for key in history.deadline_labels()}
        return {
            "values": values,
            "deadlines": [
                {"key": key, "label": label, "late": bool(days[key] and days[key] < today),
                 "text": history.deadline_text(days[key], today) if days[key] else ""}
                for key, label in history.deadline_labels().items()
            ],
            "exercises": [
                {"uid": row.uid, "text": row.exercises, "title": sheet.title(row),
                 "date": dates.short_date(row.started_at)}
                for row in history.exercises(self.db.list_dives())
            ],
        }

    def set_diver(self, values: dict[str, str]) -> dict[str, Any]:
        self.db.update_diver(values)
        return self.diver()

    # -- reglages -----------------------------------------------------------

    def settings(self) -> dict[str, Any]:
        current = config.settings()
        return {name: getattr(current, name) for name in SETTINGS}

    def set_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        current = config.settings().copy()
        for name, value in values.items():
            if name in SETTINGS:
                setattr(current, name, type(getattr(current, name))(value))
        current.save()
        config.set_settings(current)
        return self.settings()

    def is_newer(self, version: str) -> bool:
        """Vrai si cette version publiee est plus recente que celle-ci."""
        return updates.is_newer(version)

    # -- imports ------------------------------------------------------------

    @staticmethod
    def _imported(result: ImportResult) -> dict[str, Any]:
        return {"message": result.message, "added": result.count, "errors": result.errors}

    def read_computer(
        self, link: Link, full: bool, progress: Callable[[str], None]
    ) -> dict[str, Any]:
        """Lit l'ordinateur branche; appele par la machine, pas par la page."""
        settings = config.settings()
        device = MaresDevice(
            LinkTransport(link, settings.timeout),  # type: ignore[arg-type]
            retries=settings.retries, retry_delay=settings.retry_delay,
            force_model=settings.force_model, packet_size=settings.packet_size,
        )
        try:
            result = import_dives(
                self.db, device, full=full, progress=lambda step, done, total: progress(step))
        finally:
            try:
                device.close()
            except TransportError as exc:
                log.warning("Fermeture du câble : %s", exc)
        return self._imported(result)

    def import_csv(self, text: str) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "carnet.csv"
            path.write_text(text, encoding="utf-8")
            content = parse_csv_file(path)
        annotate_known(self.db, content)
        result = import_rows(self.db, [row for row in content.rows if not row.duplicate])
        result.errors.extend(content.errors)
        return self._imported(result)

    def demo(self) -> dict[str, Any]:
        """Ajoute des plongees inventees, qui ne sont jamais synchronisees."""
        return self._imported(import_dives(self.db, SimulatedDevice()))

    def clear_demo(self) -> dict[str, Any]:
        rows = [row for row in self.db.list_dives() if row.device_serial == SIMULATED_SERIAL]
        for row in rows:
            self.db.delete_dive(row.uid)
        return {"message": count_label(
            len(rows), "{count} plongée inventée retirée", "{count} plongées inventées retirées")}

    # -- synchronisation ----------------------------------------------------

    def sync_start(self, repository: str) -> dict[str, Any]:
        """Commence une synchronisation; rend la premiere requete a envoyer."""
        self._exchange = sync.synchronize(self.db, repository)
        return self._advance(None)

    def sync_find(self) -> dict[str, Any]:
        """Cherche le depot du carnet avec la cle seule; meme echange que `sync_start`."""
        self._exchange = sync.find_repository()
        return self._advance(None)

    def sync_step(self, status: int, body: Any = None) -> dict[str, Any]:
        """Recoit la reponse de GitHub; rend la requete suivante, ou le bilan."""
        if self._exchange is None:
            raise RuntimeError(T("Aucune synchronisation en cours."))
        return self._advance(sync.Response(status, body))

    def _advance(self, response: sync.Response | None) -> dict[str, Any]:
        assert self._exchange is not None
        try:
            request = self._exchange.send(response)  # type: ignore[arg-type]
        except StopIteration as stop:
            self._exchange = None
            if isinstance(stop.value, str):
                return {"done": True, "repository": stop.value}
            result: sync.SyncResult = stop.value
            return {"done": True, "message": result.message, "changed": result.changed,
                    "conflicts": result.conflicts}
        except BaseException:
            self._exchange = None
            raise
        return {"done": False, "method": request.method, "url": sync.API + request.path,
                "body": request.body}

    def sync_forget(self) -> None:
        sync.forget(self.db)


#: Commandes ouvertes a la page.
COMMANDS = frozenset({
    "info", "dives", "dive", "save", "hide", "hidden", "restore", "join", "separate",
    "suggestions", "position", "sites", "set_position", "overview", "settings",
    "set_settings", "import_csv", "demo", "clear_demo", "sync_find", "sync_start", "sync_step",
    "sync_forget", "designs", "draw_sheet", "save_zone", "save_many", "add_dive", "history",
    "review", "draw_year", "groups", "group", "diver", "set_diver", "is_newer",
})

_session: Session | None = None


def session() -> Session:
    global _session
    if _session is None:
        _session = Session()
    return _session


def _answer(action: Callable[[], Any]) -> str:
    """Execute et emballe: `{"ok": ...}` ou `{"error": "phrase a afficher"}`."""
    try:
        return json.dumps({"ok": action()}, ensure_ascii=False)
    except (TimeoutError, ProtocolError, TransportError) as exc:
        silent = isinstance(exc, TimeoutError) or isinstance(exc.__cause__, TimeoutError)
        message = T(
            "L'ordinateur ne répond pas. Vérifiez que le clip est bien enfoncé sur "
            "les contacts et réveillez l'ordinateur, puis recommencez.") if silent else str(exc)
    except (sync.SyncError, CsvFormatError, LookupError, ValueError) as exc:
        message = str(exc)
    except Exception as exc:  # noqa: BLE001 - la page doit toujours pouvoir l'afficher
        log.exception("Commande en échec")
        message = f"{type(exc).__name__}: {exc}"
    return json.dumps({"error": message}, ensure_ascii=False)


def call(name: str, payload: str = "{}") -> str:
    """Execute une commande; `payload` est un objet JSON de ses parametres."""
    def run() -> Any:
        if name not in COMMANDS:
            raise ValueError(f"Commande inconnue : {name}")
        return getattr(session(), name)(**json.loads(payload or "{}"))
    return _answer(run)


def read_computer(link: Link, full: bool, progress: Callable[[str], None]) -> str:
    """Lit l'ordinateur de plongee; meme emballage que `call`."""
    return _answer(lambda: session().read_computer(link, full, progress))
