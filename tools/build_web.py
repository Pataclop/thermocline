"""Assemble la page web dans `dist/web`, prete pour GitHub Pages.

    python tools/build_web.py            fabrique dist/web
    python tools/build_web.py --serve    la fabrique, puis la sert en local

Le dossier `web/` est copie tel quel. On y ajoute `core.zip`, le carnet en
Python que Pyodide execute dans la page, et on inscrit dans `sw.js` la liste des
fichiers et une empreinte de leur contenu: une nouvelle empreinte suffit a
faire arriver la mise a jour chez les utilisateurs.

L'application Android n'a pas besoin de ce script: elle embarque `web/`.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
CORE = ROOT / "thermocline"
TARGET = ROOT / "dist" / "web"

#: Modules qui ne servent qu'au programme de bureau.
DESKTOP = {"__main__.py", "app.py", "cli.py", "secret_store.py"}
#: Fichiers de `web/` destines aux developpeurs, pas aux visiteurs.
PRIVATE = {"API.md"}


def core_modules() -> list[Path]:
    """Le carnet sans interface: ni PyQt, ni pyserial, ni numpy."""
    return sorted([
        *(path for path in CORE.glob("*.py") if path.name not in DESKTOP),
        *(CORE / "sheets").glob("*.py"),
        CORE / "resources" / "land.json.gz",
    ])


def write_core(target: Path) -> None:
    """Dates figees: le meme code donne le meme fichier, donc la meme empreinte."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in core_modules():
            entry = zipfile.ZipInfo(f"thermocline/{path.relative_to(CORE).as_posix()}", (2020, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            content = path.read_bytes()
            bundle.writestr(
                entry, content.replace(b"\r\n", b"\n") if path.suffix == ".py" else content)


def build(target: Path = TARGET) -> str:
    """Fabrique la page complete et rend son empreinte."""
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(
        WEB, target, ignore=lambda _, names: PRIVATE.union(
            name for name in names if name in ("__pycache__", ".DS_Store")))
    write_core(target / "core.zip")

    files = sorted(
        path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file())
    stamp = hashlib.sha256()
    for name in files:
        stamp.update(name.encode() + b"\0" + (target / name).read_bytes())
    version = stamp.hexdigest()[:12]

    worker = target / "sw.js"
    text = worker.read_text(encoding="utf-8")
    for mark, value in (
        ('"__VERSION__"', json.dumps(version)),
        ('["__FILES__"]', json.dumps([name for name in files if name != "sw.js"])),
    ):
        if text.count(mark) != 1:
            raise ValueError(f"sw.js doit contenir {mark} une seule fois")
        text = text.replace(mark, value)
    worker.write_text(text, encoding="utf-8", newline="\n")
    # Sans ce fichier, GitHub Pages passerait la page dans Jekyll.
    (target / ".nojekyll").touch()
    return version


class Handler(http.server.SimpleHTTPRequestHandler):
    """Types exacts: Windows annonce parfois les modules JavaScript en texte."""

    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
        ".webmanifest": "application/manifest+json",
    }

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


def serve(folder: Path, port: int) -> None:
    handler = functools.partial(Handler, directory=str(folder))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"http://localhost:{port}/  (Ctrl+C pour arrêter)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", help="sert la page en local")
    parser.add_argument("--port", type=int, default=8123)
    args = parser.parse_args()

    version = build()
    size = sum(path.stat().st_size for path in TARGET.rglob("*") if path.is_file())
    print(f"{TARGET.relative_to(ROOT)} : version {version}, {size / 1e3:.0f} ko")
    if args.serve:
        serve(TARGET, args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
