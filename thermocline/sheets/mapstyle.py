"""Couleurs des cartes, et passerelle vers leur dessin.

La carte a besoin de Shapely: sans cette bibliotheque, ou avec un fond de
carte abime, la fiche s'imprime simplement sans carte.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from .canvas import SANS, Canvas, Data

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Style:
    sea: str
    land: str
    shore: str
    marker: str
    ink: str
    halo: str
    """Couleur du papier autour de la carte."""
    road: str
    wood: str
    family: Sequence[str] = SANS
    radius: float = 0.0
    frame: str | None = None
    glow: str | None = None
    paint: bool = False


def ready(place: tuple[float, float] | None) -> bool:
    """Vrai si la carte de ce lieu peut etre dessinee."""
    if place is None:
        return False
    try:
        from . import maps

        maps.zone(*place)
        maps.continents()
    except Exception as exc:  # noqa: BLE001 - une carte ne doit jamais bloquer l'impression
        log.warning("Carte indisponible (%s: %s).", type(exc).__name__, exc)
        return False
    return True


def both(c: Canvas, d: Data, x: float, y: float, w: float, h: float, style: Style) -> None:
    """Le globe et la carte, cote a cote."""
    from . import maps

    maps.both(c, d, x, y, w, h, style)
