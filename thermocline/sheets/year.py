"""Le bilan d'une annee sur une page, a envoyer ou a imprimer."""

from __future__ import annotations

from .. import dates
from ..history import Review
from ..i18n import T
from .aquarelle import BLUE, CORAL, GREEN, INK, LILAC, wash, weed
from .canvas import CENTER, HAND, PRINT, RIGHT, Canvas, H, W, bubbles, color, fish, wave

SOFT = "#6d8794"


def _heading(c: Canvas, x: float, y: float, w: float, text: str, tint: str) -> None:
    c.text(x, y, w, text, 4.4, tint, family=HAND, weight=700)


def _list(c: Canvas, x: float, y: float, w: float, rows: list[tuple[str, str]], step: float) -> None:
    for index, (label, value) in enumerate(rows):
        c.text(x, y + index * step, w * .74, label, 2.9, INK, family=PRINT)
        c.text(x + w * .74, y + index * step, w * .26, value, 2.9, BLUE, RIGHT, family=PRINT, weight=700)


def draw(c: Canvas, review: Review) -> None:
    c.rect(0, 0, W, H, "#ffffff")
    wash(c, 26, 8, 56, 22, "#58c4d6", 3)
    wash(c, 108, 8, 38, 20, "#8fa8ea", 8)
    wash(c, 72, 18, 40, 12, "#7fdcc0", 5)
    c.text(6, 5, W - 12, T("Mon année sous l'eau"), 7.4, INK, CENTER, family=HAND, weight=700)
    c.text(6, 17, W - 12, str(review.year), 13, INK, CENTER, family=PRINT, weight=700)

    deepest = f"{review.deepest.max_depth:.1f} m" if review.deepest else "-"
    keys = [
        (str(review.dives), T("plongées") if review.dives > 1 else T("plongée")),
        (review.time_text if review.seconds else "-", T("sous l'eau")),
        (deepest, T("au plus profond")),
    ]
    for index, ((value, label), tint) in enumerate(zip(keys, ("#58b8d6", "#7fd0b0", "#f6a08f"))):
        x = 25 + index * 41
        wash(c, x, 48, 18, 9, tint, 20 + index)
        c.text(x - 19, 40.5, 38, value, 7, INK, CENTER, family=PRINT, weight=700)
        c.text(x - 19, 51, 38, label, 2.9, INK, CENTER, family=PRINT)

    _months(c, review, 8, 64, W - 16, 30)

    _heading(c, 9, 103, 58, T("Mes sites"), BLUE)
    _list(c, 9, 111, 54, [(name, f"× {count}") for name, count in review.places[:5]], 5.2)
    _heading(c, 71, 103, 54, T("Mes binômes"), CORAL)
    if review.people:
        _list(c, 71, 111, 52, [(name, f"× {count}") for name, count in review.people[:5]], 5.2)
    else:
        c.text(71, 111, 52, T("aucun nom noté"), 2.9, SOFT, family=PRINT)

    _heading(c, 9, 140, 110, T("Les moments forts"), GREEN)
    for index, (label, value) in enumerate(_moments(review)[:6]):
        y = 148.5 + index * 5.2
        c.text(9, y, 48, label, 2.9, SOFT, family=PRINT)
        c.text(58, y, 65, value, 2.9, INK, family=PRINT, weight=700)

    wash(c, 22, 192, 50, 8, "#f3cf9b", 60)
    wash(c, 102, 193, 50, 8, "#f3cf9b", 61)
    weed(c, 3, 189, 9, GREEN, 2)
    weed(c, 121, 189, 8, LILAC, 5)
    for x, size, tint, flip in ((40, 6, CORAL, False), (54, 4.5, "#f2b04c", False), (92, 5.5, BLUE, True)):
        fish(c, x, 185.5, size, color(tint, .8), flip)
    bubbles(c, 112, 184, 20, color(BLUE, .5), 4)


def _moments(review: Review) -> list[tuple[str, str]]:
    """Caps de l'annee, puis ses plongees marquantes."""
    found = [(item.title, _where(item.row)) for item in review.milestones[:3]]
    keep = (T("Plus profonde"), T("Plus longue"), T("Eau la plus froide"))
    return found + [(label, value) for label, value in review.facts() if label in keep]


def _where(row) -> str:
    day = f"{row.started_at.day} {dates.month_name(row.started_at.month)}"
    return f"{row.site} · {day}" if row.site else day


def _months(c: Canvas, review: Review, x: float, y: float, w: float, h: float) -> None:
    """Une vague, et une colonne d'eau par mois."""
    step, most = w / 12, max(review.months) or 1
    base = y + h
    c.curve(wave(base, .35, 9, 0, x, x + w), color(BLUE, .7), .4)
    for index, count in enumerate(review.months):
        left, tall = x + index * step, (h - 7) * count / most
        if count:
            c.rect(left + 1.4, base - tall, step - 2.8, tall,
                   c.vertical(base - tall, base, ("#8ccfdd", "#4f8fce")), radius=1.4)
            c.text(left, base - tall - 5, step, str(count), 3.1, INK, CENTER, family=PRINT, weight=700)
        c.text(left - .5, base + 1.4, step + 1, dates.short_month(index + 1), 2.5, SOFT, CENTER,
               family=PRINT)
