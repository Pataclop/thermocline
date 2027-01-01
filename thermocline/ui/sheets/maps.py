"""Cartes des fiches: un globe pour situer, une carte de quelques kilometres.

Tout est dessine en vectoriel a partir des donnees de `places.py`. Chaque design
donne ses couleurs dans un `Style`; `paint` demande un rendu a l'aquarelle.
"""

from __future__ import annotations

import gzip
import json
import math
import random
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PyQt6 import QtCore, QtGui
from shapely import STRtree
from shapely.geometry import LineString, Polygon, box
from shapely.geometry import Point as Spot
from shapely.ops import linemerge, polygonize, unary_union

from ...i18n import T
from ...places import REACH_KM, zone_path
from .canvas import CENTER, LEFT, RIGHT, Canvas, Data, Point, color, mix
from .mapstyle import Style

WIDE_KM = 10.0
"""Largeur de la carte zoomee."""
CREDIT = "© OpenStreetMap"
"""Mention imposee par la licence des donnees (ODbL)."""
LAND = Path(__file__).resolve().parents[2] / "resources" / "land.json.gz"
"""Terres emergees de Natural Earth (domaine public), au dixieme de degre pres."""


# -- donnees ---------------------------------------------------------------


@lru_cache
def continents() -> list[list[Point]]:
    """Contours exterieurs, en (longitude, latitude), sans arete de plus de 2 degres."""
    rings = []
    for outline in json.loads(gzip.decompress(LAND.read_bytes())):
        ring: list[Point] = []
        for (x0, y0), (x1, y1) in zip(outline, outline[1:]):
            steps = max(math.ceil(max(abs(x1 - x0), abs(y1 - y0)) / 2), 1)
            ring += [(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
                     for i in range(steps)]
        rings.append(ring)
    return rings


@dataclass
class Zone:
    """Alentours d'un site, en kilometres, le site a l'origine."""

    land: object
    water: object
    wood: object
    roads: list
    names: list[tuple[str, str, float, float]]


def zone(lat: float, lon: float) -> Zone:
    """Alentours d'un site, relus seulement si leur fichier a change."""
    source = zone_path(lat, lon)
    return _read_zone(source, source.stat().st_mtime_ns, lat, lon)


@lru_cache(maxsize=16)
def _read_zone(source: Path, _changed: int, lat: float, lon: float) -> Zone:
    wide = 111.32 * math.cos(math.radians(lat))
    frame = box(-REACH_KM + .3, -REACH_KM + .3, REACH_KM - .3, REACH_KM - .3)

    def line(nodes) -> list[Point]:
        return [((n["lon"] - lon) * wide, (n["lat"] - lat) * 110.57) for n in nodes if n]

    def outline(element) -> object:
        if element["type"] == "way":
            points = line(element["geometry"])
            closed = len(points) > 3 and points[0] == points[-1]
            return Polygon(points).buffer(0) if closed else Polygon()
        sides: dict[str, list] = {"outer": [], "inner": []}
        for member in element.get("members", ()):
            points = line(member.get("geometry") or ())
            if len(points) > 1:
                sides["inner" if member["role"] == "inner" else "outer"].append(points)
        outer, inner = (
            unary_union(list(polygonize(linemerge(part)))) if part else Polygon()
            for part in sides.values())
        return outer.buffer(0).difference(inner.buffer(0))

    coast, water, wood, roads, names = [], [], [], [], []
    content = json.loads(source.read_text(encoding="utf-8"))
    for element in content["elements"]:
        tags = element.get("tags", {})
        if element["type"] == "node":
            (x, y), = line([element])
            names.append((tags.get("name", ""), tags.get("place", ""), x, y))
            continue
        if tags.get("natural") == "coastline":
            coast.append(LineString(line(element["geometry"])))
        elif tags.get("natural") == "water":
            water.append(outline(element))
        elif tags.get("natural") == "wood" or tags.get("landuse") == "forest":
            wood.append(outline(element))
        elif "highway" in tags:
            road = LineString(line(element["geometry"])).intersection(frame)
            roads.append((road.simplify(.02), tags["highway"]))
        if tags.get("place") in ("island", "islet") and tags.get("name"):
            middle = outline(element).representative_point()
            if not middle.is_empty:
                names.append((tags["name"], tags["place"], middle.x, middle.y))

    land = shore_to_land(coast, frame)
    lakes = unary_union([w for w in water if w.area > .004]).intersection(frame)
    woods = unary_union([w for w in wood if w.area > .01]).intersection(land)
    return Zone(land.simplify(.008), lakes.simplify(.008),
                woods.buffer(.03).buffer(-.03).simplify(.02), roads, names)


def shore_to_land(coast: list[LineString], frame: Polygon) -> object:
    """Terre ferme du cadre: OpenStreetMap laisse toujours la terre a gauche du trait."""
    lines = [c.intersection(frame) for c in coast]
    lines = [part for c in lines for part in getattr(c, "geoms", [c])
             if part.geom_type == "LineString" and not part.is_empty]
    if not lines:
        return frame
    faces = list(polygonize(unary_union([*lines, frame.boundary])))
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
    return unary_union([face for face, vote in zip(faces, votes) if vote > 0])


# -- dessin ----------------------------------------------------------------


def path(c: Canvas, shape, x: float, y: float, scale: float) -> QtGui.QPainterPath:
    """Formes en kilometres vers un trace; `x, y` est la place du site."""
    found = QtGui.QPainterPath()
    found.setFillRule(QtCore.Qt.FillRule.OddEvenFill)

    def add(points: Iterable[Point], closed: bool) -> None:
        found.addPolygon(QtGui.QPolygonF([
            QtCore.QPointF((x + a * scale) * c.u, (y - b * scale) * c.u) for a, b in points]))
        if closed:
            found.closeSubpath()

    for part in getattr(shape, "geoms", [shape]):
        if part.is_empty:
            continue
        if part.geom_type == "Polygon":
            add(part.exterior.coords, True)
            for hole in part.interiors:
                add(hole.coords, True)
        elif part.geom_type == "LineString":
            add(part.coords, False)
    return found


def put(c: Canvas, shape: QtGui.QPainterPath, fill=None, stroke=None, width=.2) -> None:
    c._pen(stroke, width)
    c._brush(fill)
    c.p.drawPath(shape)


def halo_text(c: Canvas, x, y, text, size, ink, halo, align=LEFT, **style) -> None:
    """Texte cerne de la couleur du fond, lisible sur la carte."""
    font = c.font(size, **style)
    wide = c.width(text, size, **style)
    x -= {LEFT: 0, CENTER: wide / 2, RIGHT: wide}[align]
    letters = QtGui.QPainterPath()
    letters.addText(QtCore.QPointF(x * c.u, (y + size * .36) * c.u), font, text)
    put(c, letters, None, color(halo, .85), size * .32)
    put(c, letters, ink)


def pin(c: Canvas, x: float, y: float, size: float, style: Style) -> None:
    """Epingle dont la pointe touche le site."""
    top = y - size * 1.5
    left, right = math.radians(150), math.radians(30)
    steps = 30
    arc = [(x + size * .62 * math.cos(a), top + size * .62 * math.sin(a))
           for a in (left + (right + math.tau - left) * i / steps for i in range(steps + 1))]
    c.circle(x, y, size * .3, color(style.ink, .25))
    c.shape([(x, y), *arc], style.marker, "#ffffff", size * .12)
    c.circle(x, top, size * .24, "#ffffff")


def globe(c: Canvas, x: float, y: float, r: float, lat: float, lon: float,
          style: Style) -> Point:
    """Planete vue de l'espace, le site pres du centre. Rend la place du site."""
    lat0, lon0 = math.radians(lat * .72), math.radians(lon + 6)

    def project(a: float, b: float) -> tuple[float, float, float]:
        a, b = math.radians(a) - lon0, math.radians(b)
        return (math.cos(b) * math.sin(a),
                math.cos(lat0) * math.sin(b) - math.sin(lat0) * math.cos(b) * math.cos(a),
                math.sin(lat0) * math.sin(b) + math.cos(lat0) * math.cos(b) * math.cos(a))

    def place_ring(ring: list[Point]) -> list[Point]:
        spots = [project(*point) for point in ring]
        if not any(front > 0 for _, _, front in spots):
            return []
        found: list[Point] = []
        for a, b, front in spots:
            if front < 0:
                # Face cachee: le contour suit le bord du disque.
                size = math.hypot(a, b) or 1.0
                a, b = a / size, b / size
            spot = (x + a * r, y - b * r)
            if not found or math.dist(found[-1], spot) > .05:
                found.append(spot)
        return found

    c.circle(x, y, r * 1.07, color(style.glow or style.sea, .35))
    c.circle(x, y, r, style.sea)
    disc = QtGui.QPainterPath()
    disc.addEllipse(QtCore.QPointF(x * c.u, y * c.u), r * c.u, r * c.u)
    c.p.save()
    c.p.setClipPath(disc)
    if style.paint:
        blotches(c, x - r, y - r, 2 * r, 2 * r, style, 5)
    for step in range(-60, 90, 30):
        arcs(c, [project(a, step) for a in range(-180, 181, 4)], x, y, r, style)
    for step in range(-180, 180, 30):
        arcs(c, [project(step, b) for b in range(-90, 91, 4)], x, y, r, style)
    for ring in continents():
        points = place_ring(ring)
        if len(points) > 2:
            if style.paint:
                c.shape(points, color(style.land, .8), color(style.shore, .55), .1)
            else:
                c.shape(points, style.land, color(style.shore, .7), .09)
    # Ombre du bord: des anneaux presque transparents donnent le volume.
    for i in range(7):
        c.circle(x, y, r * (1 - i * .025), None, color(style.ink, .045), r * .05 * (7 - i) / 4)
    c.p.restore()
    c.circle(x, y, r, None, color(style.shore, .8), .2)
    a, b, _ = project(lon, lat)
    return x + a * r, y - b * r


def arcs(c: Canvas, spots, x: float, y: float, r: float, style: Style) -> None:
    """Meridien ou parallele, seulement sur la face visible."""
    run: list[Point] = []
    for a, b, front in [*spots, (0, 0, -1)]:
        if front > 0:
            run.append((x + a * r, y - b * r))
        else:
            if len(run) > 1:
                c.curve(run, color(style.ink, .16), .08)
            run = []


def blotches(c: Canvas, x, y, w, h, style: Style, seed: int) -> None:
    """Variations de pigment d'un lavis."""
    rng = random.Random(seed)
    tints = (style.sea, "#ffffff", mix((style.sea, "#4f9fd0"), .6).name())
    for index in range(9):
        cx, cy = x + rng.random() * w, y + rng.random() * h
        size = rng.uniform(.18, .4) * max(w, h)
        phases = [(k, rng.uniform(.03, .12), rng.uniform(0, math.tau)) for k in (2, 3, 5)]
        for layer in range(6):
            grow = size * (1 - layer * .09)
            c.shape([(cx + grow * math.cos(a) * (1 + sum(m * math.sin(k * a + p) for k, m, p in phases)),
                      cy + grow * .7 * math.sin(a) * (1 + sum(m * math.sin(k * a + p) for k, m, p in phases)))
                     for a in (i / 60 * math.tau for i in range(60))],
                    color(tints[index % 3], .09))


def torn(x: float, y: float, w: float, h: float, seed: int, rough: float) -> list[Point]:
    """Bord irregulier d'une tache de peinture a peu pres rectangulaire."""
    rng = random.Random(seed)
    phases = [(k, rng.uniform(.3, 1), rng.uniform(0, math.tau)) for k in (3, 5, 8, 13, 21)]
    points = []
    for i in range(240):
        a = i / 240 * math.tau
        # Superellipse: un rectangle aux coins tres ronds.
        ca, sa = math.cos(a), math.sin(a)
        px = math.copysign(abs(ca) ** .38, ca) * w / 2
        py = math.copysign(abs(sa) ** .38, sa) * h / 2
        push = rough * sum(m * math.sin(k * a + p) for k, m, p in phases) / 3
        points.append((x + w / 2 + px * (1 - .03) + push * ca, y + h / 2 + py * (1 - .03) + push * sa))
    return points


def area(c: Canvas, x: float, y: float, w: float, h: float, lat: float, lon: float,
         style: Style) -> None:
    """Carte de quelques kilometres autour du site."""
    around = zone(lat, lon)
    scale = w / WIDE_KM
    east, north = drift(around, h / scale)
    cx, cy = x + w / 2 - east * scale, y + h / 2 + north * scale
    p = c.p

    def at(shape, dx: float = 0.0, dy: float = 0.0) -> QtGui.QPainterPath:
        return path(c, shape, cx + dx, cy + dy, scale)

    p.save()
    window = QtGui.QPainterPath()
    u = c.u
    if style.paint:
        # Deux bords decales: la peinture deborde un peu, comme sur du papier.
        for seed, alpha in ((11, .22), (12, .35)):
            c.shape(torn(x - .5, y - .5, w + 1, h + 1, seed, .8), color(style.sea, alpha))
        window.addPolygon(c._polygon(torn(x, y, w, h, 13, .6)))
        window.closeSubpath()
    else:
        window.addRoundedRect(QtCore.QRectF(x * u, y * u, w * u, h * u),
                              style.radius * u, style.radius * u)
    p.setClipPath(window)
    c.rect(x - 2, y - 2, w + 4, h + 4, style.sea)
    if style.paint:
        blotches(c, x, y, w, h, style, 21)

    wet = around.water
    # Lignes d'eau le long des cotes, comme sur les cartes marines anciennes.
    for index, reach in enumerate((.75, .48, .24)):
        put(c, at(around.land.buffer(reach).simplify(.02)), color("#ffffff", .20 + .05 * index))

    if style.paint:
        rng = random.Random(3)
        for _ in range(4):
            put(c, at(around.land, rng.uniform(-.18, .18), rng.uniform(-.18, .18)),
                color(style.land, .42))
        for _ in range(3):
            put(c, at(around.wood.buffer(rng.uniform(-.02, .05)), rng.uniform(-.2, .2),
                      rng.uniform(-.2, .2)), color(style.wood, .34))
    else:
        put(c, at(around.land), style.land)
        put(c, at(around.wood), style.wood)
    for road, kind in around.roads:
        big = kind in ("motorway", "trunk", "primary")
        put(c, at(road), None, color(style.road, .9), .34 if big else .2)
    if not wet.is_empty:
        put(c, at(wet), style.sea, None)
        p.save()
        p.setClipPath(at(wet), QtCore.Qt.ClipOperation.IntersectClip)
        if style.paint:
            blotches(c, x, y, w, h, style, 22)
        for reach in (.5, .3, .14):
            put(c, at(wet.boundary), None, color("#ffffff", .22), reach * 2 * scale)
        p.restore()
        put(c, at(wet), None, color(style.shore, .7), .14)
    put(c, at(around.land.boundary.difference(
        box(-REACH_KM + .31, -REACH_KM + .31, REACH_KM - .31, REACH_KM - .31).exterior.buffer(.03))),
        None, style.shore, .16 if style.paint else .22)

    labels(c, around, cx, cy, scale, (x, y, w, h), style)
    pin(c, cx, cy, 2.3, style)

    # Echelle en bas a gauche, source en bas a droite.
    size = 2 * scale
    sx, sy = x + 2.2, y + h - 2
    c.line(sx, sy, sx + size, sy, color(style.halo, .85), .8)
    c.line(sx, sy, sx + size, sy, style.ink, .3)
    halo_text(c, sx + size / 2, sy - 1.6, "2 km", 1.7, style.ink, style.halo, CENTER,
              family=style.family)
    halo_text(c, x + w - (4.2 if style.paint else 1.4), sy, CREDIT, 1.45, style.ink, style.halo, RIGHT,
              family=style.family)
    p.restore()
    if not style.paint:
        c.rect(x, y, w, h, None, style.frame or color(style.shore, .55),
               .45 if style.frame else .2, style.radius)


def drift(around: Zone, tall: float) -> Point:
    """Decale la carte vers la terre quand le site est au large: elle dit mieux ou l'on est."""
    window = box(-WIDE_KM / 2, -tall / 2, WIDE_KM / 2, tall / 2)
    near = around.land.intersection(window)
    if near.area > window.area * .2:
        return 0.0, 0.0
    land = near if not near.is_empty else around.land
    if land.is_empty:
        return 0.0, 0.0
    room_x, room_y = REACH_KM - .4 - WIDE_KM / 2, REACH_KM - .4 - tall / 2
    return (min(max(land.centroid.x * .6, -room_x), room_x),
            min(max(land.centroid.y * .6, -room_y), room_y))


def labels(c: Canvas, around: Zone, cx, cy, scale, window, style: Style) -> None:
    """Quelques noms de lieux, les plus importants d'abord, sans chevauchement."""
    x, y, w, h = window
    rank = {"city": 0, "town": 1, "island": 1, "village": 2, "islet": 3}
    taken = [(cx - 2.5, cy - 5.2, cx + 2.5, cy + 1.2), (x, y + h - 5.5, x + w, y + h)]
    shown: set[str] = set()
    for name, kind, a, b in sorted(around.names, key=lambda n: (rank.get(n[1], 9), math.hypot(n[2], n[3]))):
        if not name or name in shown or len(shown) >= 4:
            continue
        # Un ilot ne sert de repere que faute de mieux: son nom couvrirait ses voisins.
        if kind == "islet" and len(shown) >= 2:
            continue
        size = 2.0 if rank.get(kind, 9) < 2 else 1.7
        wide = c.width(name, size, family=style.family)
        px, py = cx + a * scale, cy - b * scale
        spot = (px - wide / 2 - .6, py - size * .8, px + wide / 2 + .6, py + size * .8)
        if spot[0] < x + 1 or spot[2] > x + w - 1 or spot[1] < y + 1 or spot[3] > y + h - 1:
            continue
        if any(spot[0] < o[2] and spot[2] > o[0] and spot[1] < o[3] and spot[3] > o[1] for o in taken):
            continue
        halo_text(c, px, py, name, size, style.ink, style.halo, CENTER, family=style.family)
        taken.append(spot)
        shown.add(name)


def coordinates(lat: float, lon: float) -> str:
    north, east = "N" if lat >= 0 else "S", T("E") if lon >= 0 else T("O")
    return f"{abs(lat):.2f}° {north}   {abs(lon):.2f}° {east}"


def both(c: Canvas, d: Data, x: float, y: float, w: float, h: float, style: Style) -> None:
    """Le globe a gauche, la carte a droite, relies par un faisceau."""
    lat, lon = d.place
    r = min(h * .36, w * .19)
    gx, gy = x + r * 1.07, y + h * .46
    left = x + 2 * r + 4.5
    # Le faisceau passe derriere le globe, qui reste net.
    spot = (gx, gy - r * .35)
    beam = color(style.marker, .16)
    c.shape([spot, (left, y + (2.5 if style.paint else 1)), (left, y + h - (2.5 if style.paint else 1))], beam)
    c.circle(gx, gy, r, style.halo)
    spot = globe(c, gx, gy, r, lat, lon, style)
    area(c, left, y, x + w - left, h, lat, lon, style)
    c.circle(*spot, .95, style.marker, "#ffffff", .25)
    c.text(x - 1, gy + r * 1.07 + 1.2, 2 * r * 1.07 + 2, coordinates(lat, lon), 1.9, style.ink,
           CENTER, family=style.family)
