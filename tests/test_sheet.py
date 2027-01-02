"""Tests de la fiche imprimee: contenu, graduations et PDF."""

from __future__ import annotations

import datetime as _dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from thermocline import analytics, config, i18n, places, sheet
from thermocline.models import Dive, DiveMode, GasMix, Sample
from thermocline.storage import DiveSummary


def example(source: str = "default", profile: bool = True) -> tuple[DiveSummary, Dive]:
    start = _dt.datetime(2026, 7, 14, 11, 11)
    depths = [0, 10, 20, 20, 12, 5, 5, 0]
    samples = [
        Sample(time=i * 300, depth=d, temperature=24 - d / 4) for i, d in enumerate(depths)
    ]
    dive = Dive(
        datetime=start, mode=DiveMode.AIR, max_depth=20.0, avg_depth=9.0, duration=2100,
        sample_interval=300, gasmixes=[GasMix()], samples=samples if profile else [],
    )
    summary = DiveSummary(
        uid="x", number=7, started_at=start, mode=DiveMode.AIR, duration=2100,
        max_depth=20.0, avg_depth=9.0, temp_min=19.0, temp_max=24.0,
        gasmixes=[GasMix()], site="Calanque", buddy="Maya", notes="Belle eau. " * 60,
        tank_source=source,
    )
    return summary, dive


def compute(summary: DiveSummary, dive: Dive) -> analytics.DiveStats:
    return analytics.compute(
        dive, summary.tank_volume, summary.pressure_start, summary.pressure_end
    )


class SheetTests(unittest.TestCase):
    def setUp(self) -> None:
        i18n.set_language("fr")

    def rows(self, **options) -> dict[str, str]:
        summary, dive = example(**options)
        return dict(sheet.parameters(summary, dive, compute(summary, dive)))

    def test_important_values_are_there(self) -> None:
        rows = self.rows()
        self.assertEqual(rows["Prof. max"], "20.0 m")
        self.assertEqual(rows["Durée"], "35:00")
        self.assertEqual(rows["Temp. min"], "19.0 °C")
        self.assertEqual(rows["Heures"], "11:11 – 11:46")

    def test_assumed_tank_is_never_printed(self) -> None:
        self.assertNotIn("Conso.", self.rows())
        self.assertNotIn("Pression", self.rows())
        self.assertIn("Conso.", self.rows(source="user"))
        self.assertIn("Pression", self.rows(source="device"))

    def test_unknown_pressure_is_not_printed(self) -> None:
        for name in ("pressure_start", "pressure_end"):
            summary, dive = example(source="user")
            setattr(summary, name, 0.0)
            rows = dict(sheet.parameters(summary, dive, compute(summary, dive)))
            self.assertNotIn("Conso.", rows)
            self.assertNotIn("Pression", rows)

    def test_dive_without_profile_uses_the_summary(self) -> None:
        rows = self.rows(profile=False)
        self.assertEqual(rows["Prof. moy"], "9.0 m")
        self.assertEqual(rows["Temp. max"], "24.0 °C")
        self.assertNotIn("Remontée max", rows)

    def test_key_values_are_set_apart(self) -> None:
        rows = list(self.rows(source="user").items())
        main, others = sheet.split_parameters(rows)
        self.assertEqual([label for label, _ in main], ["Prof. max", "Durée", "Temp. min"])
        self.assertEqual(len(main) + len(others), len(rows))

    def test_unknown_format_falls_back_to_the_small_a5(self) -> None:
        self.assertEqual(sheet.fiche_name("Letter"), "A5R")
        self.assertEqual(sheet.fiche_name("A5"), "A5")

    def test_peaks_keep_the_highest_of_close_neighbours(self) -> None:
        series = [(0, 0), (10, 6), (20, 9), (30, 2), (40, 7), (50, 0), (200, 12), (210, 0)]
        self.assertEqual(sheet.peaks(series, 5, 60), [(20, 9), (200, 12)])
        self.assertEqual(sheet.peaks(series, 5, 10), [(20, 9), (40, 7), (200, 12)])
        self.assertEqual(sheet.peaks([(0, 1)], 5, 10), [])
        ripple = [(0, 0), (10, 10), (20, 4.5), (30, 5.2), (40, 4.6), (50, 15)]
        self.assertEqual(sheet.peaks(ripple, 5, 5), [(10, 10), (50, 15)])

    def test_small_a5_prints_in_pairs_on_a4(self) -> None:
        self.assertEqual(sheet.FICHE_SIZES["A5R"], (132.0, 190.0))
        self.assertEqual(sheet.papers_for("A5R"), [("A4", 2)])
        self.assertEqual(sheet.tiling("A5R", "A4"), (2, 1, True))

    def test_a4_holds_four_a6_or_two_a5(self) -> None:
        self.assertEqual(sheet.tiling("A6", "A4"), (2, 2, False))
        self.assertEqual(sheet.tiling("A5", "A4"), (2, 1, True))
        self.assertEqual(sheet.papers_for("A6"), [("A6", 1), ("A5", 2), ("A4", 4)])
        self.assertEqual(sheet.papers_for("A4"), [("A4", 1)])

    def test_unknown_design_falls_back(self) -> None:
        self.assertEqual(sheet.design_name("affiche"), sheet.DEFAULT_DESIGN)
        self.assertEqual(sheet.design_name("classique"), "classique")

    def test_ticks_are_round_and_inside(self) -> None:
        self.assertEqual(sheet.ticks(0, 41.4), [0, 10, 20, 30, 40])
        self.assertEqual(sheet.ticks(12.2, 14.1, 4), [12.5, 13.0, 13.5, 14.0])
        self.assertEqual(sheet.ticks(3, 3), [3])


try:
    from PyQt6 import QtCore, QtGui, QtWidgets

    from thermocline import sheets
    from thermocline.ui import printing
except ImportError:  # pragma: no cover - bibliotheques graphiques absentes
    printing = None


@unittest.skipIf(printing is None, "Qt indisponible")
class PrintingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def items(self) -> list:
        found = []
        for profile in (True, False):
            summary, dive = example(profile=profile)
            found.append(printing.PrintableDive(summary, dive, compute(summary, dive)))
        return found

    def test_pdf_has_the_expected_number_of_pages(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            for fiche, paper, expected in (
                ("A6", "A6", 6), ("A5", "A5", 6), ("A4", "A4", 6),
                ("A6", "A5", 3), ("A6", "A4", 2), ("A5", "A4", 3), ("A5R", "A4", 3),
            ):
                path = Path(folder) / f"{fiche}-{paper}.pdf"
                items = self.items() * 3
                self.assertTrue(printing.write_pdf(str(path), items, fiche, paper))
                data = path.read_bytes()
                self.assertTrue(data.startswith(b"%PDF"))
                self.assertEqual(data.count(b"/Type /Page\n"), expected)

    def test_sheet_is_black_on_white_and_saves_ink(self) -> None:
        for paper in sheet.PAPER_SIZES:
            image = printing.render_image(self.items()[:1], paper, paper, dpi=100)
            grey = image.convertToFormat(QtGui.QImage.Format.Format_Grayscale8)
            self.assertEqual(grey.convertToFormat(image.format()), image)
            values = [
                grey.pixelColor(x, y).red()
                for y in range(0, grey.height(), 2)
                for x in range(0, grey.width(), 2)
            ]
            coverage = 1 - sum(values) / len(values) / 255
            self.assertGreater(coverage, 0.002)
            self.assertLess(coverage, 0.10)

    def test_long_notes_are_wrapped_without_losing_words(self) -> None:
        image = QtGui.QImage(10, 10, QtGui.QImage.Format.Format_RGB32)
        text = "un deux trois quatre cinq six sept huit"
        lines, complete = printing._wrap(text, QtGui.QFont(), image, [90.0] * 8)
        self.assertTrue(complete)
        self.assertGreater(len(lines), 1)
        self.assertEqual(" ".join(lines), text)
        lines, complete = printing._wrap(text, QtGui.QFont(), image, [90.0])
        self.assertFalse(complete)
        self.assertEqual(lines, [text])

    def test_custom_sizes_respect_the_printer_limits(self) -> None:
        def printer(smallest: float) -> SimpleNamespace:
            unit = QtGui.QPageSize.Unit.Millimeter
            return SimpleNamespace(
                supportedPageSizes=lambda: [QtGui.QPageSize(printing.PAGE_IDS["A4"])],
                supportsCustomPageSizes=lambda: True,
                minimumPhysicalPageSize=lambda: QtGui.QPageSize(
                    QtCore.QSizeF(smallest, smallest * 1.33), unit),
                maximumPhysicalPageSize=lambda: QtGui.QPageSize(
                    QtCore.QSizeF(216, 297), unit),
            )

        self.assertFalse(printing.supports(printer(210), "A6"))
        self.assertTrue(printing.supports(printer(210), "A4"))
        self.assertTrue(printing.supports(printer(76), "A6"))

    def test_unwritable_pdf_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            target = str(Path(folder) / "absent" / "fiche.pdf")
            self.assertFalse(printing.write_pdf(target, self.items(), "A6", "A6"))

    # -- designs en couleur

    def test_every_design_is_listed_and_named(self) -> None:
        self.assertEqual(set(sheet.DESIGNS), {"classique", *sheets.DESIGNS})
        self.assertEqual(set(sheets.labels()), set(sheets.DESIGNS))

    def test_designs_draw_every_format_in_color(self) -> None:
        for design in sheets.DESIGNS:
            look = sheet.Look(design)
            for item in self.items():
                for fiche in sheet.FICHE_SIZES:
                    paper = "A4" if fiche == "A5R" else fiche
                    image = printing.render_image([item], fiche, paper, 40, look)
                    grey = image.convertToFormat(QtGui.QImage.Format.Format_Grayscale8)
                    self.assertNotEqual(grey.convertToFormat(image.format()), image)

    def test_speed_can_be_hidden(self) -> None:
        for design in sheet.DESIGNS:
            shown, hidden = (
                printing.render_image(self.items()[:1], "A6", "A6", 60,
                                      sheet.Look(design, speed))
                for speed in (True, False)
            )
            self.assertNotEqual(shown, hidden, design)

    def test_a_design_stays_within_its_own_sheet(self) -> None:
        width = sheet.FICHE_SIZES["A5R"][0]
        for design in sheets.DESIGNS:
            image = printing.render_image(
                self.items()[:1], "A5R", "A4", 50, sheet.Look(design))
            edge = round((width + 1) * 50 / 25.4)
            outside = image.copy(edge, 0, image.width() - edge, image.height())
            blank = outside.copy()
            blank.fill(QtCore.Qt.GlobalColor.white)
            self.assertEqual(outside, blank, design)

    def test_color_pdf_has_the_expected_number_of_pages(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "couleur.pdf"
            look = sheet.Look("lagon")
            self.assertTrue(printing.write_pdf(str(path), self.items() * 3, "A6", "A4", look))
            self.assertEqual(path.read_bytes().count(b"/Type /Page\n"), 2)

    def test_map_appears_once_the_site_is_known(self) -> None:
        item = self.items()[0]
        look = sheet.Look("lagon")
        coast = [{"lat": 43.0, "lon": 4.0}, {"lat": 43.0, "lon": 6.0}]
        zone = {"elements": [
            {"type": "way", "tags": {"natural": "coastline"}, "geometry": coast}]}
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {"THERMOCLINE_HOME": home}):
            without = printing.render_image([item], "A6", "A6", 60, look)
            places.remember("  calanque ", 43.01, 5.0)
            self.assertIsNone(places.find("Calanque"))
            path = places.zone_path(43.01, 5.0)
            path.write_text("{", encoding="utf-8")
            # Un fond de carte abime n'empeche pas d'imprimer.
            with self.assertLogs("thermocline.sheets.mapstyle", "WARNING"):
                self.assertEqual(
                    printing.render_image([item], "A6", "A6", 60, look), without)
            path.write_text(json.dumps(zone), encoding="utf-8")
            self.assertEqual(places.find("Calanque"), (43.01, 5.0))
            self.assertNotEqual(
                printing.render_image([item], "A6", "A6", 60, look), without)
            self.assertEqual(
                printing.render_image([item], "A6", "A6", 60,
                                      sheet.Look("lagon", map=False)), without)

    def test_dialog_offers_the_map_only_when_possible(self) -> None:
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {"THERMOCLINE_HOME": home}):
            dialog = printing.PrintDialog(self.items(), config.Settings())
            self.assertEqual(dialog.look, sheet.Look(sheet.DEFAULT_DESIGN))
            self.assertFalse(dialog.map_check.isEnabled())
            places.remember("Calanque", 43.01, 5.0)
            places.zone_path(43.01, 5.0).write_text('{"elements": []}', encoding="utf-8")
            dialog = printing.PrintDialog(self.items(), config.Settings())
            self.assertTrue(dialog.map_check.isEnabled())
            dialog.design_combo.setCurrentIndex(0)
            self.assertFalse(dialog.map_check.isEnabled())
            dialog.speed_check.setChecked(False)
            self.assertEqual(dialog.look, sheet.Look("classique", speed=False))

    def test_a_site_can_be_placed_from_the_preview(self) -> None:
        def locate(summary: DiveSummary, _parent: object) -> bool:
            summary.site = "Nouveau site"
            places.save_zone(43.01, 5.0, b'{"elements": []}')
            places.remember(summary.site, 43.01, 5.0)
            return True

        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {"THERMOCLINE_HOME": home}):
            dialog = printing.PrintDialog(
                self.items()[:1], config.Settings(), locate=locate)
            self.assertFalse(dialog.place_button.isHidden())
            dialog.place_button.click()
            self.assertTrue(dialog.place_button.isHidden())
            self.assertTrue(dialog.map_check.isEnabled())


if __name__ == "__main__":
    unittest.main()
