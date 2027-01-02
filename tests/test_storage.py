"""Tests de la base: doublons, valeurs de bloc par defaut, masquage."""

from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from thermocline.importer import import_dives
from thermocline.simulator import SimulatedDevice
from thermocline.storage import (
    DEFAULT_PRESSURE_END,
    DEFAULT_TANK_VOLUME,
    Database,
)


class DatabaseTestCase(unittest.TestCase):
    """Base neuve dans un dossier temporaire, remplie par le simulateur."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "dives.sqlite"
        self.db = Database(self.path)
        # Un seul appareil par test: il date ses plongees a la minute pres, et
        # deux appareils crees de part et d'autre d'une minute different.
        self.device = SimulatedDevice()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def fill(self, count: int | None = None) -> None:
        device = self.device if count is None else SimulatedDevice(count=count)
        import_dives(self.db, device)


class ImportTests(DatabaseTestCase):
    def test_import_then_reimport_adds_nothing(self) -> None:
        first = import_dives(self.db, self.device)
        self.assertGreater(first.count, 0)

        second = import_dives(self.db, self.device)
        self.assertEqual(second.count, 0)
        self.assertEqual(len(self.db.list_dives()), first.count)

    def test_numbering_follows_chronology(self) -> None:
        self.fill()
        rows = self.db.list_dives(order="asc")
        self.assertEqual([row.number for row in rows], list(range(1, len(rows) + 1)))
        self.assertEqual(rows, sorted(rows, key=lambda r: r.started_at))


class DiveNumberTests(DatabaseTestCase):
    def test_number_is_optional_and_removable(self) -> None:
        self.fill(count=2)
        row = self.db.list_dives()[0]
        self.assertIsNone(row.dive_number)

        self.db.update_annotations(row.uid, dive_number=128)
        self.assertEqual(self.db.list_dives()[0].number, 128)
        self.db.update_annotations(row.uid, site="Ailleurs")
        self.assertEqual(self.db.list_dives()[0].dive_number, 128)
        self.db.update_annotations(row.uid, dive_number=0)
        self.assertIsNone(self.db.list_dives()[0].dive_number)

    def test_numbering_a_selection_in_sequence(self) -> None:
        self.fill(count=3)
        rows = self.db.list_dives(order="asc")
        self.db.number_dives([row.uid for row in rows], 100)
        self.assertEqual(
            [row.dive_number for row in self.db.list_dives(order="asc")], [100, 101, 102]
        )

    def texts(self) -> list[str]:
        return [row.number_text for row in self.db.list_dives(order="asc")]

    def test_numbers_carry_on_from_the_one_entered(self) -> None:
        self.fill(count=5)
        rows = self.db.list_dives(order="asc")
        self.assertEqual(self.texts(), ["1", "2", "3", "4", "5"])
        self.db.update_annotations(rows[2].uid, dive_number=7)
        self.assertEqual(self.texts(), ["5", "6", "7", "8", "9"])

    def test_joined_dives_become_one_and_can_be_split(self) -> None:
        self.fill(count=3)
        a, b, c = self.db.list_dives(order="asc")
        self.assertIsNone(self.db.join_dives([a.uid, b.uid]))  # trop eloignees
        close = (a.ended_at + dt.timedelta(minutes=4)).isoformat(timespec="seconds")
        self.db.conn.execute(
            "UPDATE dives SET started_at = ? WHERE uid = ?", (close, b.uid)
        )
        before = self.db.depth_histogram()
        self.assertEqual(self.db.join_dives([b.uid, a.uid]), a.uid)

        joined, last = self.db.list_dives(order="asc")
        self.assertEqual((joined.uid, joined.parts, joined.surface), (a.uid, 2, 240))
        self.assertEqual(joined.duration, a.duration + b.duration)
        self.assertEqual(joined.max_depth, max(a.max_depth, b.max_depth))
        self.assertEqual((joined.number, last.number), (1, 2))
        self.assertEqual(self.db.depth_histogram(), before)
        dive = self.db.load_dive(a.uid)
        times = [sample.time for sample in dive.samples]
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual(dive.end_datetime, joined.ended_at)

        self.db.separate_dive(a.uid)
        self.assertEqual(
            [row.uid for row in self.db.list_dives(order="asc")], [a.uid, b.uid, c.uid]
        )

    def test_hiding_a_joined_dive_hides_every_part(self) -> None:
        self.fill(count=2)
        a, b = self.db.list_dives(order="asc")
        self.db.conn.execute(
            "UPDATE dives SET joined_to = ? WHERE uid = ?", (a.uid, b.uid)
        )
        self.db.hide_dive(a.uid)
        self.assertEqual((len(self.db.list_dives()), self.db.hidden_count()), (0, 2))

    def test_training_dives_get_a_decimal(self) -> None:
        self.fill(count=5)
        rows = self.db.list_dives(order="asc")
        for index in (0, 1, 3):
            self.db.update_annotations(rows[index].uid, training=True)
        self.db.update_annotations(rows[2].uid, dive_number=7)
        self.assertEqual(self.texts(), ["6.1", "6.2", "7", "7.1", "8"])

    def test_training_dives_are_left_out_of_the_histogram(self) -> None:
        self.fill(count=2)
        before = sum(seconds for _, seconds in self.db.depth_histogram())
        self.db.update_annotations(self.db.list_dives()[0].uid, training=True)
        self.assertLess(sum(s for _, s in self.db.depth_histogram()), before)

    def test_older_database_gains_the_column(self) -> None:
        self.fill(count=2)
        self.db.conn.execute("ALTER TABLE dives DROP COLUMN dive_number")
        self.db.conn.commit()
        self.db.close()
        self.db = Database(self.path)
        self.assertEqual(len(self.db.list_dives()), 2)
        self.assertIsNone(self.db.list_dives()[0].dive_number)


class TankDefaultTests(DatabaseTestCase):
    def test_new_dives_get_default_tank(self) -> None:
        self.fill(count=2)
        row = self.db.list_dives()[0]
        self.assertEqual(row.tank_volume, DEFAULT_TANK_VOLUME)
        # Les pressions habituelles sont une supposition: rien n'est calcule avec.
        self.assertEqual((row.pressure_start, row.pressure_end), (0, 0))
        self.assertFalse(row.pressures_known)
        self.assertFalse(row.tank_edited)

    def test_saving_the_tank_marks_it_as_entered(self) -> None:
        self.fill(count=2)
        row = self.db.list_dives()[0]
        self.db.update_annotations(row.uid, tank_volume=15.0)

        updated = self.db.list_dives()[0]
        self.assertEqual(updated.tank_volume, 15.0)
        self.assertEqual((updated.pressure_start, updated.pressure_end), (0, 0))
        self.assertTrue(updated.tank_edited)

    def test_notes_alone_do_not_mark_the_tank(self) -> None:
        self.fill(count=2)
        row = self.db.list_dives()[0]
        self.db.update_annotations(row.uid, site="Les Moyades")

        updated = self.db.list_dives()[0]
        self.assertEqual(updated.site, "Les Moyades")
        self.assertFalse(updated.tank_edited)


class HiddenDiveTests(DatabaseTestCase):
    def test_hidden_dive_leaves_the_logbook(self) -> None:
        self.fill()
        rows = self.db.list_dives()
        target = rows[0]

        self.assertTrue(self.db.hide_dive(target.uid))
        remaining = self.db.list_dives()

        self.assertEqual(len(remaining), len(rows) - 1)
        self.assertNotIn(target.uid, [row.uid for row in remaining])
        self.assertEqual(self.db.hidden_count(), 1)
        self.assertIn(
            target.fingerprint, self.db.ignored_fingerprints(target.device_serial)
        )
        # Le profil part avec la plongee.
        self.assertIsNone(self.db.load_dive(target.uid))

    def test_hidden_dive_is_not_reimported(self) -> None:
        self.fill()
        target = self.db.list_dives()[0]
        self.db.hide_dive(target.uid)
        before = len(self.db.list_dives())

        # Relecture complete: l'ordinateur repropose toutes ses plongees.
        result = import_dives(self.db, self.device, full=True)

        self.assertEqual(result.count, 0)
        self.assertEqual(result.ignored, 1)
        self.assertEqual(len(self.db.list_dives()), before)

    def test_hidden_entry_keeps_a_readable_label(self) -> None:
        self.fill()
        target = self.db.list_dives()[0]
        self.db.update_annotations(target.uid, site="Épave du Donator")
        self.db.hide_dive(target.uid)

        entry = self.db.hidden_dives()[0]
        self.assertEqual(entry.fingerprint, target.fingerprint)
        self.assertIn("Épave du Donator", entry.label)
        self.assertIn(f"{target.max_depth:.1f} m", entry.label)

    def test_restoring_allows_the_dive_back(self) -> None:
        self.fill()
        target = self.db.list_dives()[0]
        self.db.hide_dive(target.uid)
        self.db.restore_hidden(target.device_serial, target.fingerprint)

        self.assertEqual(self.db.hidden_count(), 0)
        result = import_dives(self.db, self.device, full=True)

        self.assertEqual(result.count, 1)
        self.assertIn(target.fingerprint, self.db.known_fingerprints(target.device_serial))

    def test_hiding_the_latest_moves_the_stop_marker(self) -> None:
        """L'import incremental doit repartir de la plongee restante la plus recente."""
        self.fill()
        rows = self.db.list_dives()  # du plus recent au plus ancien
        self.db.hide_dive(rows[0].uid)

        self.assertEqual(
            self.db.last_fingerprint(rows[1].device_serial),
            bytes.fromhex(rows[1].fingerprint),
        )
        # Un import incremental ne ramene pas la plongee masquee.
        result = import_dives(self.db, self.device)
        self.assertEqual(result.count, 0)


class MigrationTests(unittest.TestCase):
    def test_old_database_gains_the_new_columns(self) -> None:
        """Une base au format precedent doit s'ouvrir et se completer."""
        import sqlite3

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.sqlite"
            conn = sqlite3.connect(path)
            conn.executescript(
                """
                CREATE TABLE dives (
                    uid TEXT PRIMARY KEY,
                    device_serial TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    mode INTEGER NOT NULL,
                    duration INTEGER NOT NULL,
                    max_depth REAL NOT NULL,
                    imported_at TEXT NOT NULL
                );
                INSERT INTO dives VALUES
                    ('abc', '1', 'ff', '2024-05-01T10:00:00', 0, 1800, 22.0,
                     '2024-05-01T12:00:00');
                """
            )
            conn.commit()
            conn.close()

            db = Database(path)
            try:
                columns = {
                    row["name"] for row in db.conn.execute("PRAGMA table_info(dives)")
                }
                self.assertLessEqual(
                    {"tank_volume", "pressure_start", "pressure_end", "tank_edited"},
                    columns,
                )
                row = db.conn.execute(
                    "SELECT tank_volume, pressure_end FROM dives WHERE uid = 'abc'"
                ).fetchone()
                # La plongee existante recoit les valeurs par defaut.
                self.assertEqual(row["tank_volume"], DEFAULT_TANK_VOLUME)
                self.assertEqual(row["pressure_end"], DEFAULT_PRESSURE_END)
                self.assertEqual(db.hidden_count(), 0)
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
