"""Interface commune au telephone et au navigateur."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_sync import FakeGitHub
from thermocline import config, mobile
from thermocline.device import XOR
from thermocline.sync import Request


class MobileTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "dives.sqlite").touch()
        for patch in (
            mock.patch.dict(os.environ, THERMOCLINE_HOME=folder.name),
            mock.patch.object(config, "_settings", config.Settings(language="fr")),
            mock.patch.object(mobile, "_session", None),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(lambda: mobile.session().close())

    def ok(self, name: str, **values: object):
        answer = json.loads(mobile.call(name, json.dumps(values)))
        self.assertIn("ok", answer, answer)
        return answer["ok"]

    def error(self, name: str, **values: object) -> str:
        return json.loads(mobile.call(name, json.dumps(values)))["error"]

    def test_the_whole_logbook_can_be_read(self) -> None:
        self.assertEqual(self.ok("dives"), [])
        self.assertEqual(self.ok("overview")["total"], 0)
        self.assertGreater(self.ok("demo")["added"], 0)
        for row in self.ok("dives"):
            dive = self.ok("dive", uid=row["uid"])
            self.assertEqual(len(dive["cards"]), 12)
            self.assertEqual(len(dive["profile"]["time"]), len(dive["profile"]["depth"]))
        self.assertTrue(self.ok("overview")["records"])
        self.ok("clear_demo")
        self.assertEqual(self.ok("dives"), [])

    def test_saving_only_touches_what_changed(self) -> None:
        self.ok("demo")
        uid = self.ok("dives")[0]["uid"]
        form = self.ok("dive", uid=uid)["form"]
        source = form.pop("tank_source")
        saved = self.ok("save", uid=uid, fields={**form, "site": "Épave", "rating": 4})
        self.assertEqual((saved["site"], saved["rating"]), ("Épave", 4))
        self.assertEqual(saved["form"]["tank_source"], source)
        self.ok("set_position", site="Épave", lat=43.1, lon=5.2)
        self.assertEqual(self.ok("dive", uid=uid)["position"]["text"], "43.1000° N, 5.2000° E")
        self.assertEqual(self.ok("sites")[0]["dives"], 1)
        self.assertIn("Épave", self.ok("suggestions")["site"])

    def test_training_is_left_out_of_the_statistics(self) -> None:
        self.ok("demo")
        total = self.ok("overview")["total"]
        self.ok("save", uid=self.ok("dives")[0]["uid"], fields={"training": True})
        self.assertEqual(self.ok("overview")["total"], total - 1)

    def test_hiding_and_restoring(self) -> None:
        self.ok("demo")
        self.ok("hide", uid=self.ok("dives")[0]["uid"])
        (hidden,) = self.ok("hidden")
        self.ok("restore", serial=hidden["serial"], fingerprint=hidden["fingerprint"])
        self.assertEqual(self.ok("hidden"), [])

    def test_settings_are_kept(self) -> None:
        self.assertEqual(self.ok("set_settings", values={"tank_volume": 15})["tank_volume"], 15.0)
        self.assertEqual(config.Settings.load().tank_volume, 15.0)

    def test_errors_are_sentences(self) -> None:
        self.assertIn("carnet", self.error("dive", uid="absente"))
        self.assertIn("compte/nom", self.error("sync_start", repository="rien"))
        self.assertIn("inconnue", self.error("close"))

    def test_synchronising_step_by_step(self) -> None:
        github = FakeGitHub()
        step = self.ok("sync_start", repository="moi/carnet")
        while not step["done"]:
            answer = github(Request(
                step["method"], step["url"].removeprefix("https://api.github.com"), step["body"]))
            step = self.ok("sync_step", status=answer.status, body=answer.body)
        self.assertTrue(step["message"])
        self.ok("sync_start", repository="moi/carnet")
        self.assertIn("connexion", self.error("sync_step", status=0))

    def test_a_silent_cable_is_explained(self) -> None:
        sent = []

        class Silent:
            def open(self) -> None: ...
            def close(self) -> None: sent.append("close")
            def purge(self) -> None: ...
            def write(self, data: bytes) -> None: sent.append(data)
            def read(self, size: int, timeout_ms: int) -> bytes: return b""

        config.settings().retries, config.settings().retry_delay = 1, 0.0
        answer = json.loads(mobile.read_computer(Silent(), False, lambda text: None))
        self.assertIn("ne répond pas", answer["error"])
        self.assertEqual(sent[0][0] ^ XOR, sent[0][1])
        self.assertEqual(sent[-1], "close")


if __name__ == "__main__":
    unittest.main()
