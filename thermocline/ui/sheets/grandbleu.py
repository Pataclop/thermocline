"""Grand bleu: la page entiere est le site, du ciel au sable."""

from __future__ import annotations

import random

from .canvas import (
    CENTER,
    GEO,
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
    rays,
    speed_curve,
    stars,
    wave,
)
from .mapstyle import Style, both

INK, WHITE, SAND, SOFT = "#123a56", "#ffffff", "#f7e8c9", "#7b6a47"
TOP, BOTTOM = 36, 103
DEEP = "#1b5478"
HEAT = ("#2f55e0", "#1199cf", "#2dbb93", "#f5ad2b", "#f2603a")


def boat(c, x, y):
    c.shape([(x - 8, y - 2.6), (x + 9.5, y - 2.6), (x + 6.5, y + 1), (x - 6.5, y + 1)], "#e4573d")
    c.rect(x - 4.5, y - 5.6, 7, 3, WHITE, INK, .2)
    c.rect(x - 3.5, y - 4.9, 2, 1.3, "#5bb5d8")
    c.rect(x - .5, y - 4.9, 2, 1.3, "#5bb5d8")
    c.line(x + 4, y - 2.6, x + 4, y - 10.5, INK, .3)
    c.rect(x + 4.1, y - 10.4, 4.6, 3.1, "#2363b5")
    c.shape([(x + 8.8, y - 10.5), (x + 8.8, y - 7.2), (x + 7.2, y - 8.85)], "#dff2f8")


def draw(c: Canvas, d: Data) -> None:
    c.rect(0, 0, W, TOP + 3, c.vertical(0, TOP, ("#dcf2fa", "#fffaf0")))
    c.circle(114, 13.5, 9.5, color("#ffd877", .35))
    c.circle(114, 13.5, 6.5, "#ffc94d")
    c.text(9, 5, 90, d.title, 7, INK, family=GEO, weight=700)
    c.text(9, 14.8, 90, ", ".join(filter(None, (d.long_number, d.date, d.hour))), 3, INK, family=GEO)
    for i, (label, value) in enumerate(d.keys):
        c.text(9 + i * 29, 20, 28, value, 5, INK, family=GEO, weight=700)
        c.text(9 + i * 29, 26.3, 28, label, 2.5, "#4a7288", family=GEO)
    boat(c, 110, TOP - .7)

    water = [(0, BOTTOM + 4), *wave(TOP, .8, 18), (W, BOTTOM + 4)]
    c.shape(water, c.vertical(TOP, BOTTOM, ("#d6f4f4", "#b3e5ee", "#90d0e6", "#79bcdc")))
    rays(c, ((14, 9), (46, 14), (84, 10)), TOP + 1, 92,
         (TOP, BOTTOM, ("#d6f4f4", "#b3e5ee", "#90d0e6", "#79bcdc")), .45)

    plot = Plot(d, 16, TOP + 2, 99, 53)
    for depth in plot.depths():
        c.line(16, plot.py(depth), 115, plot.py(depth), color(DEEP, .22), .15, (.8, 1))
        c.text(4, plot.py(depth) - 1.8, 10.5, f"{depth:g} m", 2.6, DEEP, RIGHT, family=GEO)
    for i in range(7):
        rng = random.Random(70 + i)
        fish(c, 52 + rng.uniform(-10, 10), TOP + 11 + rng.uniform(-5, 5), rng.uniform(2.6, 4.4),
             color(DEEP, .28))
    speed_curve(c, plot, "#6b4fb8", DEEP, "#d9482f", family=GEO)
    heat_curve(c, plot, HEAT, .95, color(WHITE, .95))
    x, y = plot.deepest
    if plot.shown:
        c.circle(x, y, 1.3, "#ffc94d", WHITE, .35)
    for minute in plot.minutes():
        c.text(plot.px(minute * 60) - 8, TOP + 55.4, 16, f"{minute:g} min", 2.4,
               DEEP, CENTER, family=GEO)
    legend(c, plot, TOP + 59.3, HEAT, "#6b4fb8", DEEP, family=GEO)

    c.shape([(0, H), *wave(BOTTOM, 1.3, 84, 1.0), (W, H)],
            c.vertical(BOTTOM, 138, (SAND, "#fdf8ec", "#ffffff")))
    for base, tint, lean in ((4, "#e4573d", 1), (128, "#f08a5d", -1)):
        for i in range(4):
            stem = [(base + lean * (i * 2.1 - 2 + j * (i - 1) * .22),
                     BOTTOM + 2 - j * (.75 + .2 * (i % 2))) for j in range(7)]
            c.curve(stem, tint, 1.1)

    if d.place:
        both(c, d, 9, 108, 58, 35.5, Style(
            sea="#9ad8e6", land="#fff6df", shore="#12649a", marker="#e4573d", ink=INK,
            halo=SAND, road="#e6cd95", wood="#c5dba3", family=GEO, radius=2.5))
        for i, (label, value) in enumerate(d.others[:9]):
            c.text(72, 107.5 + i * 4.1, 24, label, 2.6, SOFT, family=GEO)
            c.text(94, 107.5 + i * 4.1, 29, value, 2.65, INK, RIGHT, family=GEO, weight=700)
    else:
        for i, (label, value) in enumerate(d.others[:9]):
            x, y = 9 + (i % 3) * 39, 110 + (i // 3) * 10.8
            c.text(x, y, 36, label, 2.4, SOFT, family=GEO)
            c.text(x, y + 3.2, 36, value, 3.1, INK, family=GEO, weight=700)
    c.text(9, 147, 35, d.buddy, 3, "#c9452d", family=GEO, weight=700)
    c.text(44, 146.5, 22, stars(d.summary.rating), 3.4, "#e09a22", RIGHT)
    c.paragraph(9, 153.3 - d.lift, 57, d.notes, 2.75, INK, 8, family=GEO)
