"""Persistance des plongees en SQLite.

Une plongee est identifiee par son empreinte materielle (date/heure encodee
dans l'entete) couplee au numero de serie de l'ordinateur: reimporter la meme
plongee ne cree donc jamais de doublon. Les octets bruts sont conserves, ce
qui permet de rejouer le decodage apres correction du parseur.

Masquer une plongee l'inscrit dans la table `ignored`: elle est retiree du
carnet et l'import ne la reprendra plus, meme lors d'une relecture complete.
C'est ce qu'il faut pour un ordinateur d'occasion, dont la memoire contient
les plongees de l'ancien proprietaire.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import sqlite3
import uuid
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path

from . import config
from .i18n import T, count_label
from .models import DeviceInfo, Dive, DiveMode, GasMix, Sample

log = logging.getLogger(__name__)

SCHEMA_VERSION = 6

#: Au-dela, deux enregistrements sont deux plongees (secondes).
MAX_JOIN_GAP = 3600

#: Emplacement de la base: dossier de l'application, ou celui de l'ancienne
#: version si un carnet y dort encore.
DEFAULT_DB_PATH = config.default_db_path()

#: Bloc et pressions supposes tant que le plongeur n'a rien saisi et que
#: l'ordinateur ne mesure rien. Ils permettent d'afficher une consommation des
#: le premier import; la fiche signale qu'il s'agit d'une hypothese. Les
#: parametres permettent de les remplacer par celles de son propre bloc.
DEFAULT_TANK_VOLUME = 12.0
DEFAULT_PRESSURE_START = 195.0
DEFAULT_PRESSURE_END = 52.0


class TankSource(str, Enum):
    """D'ou viennent le bloc et les pressions d'une plongee."""

    DEFAULT = "default"
    """Valeurs par defaut: l'ordinateur ne mesure rien, rien n'a ete saisi."""
    DEVICE = "device"
    """Pressions mesurees par un ordinateur a integration d'air."""
    USER = "user"
    """Valeurs saisies par le plongeur, qui priment sur tout le reste."""

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS devices (
    serial      TEXT PRIMARY KEY,
    model       TEXT NOT NULL,
    memory_size INTEGER DEFAULT 0,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dives (
    uid             TEXT PRIMARY KEY,
    device_serial   TEXT NOT NULL,
    fingerprint     TEXT NOT NULL,
    started_at      TEXT NOT NULL,
    mode            INTEGER NOT NULL,
    duration        INTEGER NOT NULL,
    max_depth       REAL NOT NULL,
    avg_depth       REAL,
    temp_min        REAL,
    temp_max        REAL,
    atmospheric     REAL,
    salinity        TEXT,
    units_metric    INTEGER DEFAULT 1,
    sample_interval INTEGER DEFAULT 5,
    settings        INTEGER DEFAULT 0,
    gasmixes        TEXT DEFAULT '[]',
    site            TEXT DEFAULT '',
    buddy           TEXT DEFAULT '',
    notes           TEXT DEFAULT '',
    rating          INTEGER DEFAULT 0,
    tank_volume     REAL DEFAULT {DEFAULT_TANK_VOLUME},
    pressure_start  REAL DEFAULT {DEFAULT_PRESSURE_START},
    pressure_end    REAL DEFAULT {DEFAULT_PRESSURE_END},
    tank_edited     INTEGER DEFAULT 0,
    tank_source     TEXT DEFAULT 'default',
    dive_number     INTEGER,
    training        INTEGER DEFAULT 0,
    joined_to       TEXT,
    visibility      REAL,
    weight          REAL,
    suit            TEXT DEFAULT '',
    drift           TEXT DEFAULT '',
    species         TEXT DEFAULT '',
    exercises       TEXT DEFAULT '',
    imported_at     TEXT NOT NULL,
    raw             BLOB,
    UNIQUE (device_serial, fingerprint)
);

CREATE INDEX IF NOT EXISTS idx_dives_started ON dives (started_at DESC);

CREATE TABLE IF NOT EXISTS samples (
    dive_uid    TEXT NOT NULL REFERENCES dives (uid) ON DELETE CASCADE,
    time        INTEGER NOT NULL,
    depth       REAL NOT NULL,
    temperature REAL,
    gasmix      INTEGER,
    pressure    REAL,
    PRIMARY KEY (dive_uid, time)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS ignored (
    device_serial TEXT NOT NULL,
    fingerprint   TEXT NOT NULL,
    started_at    TEXT,
    max_depth     REAL,
    duration      INTEGER,
    site          TEXT DEFAULT '',
    hidden_at     TEXT NOT NULL,
    PRIMARY KEY (device_serial, fingerprint)
);

CREATE TABLE IF NOT EXISTS imports (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    at            TEXT NOT NULL,
    device_serial TEXT,
    added         INTEGER DEFAULT 0,
    skipped       INTEGER DEFAULT 0,
    message       TEXT DEFAULT ''
);
"""

#: Colonnes ajoutees apres coup, avec leur definition pour les bases anciennes.
MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("tank_volume", f"REAL DEFAULT {DEFAULT_TANK_VOLUME}"),
    ("pressure_start", f"REAL DEFAULT {DEFAULT_PRESSURE_START}"),
    ("pressure_end", f"REAL DEFAULT {DEFAULT_PRESSURE_END}"),
    ("tank_edited", "INTEGER DEFAULT 0"),
    ("tank_source", "TEXT DEFAULT 'default'"),
    ("dive_number", "INTEGER"),
    ("training", "INTEGER DEFAULT 0"),
    ("joined_to", "TEXT"),
    ("visibility", "REAL"),
    ("weight", "REAL"),
    ("suit", "TEXT DEFAULT ''"),
    ("drift", "TEXT DEFAULT ''"),
    ("species", "TEXT DEFAULT ''"),
    ("exercises", "TEXT DEFAULT ''"),
)

MANUAL_SERIAL = "csv-import"
"""Numero de serie des plongees saisies a la main ou venues d'un tableur."""

DRIFTS = ("none", "light", "medium", "strong")
"""Forces de courant; une chaine vide quand le plongeur n'a rien note."""

DIVER_KEY = "plongeur"
DIVER_FIELDS = ("level", "level_date", "medical_until", "licence_until", "gear_until")
"""Ce qui concerne le plongeur et non une plongee; les dates sont en ISO."""


@dataclass
class DiveSummary:
    """Ligne de resume, sans le profil: ce qu'affiche la liste des plongees."""

    uid: str
    number: int
    started_at: _dt.datetime
    mode: DiveMode
    duration: int
    max_depth: float
    avg_depth: float | None
    temp_min: float | None
    temp_max: float | None
    gasmixes: list[GasMix]
    site: str = ""
    buddy: str = ""
    notes: str = ""
    rating: int = 0
    tank_volume: float = DEFAULT_TANK_VOLUME
    pressure_start: float = DEFAULT_PRESSURE_START
    pressure_end: float = DEFAULT_PRESSURE_END
    tank_edited: bool = False
    """Vrai si le plongeur a saisi lui-meme le bloc et les pressions."""
    tank_source: str = TankSource.DEFAULT.value
    """`default`, `device` ou `user`: d'ou viennent le bloc et les pressions."""
    device_serial: str = ""
    fingerprint: str = ""
    salinity: str = "salt"
    dive_number: int | None = None
    """Numero saisi par le plongeur; les plongees suivantes continuent a partir de la."""
    training: bool = False
    """Fosse ou piscine: gardee dans la liste, mais pas comptee comme plongee."""
    fraction: int = 0
    """Rang d'une fosse depuis la derniere vraie plongee: le 2 de `6.2`."""

    visibility: float | None = None
    """Visibilite en metres, si elle a ete notee."""
    weight: float | None = None
    """Lestage en kilos; zero veut dire sans plomb."""
    suit: str = ""
    drift: str = ""
    """Courant: une valeur de `DRIFTS`, ou rien."""
    species: str = ""
    """Ce que le plongeur a vu."""
    exercises: str = ""
    """Exercices valides pendant la plongee."""

    parts: int = 1
    """Nombre d'enregistrements de l'ordinateur joints en cette plongee."""
    surface: int = 0
    """Temps en surface entre ces enregistrements (s), hors de `duration`."""

    @property
    def manual(self) -> bool:
        """Saisie a la main: date, profondeur et duree peuvent etre corrigees."""
        return self.device_serial == MANUAL_SERIAL

    @property
    def drift_label(self) -> str:
        return {
            "none": T("aucun"), "light": T("faible"), "medium": T("moyen"), "strong": T("fort"),
        }.get(self.drift, "")

    @property
    def ended_at(self) -> _dt.datetime:
        return self.started_at + _dt.timedelta(seconds=self.duration + self.surface)

    @property
    def number_text(self) -> str:
        """`12`, ou `12.1` pour une fosse faite apres la plongee 12."""
        return f"{self.number}.{self.fraction}" if self.training else str(self.number)

    @property
    def duration_label(self) -> str:
        """Une duree de zero veut dire que personne ne l'a notee."""
        m, s = divmod(max(self.duration, 0), 60)
        return f"{m}:{s:02d}" if self.duration > 0 else "-"

    @property
    def depth_label(self) -> str:
        return f"{self.max_depth:.1f} m" if self.max_depth > 0 else "-"

    @property
    def pressures_known(self) -> bool:
        """Une pression de zero veut dire que le plongeur ne la connait pas."""
        return self.pressure_start > 0 and self.pressure_end > 0

    @property
    def pressure_label(self) -> str:
        """`200 → 50 bar`, ou `200 → ? bar` quand une des deux est inconnue."""
        if self.pressure_start <= 0 and self.pressure_end <= 0:
            return "-"
        start, end = (
            f"{value:.0f}" if value > 0 else "?"
            for value in (self.pressure_start, self.pressure_end)
        )
        return f"{start} → {end} bar"

    @property
    def gas_label(self) -> str:
        return " / ".join(g.label for g in self.gasmixes) if self.gasmixes else "-"

    @property
    def label(self) -> str:
        """Libelle court, pour les messages et la liste des plongees masquees."""
        place = f" · {self.site}" if self.site else ""
        return (
            f"{self.started_at:%d/%m/%Y %H:%M} · {self.depth_label} · "
            f"{self.duration_label}{place}"
        )


@dataclass
class HiddenDive:
    """Une plongee masquee, que l'import doit continuer d'ignorer."""

    device_serial: str
    fingerprint: str
    started_at: _dt.datetime | None
    max_depth: float | None
    duration: int | None
    site: str
    hidden_at: _dt.datetime | None

    @property
    def label(self) -> str:
        if self.started_at is None:
            return f"empreinte {self.fingerprint}"
        bits = [f"{self.started_at:%d/%m/%Y %H:%M}"]
        if self.max_depth:
            bits.append(f"{self.max_depth:.1f} m")
        if self.duration:
            minutes, seconds = divmod(self.duration, 60)
            bits.append(f"{minutes}:{seconds:02d}")
        if self.site:
            bits.append(self.site)
        return " · ".join(bits)


@dataclass
class ImportResult:
    """Bilan d'un import."""

    added: list[DiveSummary] = field(default_factory=list)
    skipped: int = 0
    ignored: int = 0
    errors: list[str] = field(default_factory=list)
    device: DeviceInfo | None = None

    @property
    def count(self) -> int:
        return len(self.added)

    @property
    def message(self) -> str:
        if self.count == 0 and not self.errors and not self.ignored:
            return T("Aucune nouvelle plongée : la base est à jour.")
        parts = []
        if self.count:
            parts.append(
                count_label(
                    self.count, "{count} plongée importée", "{count} plongées importées"
                )
            )
        if self.skipped:
            parts.append(
                count_label(
                    self.skipped, "{count} déjà connue", "{count} déjà connues"
                )
            )
        if self.ignored:
            parts.append(
                count_label(
                    self.ignored,
                    "{count} masquée ignorée",
                    "{count} masquées ignorées",
                )
            )
        if self.errors:
            parts.append(
                count_label(
                    len(self.errors), "{count} en erreur", "{count} en erreur"
                )
            )
        return ", ".join(parts) + "." if parts else T("Rien à importer.")


class Database:
    """Acces SQLite aux plongees."""

    def __init__(self, path: str | Path = DEFAULT_DB_PATH) -> None:
        self.path = Path(path)
        if self.path.parent and str(self.path.parent) not in ("", "."):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, detect_types=0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Database:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _migrate(self) -> None:
        self.conn.executescript(SCHEMA)
        # Bases creees par une version anterieure: on ajoute les colonnes
        # manquantes plutot que de refuser de les ouvrir.
        existing = {
            row["name"] for row in self.conn.execute("PRAGMA table_info(dives)")
        }
        for column, definition in MIGRATIONS:
            if column not in existing:
                log.info("Migration: ajout de la colonne dives.%s", column)
                self.conn.execute(f"ALTER TABLE dives ADD COLUMN {column} {definition}")
        # Les plongees importees avant l'introduction des valeurs par defaut
        # avaient un bloc a zero, ce qui empechait tout calcul de consommation.
        self.conn.execute(
            """
            UPDATE dives
            SET tank_volume = ?, pressure_start = ?, pressure_end = ?
            WHERE COALESCE(tank_edited, 0) = 0 AND COALESCE(tank_volume, 0) = 0
            """,
            (DEFAULT_TANK_VOLUME, DEFAULT_PRESSURE_START, DEFAULT_PRESSURE_END),
        )
        # Bases anterieures a la colonne `tank_source`: un bloc saisi par le
        # plongeur reste un bloc saisi par le plongeur.
        self.conn.execute(
            """
            UPDATE dives SET tank_source = ?
            WHERE COALESCE(tank_edited, 0) = 1 AND COALESCE(tank_source, '') <> ?
            """,
            (TankSource.USER.value, TankSource.USER.value),
        )
        self.conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        self.conn.commit()

    # -- ecriture -----------------------------------------------------------

    def upsert_device(self, info: DeviceInfo) -> None:
        now = _dt.datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            """
            INSERT INTO devices (serial, model, memory_size, first_seen, last_seen)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (serial) DO UPDATE SET
                model = excluded.model,
                memory_size = excluded.memory_size,
                last_seen = excluded.last_seen
            """,
            (info.serial, info.model_name, info.memory_size, now, now),
        )
        self.conn.commit()

    def tank_defaults(self, dive: Dive) -> tuple[float, float, float, str]:
        """Bloc et pressions a inscrire pour une plongee qui arrive.

        Les pressions mesurees par un ordinateur a integration d'air ont la
        priorite; a defaut on reprend le bloc declare dans les parametres.
        """
        preferences = config.settings()
        tank = dive.measured_tank if preferences.use_device_tank else None
        if tank is not None:
            volume = tank.volume or preferences.tank_volume
            return (
                volume,
                tank.begin_pressure,
                tank.end_pressure,
                TankSource.DEVICE.value,
            )
        return (
            preferences.tank_volume,
            preferences.pressure_start,
            preferences.pressure_end,
            TankSource.DEFAULT.value,
        )

    def add_dive(self, dive: Dive, site: str = "") -> bool:
        """Insere une plongee. Renvoie False si elle etait deja en base."""
        if self.has_dive(dive.device_serial, dive.fingerprint):
            return False

        now = _dt.datetime.now().isoformat(timespec="seconds")
        gasmixes = json.dumps([[g.oxygen, g.helium] for g in dive.gasmixes])
        volume, start, end, source = self.tank_defaults(dive)
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO dives (
                    uid, device_serial, fingerprint, started_at, mode, duration,
                    max_depth, avg_depth, temp_min, temp_max, atmospheric,
                    salinity, units_metric, sample_interval, settings, gasmixes,
                    site, tank_volume, pressure_start, pressure_end, tank_edited,
                    tank_source, imported_at, raw
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                          ?, ?, 0, ?, ?, ?)
                """,
                (
                    dive.uid,
                    dive.device_serial,
                    dive.fingerprint,
                    dive.datetime.isoformat(timespec="seconds"),
                    int(dive.mode),
                    dive.duration,
                    dive.max_depth,
                    dive.avg_depth,
                    dive.temperature_min,
                    dive.temperature_max,
                    dive.atmospheric,
                    dive.salinity,
                    int(dive.units_metric),
                    dive.sample_interval,
                    dive.settings,
                    gasmixes,
                    site,
                    volume,
                    start,
                    end,
                    source,
                    now,
                    dive.raw,
                ),
            )
            self.conn.executemany(
                """
                INSERT OR REPLACE INTO samples
                    (dive_uid, time, depth, temperature, gasmix, pressure)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (dive.uid, s.time, s.depth, s.temperature, s.gasmix, s.pressure)
                    for s in dive.samples
                ],
            )
        return True

    def log_import(self, result: ImportResult) -> None:
        self.conn.execute(
            """
            INSERT INTO imports (at, device_serial, added, skipped, message)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                _dt.datetime.now().isoformat(timespec="seconds"),
                result.device.serial if result.device else None,
                result.count,
                result.skipped,
                result.message,
            ),
        )
        self.conn.commit()

    def update_annotations(
        self,
        uid: str,
        *,
        site: str | None = None,
        buddy: str | None = None,
        notes: str | None = None,
        rating: int | None = None,
        tank_volume: float | None = None,
        pressure_start: float | None = None,
        pressure_end: float | None = None,
        dive_number: int | None = None,
        training: bool | None = None,
        visibility: float | None = None,
        weight: float | None = None,
        suit: str | None = None,
        drift: str | None = None,
        species: str | None = None,
        exercises: str | None = None,
    ) -> None:
        """Met a jour les champs saisis par le plongeur.

        `None` laisse un champ tel quel; `dive_number=0` retire le numero, et
        une pression de zero la declare inconnue. Une visibilite ou un lestage
        negatif efface la valeur.
        """
        updates: dict[str, object | None] = {
            "site": site,
            "buddy": buddy,
            "notes": notes,
            "rating": rating,
            "tank_volume": tank_volume,
            "pressure_start": pressure_start,
            "pressure_end": pressure_end,
            "suit": suit,
            "drift": drift,
            "species": species,
            "exercises": exercises,
        }
        pairs = {key: value for key, value in updates.items() if value is not None}
        if dive_number is not None:
            pairs["dive_number"] = dive_number or None
        if training is not None:
            pairs["training"] = int(training)
        for name, value in (("visibility", visibility), ("weight", weight)):
            if value is not None:
                pairs[name] = value if value >= 0 else None
        if not pairs:
            return
        if {"tank_volume", "pressure_start", "pressure_end"} & pairs.keys():
            row = self.conn.execute(
                "SELECT tank_source FROM dives WHERE uid = ?", (uid,)
            ).fetchone()
            if row is not None and (row["tank_source"] or "default") == TankSource.DEFAULT.value:
                # La base garde le bloc habituel: la pression que le plongeur
                # n'a pas saisie ne doit pas passer pour une vraie.
                pairs.setdefault("pressure_start", 0.0)
                pairs.setdefault("pressure_end", 0.0)
            pairs["tank_edited"] = 1
            pairs["tank_source"] = TankSource.USER.value
        assignments = ", ".join(f"{key} = ?" for key in pairs)
        with self.conn:
            self.conn.execute(
                f"UPDATE dives SET {assignments} WHERE uid = ?", (*pairs.values(), uid)
            )

    def create_dive(
        self,
        started_at: _dt.datetime,
        max_depth: float = 0.0,
        duration: int = 0,
        temp_min: float | None = None,
        salinity: str = "salt",
        site: str = "",
    ) -> str:
        """Ajoute une plongee faite sans ordinateur; rend son identifiant."""
        dive = Dive(
            datetime=started_at, mode=DiveMode.AIR, max_depth=max_depth, avg_depth=None,
            duration=duration, temperature_min=temp_min, salinity=salinity,
            gasmixes=[GasMix()], device_serial=MANUAL_SERIAL,
            fingerprint=uuid.uuid4().hex[:20],
        )
        self.add_dive(dive, site=site)
        return dive.uid

    def update_record(
        self, uid: str, *, started_at: _dt.datetime | None = None,
        max_depth: float | None = None, duration: int | None = None,
        temp_min: float | None = None,
    ) -> None:
        """Corrige les mesures d'une plongee saisie a la main, jamais celles d'un ordinateur.

        Une temperature sous -5 °C efface la valeur.
        """
        pairs: dict[str, object | None] = {}
        if started_at is not None:
            pairs["started_at"] = started_at.isoformat(timespec="seconds")
        if max_depth is not None:
            pairs["max_depth"] = max_depth
        if duration is not None:
            pairs["duration"] = duration
        if temp_min is not None:
            pairs["temp_min"] = temp_min if temp_min > -5 else None
        if not pairs:
            return
        assignments = ", ".join(f"{key} = ?" for key in pairs)
        with self.conn:
            self.conn.execute(
                f"UPDATE dives SET {assignments} WHERE uid = ? AND device_serial = ?",
                (*pairs.values(), uid, MANUAL_SERIAL),
            )

    # -- plongeur -----------------------------------------------------------

    def diver(self) -> dict[str, str]:
        """Niveau et echeances du plongeur; une chaine vide si rien n'est note."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (DIVER_KEY,)).fetchone()
        known = json.loads(row["value"]) if row else {}
        return {name: str(known.get(name, "")) for name in DIVER_FIELDS}

    def update_diver(self, values: dict[str, str]) -> None:
        with self.conn:
            self.write_diver(values)

    def write_diver(self, values: dict[str, str]) -> None:
        """Comme `update_diver`, dans la transaction en cours."""
        content = self.diver() | {k: v for k, v in values.items() if k in DIVER_FIELDS}
        self.conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            (DIVER_KEY, json.dumps(content, ensure_ascii=False)),
        )

    def number_dives(self, uids: Iterable[str], first: int) -> None:
        """Numerote des plongees a la suite, dans l'ordre donne."""
        with self.conn:
            self.conn.executemany(
                "UPDATE dives SET dive_number = ? WHERE uid = ?",
                [(first + rank, uid) for rank, uid in enumerate(uids)],
            )

    # -- jonction -----------------------------------------------------------

    def join_dives(self, uids: Iterable[str]) -> str | None:
        """Reunit plusieurs enregistrements en une seule plongee.

        L'ordinateur ferme la plongee apres trois minutes en surface: une
        remontee d'exercice la coupe en deux. Les enregistrements restent
        intacts en base, `separate_dive` les rend. Renvoie l'identifiant de la
        plongee obtenue, ou None s'il n'y a rien a joindre ou si plus de
        `MAX_JOIN_GAP` les separe.
        """
        wanted = set(uids)
        chosen = [row for row in self.list_dives("asc") if row.uid in wanted]
        if len(chosen) < 2:
            return None
        for previous, current in zip(chosen, chosen[1:]):
            if (current.started_at - previous.ended_at).total_seconds() > MAX_JOIN_GAP:
                return None
        first = chosen[0]
        notes = "\n".join(row.notes for row in chosen if row.notes)
        with self.conn:
            for row in chosen[1:]:
                self.conn.execute(
                    "UPDATE dives SET joined_to = ? WHERE uid = ? OR joined_to = ?",
                    (first.uid, row.uid, row.uid),
                )
            self.conn.execute(
                "UPDATE dives SET notes = ? WHERE uid = ?", (notes, first.uid)
            )
        return first.uid

    def separate_dive(self, uid: str) -> None:
        """Annule `join_dives`: chaque enregistrement redevient une plongee."""
        with self.conn:
            self.conn.execute(
                "UPDATE dives SET joined_to = NULL WHERE joined_to = ?", (uid,)
            )

    def _joined_uids(self, uid: str) -> list[str]:
        rows = self.conn.execute(
            "SELECT uid FROM dives WHERE joined_to = ? ORDER BY started_at", (uid,)
        ).fetchall()
        return [row["uid"] for row in rows]

    # -- masquage -----------------------------------------------------------

    def hide_dive(self, uid: str) -> bool:
        """Retire une plongee du carnet et interdit sa reimportation.

        Utile pour les plongees de l'ancien proprietaire d'un ordinateur
        d'occasion: elles restent dans la memoire de l'appareil, mais l'import
        ne les reprendra plus.
        """
        for part in self._joined_uids(uid):
            self.hide_dive(part)
        row = self.conn.execute(
            """
            SELECT device_serial, fingerprint, started_at, max_depth, duration, site
            FROM dives WHERE uid = ?
            """,
            (uid,),
        ).fetchone()
        if row is None:
            return False
        with self.conn:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO ignored (
                    device_serial, fingerprint, started_at, max_depth, duration,
                    site, hidden_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["device_serial"],
                    row["fingerprint"],
                    row["started_at"],
                    row["max_depth"],
                    row["duration"],
                    row["site"] or "",
                    _dt.datetime.now().isoformat(timespec="seconds"),
                ),
            )
            self.conn.execute("DELETE FROM samples WHERE dive_uid = ?", (uid,))
            self.conn.execute("DELETE FROM dives WHERE uid = ?", (uid,))
        return True

    def restore_hidden(self, device_serial: str, fingerprint: str) -> None:
        """Reautorise l'import d'une plongee masquee."""
        with self.conn:
            self.conn.execute(
                "DELETE FROM ignored WHERE device_serial = ? AND fingerprint = ?",
                (device_serial, fingerprint),
            )

    def hidden_dives(self) -> list[HiddenDive]:
        rows = self.conn.execute(
            "SELECT * FROM ignored ORDER BY started_at DESC"
        ).fetchall()
        return [
            HiddenDive(
                device_serial=row["device_serial"],
                fingerprint=row["fingerprint"],
                started_at=_parse_datetime(row["started_at"]),
                max_depth=row["max_depth"],
                duration=row["duration"],
                site=row["site"] or "",
                hidden_at=_parse_datetime(row["hidden_at"]),
            )
            for row in rows
        ]

    def ignored_fingerprints(self, device_serial: str) -> set[str]:
        rows = self.conn.execute(
            "SELECT fingerprint FROM ignored WHERE device_serial = ?", (device_serial,)
        ).fetchall()
        return {row["fingerprint"] for row in rows}

    def hidden_count(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) AS n FROM ignored").fetchone()
        return int(row["n"])

    def delete_dive(self, uid: str) -> None:
        """Supprime une plongee sans interdire sa reimportation."""
        for part in self._joined_uids(uid):
            self.delete_dive(part)
        with self.conn:
            self.conn.execute("DELETE FROM samples WHERE dive_uid = ?", (uid,))
            self.conn.execute("DELETE FROM dives WHERE uid = ?", (uid,))

    # -- lecture ------------------------------------------------------------

    def has_dive(self, device_serial: str, fingerprint: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM dives WHERE device_serial = ? AND fingerprint = ?",
            (device_serial, fingerprint),
        ).fetchone()
        return row is not None

    def last_fingerprint(self, device_serial: str) -> bytes | None:
        """Empreinte de la plongee la plus recente deja en base.

        Elle sert de point d'arret lors de l'import: l'ordinateur restitue ses
        plongees de la plus recente a la plus ancienne.
        """
        row = self.conn.execute(
            """
            SELECT fingerprint FROM dives
            WHERE device_serial = ?
            ORDER BY started_at DESC LIMIT 1
            """,
            (device_serial,),
        ).fetchone()
        if row is None:
            return None
        try:
            return bytes.fromhex(row["fingerprint"])
        except ValueError:
            return None

    def known_fingerprints(self, device_serial: str) -> set[str]:
        rows = self.conn.execute(
            "SELECT fingerprint FROM dives WHERE device_serial = ?", (device_serial,)
        ).fetchall()
        return {row["fingerprint"] for row in rows}

    def list_dives(self, order: str = "desc") -> list[DiveSummary]:
        """Renvoie les resumes, numerotes par `assign_numbers`."""
        direction = "DESC" if order.lower() == "desc" else "ASC"
        rows = self.conn.execute(
            f"""
            SELECT uid, device_serial, fingerprint, started_at, mode, duration,
                   max_depth, avg_depth, temp_min, temp_max, gasmixes, site,
                   buddy, notes, rating, salinity, tank_volume, pressure_start,
                   pressure_end, tank_edited, tank_source, dive_number,
                   training, joined_to, visibility, weight, suit, drift,
                   species, exercises
            FROM dives
            ORDER BY started_at {direction}
            """
        ).fetchall()
        summaries = [
            self._summary_from_row(row) for row in rows if row["joined_to"] is None
        ]
        by_uid = {summary.uid: summary for summary in summaries}
        parts = [row for row in rows if row["joined_to"] in by_uid]
        for row in sorted(parts, key=lambda row: row["started_at"]):
            _absorb(by_uid[row["joined_to"]], self._summary_from_row(row))
        assign_numbers(sorted(summaries, key=lambda summary: summary.started_at))
        return summaries

    def load_dive(self, uid: str) -> Dive | None:
        """Recharge une plongee complete, profil inclus."""
        dive = self._load_record(uid)
        if dive is not None:
            for part_uid in self._joined_uids(uid):
                part = self._load_record(part_uid)
                if part is not None:
                    _append_record(dive, part)
        return dive

    def _load_record(self, uid: str) -> Dive | None:
        """Un enregistrement de l'ordinateur, sans ceux qui lui sont joints."""
        row = self.conn.execute("SELECT * FROM dives WHERE uid = ?", (uid,)).fetchone()
        if row is None:
            return None
        samples = [
            Sample(
                time=s["time"],
                depth=s["depth"],
                temperature=s["temperature"],
                gasmix=s["gasmix"],
                pressure=s["pressure"],
            )
            for s in self.conn.execute(
                "SELECT * FROM samples WHERE dive_uid = ? ORDER BY time", (uid,)
            )
        ]
        return Dive(
            datetime=_dt.datetime.fromisoformat(row["started_at"]),
            mode=DiveMode(row["mode"]),
            max_depth=row["max_depth"],
            avg_depth=row["avg_depth"],
            duration=row["duration"],
            sample_interval=row["sample_interval"],
            temperature_min=row["temp_min"],
            temperature_max=row["temp_max"],
            atmospheric=row["atmospheric"],
            salinity=row["salinity"] or "salt",
            units_metric=bool(row["units_metric"]),
            gasmixes=_decode_gasmixes(row["gasmixes"]),
            samples=samples,
            settings=row["settings"],
            device_serial=row["device_serial"],
            fingerprint=row["fingerprint"],
            raw=row["raw"] or b"",
        )

    def devices(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM devices ORDER BY last_seen DESC"
        ).fetchall()

    def import_history(self, limit: int = 20) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM imports ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()

    def depth_histogram(self, bucket: float = 3.0) -> list[tuple[float, int]]:
        """Temps cumule passe par tranche de profondeur, tous profils confondus.

        Renvoie `(borne_basse_de_tranche, secondes)`. Le pas de temps vient de
        l'intervalle d'echantillonnage propre a chaque plongee.
        """
        rows = self.conn.execute(
            """
            SELECT CAST(s.depth / ? AS INTEGER) AS slot,
                   SUM(d.sample_interval) AS seconds
            FROM samples s
            JOIN dives d ON d.uid = s.dive_uid
            JOIN dives main ON main.uid = COALESCE(d.joined_to, d.uid)
            WHERE s.depth >= 0.5 AND COALESCE(main.training, 0) = 0
            GROUP BY slot
            ORDER BY slot
            """,
            (bucket,),
        ).fetchall()
        return [(row["slot"] * bucket, int(row["seconds"] or 0)) for row in rows]

    def _summary_from_row(self, row: sqlite3.Row) -> DiveSummary:
        source = row["tank_source"] or TankSource.DEFAULT.value
        # Les pressions habituelles ne sont qu'une supposition: tant que rien
        # n'est saisi ni mesure, la plongee n'en a pas.
        known = source != TankSource.DEFAULT.value
        return DiveSummary(
            uid=row["uid"],
            number=0,
            started_at=_dt.datetime.fromisoformat(row["started_at"]),
            mode=DiveMode(row["mode"]),
            duration=row["duration"],
            max_depth=row["max_depth"],
            avg_depth=row["avg_depth"],
            temp_min=row["temp_min"],
            temp_max=row["temp_max"],
            gasmixes=_decode_gasmixes(row["gasmixes"]),
            site=row["site"] or "",
            buddy=row["buddy"] or "",
            notes=row["notes"] or "",
            rating=row["rating"] or 0,
            tank_volume=row["tank_volume"] or 0.0,
            pressure_start=row["pressure_start"] or 0.0 if known else 0.0,
            pressure_end=row["pressure_end"] or 0.0 if known else 0.0,
            tank_edited=bool(row["tank_edited"]),
            tank_source=source,
            device_serial=row["device_serial"],
            fingerprint=row["fingerprint"],
            salinity=row["salinity"] or "salt",
            dive_number=row["dive_number"],
            training=bool(row["training"]),
            visibility=row["visibility"],
            weight=row["weight"],
            suit=row["suit"] or "",
            drift=row["drift"] or "",
            species=row["species"] or "",
            exercises=row["exercises"] or "",
        )

    # -- import -------------------------------------------------------------

    def import_dives(
        self, dives: Iterable[tuple[Dive, str]], device: DeviceInfo | None = None
    ) -> ImportResult:
        """Insere une serie de plongees et journalise le bilan."""
        result = ImportResult(device=device)
        if device:
            self.upsert_device(device)
        for dive, site in dives:
            try:
                if self.add_dive(dive, site=site):
                    summary = self._summary_of(dive.uid)
                    if summary:
                        result.added.append(summary)
                else:
                    result.skipped += 1
            except sqlite3.Error as exc:
                result.errors.append(f"{dive.datetime:%Y-%m-%d %H:%M}: {exc}")
        self.log_import(result)
        return result

    def _summary_of(self, uid: str) -> DiveSummary | None:
        return next((row for row in self.list_dives() if row.uid == uid), None)


def _surface_gap(end: _dt.datetime, start: _dt.datetime) -> int:
    """Secondes entre deux enregistrements; les dates ne sont qu'a la minute pres."""
    return max(int((start - end).total_seconds()), 0)


def _absorb(main: DiveSummary, part: DiveSummary) -> None:
    """Ajoute au resume `main` l'enregistrement `part`, qui le suit."""
    total = main.duration + part.duration
    if main.avg_depth is not None and part.avg_depth is not None and total:
        weighted = main.avg_depth * main.duration + part.avg_depth * part.duration
        main.avg_depth = round(weighted / total, 1)
    main.surface += _surface_gap(main.ended_at, part.started_at)
    main.duration = total
    main.max_depth = max(main.max_depth, part.max_depth)
    lows = [t for t in (main.temp_min, part.temp_min) if t is not None]
    highs = [t for t in (main.temp_max, part.temp_max) if t is not None]
    main.temp_min = min(lows, default=None)
    main.temp_max = max(highs, default=None)
    main.gasmixes += [mix for mix in part.gasmixes if mix not in main.gasmixes]
    main.parts += 1


def _append_record(dive: Dive, part: Dive) -> None:
    """Met bout a bout deux profils, avec un passage en surface entre les deux."""
    gap = _surface_gap(dive.end_datetime, part.datetime)
    end = dive.duration + dive.surface
    offset = end + gap
    samples = [sample for sample in dive.samples if sample.time <= end]
    if gap and samples:
        # Deux points suffisent a tracer la surface sans peser sur la moyenne.
        edge = min(30, gap // 3)
        temperature = samples[-1].temperature
        mix = samples[-1].gasmix
        samples += [
            Sample(time=moment, depth=0.0, temperature=temperature, gasmix=mix)
            for moment in sorted({end + edge, offset - edge})
        ]
    mixes = dive.gasmixes + [mix for mix in part.gasmixes if mix not in dive.gasmixes]
    for sample in part.samples:
        index = sample.gasmix
        if index is not None and index < len(part.gasmixes):
            index = mixes.index(part.gasmixes[index])
        samples.append(replace(sample, time=sample.time + offset, gasmix=index))
    lows = [t for t in (dive.temperature_min, part.temperature_min) if t is not None]
    highs = [t for t in (dive.temperature_max, part.temperature_max) if t is not None]
    dive.temperature_min = min(lows, default=None)
    dive.temperature_max = max(highs, default=None)
    dive.max_depth = max(dive.max_depth, part.max_depth)
    dive.gasmixes = mixes
    dive.samples = samples
    dive.surface += gap
    dive.duration += part.duration


def assign_numbers(ordered: list[DiveSummary]) -> None:
    """Numerote des plongees donnees de la plus ancienne a la plus recente.

    Un numero saisi sert de point de depart: les plongees suivantes continuent,
    et celles d'avant remontent jusqu'a lui. Les fosses et piscines ne font pas
    avancer le compte, elles prennent une decimale (6.1, 6.2, puis 7).
    """
    counted = [row for row in ordered if not row.training]
    current = 0
    for rank, row in enumerate(counted):
        if row.dive_number is not None:
            current = max(row.dive_number - rank - 1, 0)
            break
    fraction = 0
    for row in ordered:
        if row.training:
            fraction += 1
            row.fraction = fraction
        else:
            current = current + 1 if row.dive_number is None else row.dive_number
            fraction = row.fraction = 0
        row.number = current


def _decode_gasmixes(raw: str | None) -> list[GasMix]:
    if not raw:
        return []
    try:
        return [GasMix(oxygen=int(o), helium=int(he)) for o, he in json.loads(raw)]
    except (ValueError, TypeError):
        log.warning("Melanges illisibles en base: %r", raw)
        return []


def _parse_datetime(value: str | None) -> _dt.datetime | None:
    if not value:
        return None
    try:
        return _dt.datetime.fromisoformat(value)
    except ValueError:
        return None


def iter_samples(db: Database, uid: str) -> Iterator[Sample]:
    """Itere les echantillons d'une plongee sans charger tout l'objet."""
    for row in db.conn.execute(
        "SELECT * FROM samples WHERE dive_uid = ? ORDER BY time", (uid,)
    ):
        yield Sample(
            time=row["time"],
            depth=row["depth"],
            temperature=row["temperature"],
            gasmix=row["gasmix"],
            pressure=row["pressure"],
        )
