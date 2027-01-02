"""Synchronisation du bureau: cle d'acces, fil de fond, fenetre et reglages.

GitHub est le `FakeGitHub` de `test_sync.py`; rien ne sort de la machine.
"""

from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from tests.test_sync import FakeGitHub
from thermocline import analytics, config, csv_import, i18n, places, secret_store, sync
from thermocline.importer import import_dives
from thermocline.simulator import SimulatedDevice
from thermocline.storage import Database
from thermocline.sync import Response

try:
    from PyQt6 import QtTest, QtWidgets

    from thermocline.ui import dialogs, main_window, place_dialog, workers
    from thermocline.ui.main_window import MainWindow
    from thermocline.ui.settings_dialog import SettingsDialog
except ImportError:  # pragma: no cover - bibliotheques graphiques absentes
    workers = None

ROOT = Path(__file__).resolve().parent.parent
REPOSITORY = "moi/carnet"


class HomeCase(unittest.TestCase):
    """Un dossier et un nom de cle a soi: le vrai carnet et la vraie cle sont hors d'atteinte."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        for patch in (
            mock.patch.dict(os.environ, THERMOCLINE_HOME=folder.name),
            mock.patch.object(secret_store, "TARGET", f"Thermocline test {uuid.uuid4()}"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(secret_store.delete)
        i18n.set_language("fr")


class SecretStoreTests(HomeCase):
    def test_round_trip(self) -> None:
        self.assertEqual(secret_store.read(), "")
        for secret in ("github_pat_essai", "une_autre"):
            secret_store.write(secret)
            self.assertEqual(secret_store.read(), secret)
        secret_store.delete()
        self.assertEqual(secret_store.read(), "")
        secret_store.delete()

    @unittest.skipUnless(sys.platform == "win32", "coffre de Windows")
    def test_windows_keeps_nothing_in_the_folder(self) -> None:
        self.assertTrue(secret_store.write("github_pat_essai"))
        self.assertEqual(list(self.home.iterdir()), [])

    def test_without_a_vault_the_key_goes_to_a_private_file(self) -> None:
        with mock.patch.object(secret_store, "protected", return_value=False):
            self.assertFalse(secret_store.write("github_pat_essai"))
            self.assertEqual(secret_store.read(), "github_pat_essai")
            if os.name == "posix":
                self.assertEqual(secret_store.key_file().stat().st_mode & 0o777, 0o600)
            secret_store.delete()
            self.assertFalse(secret_store.key_file().exists())

    def test_the_key_is_never_an_argument(self) -> None:
        """La liste des processus se lit par tous les utilisateurs de la machine."""
        vault: dict[str, str] = {}
        calls = []

        def run(command, *, input, **_options):  # noqa: A002 - nom impose par subprocess
            calls.append(command)
            if command[0] == "security" and command[1] == "-i":
                vault["key"] = bytes.fromhex(input.split("-X ")[1].strip()).decode()
            elif command[1] == "store":
                vault["key"] = input
            elif command[1] in ("delete-generic-password", "clear"):
                vault.clear()
            found = vault.get("key", "")
            return subprocess.CompletedProcess(command, 0 if found else 44, found + "\n", "")

        for platform in ("darwin", "linux"):
            with (
                mock.patch.object(secret_store.sys, "platform", platform),
                mock.patch.object(secret_store.shutil, "which", return_value="secret-tool"),
                mock.patch.object(secret_store.subprocess, "run", run),
            ):
                self.assertTrue(secret_store.write("github_pat_essai"))
                self.assertEqual(secret_store.read(), "github_pat_essai")
                secret_store.delete()
                self.assertEqual(secret_store.read(), "")
        self.assertNotIn("github_pat_essai", repr(calls))
        self.assertNotIn(b"github_pat_essai".hex(), repr(calls))


class EngineTests(HomeCase):
    """Defauts du moteur trouves en le branchant au bureau."""

    def setUp(self) -> None:
        super().setUp()
        self.db = Database(self.home / "dives.sqlite")
        self.addCleanup(self.db.close)

    def test_a_note_typed_during_the_exchange_loses_nothing(self) -> None:
        github = FakeGitHub()
        fill(self.db)
        sync.run(sync.synchronize(self.db, REPOSITORY), github)
        uid = self.db.list_dives()[0].uid
        edit_remotely(github, uid, notes="du bord")
        self.db.update_annotations(uid, buddy="Camille")
        github.before_move = lambda: self.db.update_annotations(uid, notes="du PC")
        sync.run(sync.synchronize(self.db, REPOSITORY), github)
        self.assertEqual(self.db.list_dives()[0].notes, "du PC")
        result = sync.run(sync.synchronize(self.db, REPOSITORY), github)
        self.assertEqual(self.db.list_dives()[0].notes, "du PC\ndu bord")
        self.assertEqual(result.conflicts, [uid])

    def test_positions_survive_two_threads(self) -> None:
        def write(name: str) -> None:
            for index in range(25):
                places.remember(f"{name}{index}", 43.0, 5.0)

        threads = [threading.Thread(target=write, args=(name,)) for name in "abc"]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(places.positions()), 75)

    def test_a_refused_header_does_not_put_the_key_in_the_log(self) -> None:
        with self.assertLogs("thermocline.sync", "WARNING") as logs:
            answer = sync.http_sender("secret\nsuite", 1)(sync.Request("GET", "/"))
        self.assertEqual(answer.status, 0)
        self.assertNotIn("secret", "".join(logs.output))

    def test_a_truncated_answer_is_a_network_failure(self) -> None:
        class Truncated(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", "100")
                self.end_headers()
                self.wfile.write(b"{")

            def log_message(self, *args: object) -> None:
                pass

        with serve(Truncated) as url, mock.patch.object(sync, "API", url), \
                self.assertLogs("thermocline.sync", "WARNING"):
            self.assertEqual(sync.http_sender("cle", 2)(sync.Request("GET", "/")).status, 0)


class serve:  # noqa: N801 - s'emploie comme une fonction
    """Serveur local, le temps d'un bloc `with`."""

    def __init__(self, handler: type) -> None:
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)

    def __enter__(self) -> str:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.server.server_port}"

    def __exit__(self, *exc_info: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def fill(db: Database, count: int = 4) -> None:
    source = SimulatedDevice(count=count)
    source.serial, source.sites = "1234567", {}
    import_dives(db, source, full=True)


def edit_remotely(github: FakeGitHub, uid: str, **fields: object) -> None:
    """Ce qu'aurait ecrit le telephone."""
    files = dict(github.trees[github.head])
    content = json.loads(github.blobs[files[sync.LOGBOOK]])
    for name, value in fields.items():
        content["plongees"][uid][name] = value
    files[sync.LOGBOOK] = github._blob(sync.logbook_file(sync._flatten(content)))
    github.head = github._tree(files)


class CheckedGitHub(FakeGitHub):
    """Ajoute l'ecriture d'un contenu isole, dont se sert le bouton « Tester »."""

    status = 201
    listed: list[dict] = []
    logbook = False

    def __call__(self, request: sync.Request) -> Response:
        if request.path.startswith("/user/repos"):
            return Response(200, self.listed)
        if request.method == "GET" and "/contents/" in request.path:
            return Response(200 if self.logbook else 404, {})
        if request.path.endswith("/git/blobs") and request.method == "POST":
            return Response(self.status, {})
        return super().__call__(request)


@unittest.skipIf(workers is None, "Qt indisponible")
class WindowCase(HomeCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self) -> None:
        super().setUp()
        self.github = CheckedGitHub()
        self.keys: list[str] = []
        self.boxes: list[str] = []

        def open_sender(key: str = "", timeout: float = 0):
            self.keys.append(key)
            return lambda request: self.github(request)

        previous = config._settings
        self.addCleanup(setattr, config, "_settings", previous)
        for target, name, value in (
            (workers, "open_sender", open_sender),
            (main_window, "SYNC_START_MS", 20),
            (main_window, "SYNC_DELAY_MS", 60),
            (main_window.ZoneFiller, "fill", lambda _self, sites: self.sites.extend(sites)),
            (QtWidgets.QMessageBox, "warning", lambda *args: self.boxes.append(args[2])),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.sites: list[str] = []
        self.db = Database(self.home / "dives.sqlite")
        self.addCleanup(self.db.close)
        fill(self.db)

    def open(self, repository: str = REPOSITORY) -> MainWindow:
        settings = config.Settings(sync_repository=repository)
        window = MainWindow(self.db, settings=settings)
        self.addCleanup(window.close)
        window.show()
        return window

    def wait(self, condition) -> None:
        for _ in range(1000):
            if condition():
                return
            QtTest.QTest.qWait(5)
        self.fail("rien ne s'est passé en 5 s")

    def settle(self, window: MainWindow) -> None:
        """Attend que plus rien ne soit en cours ni prevu."""
        self.wait(lambda: window.sync_worker is None and not window._sync_pending
                  and not window._sync_timer.isActive())

    def notes(self) -> dict:
        return json.loads(self.github.files[sync.LOGBOOK])["plongees"]


class WindowTests(WindowCase):
    def test_nothing_happens_until_it_is_configured(self) -> None:
        window = self.open("")
        window.save_annotations()
        QtTest.QTest.qWait(150)
        self.assertEqual((self.keys, self.github.head), ([], ""))

    def test_starting_then_saving_sends_the_logbook(self) -> None:
        window = self.open()
        self.settle(window)
        self.assertEqual(len(self.notes()), 4)
        self.assertIn("Synchronisé", window.sync_label.text())
        writes = self.github.writes
        for letter in "abc":  # trois enregistrements de suite, un seul envoi
            window.buddy_edit.setText(letter)
            window.save_button.click()
        self.settle(window)
        self.assertEqual(self.github.writes, writes + 1)
        self.assertEqual(self.notes()[window.current.uid]["buddy"], "c")

    def test_what_is_being_typed_survives(self) -> None:
        window = self.open()
        self.settle(window)
        window.table.selectRow(2)
        uid = window.current.uid
        window.notes_edit.setPlainText("en train d'écrire")
        edit_remotely(self.github, uid, site="Le Sec", notes="du bord")
        window.start_sync()
        self.settle(window)
        self.assertEqual(window.current.uid, uid)
        self.assertEqual(window.site_edit.text(), "Le Sec")
        self.assertEqual(window.notes_edit.toPlainText(), "en train d'écrire\ndu bord")
        window.save_button.click()
        self.settle(window)
        saved = self.notes()[uid]
        self.assertEqual((saved["site"], saved["notes"]), ("Le Sec", "en train d'écrire\ndu bord"))

    def test_a_pressure_can_be_unknown(self) -> None:
        other = self.db.list_dives()[1].uid
        self.db.update_annotations(other, pressure_start=200, pressure_end=80)
        window = self.open("")
        uid = window.current.uid
        window.start_spin.setValue(200)
        window.end_spin.setValue(60)
        window.save_annotations()
        self.assertTrue(window.current_stats.sac)
        window.end_spin.unknown.click()
        self.assertEqual(window.end_spin.spin.text(), "inconnue")
        window.end_spin.unknown.click()
        self.assertEqual(window.end_spin.value(), 60)  # un clic de trop ne perd rien
        window.end_spin.unknown.click()
        window.save_annotations()
        self.assertEqual(window.current.uid, uid)
        self.assertEqual((window.current.pressure_start, window.current.pressure_end), (200, 0))
        self.assertIsNone(window.current_stats.sac)
        moments = [moment for moment, _ in analytics.compute_overview(self.db.list_dives()).sac_progression]
        self.assertTrue(moments)
        self.assertNotIn(window.current.started_at, moments)
        self.assertEqual(window.current_stats.pressure_series, [])
        low, high = window.rate_plot.item.viewRange()[0]  # axe lie a celui de la pression
        self.assertGreater(high - low, window.current.duration)
        self.assertTrue(window.end_spin.unknown.isChecked())
        self.assertFalse(window.start_spin.unknown.isChecked())
        target = self.home / "carnet.csv"
        with mock.patch.object(
            QtWidgets.QFileDialog, "getSaveFileName", lambda *_args: (str(target), "")
        ):
            window.export_csv()
        row = next(row for row in csv_import.parse_csv_file(target).rows if row.pressure_end == 0)
        self.assertEqual(row.pressure_start, 200)

    def test_pressures_are_suggested_not_assumed(self) -> None:
        window = self.open("")
        self.assertTrue(window.start_spin.unknown.isChecked())
        self.assertIsNone(window.current_stats.sac)
        window.start_spin.unknown.click()
        self.assertEqual(window.start_spin.value(), window.settings.pressure_start)

    def test_conditions_are_saved(self) -> None:
        window = self.open("")
        uid = window.current.uid
        window.visibility_spin.setValue(12)
        window.weight_spin.setValue(0)
        window.suit_combo.setCurrentText("5 mm")
        window.drift_combo.setCurrentIndex(window.drift_combo.findData("light"))
        window.species_edit.setText("poulpe")
        depth = window.current.max_depth
        window.depth_spin.setValue(99)  # mesure par l'ordinateur: on n'y touche pas
        window.save_annotations()
        row = next(row for row in self.db.list_dives() if row.uid == uid)
        self.assertEqual((row.visibility, row.weight, row.suit, row.drift, row.species),
                         (12, 0, "5 mm", "light", "poulpe"))
        self.assertEqual(row.max_depth, depth)
        self.assertFalse(window.measures_box.isVisible())
        window.weight_spin.setValue(-1)
        window.save_annotations()
        self.assertIsNone(window.current.weight)
        target = self.home / "conditions.csv"
        with mock.patch.object(
            QtWidgets.QFileDialog, "getSaveFileName", lambda *_args: (str(target), "")
        ):
            window.export_csv()
        kept = [row for row in csv_import.parse_csv_file(target).rows if row.species]
        self.assertEqual([(row.visibility, row.suit, row.drift) for row in kept],
                         [(12, "5 mm", "light")])

    def test_a_dive_is_added_by_hand(self) -> None:
        window = self.open("")

        def fill(dialog) -> int:
            dialog.site.setText("Le Sec")
            dialog.depth.setValue(18.5)
            dialog._add()
            return QtWidgets.QDialog.DialogCode.Accepted

        with mock.patch.object(dialogs.ManualDiveDialog, "exec", fill):
            window.add_dive()
        self.assertEqual((window.current.site, window.current.max_depth), ("Le Sec", 18.5))
        self.assertTrue(window.current.manual)
        self.assertIsNone(window.current.temp_min)
        window.minutes_spin.setValue(41)
        window.save_annotations()
        self.assertEqual(window.current.duration, 41 * 60)

    def test_several_dives_change_together(self) -> None:
        window = self.open("")
        window.table.selectAll()
        self.assertTrue(window.edit_button.isEnabled())
        before = {row.uid: row.site for row in self.db.list_dives()}

        def fill(dialog) -> int:
            self.assertFalse(dialog.save_button.isEnabled())
            dialog.checks["buddy"].setChecked(True)
            dialog.buddy.setText("Camille")
            dialog._apply()
            return QtWidgets.QDialog.DialogCode.Accepted

        with mock.patch.object(dialogs.BulkEditDialog, "exec", fill):
            window.edit_dives(window._selected_summaries())
        rows = self.db.list_dives()
        self.assertEqual({row.buddy for row in rows}, {"Camille"})
        self.assertEqual({row.uid: row.site for row in rows}, before)
        self.assertEqual(window.groups_page.groups["buddy"][0].name, "Camille")

    def test_history_diver_and_year_picture(self) -> None:
        window = self.open("")
        window.diver_page.level.setText("Niveau 2")
        window.diver_page.level.editingFinished.emit()
        window.diver_page.deadlines["medical_until"].set_value("2020-05-01")
        self.assertEqual(self.db.diver()["level"], "Niveau 2")
        self.assertEqual(self.db.diver()["medical_until"], "2020-05-01")
        self.assertIn("Certificat", window.notice.text())
        window._follow_notice("diver")
        self.assertIs(window.tabs.currentWidget(), window.diver_page)
        window._on_new_version("99.0.0")
        self.assertIn("99.0.0", window.notice.text())
        shown = []
        with mock.patch.object(dialogs.ImageDialog, "exec", lambda dialog: shown.append(dialog)):
            window.history_page.picture_button.click()
        self.assertGreater(shown[0].image.width(), 1000)
        uid = self.db.list_dives()[-1].uid
        window.search.setText("introuvable")
        window.open_dive(uid)
        self.assertEqual(window.current.uid, uid)

    def test_an_empty_logbook_opens(self) -> None:
        for row in self.db.list_dives():
            self.db.delete_dive(row.uid)
        window = self.open("")
        self.assertIsNone(window.current)
        window._clear_dive_view()

    def test_saving_an_old_form_does_not_undo_what_arrived(self) -> None:
        window = self.open()
        self.settle(window)
        uid = window.current.uid
        self.db.update_annotations(uid, site="Le Sec")  # pas encore reaffiche
        window.buddy_edit.setText("Camille")
        window.save_annotations()
        self.assertEqual((window.current.site, window.current.buddy), ("Le Sec", "Camille"))

    def test_a_renamed_dive_stays_on_screen_despite_the_filter(self) -> None:
        window = self.open()
        self.settle(window)
        uid = self.db.list_dives()[2].uid
        self.db.update_annotations(uid, site="Calanque")
        window.reload(select_uid=uid)
        window.search.setText("calanque")
        window.buddy_edit.setText("Mar")
        self.db.update_annotations(uid, site="Le Sec")
        window._reload_after_sync()
        self.assertEqual((window.current.uid, window.buddy_edit.text()), (uid, "Mar"))

    def test_the_list_waits_for_an_open_dialog(self) -> None:
        window = self.open()
        self.settle(window)
        uid = window.current.uid
        dialog = QtWidgets.QDialog(window)
        dialog.setModal(True)
        dialog.show()
        edit_remotely(self.github, uid, site="Le Sec")
        window.start_sync()
        self.wait(lambda: window.sync_worker is None)
        self.assertEqual(window.site_edit.text(), "")
        dialog.close()
        self.wait(lambda: window.site_edit.text() == "Le Sec")

    def test_conflicts_are_told_in_one_sentence(self) -> None:
        window = self.open()
        self.settle(window)
        uid = window.current.uid
        edit_remotely(self.github, uid, notes="du bord")
        window.notes_edit.setPlainText("du PC")
        window.save_button.click()
        self.settle(window)
        self.assertEqual(window.notes_edit.toPlainText(), "du PC\ndu bord")
        self.assertIn("Modifié sur deux appareils", window.status.currentMessage())
        self.assertEqual(self.boxes, [])

    def test_only_the_button_complains(self) -> None:
        with mock.patch.object(self, "github", lambda _request: Response(0)):
            window = self.open()
            self.wait(lambda: "Pas de connexion" in window.sync_label.text())
            self.wait(lambda: window.sync_worker is None)
            self.assertEqual(self.boxes, [])
            window.sync_button.click()
            self.wait(lambda: self.boxes)
            self.wait(lambda: window.sync_worker is None)
            window.close()

    def test_an_import_waits_for_the_exchange_to_stop(self) -> None:
        gate, entered = threading.Event(), threading.Event()
        self.addCleanup(gate.set)
        github = self.github

        def slow(request: sync.Request) -> Response:
            entered.set()
            gate.wait(5)
            return github(request)

        self.github = slow
        window = self.open()
        window.demo_check.setChecked(True)
        self.wait(entered.is_set)
        window.start_sync()
        window.start_import()
        self.assertIsNone(window.worker)
        self.assertFalse(window.import_button.isEnabled())
        gate.set()
        self.wait(lambda: window.worker is not None)
        self.assertIsNone(window.sync_worker)
        window.start_sync()  # refuse tant que l'import tourne
        self.assertTrue(window.sync_worker is None or not window._importing)
        self.wait(lambda: len(self.db.list_dives()) > 4 and window.import_button.isEnabled())
        self.github = github
        self.settle(window)
        self.assertEqual(len(self.notes()), 4)
        self.assertEqual(self.boxes, [])

    def test_another_repository_starts_afresh(self) -> None:
        window = self.open()
        self.settle(window)
        self.github = CheckedGitHub()
        other = FakeGitHub.__call__

        def renamed(request: sync.Request) -> Response:
            path = request.path.replace("/repos/moi/neuf", "/repos/moi/carnet")
            return other(self.target, sync.Request(request.method, path, request.body))

        self.target, self.github = self.github, renamed
        before, window.settings.sync_repository = REPOSITORY, "moi/neuf"
        window._follow_settings(before, False)
        self.settle(window)
        self.assertEqual(len(self.db.list_dives()), 4)
        self.assertEqual(len(json.loads(self.target.files[sync.LOGBOOK])["plongees"]), 4)

    def test_closing_sends_the_last_change(self) -> None:
        window = self.open()
        self.settle(window)
        uid = window.current.uid
        window.buddy_edit.setText("Camille")
        window.save_annotations()
        window.close()
        self.assertEqual(self.notes()[uid]["buddy"], "Camille")

    def test_sites_of_the_logbook_get_their_map(self) -> None:
        self.db.update_annotations(self.db.list_dives()[0].uid, site="Sec")
        self.settle(self.open())
        self.assertEqual(set(self.sites), {"Sec"})


@unittest.skipIf(workers is None, "Qt indisponible")
class QuitTests(HomeCase):
    def test_a_missing_key_is_explained(self) -> None:
        with self.assertRaisesRegex(sync.SyncError, "Synchronisation"):
            workers.open_sender()

    SCRIPT = """
import sys, time
from PyQt6 import QtCore, QtWidgets
from thermocline import config
from thermocline.storage import Database
from thermocline.ui import main_window, workers
def stuck(request):
    print("appel", flush=True)
    time.sleep(60)
workers.open_sender = lambda key="", timeout=0: stuck
main_window.SYNC_START_MS = 10
main_window.SYNC_CLOSE_S = 0.5
app = QtWidgets.QApplication([])
base = Database(config.app_dir() / "dives.sqlite")
window = main_window.MainWindow(base, settings=config.Settings(sync_repository="moi/carnet"))
window.show()
QtCore.QTimer.singleShot(600, window.close)
code = app.exec()
print("fini", flush=True)
sys.exit(code)
"""

    def test_a_stuck_network_does_not_keep_the_program_open(self) -> None:
        environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(ROOT)}
        start = time.monotonic()
        done = subprocess.run(
            [sys.executable, "-c", self.SCRIPT], env=environment, cwd=self.home,
            capture_output=True, text=True, timeout=50, check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split(), ["appel", "fini"])
        self.assertNotIn("Destroyed", done.stderr)
        self.assertLess(time.monotonic() - start, 30)


class SettingsTests(WindowCase):
    def dialog(self, repository: str = "") -> SettingsDialog:
        dialog = SettingsDialog(config.Settings(sync_repository=repository))
        self.addCleanup(dialog.close)
        return dialog

    def test_the_key_goes_to_the_vault_and_nowhere_else(self) -> None:
        dialog = self.dialog()
        dialog.repository_edit.setText("https://github.com/moi/carnet.git")
        dialog.key_edit.setText(" github_pat_essai\n")
        dialog._save()
        self.assertEqual(dialog.draft.sync_repository, REPOSITORY)
        self.assertTrue(dialog.key_changed)
        self.assertEqual(secret_store.read(), "github_pat_essai")
        self.db.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        for path in self.home.rglob("*"):
            if path.is_file() and path != secret_store.key_file():
                self.assertNotIn(b"github_pat_essai", path.read_bytes(), path.name)

        again = self.dialog(REPOSITORY)
        self.assertEqual(again.key_edit.text(), "")
        again._save()
        self.assertEqual(secret_store.read(), "github_pat_essai")
        again = self.dialog(REPOSITORY)
        again.repository_edit.clear()
        again._save()
        self.assertEqual(secret_store.read(), "")

    def test_a_malformed_repository_is_refused(self) -> None:
        dialog = self.dialog()
        dialog.repository_edit.setText("carnet")
        dialog._save()
        self.assertEqual(len(self.boxes), 1)
        self.assertFalse(config.settings_path().exists())

    def test_default_values_keep_the_repository(self) -> None:
        self.assertEqual(
            config.Settings(sync_repository=REPOSITORY).reset().sync_repository, REPOSITORY)

    def check(self, dialog: SettingsDialog) -> str:
        dialog._test_access()
        self.wait(dialog.access_button.isEnabled)
        return dialog.access_label.text()

    def test_the_test_button_checks_the_right_to_write(self) -> None:
        dialog = self.dialog(REPOSITORY)
        dialog.key_edit.setText("github_pat_essai")
        self.assertIn("fonctionne", self.check(dialog))
        self.assertEqual(self.keys, ["github_pat_essai"])
        self.github.status = 403
        self.assertIn("Read and write", self.check(dialog))
        self.github.private = False
        self.assertIn("public", self.check(dialog))
        self.assertEqual(self.github.head, "")


    def test_the_key_alone_finds_the_logbook(self) -> None:
        dialog = self.dialog()
        clipboard = QtWidgets.QApplication.clipboard()
        clipboard.setText("autre chose")
        dialog._paste_key()
        self.assertIn("Aucune clé", dialog.access_label.text())
        self.assertEqual(dialog.key_edit.text(), "")
        clipboard.setText(" github_pat_" + "a" * 30 + "\n")
        dialog._paste_key()
        self.wait(dialog.access_button.isEnabled)
        self.assertEqual(dialog.repository_edit.text(), "")
        dialog._save()  # cle sans depot: rien n'est perdu en silence
        self.assertEqual(len(self.boxes), 1)
        self.github.listed = [{"full_name": REPOSITORY, "private": True}]
        self.github.logbook = True
        self.assertIn("fonctionne", self.check(dialog))
        self.assertEqual(dialog.repository_edit.text(), REPOSITORY)
        dialog._save()
        self.assertEqual(dialog.draft.sync_repository, REPOSITORY)


@unittest.skipIf(workers is None, "Qt indisponible")
class ZoneTests(HomeCase):
    def test_missing_maps_arrive_one_by_one_without_the_name(self) -> None:
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.assertIsNotNone(app)
        asked: list[bytes] = []
        active = [0, 0]

        class Overpass(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                active[0] += 1
                active[1] = max(active)
                asked.append(self.rfile.read(int(self.headers["Content-Length"])))
                time.sleep(0.05)
                active[0] -= 1
                self.send_response(200)
                self.send_header("Content-Length", "16")
                self.end_headers()
                self.wfile.write(b'{"elements": []}')

            def log_message(self, *args: object) -> None:
                pass

        places.remember("Secret A", 43.0, 5.0)
        places.remember("Secret B", 42.0, 5.0)
        places.remember("Ailleurs", 41.0, 5.0)
        with serve(Overpass) as url, mock.patch.object(place_dialog, "OVERPASS", url), \
                mock.patch.object(place_dialog, "PAUSE_MS", 10):
            filler = place_dialog.ZoneFiller()
            self.addCleanup(filler.stop)
            filler.fill(["secret a", "Secret A", "Secret B", "Inconnu"])
            filler.fill(["Secret A", "Secret B"])
            for _ in range(500):
                if places.find("Secret A") and places.find("Secret B"):
                    break
                QtTest.QTest.qWait(10)
            QtTest.QTest.qWait(80)
            filler.fill(["Secret A"])
            QtTest.QTest.qWait(30)
        self.assertTrue(places.find("Secret A") and places.find("Secret B"))
        self.assertIsNone(places.find("Ailleurs"))
        self.assertEqual((len(asked), active[1]), (2, 1))
        self.assertNotIn(b"ecret", b"".join(asked))


if __name__ == "__main__":
    unittest.main()
