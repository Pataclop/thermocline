"""Fiches en couleur: le choix des designs et leur mise au format."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6 import QtCore, QtGui

from ... import sheet
from ...analytics import DiveStats
from ...i18n import T
from ...models import Dive
from ...storage import DiveSummary
from . import abysses, aquarelle, grandbleu, lagon, maree, retro
from .canvas import Canvas, Data, H, W
from .mapstyle import ready

DESIGNS: dict[str, Callable[[Canvas, Data], None]] = {
    "aquarelle": aquarelle.draw,
    "lagon": lagon.draw,
    "abysses": abysses.draw,
    "retro": retro.draw,
    "maree": maree.draw,
    "grandbleu": grandbleu.draw,
}


def labels() -> dict[str, str]:
    """Nom affiche de chaque design, dans l'ordre de la liste."""
    return {
        "aquarelle": T("Aquarelle"),
        "lagon": T("Lagon"),
        "abysses": T("Abysses"),
        "retro": T("Rétro"),
        "maree": T("Marée"),
        "grandbleu": T("Grand bleu"),
    }


def draw(
    painter: QtGui.QPainter,
    design: str,
    summary: DiveSummary,
    dive: Dive,
    stats: DiveStats,
    fiche: str,
    unit: float,
    speed: bool,
    place: tuple[float, float] | None,
) -> None:
    """Dessine une fiche a l'origine du peintre, sans deborder sur ses voisines."""
    width, height = sheet.FICHE_SIZES[fiche]
    data = Data(summary, dive, stats, speed, place if ready(place) else None)
    painter.save()
    painter.setClipRect(
        QtCore.QRectF(0, 0, width * unit, height * unit),
        QtCore.Qt.ClipOperation.IntersectClip,
    )
    # Les formats ont les memes proportions a 2 % pres: etirer d'autant la
    # largeur ne se voit pas, et le fond va jusqu'aux bords.
    scale = height / H
    painter.scale(width / W / scale, 1.0)
    DESIGNS[design](Canvas(painter, unit * scale), data)
    painter.restore()
