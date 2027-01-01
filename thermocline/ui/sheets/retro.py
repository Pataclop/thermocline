"""Retro: affiche de bord de mer des annees 70, aplats chauds sur creme."""

from __future__ import annotations

import math

from .canvas import (
    CENTER,
    RIGHT,
    SLAB,
    Canvas,
    Data,
    H,
    Plot,
    W,
    heat_curve,
    legend,
    speed_curve,
    stars,
    wave,
)
from .mapstyle import Style, both

PAPER, INK, RED, ORANGE, SUN, TEAL, NAVY = (
    "#f8edd6", "#2c3e46", "#d9523a", "#ec8b3c", "#f4bf4f", "#2b8c8c", "#1f4e5f")
LAYERS = ("#dbefe2", "#b9dfd0", "#94ccc0", "#74b8b2", "#5aa3a4", "#488f96", "#3c7d88")

HEAT = ("#274b9f", "#3d8fc4", "#f4e3a0", "#f09a3e", "#d9422c")


def draw(c: Canvas, d: Data) -> None:
    c.rect(0, 0, W, H, "#ffffff")
    c.rect(0, 0, W, 39, PAPER)
    c.clip([(0, 0), (W, 0), (W, 36.5), (0, 36.5)])
    for r, fill in ((32, SUN), (26, ORANGE), (20, RED), (14, PAPER), (12, SUN)):
        c.circle(105, 36.5, r, fill)
    c.unclip()
    for i, fill in enumerate(("#b9dfd0", "#8cc9b5", "#5fb0a8")):
        y = 36.5 + i * 2.1
        c.shape([(0, 44), (0, y), *wave(y, 1, 22, i * 1.7), (W, 44)], fill)
    c.text(9, 5.5, 55, d.short_number, 3.9, RED, family=SLAB, weight=700)
    words, lines = d.title.split(), [""]
    for word in words:
        if lines[-1] and c.width(f"{lines[-1]} {word}", 6.9, family=SLAB, weight=700) > 58:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    if len(lines) > 2:
        lines = [lines[0], " ".join(lines[1:])]
    for i, line in enumerate(lines):
        c.text(9, 10.5 + i * 7.6, 60, line, 6.9, NAVY, family=SLAB, weight=700)
    c.text(9, 27.5 if len(lines) > 1 else 21, 56, f"{d.date}, {d.hour}", 3, INK, family=SLAB)

    for i, ((label, value), fill) in enumerate(zip(d.keys, (NAVY, TEAL, RED))):
        x = 9 + i * 38.7
        c.text(x, 46, 36.6, value, 6.2, fill, CENTER, family=SLAB, weight=700)
        c.text(x, 53.8, 36.6, label, 2.8, INK, CENTER, family=SLAB)
        if i:
            c.line(x - 1, 47.5, x - 1, 56.5, "#cdbb98", .25)

    plot = Plot(d, 17, 60.5, 96, 34)
    c.clip(plot.area)
    step = 10 if plot.deep > 25 else 5
    bands = math.ceil(plot.deep / step)
    for i in range(bands):
        y = plot.py(i * step)
        c.rect(17, y, 96, plot.py((i + 1) * step) - y + .1, LAYERS[min(i, 6)])
    c.unclip()
    speed_curve(c, plot, "#7a4b6b", INK, RED, 2.4, family=SLAB)
    heat_curve(c, plot, HEAT, .85, "#ffffff")
    for depth in plot.depths():
        c.text(4, plot.py(depth) - 1.8, 11.5, f"{depth:g} m", 2.5, INK, RIGHT, family=SLAB)
    c.line(17, 60.5, 113, 60.5, NAVY, .5)
    for minute in plot.minutes():
        c.text(plot.px(minute * 60) - 8, 95, 16, f"{minute:g} min", 2.4, INK, CENTER,
               family=SLAB)
    legend(c, plot, 99.3, HEAT, "#7a4b6b", INK, family=SLAB)

    def row(x, y, wide, label, value, size=2.7):
        c.text(x, y, 30, label, size, INK, family=SLAB)
        start = x + c.width(label, size, family=SLAB) + 1
        end = x + wide - c.width(value, size, family=SLAB, weight=700) - 1
        if end > start:
            c.line(start, y + size * 1.05, end, y + size * 1.05, "#b8a67f", .25, (.3, .9))
        c.text(x + wide - 35, y, 35, value, size, NAVY, RIGHT, family=SLAB, weight=700)

    if d.place:
        both(c, d, 9, 105.5, 58, 35, Style(
            sea="#b9dfd0", land="#f4dca6", shore=NAVY, marker=RED, ink=NAVY, halo=PAPER,
            road="#dcb36a", wood="#b9c98a", family=SLAB, frame=NAVY))
        for i, pair in enumerate(d.others[:9]):
            row(72, 105 + i * 4.05, 51, *pair, 2.75)
    else:
        for i, pair in enumerate(d.others[:9]):
            row(9 + (i % 2) * 59, 108 + (i // 2) * 6, 55, *pair, 2.8)

    c.text(9, 144.5, 36, d.buddy, 3.3, RED, family=SLAB, weight=700)
    c.text(46, 144.3, 21, stars(d.summary.rating), 3.4, ORANGE, RIGHT)
    c.paragraph(9, 151.3 - d.lift, 58, d.notes, 2.85, INK, 8, family=SLAB)
