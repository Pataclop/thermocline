"""Position des sites et fonds de carte, ranges a cote de la base.

Une carte imprimee demande deux choses, gardees dans le dossier `cartes`:

    lieux.json                position de chaque site, retrouve par son nom
    zone_<lat>_<lon>.json     donnees OpenStreetMap des alentours

Rien n'est telecharge ici: on ne lit que ce qui est deja sur le disque.
`tools/fetch_place.py` ajoute un site, en attendant de pouvoir le choisir sur
une carte dans l'application.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from . import config

log = logging.getLogger(__name__)

REACH_KM = 7.0
"""Distance du site au bord de la zone enregistree."""


def folder() -> Path:
    return config.app_dir() / "cartes"


def zone_path(lat: float, lon: float) -> Path:
    return folder() / f"zone_{lat:.4f}_{lon:.4f}.json"


def _key(site: str) -> str:
    return " ".join(site.split()).casefold()


def positions() -> dict[str, tuple[float, float]]:
    """Positions connues, par nom de site normalise; vide si rien n'est lisible."""
    path = folder() / "lieux.json"
    if not path.exists():
        return {}
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
        return {_key(site): (float(lat), float(lon)) for site, (lat, lon) in content.items()}
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        log.warning("Positions des sites illisibles (%s).", exc)
        return {}


def find(site: str) -> tuple[float, float] | None:
    """Position d'un site, si son fond de carte est la aussi."""
    found = positions().get(_key(site)) if site.strip() else None
    return found if found and zone_path(*found).exists() else None


def remember(site: str, lat: float, lon: float) -> None:
    """Associe une position a un nom de site."""
    known = positions()
    known[_key(site)] = (lat, lon)
    folder().mkdir(parents=True, exist_ok=True)
    path = folder() / "lieux.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)
