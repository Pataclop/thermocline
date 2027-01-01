"""Tests des positions de sites et du choix du lieu, contre un serveur local."""

from __future__ import annotations

import http.server
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

from thermocline import i18n, places


class PositionTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.dict(os.environ, {"THERMOCLINE_HOME": folder.name})
        patch.start()
        self.addCleanup(patch.stop)

    def test_positions_are_read_in_the_usual_forms(self) -> None:
        self.assertEqual(places.parse_position("43.2110, 5.3870"), (43.211, 5.387))
        self.assertEqual(places.parse_position("43,211° N 5,387° O"), (43.211, -5.387))
        self.assertEqual(places.parse_position("-20.5 55.25"), (-20.5, 55.25))
        for text in ("", "43", "43 12 5", "Marseille 43 5", "91, 5", "43, 190", "5 E 43 N"):
            self.assertIsNone(places.parse_position(text), text)

    def test_positions_are_written_as_they_are_read(self) -> None:
        i18n.set_language("fr")
        text = places.coordinates(-20.5, -55.25)
        self.assertEqual(text, "20.5000° S, 55.2500° O")
        self.assertEqual(places.parse_position(text), (-20.5, -55.25))

    def test_open_sea_is_not_land(self) -> None:
        self.assertTrue(places.on_land(46.0, 2.0))
        self.assertFalse(places.on_land(42.0, 5.0))

    def test_moving_a_site_forgets_its_old_map(self) -> None:
        zone = b'{"elements": []}'
        places.save_zone(43.0, 5.0, zone)
        places.remember("Sec", 43.0, 5.0)
        places.remember("Voisin", 43.0, 5.0)
        places.remember("Sec", 42.0, 5.0)
        self.assertTrue(places.zone_path(43.0, 5.0).exists())
        places.remember("Voisin", 42.0, 5.0)
        self.assertFalse(places.zone_path(43.0, 5.0).exists())
        self.assertIsNone(places.find("Sec"))
        self.assertEqual(places.position(" sec "), (42.0, 5.0))

    def test_truncated_answers_are_refused(self) -> None:
        for content in (b"<html>", b"[]", b'{"elements": [], "remark": "timed out"}'):
            with self.assertRaises(ValueError):
                places.save_zone(43.0, 5.0, content)
        self.assertFalse(places.zone_path(43.0, 5.0).exists())


try:
    from PyQt6 import QtCore, QtGui, QtTest, QtWidgets

    from thermocline.ui import place_dialog
except ImportError:  # pragma: no cover - bibliotheques graphiques absentes
    place_dialog = None


class QuietServer(http.server.ThreadingHTTPServer):
    def handle_error(self, *args: object) -> None:
        """Une tuile annulee coupe la connexion: c'est attendu."""


class Server(http.server.BaseHTTPRequestHandler):
    """Imite les tuiles et Overpass; `answers` donne les reponses successives."""

    answers: list[tuple[int, bytes]] = []
    asked: list[tuple[str, bytes]] = []
    tile = b""

    def reply(self, code: int, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self.reply(200, self.tile)

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.asked.append((self.headers["User-Agent"], body))
        self.reply(*self.answers.pop(0))

    def log_message(self, *args: object) -> None:
        pass


@unittest.skipIf(place_dialog is None, "Qt indisponible")
class PlaceDialogTests(PositionTests):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        image = QtGui.QImage(256, 256, QtGui.QImage.Format.Format_RGB32)
        image.fill(QtGui.QColor("#ff00ff"))
        buffer = QtCore.QBuffer()
        buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        Server.tile = buffer.data().data()
        cls.server = QuietServer(("127.0.0.1", 0), Server)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        super().setUp()
        i18n.set_language("fr")
        root = f"http://127.0.0.1:{self.server.server_port}"
        for name, value in (("TILES", root + "/{z}/{x}/{y}.png"), ("OVERPASS", root + "/api"),
                            ("RETRY_MS", 10)):
            patch = mock.patch.object(place_dialog, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        Server.asked.clear()

    def wait(self, condition) -> None:
        for _ in range(500):
            if condition():
                return
            QtTest.QTest.qWait(10)
        self.fail("rien ne s'est passé en 5 s")

    def open(self, site: str) -> place_dialog.PlaceDialog:
        dialog = place_dialog.PlaceDialog(site)
        dialog.show()
        self.addCleanup(dialog.close)
        return dialog

    def test_projection_is_reversible(self) -> None:
        for lat, lon in ((43.211, 5.387), (-20.5, -155.25), (0.0, 0.0)):
            found = place_dialog.to_position(*place_dialog.to_world(lat, lon))
            self.assertAlmostEqual(found[0], lat, 6)
            self.assertAlmostEqual(found[1], lon, 6)

    def test_click_then_save_downloads_the_surroundings(self) -> None:
        dialog = self.open("Mon secret")
        self.assertFalse(dialog.save_button.isEnabled())
        dialog.map.go(43.211, 5.387, 12)
        self.wait(lambda: dialog.map._tiles)
        middle = QtCore.QPoint(dialog.map.width() // 2, dialog.map.height() // 2)
        QtTest.QTest.mouseClick(dialog.map, QtCore.Qt.MouseButton.LeftButton, pos=middle)
        lat, lon = dialog.map.pin
        self.assertAlmostEqual(lat, 43.211, 2)
        self.assertAlmostEqual(lon, 5.387, 2)
        # Le premier essai tombe sur un serveur occupe.
        Server.answers[:] = [(504, b""), (200, json.dumps({"elements": []}).encode())]
        dialog.save_button.click()
        self.assertFalse(dialog.save_button.isEnabled())
        self.wait(lambda: dialog.result() == QtWidgets.QDialog.DialogCode.Accepted)
        self.assertEqual(places.find("mon secret"), (lat, lon))
        self.assertEqual(len(Server.asked), 2)
        for agent, body in Server.asked:
            self.assertTrue(agent)
            self.assertNotIn(b"secret", body.lower())

    def test_dragging_moves_the_map_without_placing_the_site(self) -> None:
        dialog = self.open("Sec")
        before = dialog.map.center
        left = QtCore.Qt.MouseButton.LeftButton
        QtTest.QTest.mousePress(dialog.map, left, pos=QtCore.QPoint(200, 200))
        QtTest.QTest.mouseMove(dialog.map, QtCore.QPoint(260, 200))
        QtTest.QTest.mouseRelease(dialog.map, left, pos=QtCore.QPoint(260, 200))
        self.assertLess(dialog.map.center[0], before[0])
        self.assertIsNone(dialog.map.pin)

    def test_zoom_keeps_the_pointed_place(self) -> None:
        dialog = self.open("Sec")
        spot = QtCore.QPointF(90, 120)
        before = dialog.map._world(spot)
        dialog.map.zoom_by(3, spot)
        for a, b in zip(before, dialog.map._world(spot)):
            self.assertAlmostEqual(a, b, 9)

    def test_failure_is_explained_and_can_be_retried(self) -> None:
        dialog = self.open("Sec")
        dialog.position_edit.setText("43.2110, 5.3870")
        dialog._type_position(dialog.position_edit.text())
        Server.answers[:] = [(400, b"non")]
        with self.assertLogs("thermocline.ui.place_dialog", "WARNING"):
            dialog.save_button.click()
            self.wait(lambda: dialog.save_button.isEnabled())
        self.assertIn("Réessayez", dialog.hint.text())
        self.assertIsNone(places.position("Sec"))

    def test_closing_during_the_download_saves_nothing(self) -> None:
        dialog = self.open("Sec")
        dialog._type_position("43.2110, 5.3870")
        Server.answers[:] = [(200, b'{"elements": []}')]
        dialog.save_button.click()
        dialog.reject()
        QtTest.QTest.qWait(150)
        self.assertIsNone(places.position("Sec"))
        self.assertEqual(dialog.result(), QtWidgets.QDialog.DialogCode.Rejected)

    def test_the_logbook_shows_the_position_with_the_name(self) -> None:
        from thermocline import config
        from thermocline.importer import import_dives
        from thermocline.simulator import SimulatedDevice
        from thermocline.storage import Database
        from thermocline.ui.main_window import MainWindow

        base = Database(places.folder().parent / "essai.sqlite")
        import_dives(base, SimulatedDevice(model="Quad"))
        window = MainWindow(base, settings=config.Settings())
        self.addCleanup(window.close)
        window.site_edit.setText("Sec")
        self.assertEqual(window.position_label.text(), "Pas encore placé sur la carte")

        def choose(dialog: place_dialog.PlaceDialog) -> QtWidgets.QDialog.DialogCode:
            places.remember(dialog.site, 43.211, 5.387)
            return QtWidgets.QDialog.DialogCode.Accepted

        with mock.patch.object(place_dialog.PlaceDialog, "exec", choose):
            window.place_button.click()
        self.assertEqual(window.current.site, "Sec")
        self.assertEqual(window.position_label.text(), "43.2110° N, 5.3870° E")


if __name__ == "__main__":
    unittest.main()
