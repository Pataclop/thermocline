"""Attache le carnet a la page: cable, et copie des donnees pour IndexedDB.

Ce fichier est execute par Pyodide, apres que `js/platform/browser.js` a range
les donnees du navigateur dans le dossier virtuel THERMOCLINE_HOME.
"""

from __future__ import annotations

import os
from pathlib import Path

from js import Object
from pyodide.ffi import JsException, run_sync, to_js

from thermocline import mobile

HOME = Path(os.environ["THERMOCLINE_HOME"])
DATABASE = "dives.sqlite"


class BrowserLink:
    """Donne au carnet, qui attend, un cable de la page, qui n'attend jamais."""

    def __init__(self, port) -> None:
        self.port = port

    def _wait(self, promise):
        try:
            return run_sync(promise)
        except JsException as exc:
            raise OSError(getattr(exc, "message", "") or str(exc)) from exc

    def open(self) -> None:
        self._wait(self.port.open())

    def close(self) -> None:
        self._wait(self.port.close())

    def purge(self) -> None:
        self._wait(self.port.purge())

    def write(self, data: bytes) -> None:
        self._wait(self.port.write(to_js(data)))

    def read(self, size: int, timeout_ms: int) -> bytes:
        return self._wait(self.port.read(size, timeout_ms)).to_bytes()


def read_computer(port, full: bool, progress) -> str:
    return mobile.read_computer(BrowserLink(port), full, progress)


def snapshot():
    """Toutes les donnees, `{chemin: octets}`; la base est copiee d'un bloc.

    `serialize` lit la base par SQLite: la copie est juste meme si une partie
    des donnees se trouve encore dans le journal WAL.
    """
    files = {DATABASE: mobile.session().db.conn.serialize()}
    for path in HOME.rglob("*"):
        if path.is_file() and not path.name.startswith(DATABASE):
            files[path.relative_to(HOME).as_posix()] = path.read_bytes()
    return to_js(files, dict_converter=Object.fromEntries)
