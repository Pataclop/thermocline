"""Canevas qui note les traces au lieu de les dessiner: la page les rejoue.

Chaque trace est une courte liste, en millimetres; `web/js/sheet.js` en donne la
lecture. La page mesure ses propres polices et transmet la largeur de chaque
caractere, car le texte se coupe et se centre ici.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .canvas import (
    CENTER,
    GEO,
    HAND,
    LEFT,
    PRINT,
    SANS,
    SERIF,
    SLAB,
    TECH,
    Canvas,
    Gradient,
    Outline,
    Paint,
    tone,
)

#: Nom de chaque role pour la page, et hauteur de la ligne de base au-dessous du
#: haut du texte: celle des polices de Windows, pour lesquelles les designs sont regles.
ROLES = {
    SANS: ("sans", 1.079), TECH: ("tech", 0.794), GEO: ("geo", 0.98), SERIF: ("serif", 0.917),
    SLAB: ("slab", 0.946), HAND: ("hand", 1.089), PRINT: ("print", 1.248),
}
ELLIPSIS = "…"

Widths = dict[str, dict[str, float]]
"""Par police (`role-graisse`), largeur de chaque caractere pour un corps de 1."""


def _flat(points) -> list[float]:
    return [round(value, 3) for point in points for value in point]


def _paint(value: Paint) -> Any:
    """`null`, une couleur CSS, ou `[haut, bas, couleurs]` pour un degrade."""
    if value is None:
        return None
    if isinstance(value, Gradient):
        return [value.top, value.bottom, [_paint(stop) for stop in value.stops]]
    found = tone(value)
    if found.alpha >= 1:
        return found.name()
    return f"{found.name()}{round(found.alpha * 255):02x}"


class VectorCanvas(Canvas):
    def __init__(self, widths: Widths) -> None:
        self.widths = widths
        self.marks: list[list[Any]] = []

    def _add(self, kind: str, *values: Any) -> None:
        self.marks.append([kind, *values])

    def rect(self, x, y, w, h, fill=None, stroke=None, width=0.2, radius=0.0, dash=None):
        self._add("rect", *_flat([(x, y), (w, h)]), radius, _paint(fill), _paint(stroke), width, dash)

    def circle(self, x, y, r, fill=None, stroke=None, width=0.2, dash=None):
        self._add("circle", *_flat([(x, y, r)]), _paint(fill), _paint(stroke), width, dash)

    def line(self, x1, y1, x2, y2, stroke, width=0.2, dash=None):
        self.curve([(x1, y1), (x2, y2)], stroke, width, dash)

    def curve(self, points, stroke, width=0.5, dash=None):
        self._add("path", [[_flat(points), False]], None, _paint(stroke), width, dash)

    def shape(self, points, fill, stroke=None, width=0.2):
        self._add("path", [[_flat(points), True]], _paint(fill), _paint(stroke), width, None)

    def outline(self, rings, fill=None, stroke=None, width=0.2):
        self._add("path", self._rings(rings), _paint(fill), _paint(stroke), width, None)

    @staticmethod
    def _rings(rings: Outline) -> list[list[Any]]:
        return [[_flat(points), closed] for points, closed in rings]

    def clip_outline(self, rings):
        self._add("clip", self._rings(rings))

    def clip_circle(self, x, y, r):
        self._add("clip-circle", x, y, r)

    def clip_rect(self, x, y, w, h, radius=0.0):
        self._add("clip-rect", x, y, w, h, radius)

    def unclip(self):
        self._add("unclip")

    # -- texte

    @staticmethod
    def _font(family: Sequence[str] = SANS, weight: int = 400, italic: bool = False,
              spacing: float = 0.0) -> tuple[str, float, float]:
        role, ascent = ROLES[tuple(family)]
        return f"{role}-{weight}{'i' if italic else ''}", ascent, spacing

    def width(self, text, size, **style):
        name, _, spacing = self._font(**style)
        table = self.widths[name]
        average = table["n"]
        # Comme Qt, l'espacement est un pourcentage de chaque caractere.
        return sum(table.get(letter, average) for letter in text) * (size + spacing)

    def text(self, x, y, w, text, size, ink="#000000", align=LEFT, shrink=True, **style):
        if shrink:
            size = self.fitted(w, text, size, **style)
        if self.width(text, size, **style) > w + 0.1:
            while text and self.width(text + ELLIPSIS, size, **style) > w:
                text = text[:-1]
            text = text.rstrip() + ELLIPSIS
        if not text:
            return
        name, ascent, spacing = self._font(**style)
        x += {LEFT: 0, CENTER: w / 2}.get(align, w)
        self._add("text", *_flat([(x, y + size * ascent, size)]), name, spacing / size, align,
                  _paint(ink), text)

    def halo(self, x, y, text, size, ink, halo, **style):
        name, _, _ = self._font(**style)
        self._add("halo", *_flat([(x, y, size)]), name, _paint(ink), _paint(halo), text)
