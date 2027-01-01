"""Lagon: turquoise et corail, vagues en tete, cartes arrondies."""

from __future__ import annotations

from ...i18n import T
from .canvas import (
    CENTER,
    GEO,
    RIGHT,
    Canvas,
    Data,
    H,
    Plot,
    W,
    bubbles,
    color,
    depth_bars,
    heat_curve,
    legend,
    mix,
    speed_curve,
    stars,
    wave,
)
from .mapstyle import Style, both

DEEP, SEA, FOAM, CORAL, INK = "#0b4f71", "#14a3b8", "#e6f6f7", "#ff6f59", "#173b4d"
WATER = ("#e3f8f5", "#b3e6e8", "#7accdc", "#52a9cb")


HEAT = ("#2456c9", "#12a5c9", "#7ed9a5", "#ffc24d", "#ff6f59")


def draw(c: Canvas, d: Data) -> None:
    c.rect(0, 0, W, H, "#ffffff")
    for y, phase, fill in ((28.5, 0.4, color(SEA, .14)), (26.5, 2.0, color(SEA, .24))):
        c.shape([(0, 0), *wave(y, 1.6, 62, phase), (W, 0)], fill)
    c.shape([(0, 0), *wave(24, 1.5, 70, 3.6), (W, 0)], c.vertical(0, 26, ("#8fd6e4", "#c3eeec")))
    bubbles(c, 108, 23.5, 15, color("#ffffff", .9), 4)
    c.text(9, 5, 88, d.title, 7.2, DEEP, family=GEO, weight=700)
    c.text(9, 15, 96, f"{d.date}, {d.hour}, {d.water}", 3.3, "#1d6580", family=GEO)
    c.text(99, 4.5, 24, d.number, 10, DEEP, RIGHT, family=GEO, weight=700)

    cell = (114 - 8) / 3
    for i, (label, value) in enumerate(d.keys):
        x = 9 + i * (cell + 4)
        c.rect(x, 32.5, cell, 13, FOAM, radius=3.5)
        c.text(x, 33.5, cell, label, 2.7, "#4b7f8e", CENTER, family=GEO)
        c.text(x, 37, cell, value, 5.5, CORAL if "Temp" in label else DEEP, CENTER,
               family=GEO, weight=700)

    plot = Plot(d, 17, 49.5, 96, 36.5)
    for depth in plot.depths():
        c.line(17, plot.py(depth), 113, plot.py(depth), "#cfe3e8", .15)
        c.text(6, plot.py(depth) - 1.7, 9.5, f"{depth:g} m", 2.5, "#4b7f8e", RIGHT, family=GEO)
    c.shape(plot.area, c.vertical(49.5, plot.py(plot.deep), WATER))
    speed_curve(c, plot, "#7d4fc4", "#4b7f8e", CORAL, family=GEO)
    heat_curve(c, plot, HEAT, .85, "#ffffff")
    for minute in plot.minutes():
        c.text(plot.px(minute * 60) - 8, 86.6, 16, f"{minute:g} min", 2.4, "#4b7f8e",
               CENTER, family=GEO)
    legend(c, plot, 91, HEAT, "#7d4fc4", "#4b7f8e", family=GEO)

    if d.place:
        both(c, d, 9, 98, 57, 36, Style(
            sea="#bfe9ec", land="#fff3dc", shore=DEEP, marker=CORAL, ink=DEEP, halo=FOAM,
            road="#eccf9f", wood="#cfe5b8", family=GEO, radius=3.5))
    elif d.bands:
        c.text(9, 97, 52, T("Temps par profondeur"), 3.1, DEEP, family=GEO, weight=700)
        depth_bars(c, d, 9, 102.5, 54, 31, lambda t: mix(WATER[1:], t), INK, 2.2, 1, family=GEO)
    for i, (label, value) in enumerate(d.others[:9]):
        y = 97.3 + i * 4.15
        c.text(70, y, 24, label, 2.75, "#4b7f8e", family=GEO)
        c.text(92, y, 31, value, 2.75, INK, RIGHT, family=GEO, weight=700)

    c.text(9, 139.5, 35, d.buddy, 3.2, DEEP, family=GEO, weight=700)
    c.text(45, 139, 21, stars(d.summary.rating), 3.5, CORAL, RIGHT)
    c.paragraph(9, 146.5 - d.lift, 57, d.notes, 2.8, INK, 8, family=GEO)
