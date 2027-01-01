"""Calculs sur les formes des cartes: Shapely sur le PC, JTS sur Android.

Shapely n'existe pas pour Android. JTS, la bibliotheque Java dont il descend,
fait les memes calculs: `jts.py` lui donne les memes noms. Dans un navigateur,
la page charge Shapely au moment de dessiner une carte.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

try:
    from shapely import STRtree
    from shapely.geometry import LineString, Polygon, box
    from shapely.geometry import Point as Spot
    from shapely.ops import linemerge, polygonize, unary_union
except ImportError:
    from .jts import (
        LineString,
        Polygon,
        box,
        land_votes,
        linemerge,
        polygonize,
        unary_union,
    )
else:
    def land_votes(faces: Sequence, lines: Sequence) -> list[int]:
        """Pour chaque face, les traits de cote qui l'ont a gauche moins ceux a droite."""
        votes = [0] * len(faces)
        tree = STRtree(faces)
        for part in lines:
            points = list(part.coords)
            for (x0, y0), (x1, y1) in zip(points, points[1:]):
                long = math.hypot(x1 - x0, y1 - y0)
                if long < 1e-6:
                    continue
                for side in (1, -1):
                    spot = Spot((x0 + x1) / 2 - side * (y1 - y0) / long * 1e-4,
                                (y0 + y1) / 2 + side * (x1 - x0) / long * 1e-4)
                    for index in tree.query(spot, predicate="within"):
                        votes[index] += side
        return votes

__all__ = ["LineString", "Polygon", "box", "land_votes", "linemerge", "polygonize", "unary_union"]
