"""Souvenirs, caps, binomes, sites, echeances et bilan d'une annee."""

from __future__ import annotations

import datetime as _dt
import os
import tempfile
import unittest
from unittest import mock

from thermocline import history, i18n, places, updates
from thermocline.models import DiveMode
from thermocline.sheets import year
from thermocline.sheets.vector import VectorCanvas
from thermocline.storage import DiveSummary, assign_numbers


def dive(day: str, depth: float = 15, minutes: int = 40, **more) -> DiveSummary:
    return DiveSummary(
        uid=more.pop("uid", day), number=0, started_at=_dt.datetime.fromisoformat(f"{day}T10:00"),
        mode=DiveMode.AIR, duration=minutes * 60, max_depth=depth, avg_depth=None,
        temp_min=more.pop("temp", None), temp_max=None, gasmixes=[], **more)


def numbered(*rows: DiveSummary) -> list[DiveSummary]:
    assign_numbers(sorted(rows, key=lambda row: row.started_at))
    return list(rows)


class HistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        i18n.set_language("fr")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = mock.patch.dict(os.environ, {"THERMOCLINE_HOME": folder.name})
        home.start()
        self.addCleanup(home.stop)

    def test_names_are_split_and_compared_loosely(self) -> None:
        self.assertEqual(history.names("Maya, Léo et Sam / leo"), ["Maya", "Léo", "Sam"])
        self.assertEqual(history.names("Juliette"), ["Juliette"])
        groups = history.companions(numbered(
            dive("2026-01-01", buddy="Léo"), dive("2026-02-01", buddy="Maya & leo"),
            dive("2026-03-01", buddy="LÉO", training=True)))
        self.assertEqual([(group.name, group.count_text) for group in groups],
                         [("Léo", "2 plongées · 1 entraînement"), ("Maya", "1 plongée")])

    def test_two_names_at_the_same_spot_are_one_site(self) -> None:
        places.remember("Le Sec", 43.1, 5.2)
        places.remember("Sec nord", 43.1, 5.2)
        rows = numbered(dive("2026-07-01", site="Le Sec", temp=14.0, visibility=10),
                        dive("2026-07-09", site="Sec nord", temp=18.0), dive("2026-01-01", site="Lac"))
        groups = history.sites(rows)
        self.assertEqual([len(group.rows) for group in groups], [2, 1])
        self.assertIs(history.find(groups, "le sec"), groups[0])
        self.assertEqual(history.seasons(groups[0]), [(7, 16.0, 10.0, 2)])
        self.assertIsNone(history.find(groups, "Ailleurs"))

    def test_memories_of_past_years(self) -> None:
        rows = numbered(dive("2025-06-14", site="Lac"), dive("2025-06-16", site="Mer"),
                        dive("2024-06-20"), dive("2024-02-29", site="Froid"), dive("2026-06-15"))
        found = history.memories(rows, _dt.date(2026, 6, 15))
        self.assertEqual([item.text for item in found], ["Il y a un an : Lac"])
        found = history.memories(rows, _dt.date(2026, 3, 1))
        self.assertEqual([item.text for item in found], ["Il y a 2 ans : Froid"])
        # Autour du Nouvel An, l'annee change entre les deux dates.
        found = history.memories(numbered(dive("2025-12-31", site="Nuit")), _dt.date(2027, 1, 2))
        self.assertEqual([item.text for item in found], ["Il y a un an : Nuit"])

    def test_milestones_leave_training_out(self) -> None:
        rows = [dive(f"2026-01-{day:02d}", uid=str(day)) for day in range(1, 11)]
        rows += [dive("2026-01-05", 20.0, training=True, uid="fosse"), dive("2026-02-01", 32, 61)]
        titles = [item.title for item in history.milestones(numbered(*rows))]
        self.assertEqual(titles, ["Première plongée d'une heure", "Première fois sous 30 m",
                                  "10e plongée", "Première plongée"])
        self.assertEqual(history.next_text(rows), "Plus que 14 plongées avant la 25e")
        self.assertEqual(history.next_text([]), "")

    def test_a_logbook_taken_up_later_does_not_invent_milestones(self) -> None:
        rows = numbered(dive("2026-01-01", dive_number=30), dive("2026-01-02"))
        self.assertEqual(history.milestones(rows), [])

    def test_reminders(self) -> None:
        today = _dt.date(2026, 6, 1)
        found = history.reminders(
            {"medical_until": "2026-05-30", "gear_until": "2026-06-11",
             "licence_until": "2026-12-31", "level": "N2"}, today)
        self.assertEqual([(item.key, item.late) for item in found],
                         [("medical_until", True), ("gear_until", False)])
        self.assertEqual(found[1].text, "Révision du matériel : dans 10 jours (11 juin 2026)")

    def test_weight_comes_from_the_same_water(self) -> None:
        rows = numbered(dive("2026-01-01", weight=4.0, salinity="fresh"),
                        dive("2026-02-01", weight=6.0, suit="7 mm"), dive("2026-03-01", weight=5.0),
                        dive("2026-04-01"))
        self.assertEqual(history.weight_hint(rows, rows[3]), "La dernière fois en eau de mer : 5 kg")
        rows[3].suit = "7 MM"
        self.assertEqual(history.weight_hint(rows, rows[3]),
                         "La dernière fois en eau de mer : 6 kg, 7 mm")
        self.assertEqual(history.weight_hint(rows, rows[0]), "")

    def test_review_counts_only_its_year(self) -> None:
        rows = numbered(
            dive("2025-07-01", site="Lac"), dive("2026-07-01", 31, 50, site="lac", buddy="Maya", temp=8.0),
            dive("2026-07-02", 12, 55, site="Mer", buddy="Maya"), dive("2026-08-02", 0, 0),
            dive("2026-08-03", 20, training=True, site="Fosse"))
        found = history.review(rows, 2026)
        self.assertEqual((found.dives, found.time_text, found.new_places), (3, "1 h 45", 1))
        self.assertEqual((found.months[6], found.months[7]), (2, 1))
        self.assertEqual(dict(found.facts())["Binôme le plus fidèle"], "Maya (2)")
        self.assertEqual(history.years(rows), [2026, 2025])
        widths = mock.MagicMock()
        widths.__getitem__.return_value = {"n": .55}
        for value in (found, history.review(rows, 1999)):
            canvas = VectorCanvas(widths)
            year.draw(canvas, value)
            self.assertIn(str(value.year), str(canvas.marks))


class UpdateTests(unittest.TestCase):
    def test_versions_are_compared_as_numbers(self) -> None:
        self.assertTrue(updates.is_newer("v1.10.0", "1.9.2"))
        for version in ("v1.9.2", "1.9.1", "", "bientôt"):
            self.assertFalse(updates.is_newer(version, "1.9.2"), version)


if __name__ == "__main__":
    unittest.main()
