"""Synchronisation du carnet, face a un GitHub de poche tenu en memoire."""

from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from thermocline import places, sync
from thermocline.importer import import_dives
from thermocline.simulator import SimulatedDevice
from thermocline.storage import Database
from thermocline.sync import Request, Response


class FakeGitHub:
    """Le strict necessaire de l'API: arbres, commits et une branche."""

    def __init__(self, private: bool = True) -> None:
        self.private = private
        self.blobs: dict[str, str] = {}
        self.trees: dict[str, dict[str, str]] = {}
        self.head = ""
        self.writes = 0
        self.before_move = None

    @property
    def files(self) -> dict[str, str]:
        return {path: self.blobs[sha] for path, sha in self.trees[self.head].items()}

    def _tree(self, files: dict[str, str]) -> str:
        sha = hashlib.sha1(json.dumps(files, sort_keys=True).encode()).hexdigest()
        self.trees[sha] = files
        return sha

    def _blob(self, text: str) -> str:
        sha = sync.blob_sha(text)
        self.blobs[sha] = text
        return sha

    def __call__(self, request: Request) -> Response:
        path = request.path.removeprefix("/repos/moi/carnet")
        body = request.body or {}
        if path == "":
            return Response(200, {"private": self.private})
        if path.startswith("/git/ref/"):
            if not self.head:
                return Response(409, {"message": "Git Repository is empty."})
            return Response(200, {"object": {"sha": self.head}})
        if path.startswith("/contents/"):
            text = base64.b64decode(body["content"]).decode()
            self.head = self._tree({"README.md": self._blob(text)})
            return Response(201, {})
        if path.startswith("/git/trees/"):
            sha = path.split("/")[-1].split("?")[0]
            return Response(200, {"sha": sha, "tree": [
                {"path": name, "sha": blob, "type": "blob"}
                for name, blob in self.trees[sha].items()
            ]})
        if path.startswith("/git/blobs/"):
            text = self.blobs[path.split("/")[-1]]
            return Response(200, {"content": base64.encodebytes(text.encode()).decode()})
        if path == "/git/trees":
            files = dict(self.trees[body["base_tree"]])
            for item in body["tree"]:
                if "content" in item:
                    files[item["path"]] = self._blob(item["content"])
                else:
                    del files[item["path"]]
            return Response(201, {"sha": self._tree(files)})
        if path == "/git/commits":
            self.parent = body["parents"][0]
            return Response(201, {"sha": body["tree"]})
        if self.before_move:
            action, self.before_move = self.before_move, None
            action()
        if self.parent != self.head:
            return Response(422, {"message": "Update is not a fast forward"})
        self.head, self.writes = body["sha"], self.writes + 1
        return Response(200, {})


class SyncTest(unittest.TestCase):
    def setUp(self) -> None:
        self.github = FakeGitHub()
        self.pc, self.phone = self.device(), self.device()

    def device(self) -> tuple[Database, str]:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        database = Database(Path(folder.name) / "dives.sqlite")
        self.addCleanup(database.close)
        return database, folder.name

    def fill(self, device: tuple[Database, str], count: int = 4) -> None:
        source = SimulatedDevice(count=count)
        source.serial, source.sites = "1234567", {}
        with mock.patch.dict(os.environ, THERMOCLINE_HOME=device[1]):
            import_dives(device[0], source, full=True)

    def sync(self, device: tuple[Database, str]) -> sync.SyncResult:
        with mock.patch.dict(os.environ, THERMOCLINE_HOME=device[1]):
            return sync.run(sync.synchronize(device[0], "moi/carnet"), self.github)

    def both(self) -> None:
        self.fill(self.pc)
        self.sync(self.pc)
        self.sync(self.phone)

    @staticmethod
    def first(device: tuple[Database, str]):
        return device[0].list_dives("asc")[0]

    def test_a_new_device_receives_everything(self) -> None:
        self.fill(self.pc)
        uid = self.first(self.pc).uid
        self.pc[0].update_annotations(uid, site="Épave", notes="Belle\nvisi", tank_volume=15)
        with mock.patch.dict(os.environ, THERMOCLINE_HOME=self.pc[1]):
            places.remember("Épave", 43.1, 5.2)
        self.assertEqual(self.sync(self.pc).sent, 4)
        self.assertEqual(self.sync(self.phone).received, 4)
        self.assertEqual(self.pc[0].list_dives(), self.phone[0].list_dives())
        for dive in self.pc[0].list_dives():
            self.assertEqual(self.pc[0].load_dive(dive.uid), self.phone[0].load_dive(dive.uid))
        with mock.patch.dict(os.environ, THERMOCLINE_HOME=self.phone[1]):
            self.assertEqual(places.position("épave"), (43.1, 5.2))

    def test_nothing_is_written_when_nothing_changed(self) -> None:
        self.both()
        writes = self.github.writes
        for device in (self.pc, self.phone, self.pc):
            result = self.sync(device)
            self.assertFalse(result.pushed or result.changed)
        self.assertEqual(self.github.writes, writes)

    def test_changes_made_apart_are_both_kept(self) -> None:
        self.both()
        uid = self.first(self.pc).uid
        self.pc[0].update_annotations(uid, site="Le Sec", notes="du PC")
        self.phone[0].update_annotations(uid, buddy="Camille", notes="du bord")
        self.sync(self.pc)
        result = self.sync(self.phone)
        self.sync(self.pc)
        for device in (self.pc, self.phone):
            dive = self.first(device)
            self.assertEqual((dive.site, dive.buddy), ("Le Sec", "Camille"))
            self.assertEqual(dive.notes, "du bord\ndu PC")
        self.assertEqual(result.conflicts, [uid])

    def test_conditions_and_diver_travel(self) -> None:
        self.both()
        uid = self.first(self.pc).uid
        self.pc[0].update_annotations(uid, visibility=8.0, weight=0, suit="7 mm", drift="light")
        self.pc[0].update_diver({"level": "N2", "medical_until": "2027-05-01"})
        self.sync(self.pc)
        self.assertEqual(self.sync(self.phone).conflicts, [])
        dive = self.first(self.phone)
        self.assertEqual((dive.visibility, dive.weight, dive.suit, dive.drift),
                         (8, 0, "7 mm", "light"))
        self.assertEqual(self.phone[0].diver(), self.pc[0].diver())
        self.phone[0].update_annotations(uid, visibility=-1)
        self.phone[0].update_diver({"level": ""})
        self.sync(self.phone)
        self.sync(self.pc)
        self.assertIsNone(self.first(self.pc).visibility)
        self.assertEqual(self.pc[0].diver()["level"], "")

    def test_an_older_version_loses_nothing(self) -> None:
        self.both()
        uid = self.first(self.pc).uid
        self.pc[0].update_annotations(uid, visibility=8.0, species="Poulpe")
        self.pc[0].update_diver({"level": "N2"})
        self.sync(self.pc)

        flatten = sync._flatten

        def old_flatten(tree: dict) -> dict:
            return {key: value for key, value in flatten(tree).items() if key[0] != "plongeur"}

        old = {name: sync.FIELDS[name] for name in sync.OLD_FIELDS}
        with (mock.patch.object(sync, "FIELDS", old), mock.patch.object(sync, "_flatten", old_flatten),
              mock.patch.object(Database, "diver", lambda _self: {})):
            self.phone[0].update_annotations(uid, buddy="Maya")
            self.sync(self.phone)
        base = json.loads(self.phone[0].conn.execute(
            "SELECT value FROM meta WHERE key = ?", (sync.BASE_KEY,)).fetchone()[0])
        del base["champs"]
        with self.phone[0].conn:
            self.phone[0].conn.execute(
                "UPDATE meta SET value = ? WHERE key = ?", (json.dumps(base), sync.BASE_KEY))
        self.assertNotIn("plongeur", json.loads(self.github.files[sync.LOGBOOK]))

        # Le PC ne prend pas l'absence pour une suppression, et le telephone mis
        # a jour recoit ce qu'il ne savait pas lire.
        self.sync(self.pc)
        self.sync(self.phone)
        for device in (self.pc, self.phone):
            dive = self.first(device)
            self.assertEqual((dive.visibility, dive.species, dive.buddy), (8, "Poulpe", "Maya"))
            self.assertEqual(device[0].diver()["level"], "N2")

    def test_a_corrected_date_keeps_the_notes(self) -> None:
        self.both()
        uid = self.pc[0].create_dive(_dt.datetime(2024, 6, 16, 10), 12, 1800, site="Lac")
        self.pc[0].update_annotations(uid, notes="Brr", weight=4)
        self.sync(self.pc)
        self.sync(self.phone)
        self.pc[0].update_record(uid, started_at=_dt.datetime(2024, 7, 1, 9), max_depth=14)
        self.sync(self.pc)
        self.sync(self.phone)
        self.assertEqual(self.phone[0].list_dives(), self.pc[0].list_dives())
        dive = self.first(self.phone)
        self.assertEqual((dive.started_at.month, dive.max_depth, dive.site, dive.notes, dive.weight),
                         (7, 14, "Lac", "Brr", 4))
        self.assertEqual(sum(uid in path for path in self.github.files), 1)

    def test_importing_the_same_dives_twice_keeps_the_notes(self) -> None:
        self.fill(self.pc)
        self.fill(self.phone)
        uid = self.first(self.pc).uid
        self.pc[0].update_annotations(uid, site="Le Sec", rating=4, pressure_end=70)
        self.sync(self.pc)
        result = self.sync(self.phone)
        self.assertEqual(result.conflicts, [])
        dive = self.first(self.phone)
        self.assertEqual((dive.site, dive.rating, dive.pressure_end), ("Le Sec", 4, 70))
        self.assertTrue(dive.tank_edited)

    def test_hiding_then_restoring_reaches_the_other_device(self) -> None:
        self.both()
        hidden = self.first(self.pc)
        self.phone[0].hide_dive(hidden.uid)
        self.sync(self.phone)
        self.assertEqual(self.sync(self.pc).removed, 1)
        self.assertEqual(self.pc[0].hidden_count(), 1)
        self.pc[0].restore_hidden(hidden.device_serial, hidden.fingerprint)
        self.sync(self.pc)
        self.sync(self.phone)
        self.assertEqual(self.phone[0].hidden_count(), 0)

    def test_joining_reaches_the_other_device(self) -> None:
        self.both()
        first, second = self.pc[0].list_dives("asc")[:2]
        self.pc[0].conn.execute(
            "UPDATE dives SET joined_to = ? WHERE uid = ?", (first.uid, second.uid))
        self.pc[0].conn.commit()
        self.sync(self.pc)
        self.sync(self.phone)
        self.assertEqual(len(self.phone[0].list_dives()), 3)
        self.pc[0].separate_dive(first.uid)
        self.sync(self.pc)
        self.sync(self.phone)
        self.assertEqual(len(self.phone[0].list_dives()), 4)

    def test_an_emptied_logbook_does_not_empty_the_repository(self) -> None:
        self.both()
        for dive in self.pc[0].list_dives():
            self.pc[0].delete_dive(dive.uid)
        self.assertEqual(self.sync(self.pc).received, 4)
        self.assertEqual(len(self.pc[0].list_dives()), 4)

    def test_one_deleted_dive_is_deleted_everywhere(self) -> None:
        self.both()
        self.pc[0].delete_dive(self.first(self.pc).uid)
        self.sync(self.pc)
        self.sync(self.phone)
        self.assertEqual(len(self.phone[0].list_dives()), 3)

    def test_two_devices_writing_at_once(self) -> None:
        self.both()
        uid = self.first(self.pc).uid
        self.pc[0].update_annotations(uid, site="Le Sec")
        self.phone[0].update_annotations(uid, buddy="Camille")
        self.github.before_move = lambda: self.sync(self.phone)
        self.sync(self.pc)
        dive = self.first(self.pc)
        self.assertEqual((dive.site, dive.buddy), ("Le Sec", "Camille"))

    def test_a_public_repository_is_refused(self) -> None:
        self.github.private = False
        self.fill(self.pc)
        with self.assertRaises(sync.SyncError):
            self.sync(self.pc)
        self.assertEqual(self.github.writes, 0)

    def test_invented_dives_stay_here(self) -> None:
        with mock.patch.dict(os.environ, THERMOCLINE_HOME=self.pc[1]):
            import_dives(self.pc[0], SimulatedDevice(count=2))
        self.assertEqual(self.sync(self.pc).sent, 0)
        self.assertEqual(len(self.pc[0].list_dives()), 2)

    def test_a_failure_leaves_the_logbook_alone(self) -> None:
        self.fill(self.pc)
        before = self.pc[0].list_dives()
        for status in (0, 401, 403, 404, 500):
            with self.assertRaises(sync.SyncError):
                sync.run(sync.synchronize(self.pc[0], "moi/carnet"), lambda _, s=status: Response(s))
        with self.assertRaises(sync.SyncError):
            sync.run(sync.synchronize(self.pc[0], "sans-compte"), self.github)
        self.assertEqual(self.pc[0].list_dives(), before)


class FindTests(unittest.TestCase):
    """La cle seule doit suffire, sans jamais ecrire dans un depot au hasard."""

    def find(self, *repositories: str, logbook: bool = False, write: int = 201) -> str:
        self.written: list[str] = []

        def send(request: Request) -> Response:
            if request.path.startswith("/user/repos"):
                return Response(200, [{"full_name": name, "private": True} for name in repositories])
            if "/contents/" in request.path:
                return Response(200 if logbook else 404, {})
            if request.method == "POST":
                self.written.append(request.path)
                return Response(write, {})
            return Response(200, {"private": True})

        return sync.run(sync.find_repository(), send)

    def test_the_usual_name_wins(self) -> None:
        self.assertEqual(
            self.find("moi/autre", "moi/Thermocline-Carnet"), "moi/Thermocline-Carnet")
        self.assertEqual(self.find("moi/thermocline-carnet", write=409), "moi/thermocline-carnet")

    def test_another_name_needs_a_logbook_inside(self) -> None:
        self.assertEqual(self.find("moi/plongees", logbook=True), "moi/plongees")
        for names in ((), ("moi/travail",), ("moi/a", "moi/b")):
            with self.assertRaises(sync.SyncError) as caught:
                self.find(*names)
            self.assertIn("Only select repositories", str(caught.exception))
            self.assertEqual(self.written, [])

    def test_a_key_that_cannot_write_is_refused(self) -> None:
        with self.assertRaises(sync.SyncError):
            self.find("moi/thermocline-carnet", write=403)


if __name__ == "__main__":
    unittest.main()
