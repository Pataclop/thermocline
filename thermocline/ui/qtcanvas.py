"""Canevas des fiches dessine par Qt: apercu, imprimante et PDF."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from PyQt6 import QtCore, QtGui

from .. import sheet
from ..sheets.canvas import (
    CENTER,
    LEFT,
    RIGHT,
    SANS,
    Canvas,
    Gradient,
    H,
    Outline,
    Paint,
    Point,
    W,
    tone,
)

ALIGN = {
    LEFT: QtCore.Qt.AlignmentFlag.AlignLeft,
    CENTER: QtCore.Qt.AlignmentFlag.AlignHCenter,
    RIGHT: QtCore.Qt.AlignmentFlag.AlignRight,
}


@contextmanager
def fitted(painter: QtGui.QPainter, fiche: str, unit: float) -> Iterator[Canvas]:
    """Canevas au format demande, a l'origine du peintre, sans deborder sur ses voisins."""
    width, height = sheet.FICHE_SIZES[fiche]
    painter.save()
    painter.setClipRect(
        QtCore.QRectF(0, 0, width * unit, height * unit),
        QtCore.Qt.ClipOperation.IntersectClip,
    )
    # Les formats ont les memes proportions a 2 % pres: etirer d'autant la
    # largeur ne se voit pas, et le fond va jusqu'aux bords.
    scale = height / H
    painter.scale(width / W / scale, 1.0)
    yield QtCanvas(painter, unit * scale)
    painter.restore()


def _color(value: Paint) -> QtGui.QColor:
    return QtGui.QColor.fromRgbF(*tone(value))  # type: ignore[arg-type]


class QtCanvas(Canvas):
    def __init__(self, painter: QtGui.QPainter, unit: float) -> None:
        self.p, self.u = painter, unit
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

    def _pen(self, stroke: Paint, width: float, dash: Sequence[float] | None = None) -> None:
        if stroke is None:
            self.p.setPen(QtCore.Qt.PenStyle.NoPen)
            return
        pen = QtGui.QPen(_color(stroke), width * self.u)
        pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
        if dash:
            pen.setCapStyle(QtCore.Qt.PenCapStyle.FlatCap)
            pen.setDashPattern([d / width for d in dash])
        self.p.setPen(pen)

    def _brush(self, fill: Paint) -> None:
        if fill is None:
            self.p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        elif isinstance(fill, Gradient):
            gradient = QtGui.QLinearGradient(0, fill.top * self.u, 0, fill.bottom * self.u)
            for index, stop in enumerate(fill.stops):
                gradient.setColorAt(index / (len(fill.stops) - 1), _color(stop))
            self.p.setBrush(QtGui.QBrush(gradient))
        else:
            self.p.setBrush(_color(fill))

    def rect(self, x, y, w, h, fill=None, stroke=None, width=0.2, radius=0.0, dash=None):
        self._pen(stroke, width, dash)
        self._brush(fill)
        u = self.u
        self.p.drawRoundedRect(
            QtCore.QRectF(x * u, y * u, w * u, h * u), radius * u, radius * u
        )

    def circle(self, x, y, r, fill=None, stroke=None, width=0.2, dash=None):
        self._pen(stroke, width, dash)
        self._brush(fill)
        u = self.u
        self.p.drawEllipse(QtCore.QPointF(x * u, y * u), r * u, r * u)

    def line(self, x1, y1, x2, y2, stroke, width=0.2, dash=None):
        self._pen(stroke, width, dash)
        u = self.u
        self.p.drawLine(QtCore.QPointF(x1 * u, y1 * u), QtCore.QPointF(x2 * u, y2 * u))

    def curve(self, points, stroke, width=0.5, dash=None):
        self._pen(stroke, width, dash)
        self._brush(None)
        self.p.drawPolyline(self._polygon(points))

    def shape(self, points, fill, stroke=None, width=0.2):
        self._pen(stroke, width)
        self._brush(fill)
        self.p.drawPolygon(self._polygon(points))

    def outline(self, rings, fill=None, stroke=None, width=0.2):
        self._pen(stroke, width)
        self._brush(fill)
        self.p.drawPath(self._path(rings))

    def _polygon(self, points: Sequence[Point]) -> QtGui.QPolygonF:
        return QtGui.QPolygonF([QtCore.QPointF(x * self.u, y * self.u) for x, y in points])

    def _path(self, rings: Outline) -> QtGui.QPainterPath:
        path = QtGui.QPainterPath()
        path.setFillRule(QtCore.Qt.FillRule.OddEvenFill)
        for points, closed in rings:
            path.addPolygon(self._polygon(points))
            if closed:
                path.closeSubpath()
        return path

    def _clip(self, path: QtGui.QPainterPath) -> None:
        self.p.save()
        self.p.setClipPath(path, QtCore.Qt.ClipOperation.IntersectClip)

    def clip_outline(self, rings):
        self._clip(self._path(rings))

    def clip_circle(self, x, y, r):
        path, u = QtGui.QPainterPath(), self.u
        path.addEllipse(QtCore.QPointF(x * u, y * u), r * u, r * u)
        self._clip(path)

    def clip_rect(self, x, y, w, h, radius=0.0):
        path, u = QtGui.QPainterPath(), self.u
        path.addRoundedRect(QtCore.QRectF(x * u, y * u, w * u, h * u), radius * u, radius * u)
        self._clip(path)

    def unclip(self):
        self.p.restore()

    # -- texte

    def font(self, size: float, family: Sequence[str] = SANS, weight: int = 400,
             italic: bool = False, spacing: float = 0.0) -> QtGui.QFont:
        font = QtGui.QFont()
        font.setFamilies(list(family))
        font.setPixelSize(max(round(size * self.u), 1))
        font.setWeight(QtGui.QFont.Weight(weight))
        font.setItalic(italic)
        if spacing:
            font.setLetterSpacing(
                QtGui.QFont.SpacingType.PercentageSpacing, 100 * (1 + spacing / size)
            )
        return font

    def width(self, text, size, **style):
        font = self.font(size, **style)
        return QtGui.QFontMetricsF(font, self.p.device()).horizontalAdvance(text) / self.u

    def text(self, x, y, w, text, size, ink="#000000", align=LEFT, shrink=True, **style):
        if shrink:
            size = self.fitted(w, text, size, **style)
        font = self.font(size, **style)
        metrics = QtGui.QFontMetricsF(font, self.p.device())
        text = metrics.elidedText(text, QtCore.Qt.TextElideMode.ElideRight, w * self.u + 1)
        self.p.setFont(font)
        self.p.setPen(_color(ink))
        flags = (ALIGN[align] | QtCore.Qt.AlignmentFlag.AlignTop
                 | QtCore.Qt.TextFlag.TextSingleLine | QtCore.Qt.TextFlag.TextDontClip)
        u = self.u
        self.p.drawText(QtCore.QRectF(x * u, y * u, w * u, size * 1.5 * u), int(flags), text)

    def halo(self, x, y, text, size, ink, halo, **style):
        letters = QtGui.QPainterPath()
        letters.addText(QtCore.QPointF(x * self.u, y * self.u), self.font(size, **style), text)
        self._pen(halo, size * 0.32)
        self._brush(None)
        self.p.drawPath(letters)
        self._pen(None, 0)
        self._brush(ink)
        self.p.drawPath(letters)
