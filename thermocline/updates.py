"""Sait si une version plus recente de Thermocline est publiee."""

from __future__ import annotations

import json
import logging
import re
import urllib.request

from . import __version__

log = logging.getLogger(__name__)

LATEST = "https://api.github.com/repos/Pataclop/thermocline/releases/latest"
PAGE = "https://github.com/Pataclop/thermocline/releases/latest"


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def is_newer(version: str, current: str = __version__) -> bool:
    """`v1.10.0` est plus recente que `1.9.2`; un texte illisible ne l'est jamais."""
    return _parts(version) > _parts(current)


def latest(timeout: float = 10.0) -> str | None:
    """Derniere version publiee si elle est plus recente; None sinon, ou sans reseau.

    Rien n'est envoye que la question elle-meme.
    """
    request = urllib.request.Request(
        LATEST, headers={"Accept": "application/vnd.github+json", "User-Agent": "dive-logbook/1.1"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            version = str(json.loads(answer.read())["tag_name"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.info("Version publiée inconnue (%s).", exc)
        return None
    return version.removeprefix("v") if is_newer(version) else None
