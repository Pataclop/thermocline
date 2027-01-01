"""Garde la cle d'acces GitHub dans le coffre du systeme.

    Windows   gestionnaire d'informations d'identification
    macOS     trousseau, par la commande `security`
    Linux     service de secrets du bureau, par `secret-tool` s'il est installe

Sans coffre, la cle va dans `github.key`, a cote des reglages, lisible par son
seul proprietaire. Elle n'entre jamais dans `settings.json`, la base ou le
journal, et ne passe jamais en argument d'une commande: la liste des processus
est visible de tous.
"""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import config

log = logging.getLogger(__name__)

TARGET = "Thermocline GitHub"
"""Nom de la cle dans le coffre; les tests en prennent un autre."""
ACCOUNT = "thermocline"
FILENAME = "github.key"
TIMEOUT = 60
"""Le coffre peut demander son mot de passe a l'utilisateur (s)."""


def protected() -> bool:
    """Vrai si ce systeme a un coffre; sinon la cle ira dans un fichier."""
    if sys.platform in ("win32", "darwin"):
        return True
    return shutil.which("secret-tool") is not None


def key_file() -> Path:
    return config.app_dir() / FILENAME


def read() -> str:
    """Cle enregistree, ou une chaine vide."""
    try:
        found = _vault_read() if protected() else ""
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Coffre du système illisible (%s).", type(exc).__name__)
        found = ""
    if found:
        return found
    try:
        return key_file().read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""


def write(secret: str) -> bool:
    """Enregistre la cle; rend False si elle a du aller dans un fichier."""
    try:
        if protected() and _vault_write(secret):
            key_file().unlink(missing_ok=True)
            return True
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Coffre du système refusé (%s).", type(exc).__name__)
    path = key_file()
    path.unlink(missing_ok=True)  # un fichier deja la garderait ses droits
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(secret)
    return False


def delete() -> None:
    try:
        if protected():
            _vault_delete()
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Coffre du système refusé (%s).", type(exc).__name__)
    key_file().unlink(missing_ok=True)


# -- coffres ------------------------------------------------------------------


def _run(*command: str, text: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, input=text, capture_output=True, text=True, timeout=TIMEOUT, check=False
    )


def _vault_read() -> str:
    if sys.platform == "win32":
        return _windows_read()
    if sys.platform == "darwin":
        answer = _run("security", "find-generic-password", "-a", ACCOUNT, "-s", TARGET, "-w")
    else:
        answer = _run("secret-tool", "lookup", "service", TARGET, "account", ACCOUNT)
    return answer.stdout.strip() if answer.returncode == 0 else ""


def _vault_write(secret: str) -> bool:
    if sys.platform == "win32":
        return _windows_write(secret)
    if sys.platform == "darwin":
        # En mode interactif, la commande arrive par l'entree standard. Elle ne
        # rend pas d'erreur fiable: on relit pour en avoir le coeur net.
        _run("security", "-i", text=(
            f'add-generic-password -U -a "{ACCOUNT}" -s "{TARGET}" '
            f"-X {secret.encode('utf-8').hex()}\n"
        ))
    else:
        _run("secret-tool", "store", f"--label={TARGET}", "service", TARGET,
             "account", ACCOUNT, text=secret)
    return _vault_read() == secret


def _vault_delete() -> None:
    if sys.platform == "win32":
        _windows_delete()
    elif sys.platform == "darwin":
        _run("security", "delete-generic-password", "-a", ACCOUNT, "-s", TARGET)
    else:
        _run("secret-tool", "clear", "service", TARGET, "account", ACCOUNT)


if sys.platform == "win32":
    from ctypes import wintypes

    _GENERIC = 1
    _THIS_MACHINE = 2
    """La cle survit a la session, mais ne suit pas un profil itinerant."""

    class _Credential(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    _advapi.CredReadW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_Credential)),
    ]
    _advapi.CredReadW.restype = wintypes.BOOL
    _advapi.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
    _advapi.CredWriteW.restype = wintypes.BOOL
    _advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _advapi.CredDeleteW.restype = wintypes.BOOL
    _advapi.CredFree.argtypes = [ctypes.c_void_p]
    _advapi.CredFree.restype = None

    def _windows_read() -> str:
        found = ctypes.POINTER(_Credential)()
        if not _advapi.CredReadW(TARGET, _GENERIC, 0, ctypes.byref(found)):
            return ""
        try:
            entry = found.contents
            return ctypes.string_at(entry.CredentialBlob, entry.CredentialBlobSize).decode("utf-8")
        except ValueError:  # ecrite par un autre programme
            return ""
        finally:
            _advapi.CredFree(found)

    def _windows_write(secret: str) -> bool:
        data = secret.encode("utf-8")
        entry = _Credential(
            Type=_GENERIC, TargetName=TARGET, UserName=ACCOUNT, Persist=_THIS_MACHINE,
            CredentialBlobSize=len(data),
            CredentialBlob=(ctypes.c_ubyte * len(data)).from_buffer_copy(data),
        )
        return bool(_advapi.CredWriteW(ctypes.byref(entry), 0))

    def _windows_delete() -> None:
        _advapi.CredDeleteW(TARGET, _GENERIC, 0)
