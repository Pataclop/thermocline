"""Fiches en couleur: le choix des designs."""

from __future__ import annotations

from collections.abc import Callable

from ..analytics import DiveStats
from ..i18n import T
from ..models import Dive
from ..storage import DiveSummary
from . import abysses, aquarelle, grandbleu, lagon, maree, retro, year
from .canvas import Canvas, Data
from .mapstyle import ready

__all__ = ["DESIGNS", "draw", "labels", "year"]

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
    canvas: Canvas,
    design: str,
    summary: DiveSummary,
    dive: Dive,
    stats: DiveStats,
    speed: bool,
    place: tuple[float, float] | None,
) -> None:
    """Dessine une fiche de `W` × `H`, sans carte si celle du site est inutilisable."""
    DESIGNS[design](canvas, Data(summary, dive, stats, speed, place if ready(place) else None))
