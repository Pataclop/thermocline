"""Ajoute la position d'un site et son fond de carte, pour les fiches imprimees.

    python tools/fetch_place.py "Calanque de Podestat" 43.2110 5.3870

Le nom doit etre celui du carnet. Il reste sur ce poste: seules les
coordonnees partent vers l'API Overpass, pour recevoir les donnees
OpenStreetMap (licence ODbL) des alentours, et d'eux seuls.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from thermocline import places  # noqa: E402

OVERPASS = "https://overpass-api.de/api/interpreter"
AGENT = {"User-Agent": "dive-sheet-map/1.0"}
LIMIT = 10_000_000
"""Taille maximale d'une zone (octets): au-dela, on s'arrete."""


def bounds(lat: float, lon: float) -> tuple[float, ...]:
    """Sud, ouest, nord, est."""
    high = places.REACH_KM / 110.57
    wide = places.REACH_KM / (111.32 * math.cos(math.radians(lat)))
    return lat - high, lon - wide, lat + high, lon + wide


def ask(query: str) -> bytes:
    """Interroge Overpass, en patientant si le serveur est occupe."""
    body = urllib.parse.urlencode({"data": query}).encode()
    for attempt in range(4):
        try:
            request = urllib.request.Request(OVERPASS, data=body, headers=AGENT)
            with urllib.request.urlopen(request, timeout=90) as answer:
                found = answer.read(LIMIT + 1)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 504) or attempt == 3:
                raise
            time.sleep(10 * (attempt + 1))
            continue
        if len(found) > LIMIT:
            raise RuntimeError(f"plus de {LIMIT / 1e6:.0f} Mo")
        if remark := json.loads(found).get("remark"):
            raise RuntimeError(remark)
        return found
    raise AssertionError


def fetch(lat: float, lon: float) -> Path:
    path = places.zone_path(lat, lon)
    if path.exists():
        return path
    box = ",".join(f"{side:.5f}" for side in bounds(lat, lon))
    # Les relations (lacs, massifs) sont demandees entieres: un contour coupe au
    # bord ne dirait plus ou est l'eau.
    query = f"""[out:json][timeout:60][bbox:{box}];
(way[natural=coastline];
 way[natural=water]; way[natural=wood]; way[landuse=forest];
 way[highway~"^(motorway|trunk|primary|secondary|tertiary)$"];
 node[place~"^(city|town|village|island|islet)$"];
 way[place~"^(island|islet)$"];);
out tags geom;
(relation[natural=water][type=multipolygon];
 relation[natural=wood]; relation[landuse=forest]; relation[place=island];);
out geom;"""
    content = ask(query)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site")
    parser.add_argument("latitude", type=float)
    parser.add_argument("longitude", type=float)
    args = parser.parse_args()
    if not (abs(args.latitude) <= 80 and abs(args.longitude) <= 180):
        parser.error("coordonnées hors limites")
    try:
        path = fetch(args.latitude, args.longitude)
    except (OSError, ValueError, RuntimeError) as error:
        raise SystemExit(f"Échec : {error}") from error
    places.remember(args.site, args.latitude, args.longitude)
    print(f"{args.site} : {path} ({path.stat().st_size / 1e6:.2f} Mo)")


if __name__ == "__main__":
    main()
