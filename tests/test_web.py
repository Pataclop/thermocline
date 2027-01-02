"""Page web: assemblage complet, textes dans les deux langues, carnet sans interface."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from thermocline import mobile
from tools import build_web

WEB = build_web.WEB
#: Ce que Pyodide n'a pas, ou que la page ne doit pas avoir a telecharger.
ABSENT = ("PyQt6", "pyqtgraph", "serial", "numpy", "shapely")


def read(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


def scripts() -> dict[str, str]:
    return {
        path.relative_to(WEB).as_posix(): path.read_text(encoding="utf-8")
        for path in WEB.rglob("*.js")
    }


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.target = Path(folder.name) / "web"
        cls.version = build_web.build(cls.target)

    def test_every_file_is_kept_for_offline_use(self) -> None:
        worker = (self.target / "sw.js").read_text(encoding="utf-8")
        self.assertIn(f'VERSION = "{self.version}"', worker)
        listed = json.loads(re.search(r"const FILES = (\[.*\]);", worker)[1])
        present = {
            path.relative_to(self.target).as_posix()
            for path in self.target.rglob("*") if path.is_file()
        }
        self.assertEqual(set(listed), present - {"sw.js", ".nojekyll"})
        self.assertLessEqual(
            {"index.html", "core.zip", "manifest.webmanifest", "py/browser.py"}, present)
        self.assertNotIn("API.md", present)

    def test_the_version_follows_the_content(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(build_web.build(Path(folder) / "web"), self.version)

    def test_the_logbook_runs_without_the_desktop_modules(self) -> None:
        script = f"""
import json, os, pathlib, sys
for name in {ABSENT!r}:
    sys.modules[name] = None
sys.path.insert(0, sys.argv[1])
home = pathlib.Path(os.environ["THERMOCLINE_HOME"])
(home / "dives.sqlite").touch()
from thermocline import mobile
assert sys.argv[1] in mobile.__file__, mobile.__file__
for name in ("demo", "dives", "overview", "settings", "sites", "designs"):
    answer = json.loads(mobile.call(name))
    assert "ok" in answer, answer
mobile.session().close()
"""
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run(
                [sys.executable, "-c", script, str(self.target / "core.zip")],
                cwd=home, capture_output=True, text=True, encoding="utf-8", errors="replace",
                env={**os.environ, "THERMOCLINE_HOME": home}, timeout=60,
            )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_core_has_no_interface(self) -> None:
        with zipfile.ZipFile(self.target / "core.zip") as bundle:
            names = bundle.namelist()
        self.assertIn("thermocline/mobile.py", names)
        self.assertFalse([name for name in names if "/ui/" in name or name.endswith("/app.py")])


class PageTest(unittest.TestCase):
    def strings(self) -> dict[str, list[str]]:
        table = re.search(r"const STRINGS = \{\n(.*?)\n\};", read("js/i18n.js"), re.S)[1]
        found: dict[str, list[str]] = {}
        for line in filter(None, table.splitlines()):
            match = re.fullmatch(r"  (\w+): (\[.*\]),", line)
            self.assertIsNotNone(match, line)
            self.assertNotIn(match[1], found, "texte en double")
            found[match[1]] = json.loads(match[2])
        return found

    def test_every_text_exists_in_both_languages(self) -> None:
        for name, texts in self.strings().items():
            self.assertEqual(len(texts), 2, name)
            self.assertTrue(all(texts), name)
            holes = [set(re.findall(r"\{\w+\}", text)) for text in texts]
            self.assertEqual(holes[0], holes[1], name)

    def test_texts_and_code_agree(self) -> None:
        code = "\n".join(text for name, text in scripts().items() if name != "js/i18n.js")
        known = self.strings().keys()
        called = set(re.findall(r'\bt\("(\w+)"', code))
        self.assertEqual(called - known, set())
        quoted = set(re.findall(r'"(\w+)"', code + read("js/i18n.js")))
        self.assertEqual(known - quoted, set(), "textes inutilises")

    def test_data_never_becomes_html(self) -> None:
        for name, text in scripts().items():
            for danger in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
                self.assertNotIn(danger, text, name)

    def test_the_page_only_talks_to_known_servers(self) -> None:
        policy = re.search(r'Content-Security-Policy" content="([^"]+)"', read("index.html"))[1]
        self.assertTrue(policy.startswith("default-src 'none'"))
        self.assertNotIn("unsafe-inline", policy)
        self.assertNotIn("'unsafe-eval'", policy)
        hosts = set(re.findall(r"https://[\w.-]+", policy))
        self.assertEqual(hosts, {
            "https://cdn.jsdelivr.net", "https://api.github.com", "https://tile.openstreetmap.org",
            "https://overpass-api.de"})

    def test_the_logbook_knows_every_command_of_the_page(self) -> None:
        code = "\n".join(scripts().values())
        called = set(re.findall(r'\bcall\("(\w+)"', code))
        self.assertLessEqual({"add_dive", "save_many", "history", "draw_year", "set_diver"}, called)
        self.assertEqual({name for name in called if not hasattr(mobile.Session, name)}, set())

    def test_looking_for_a_new_version_never_sends_the_key(self) -> None:
        code = read("js/updates.js")
        self.assertIn('platform.name !== "android"', code)
        self.assertIn('credentials: "omit"', code)
        for word in ("Authorization", "getSecret", "readAccess"):
            self.assertNotIn(word, code)

    def test_one_single_version_of_pyodide(self) -> None:
        version = re.search(r'PYODIDE = "([\d.]+)"', read("js/platform/browser.js"))[1]
        for name in ("index.html", "sw.js"):
            self.assertEqual(set(re.findall(r"pyodide/v([\d.]+)/", read(name))), {version}, name)

    def test_the_manifest_points_to_real_icons(self) -> None:
        for entry in json.loads(read("manifest.webmanifest"))["icons"]:
            self.assertTrue((WEB / entry["src"]).is_file(), entry)


if __name__ == "__main__":
    unittest.main()
