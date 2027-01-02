"""Interface commune au telephone et au navigateur."""

from __future__ import annotations

import importlib.util
import json
import os
import re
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

    def test_a_dive_remembered_without_measures_shows_no_false_zero(self) -> None:
        self.ok("demo")
        before = self.ok("overview")
        self.ok("import_csv", text="date,heure,prof_max_m,duree_s,site,numero_plongee\n"
                                   "2020-06-15,10:00,0,0,Digue,1\n")
        after = self.ok("overview")
        self.assertEqual(after["total"], before["total"] + 1)
        for name in ("avg_depth", "avg_duration_text", "depth_buckets", "duration_buckets"):
            self.assertEqual(after[name], before[name], name)
        row = self.ok("dives")[-1]
        self.assertEqual((row["depth_text"], row["duration_text"]), ("-", "-"))
        dive = self.ok("dive", uid=row["uid"])
        known = {card["label"]: card["value"] for card in dive["cards"]}
        self.assertEqual({known[name] for name in ("Prof. max", "Durée", "Prof. moy", "Remontée max")}, {"-"})
        self.assertNotIn("0.0 m", str(dive["cards"]))

    def test_an_unknown_pressure_computes_no_consumption(self) -> None:
        self.ok("demo")
        uid = self.ok("dives")[0]["uid"]
        known = {"tank_volume": 12, "pressure_start": 200, "pressure_end": 60}
        before = self.ok("save", uid=uid, fields=known)
        self.assertTrue(before["series"]["pressure"])
        for name, text in (("pressure_start", "? → 60 bar"), ("pressure_end", "200 → ? bar")):
            dive = self.ok("save", uid=uid, fields={**known, name: 0})
            card = next(card for card in dive["cards"] if card["label"] == "Conso.")
            self.assertEqual((card["value"], card["hint"]), ("-", "pression inconnue"))
            self.assertEqual(dive["series"]["pressure"], [])
            self.assertIn(["Pressions", text], dive["tables"][1]["rows"])
            self.assertEqual(dive["form"][name], 0)
        again = self.ok("save", uid=uid, fields=known)
        self.assertEqual(again["series"]["pressure"], before["series"]["pressure"])

    def test_a_dive_without_a_computer(self) -> None:
        uid = self.ok("add_dive", started_at="2024-06-16T10:00", max_depth=12.5, duration=1800,
                      site="Lac", buddy="Maya", temp_min=14)
        dive = self.ok("dive", uid=uid)
        self.assertTrue(dive["manual"])
        self.assertIn("14.0 °C", [card["value"] for card in dive["cards"]])
        self.assertEqual((dive["depth_text"], dive["duration_text"], dive["buddy"]),
                         ("12.5 m", "30:00", "Maya"))
        dive = self.ok("save", uid=uid, fields={
            "started_at": "2024-06-17T11:30", "duration": 2000, "temp_min": -10,
            "visibility": 0, "weight": 6.5, "suit": "7 mm", "drift": "light"})
        self.assertEqual((dive["short_date"], dive["time"], dive["duration"]),
                         ("17/06/2024", "11:30", 2000))
        self.assertIsNone(dive["form"]["temp_min"])
        self.assertEqual(dive["tables"][0], {"title": "Conditions", "rows": [
            ["Visibilité", "0 m"], ["Courant", "faible"], ["Lestage", "6.5 kg"],
            ["Combinaison", "7 mm"]]})
        self.assertIsNone(self.ok("save", uid=uid, fields={"visibility": -1})["form"]["visibility"])
        self.ok("demo")
        other = next(row["uid"] for row in self.ok("dives") if row["demo"])
        before = self.ok("dive", uid=other)["duration"]
        self.assertEqual(self.ok("save", uid=other, fields={"duration": 5})["duration"], before)

    def test_several_dives_change_together(self) -> None:
        self.ok("demo")
        uids = [row["uid"] for row in self.ok("dives")][:3]
        self.assertEqual(self.ok("save_many", uids=uids, fields={"buddy": "Maya", "uid": "x"})["message"],
                         "3 plongées modifiées")
        self.assertEqual([row["buddy"] for row in self.ok("dives")].count("Maya"), 3)
        groups = self.ok("groups")
        self.assertEqual(groups["buddies"][0]["count"], 3)
        self.assertEqual(len(self.ok("group", kind="buddy", label="maya")["dives"]), 3)
        self.assertIn("ce nom", self.error("group", kind="site", label="Nulle part"))

    def test_diver_and_history(self) -> None:
        self.ok("demo")
        found = self.ok("set_diver", values={"level": "N2", "medical_until": "2020-01-01", "autre": "x"})
        self.assertEqual(found["values"]["level"], "N2")
        self.assertTrue(found["deadlines"][0]["late"])
        history = self.ok("history")
        self.assertEqual(history["reminders"][0]["key"], "medical_until")
        self.assertTrue(history["milestones"] and history["next"])
        self.assertTrue(self.ok("review", year=history["years"][0])["facts"])

    def test_every_design_becomes_marks_for_the_page(self) -> None:
        # Les styles que la page mesure: un design qui en demande un autre echoue ici.
        script = (Path(__file__).parent.parent / "web/js/sheet.js").read_text(encoding="utf-8")
        roles = re.findall(r"^  (\w+): '", script, re.MULTILINE)
        styles = [f"{role}-{weight}" for role in roles for weight in (400, 700)]
        styles += re.findall(r'"(\w+-\d+i?)"', script)
        widths = {style: {"n": 0.55, " ": 0.3} for style in styles}
        players = set(re.findall(r'^    "?([a-z-]+)"?: \(', script, re.MULTILINE))

        self.ok("demo")
        uid = self.ok("dives")[0]["uid"]
        self.ok("save", uid=uid, fields={"site": "Calanque", "buddy": "Camille", "rating": 4})
        designs = [name for name, _ in self.ok("designs")]
        self.assertEqual(len(designs), 6)
        sheets = {
            design: self.ok("draw_sheet", uid=uid, design=design, speed=True, map=True, widths=widths)
            for design in designs
        }
        for design, drawn in sheets.items():
            self.assertIn("Calanque", str(drawn["marks"]), design)
            self.assertLessEqual({mark[0] for mark in drawn["marks"]}, players)
            self.assertFalse(drawn["placed"])
            self.assertIsNone(drawn["zone"])

        # Le site place, la page recoit la question a poser; puis la carte apparait.
        self.ok("set_position", site="Calanque", lat=43.01, lon=5.0)
        ask = {"uid": uid, "design": "lagon", "speed": False, "map": True, "widths": widths}
        zone = self.ok("draw_sheet", **ask)["zone"]
        self.assertIn("coastline", zone["query"])
        self.assertTrue(self.error("save_zone", lat=43.01, lon=5.0, content='{"elements": [], "remark": "non"}'))
        coast = [{"lat": 43.0, "lon": 4.0}, {"lat": 43.0, "lon": 6.0}]
        self.ok("save_zone", lat=zone["lat"], lon=zone["lon"], content=json.dumps({"elements": [
            {"type": "way", "tags": {"natural": "coastline"}, "geometry": coast}]}))
        drawn = self.ok("draw_sheet", **ask)
        self.assertIsNone(drawn["zone"])
        if importlib.util.find_spec("shapely"):
            self.assertIn("© OpenStreetMap", str(drawn["marks"]))
        self.assertNotIn(
            "© OpenStreetMap", str(self.ok("draw_sheet", **{**ask, "map": False})["marks"]))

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
        step = self.ok("sync_find")
        self.assertIn("/user/repos", step["url"])
        step = self.ok("sync_step", status=200, body=[
            {"full_name": "moi/thermocline-carnet", "private": True}])
        step = self.ok("sync_step", status=200, body={"private": True})
        self.assertEqual(self.ok("sync_step", status=201, body={}), {
            "done": True, "repository": "moi/thermocline-carnet"})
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
