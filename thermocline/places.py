"""Position des sites et fonds de carte, ranges a cote de la base.

Une carte imprimee demande deux choses, gardees dans le dossier `cartes`:

    lieux.json                   position de chaque site, retrouve par son nom
    zone_<lat>_<lon>_<km>.json   donnees OpenStreetMap des alentours

Rien n'est telecharge ici: `ui/place_dialog.py` s'en charge, quand le plongeur
place un site ou quand la position d'un site arrive d'un autre appareil, et pour
les seuls alentours de ce site.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import re
import threading
from functools import lru_cache
from pathlib import Path

from . import config
from .i18n import T

log = logging.getLogger(__name__)

REACH_KM = 10.0
"""Distance du site au bord de la zone enregistree; son changement perime les zones."""
MAX_LATITUDE = 80.0
"""Au-dela, la projection des cartes n'a plus de sens."""
LAND = Path(__file__).resolve().parent / "resources" / "land.json.gz"
"""Terres emergees de Natural Earth (domaine public), au dixieme de degre pres."""


_lock = threading.RLock()
"""La synchronisation ecrit `lieux.json` depuis son propre fil."""


def folder() -> Path:
    return config.app_dir() / "cartes"


def zone_path(lat: float, lon: float) -> Path:
    return folder() / f"zone_{lat:.4f}_{lon:.4f}_{REACH_KM:g}km.json"


def _key(site: str) -> str:
    return " ".join(site.split()).casefold()


def positions() -> dict[str, tuple[float, float]]:
    """Positions connues, par nom de site normalise; vide si rien n'est lisible."""
    path = folder() / "lieux.json"
    try:
        with _lock:
            if not path.exists():
                return {}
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
    """Associe une position a un nom de site; oublie le fond de carte devenu inutile."""
    with _lock:
        known = positions()
        before = known.get(_key(site))
        known[_key(site)] = (lat, lon)
        folder().mkdir(parents=True, exist_ok=True)
        path = folder() / "lieux.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(path)
    if before and zone_path(*before) not in {zone_path(*spot) for spot in known.values()}:
        zone_path(*before).unlink(missing_ok=True)


def position(site: str) -> tuple[float, float] | None:
    """Position d'un site, que son fond de carte soit la ou non."""
    return positions().get(_key(site)) if site.strip() else None


def coordinates(lat: float, lon: float, digits: int = 4) -> str:
    """`43.2110° N, 5.3870° E`."""
    north, east = "N" if lat >= 0 else "S", T("E") if lon >= 0 else T("O")
    return f"{abs(lat):.{digits}f}° {north}, {abs(lon):.{digits}f}° {east}"


_NUMBER = re.compile(r"([-+]?\d+(?:[.,]\d+)?)\s*°?\s*([NSEWO])?", re.IGNORECASE)


def parse_position(text: str) -> tuple[float, float] | None:
    """Lit `43.2110, 5.3870` ou `43,211° N 5,387° E`; rien si ce n'est pas clair."""
    found = _NUMBER.findall(text)
    if len(found) != 2 or _NUMBER.sub("", text).strip(" ,;/"):
        return None
    values = [
        float(number.replace(",", ".")) * (-1 if side.upper() in ("S", "W", "O") else 1)
        for number, side in found if number
    ]
    sides = [side.upper() for _, side in found]
    if sides[0] in ("E", "W", "O") or sides[1] in ("N", "S"):
        return None
    lat, lon = values
    if abs(lat) > MAX_LATITUDE or abs(lon) > 180:
        return None
    return round(lat, 4), round(lon, 4)


# -- donnees ---------------------------------------------------------------


@lru_cache
def outlines() -> list[list[tuple[float, float]]]:
    """Contours des terres, en (longitude, latitude)."""
    return [[(x, y) for x, y in ring] for ring in json.loads(gzip.decompress(LAND.read_bytes()))]


def on_land(lat: float, lon: float) -> bool:
    """Vrai si le point est sur une terre emergee, a une dizaine de kilometres pres."""
    inside = False
    for ring in outlines():
        for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
            if (y0 > lat) != (y1 > lat) and lon < x0 + (lat - y0) / (y1 - y0) * (x1 - x0):
                inside = not inside
    return inside


def zone_query(lat: float, lon: float) -> str:
    """Question posee a Overpass: cotes, eaux, forets, routes et noms des alentours."""
    high = REACH_KM / 110.57
    wide = REACH_KM / (111.32 * math.cos(math.radians(lat)))
    sides = (lat - high, lon - wide, lat + high, lon + wide)
    box = ",".join(f"{side:.5f}" for side in sides)
    # Les relations (lacs, massifs) sont demandees entieres: un contour coupe au
    # bord ne dirait plus ou est l'eau.
    return f"""[out:json][timeout:60][bbox:{box}];
(way[natural=coastline];
 way[natural=water]; way[natural=wood]; way[landuse=forest];
 way[highway~"^(motorway|trunk|primary|secondary|tertiary)$"];
 node[place~"^(city|town|village|island|islet)$"];
 way[place~"^(island|islet)$"];);
out tags geom;
(relation[natural=water][type=multipolygon];
 relation[natural=wood]; relation[landuse=forest]; relation[place=island];);
out geom;"""


def save_zone(lat: float, lon: float, content: bytes) -> None:
    """Range un fond de carte; leve `ValueError` si la reponse n'en est pas un."""
    answer = json.loads(content)
    if not isinstance(answer, dict) or "elements" not in answer:
        raise ValueError("réponse inattendue")
    if answer.get("remark"):
        # Overpass signale ainsi une reponse tronquee, avec un code 200.
        raise ValueError(answer["remark"])
    folder().mkdir(parents=True, exist_ok=True)
    path = zone_path(lat, lon)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)
