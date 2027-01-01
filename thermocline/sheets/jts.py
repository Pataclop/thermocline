"""JTS, la bibliotheque Java de geometrie, sous les noms de Shapely.

Seulement ce que demandent les cartes, et seulement sur Android: ailleurs,
`java` n'existe pas et l'import echoue. Les suites de points passent en octets,
bien plus vite qu'un point a la fois; voir `Shapes.kt`.
"""

from __future__ import annotations

from array import array
from collections.abc import Iterable, Sequence

from java import jarray, jclass  # type: ignore[import-not-found]

_shapes = jclass("io.github.pataclop.thermocline.Shapes")
_Geometry = jclass("org.locationtech.jts.geom.Geometry")

Point = tuple[float, float]


def _bytes(points: Iterable[Point]) -> bytes:
    return array("d", (value for point in points for value in point)).tobytes()


def _java(shapes: Iterable[Shape]):
    return jarray(_Geometry)([shape.java for shape in shapes])


class Shape:
    """Une geometrie JTS avec les attributs de Shapely utilises par `maps.py`."""

    def __init__(self, java) -> None:
        self.java = java

    def __getattr__(self, name: str):
        # Comme Shapely: `geoms` n'existe que pour une collection.
        if name == "geoms" and self.geom_type.startswith(("Multi", "Geometry")):
            return [Shape(part) for part in _shapes.parts(self.java)]
        raise AttributeError(name)

    @property
    def geom_type(self) -> str:
        return str(self.java.getGeometryType())

    @property
    def is_empty(self) -> bool:
        return bool(self.java.isEmpty())

    @property
    def area(self) -> float:
        return float(self.java.getArea())

    @property
    def coords(self) -> list[Point]:
        values = array("d", bytes(_shapes.coordinates(self.java)))
        return list(zip(values[::2], values[1::2]))

    @property
    def exterior(self) -> Shape:
        return Shape(_shapes.exterior(self.java))

    @property
    def interiors(self) -> list[Shape]:
        return [Shape(ring) for ring in _shapes.interiors(self.java)]

    @property
    def boundary(self) -> Shape:
        return Shape(self.java.getBoundary())

    @property
    def centroid(self) -> Shape:
        return Shape(self.java.getCentroid())

    def representative_point(self) -> Shape:
        return Shape(self.java.getInteriorPoint())

    @property
    def x(self) -> float:
        return self.coords[0][0]

    @property
    def y(self) -> float:
        return self.coords[0][1]

    def buffer(self, distance: float) -> Shape:
        return Shape(_shapes.buffer(self.java, float(distance)))

    def simplify(self, tolerance: float) -> Shape:
        return Shape(_shapes.simplify(self.java, float(tolerance)))

    def intersection(self, other: Shape) -> Shape:
        return Shape(_shapes.intersection(self.java, other.java))

    def difference(self, other: Shape) -> Shape:
        return Shape(_shapes.difference(self.java, other.java))


def LineString(points: Sequence[Point]) -> Shape:  # noqa: N802 - nom de Shapely
    return Shape(_shapes.line(_bytes(points)))


def Polygon(points: Sequence[Point] = ()) -> Shape:  # noqa: N802 - nom de Shapely
    return Shape(_shapes.polygon(_bytes(points)))


def box(left: float, bottom: float, right: float, top: float) -> Shape:
    return Polygon([(right, bottom), (right, top), (left, top), (left, bottom), (right, bottom)])


def linemerge(lines: Sequence[Sequence[Point]]) -> list[Shape]:
    return [Shape(line) for line in _shapes.merge(_java(map(LineString, lines)))]


def polygonize(lines: Shape | Sequence[Shape]) -> list[Shape]:
    given = [lines] if isinstance(lines, Shape) else lines
    return [Shape(face) for face in _shapes.polygonize(_java(given))]


def unary_union(shapes: Iterable[Shape]) -> Shape:
    return Shape(_shapes.union(_java(shapes)))


def land_votes(faces: Sequence[Shape], lines: Sequence[Shape]) -> list[int]:
    return [int(vote) for vote in _shapes.landVotes(_java(faces), _java(lines))]
