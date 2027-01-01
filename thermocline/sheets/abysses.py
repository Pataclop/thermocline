"""Abysses: lumiere froide sur papier blanc, courbe coloree par la temperature."""

from __future__ import annotations

from .canvas import (
    CENTER,
    RIGHT,
    SANS,
    Canvas,
    Data,
    H,
    Plot,
    W,
    color,
    heat_curve,
    legend,
    rays,
    speed_curve,
    stars,
)
from .mapstyle import Style, both

INK, SOFT, GLOW = "#0c3352", "#5c7f97", "#169fb5"
HEAT = ("#3457e0", "#12a3cf", "#25b98c", "#f2ab24", "#f0603c")


def draw(c: Canvas, d: Data) -> None:
    c.rect(0, 0, W, H, c.vertical(0, 96, ("#d5eef8", "#eef8fc", "#ffffff")))
    rays(c, ((18, 15), (52, 22), (94, 13)), 0, 90,
         (0, 96, ("#d5eef8", "#eef8fc", "#ffffff")), .75)
    c.text(9, 6.5, 48, d.long_number.upper(), 3, GLOW, family=SANS, weight=600, spacing=.3)
    c.text(60, 6.5, 63, f"{d.date} · {d.hour}", 3, SOFT, RIGHT, family=SANS)
    c.text(9, 10.8, 114, d.title, 8.4, INK, family=SANS, weight=300)

    for i, (label, value) in enumerate(d.keys):
        x = 9 + i * 39
        c.text(x, 22.8, 36, value, 7.5, INK, family=SANS, weight=600)
        c.text(x, 32.4, 36, label.upper(), 2.5, SOFT, family=SANS, spacing=.2)

    plot = Plot(d, 18, 40.5, 95, 46)
    for depth in plot.depths():
        c.line(18, plot.py(depth), 113, plot.py(depth), color("#5c9fc0", .3), .15)
        c.text(7, plot.py(depth) - 1.7, 9.5, f"{depth:g} m", 2.4, SOFT, RIGHT, family=SANS)
    c.shape(plot.area, c.vertical(40.5, plot.py(plot.deep), ("#e6f7fa", "#b5e0ee", "#8cc4e2")))
    speed_curve(c, plot, "#8a63d2", SOFT, "#e2573a", family=SANS)
    for width, alpha in ((3.2, .30), (2.1, .55)):
        c.curve(plot.line, color("#ffffff", alpha), width)
    heat_curve(c, plot, HEAT, .75)
    for minute in plot.minutes():
        c.text(plot.px(minute * 60) - 8, 87.2, 16, f"{minute:g} min", 2.4, SOFT, CENTER,
               family=SANS)
    legend(c, plot, 91.6, HEAT, "#8a63d2", SOFT, family=SANS)

    if d.place:
        both(c, d, 9, 98.5, 58, 36, Style(
            sea="#d5eef8", land="#ffffff", shore=GLOW, marker="#f0603c", ink=INK,
            halo="#ffffff", road="#c9dbe4", wood="#dff0e6", family=SANS, radius=2.5, glow=GLOW))
        for i, (label, value) in enumerate(d.others[:9]):
            c.text(72, 97.8 + i * 4.15, 24, label, 2.65, SOFT, family=SANS)
            c.text(94, 97.8 + i * 4.15, 29, value, 2.85, INK, RIGHT, family=SANS, weight=600)
    else:
        for i, (label, value) in enumerate(d.others[:9]):
            x, y = 9 + (i % 3) * 39, 101 + (i // 3) * 10.8
            c.text(x, y, 36, label, 2.4, SOFT, family=SANS)
            c.text(x, y + 3.1, 36, value, 3.5, INK, family=SANS, weight=600)

    c.text(9, 140, 34, d.buddy, 3.2, "#0b3352", family=SANS, weight=600)
    c.text(45, 139.8, 21, stars(d.summary.rating), 3.3, "#f29f3d", RIGHT)
    c.paragraph(9, 147 - d.lift, 57, d.notes, 2.85, "#274a63", 8, family=SANS)
