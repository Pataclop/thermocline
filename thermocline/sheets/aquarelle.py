"""Aquarelle: lavis doux sur papier blanc, ecriture manuscrite, petite faune."""

from __future__ import annotations

import math
import random

from .canvas import (
    CENTER,
    HAND,
    PRINT,
    RIGHT,
    Canvas,
    Data,
    H,
    Plot,
    W,
    color,
    fish,
    heat_curve,
    legend,
    speed_curve,
    stars,
)
from .mapstyle import Style, both

INK, BLUE, CORAL, LILAC, GREEN = "#2f4858", "#2f8fae", "#ee7b6c", "#9d8fd1", "#67b99a"


def wash(c, x, y, rx, ry, tint, seed):
    """Tache d'aquarelle: des contours irreguliers presque transparents empiles."""
    rng = random.Random(seed)
    waves = [(k, rng.uniform(.02, .11), rng.uniform(0, math.tau)) for k in (2, 3, 5, 7)]
    for layer in range(9):
        grow = 1 - layer * .045
        shift = layer * .22
        points = []
        for i in range(120):
            a = i / 120 * math.tau
            r = grow * (1 + sum(m * math.sin(k * a + p + shift) for k, m, p in waves))
            points.append((x + rx * r * math.cos(a), y + ry * r * math.sin(a)))
        c.shape(points, color(tint, .055))


def weed(c, x, y, height, tint, seed):
    rng = random.Random(seed)
    for i in range(5):
        lean = rng.uniform(-5, 5)
        tall = height * rng.uniform(.6, 1)
        stem = [(x + i * 1.7 + lean * t * t + .7 * math.sin(t * 7 + i), y - tall * t)
                for t in (j / 20 for j in range(21))]
        c.curve(stem, color(tint, .65), .8)


HEAT = ("#4a67c8", "#4fa9d6", "#8ccfae", "#f6bd60", "#ee6f5e")


def draw(c: Canvas, d: Data) -> None:
    c.rect(0, 0, W, H, "#ffffff")
    wash(c, 30, 6, 52, 18, "#58c4d6", 3)
    wash(c, 108, 6, 34, 16, "#8fa8ea", 8)
    wash(c, 76, 14, 34, 11, "#7fdcc0", 5)
    c.text(9, 3.5, 90, d.title, 7.6, INK, family=HAND, weight=700)
    c.text(10, 15.8, 100, f"{d.date}, {d.hour} · {d.water}", 3.1, INK, family=PRINT)
    c.text(98, 3.8, 25, d.short_number, 6, INK, RIGHT, family=HAND, weight=700)

    for i, ((label, value), tint) in enumerate(zip(d.keys, ("#58b8d6", "#7fd0b0", "#f6a08f"))):
        x = 28 + i * 38
        wash(c, x, 33, 15.5, 7, tint, 20 + i)
        c.text(x - 17, 27.3, 34, value, 5.2, INK, CENTER, family=PRINT, weight=700)
        c.text(x - 17, 35.2, 34, label, 2.5, INK, CENTER, family=PRINT)

    plot = Plot(d, 17, 44.5, 96, 39)
    deep = plot.py(plot.deep)
    c.clip(plot.area)
    c.rect(17, 44.5, 96, 39, c.vertical(44.5, deep, ("#d3f1ee", "#86cfdd", "#5b93cf")))
    for i, (x, y, r, tint) in enumerate((
            (30, .25, 20, "#ffffff"), (60, .15, 24, "#7fdcc0"), (86, .5, 22, "#ffffff"),
            (48, .8, 24, "#6f7fd8"), (100, .15, 18, "#58c4d6"))):
        wash(c, x, 44.5 + y * (deep - 44.5), r, r * .55, tint, 40 + i)
    c.unclip()
    speed_curve(c, plot, LILAC, INK, CORAL, 2.2, family=PRINT)
    heat_curve(c, plot, HEAT, .85, color("#ffffff", .9))
    for depth in plot.depths():
        c.text(5, plot.py(depth) - 2.2, 10.5, f"{depth:g} m", 2.3, INK, RIGHT, family=PRINT)
    for minute in plot.minutes():
        c.text(plot.px(minute * 60) - 8, 83.9, 16, f"{minute:g} min", 2.3, INK, CENTER,
               family=PRINT)
    legend(c, plot, 88.4, HEAT, LILAC, INK, 2.2, family=PRINT)

    if d.place:
        both(c, d, 8, 95.5, 62, 38, Style(
            sea="#a9dce6", land="#f7ddb0", shore="#8a7a5c", marker=CORAL, ink=INK,
            halo="#fffefb", road="#e2b98a", wood="#a9cf9a", family=PRINT, paint=True))
        for i, (label, value) in enumerate(d.others[:9]):
            c.text(73.5, 94.5 + i * 4.35, 26, label, 2.55, "#6d8794", family=PRINT)
            c.text(96, 94.5 + i * 4.35, 27, value, 2.65, INK, RIGHT, family=PRINT, weight=700)
    else:
        for i, (label, value) in enumerate(d.others[:9]):
            x, y = 10 + (i % 3) * 39, 97.5 + (i // 3) * 11.5
            c.text(x, y, 36, label, 2.4, "#6d8794", family=PRINT)
            c.text(x, y + 3.6, 36, value, 3.1, INK, family=PRINT, weight=700)

    c.text(10, 136.5, 34, d.buddy, 3.5, CORAL, family=HAND, weight=700)
    c.text(45, 137, 22, stars(d.summary.rating), 3.5, "#f2b04c", RIGHT)
    c.paragraph(10, 144.5 - d.lift, 57, d.notes, 2.7, INK, 8, 1.55, family=PRINT)
    wash(c, 22, 193, 48, 8, "#f3cf9b", 60)
    wash(c, 100, 194, 48, 8, "#f3cf9b", 61)
    weed(c, 3, 190, 9, GREEN, 2)
    weed(c, 120, 190, 8, LILAC, 5)
    for x, y, size, tint, flip in ((38, 185.5, 6, CORAL, False), (51, 187, 4.5, "#f2b04c", False),
                                   (94, 186.3, 5.5, BLUE, True)):
        fish(c, x, y, size, color(tint, .8), flip)
