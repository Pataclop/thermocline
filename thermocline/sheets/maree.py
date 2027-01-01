"""Maree: page blanche et aeree, serif elegant, le profil en batons pour vedette."""

from __future__ import annotations

from .canvas import (
    CENTER,
    RIGHT,
    SERIF,
    Canvas,
    Data,
    H,
    Plot,
    W,
    legend,
    mix,
    speed_curve,
    stars,
)
from .mapstyle import Style, both

INK, GREY, PALE, LILAC = "#233a5e", "#74839a", "#e8f0f7", "#8b6cc4"
HEAT = ("#3f62c9", "#4a9fdb", "#7fd0cb", "#f7c873", "#f29a76")


def draw(c: Canvas, d: Data) -> None:
    c.rect(0, 0, W, H, "#ffffff")
    c.text(63, 0, 60, d.number, 20, PALE, RIGHT, family=SERIF, weight=700)
    c.text(9, 6.5, 92, d.title, 8.5, INK, family=SERIF)
    c.text(9, 17.8, 92, f"{d.date}, {d.hour}, {d.water}", 3.2, GREY, family=SERIF, italic=True)

    for i, ((label, value), tint) in enumerate(zip(d.keys, (HEAT[0], HEAT[2], HEAT[4]))):
        x = 9 + i * 39
        c.rect(x, 27, 9, 1, tint, radius=.5)
        c.text(x, 28.6, 36, value, 7, INK, family=SERIF)
        c.text(x, 37.8, 36, label, 2.9, GREY, family=SERIF, italic=True)

    # Profil en batons: la hauteur donne la profondeur, la couleur la temperature.
    plot = Plot(d, 18, 45.5, 95, 47)
    count = 64
    step = 95 / count
    for i in range(count if plot.shown else 0):
        s = d.samples[min(int((i + .5) / count * len(d.samples)), len(d.samples) - 1)]
        c.rect(18 + i * step, 45.5, step * .66, max(plot.py(s.depth) - 45.5, 1),
               mix(HEAT, plot.heat(s.temperature)), radius=step * .33)
    speed_curve(c, plot, LILAC, GREY, "#e0785a", family=SERIF)
    for tick in plot.depths():
        c.text(6, plot.py(tick) - 1.7, 10.5, f"{tick:g} m", 2.4, GREY, RIGHT, family=SERIF)
    for minute in plot.minutes():
        c.text(plot.px(minute * 60) - 8, 93.1, 16, f"{minute:g} min", 2.4, GREY, CENTER,
               family=SERIF)
    legend(c, plot, 97.5, HEAT, LILAC, GREY, family=SERIF)

    if d.place:
        both(c, d, 9, 104, 58, 35.5, Style(
            sea=PALE, land="#ffffff", shore=HEAT[0], marker=HEAT[4], ink=INK, halo="#ffffff",
            road="#d9d3c6", wood="#dcefe4", family=SERIF))
        for i, (label, value) in enumerate(d.others[:9]):
            c.text(72, 103.4 + i * 4.1, 24, label, 2.65, GREY, family=SERIF, italic=True)
            c.text(94, 103.4 + i * 4.1, 29, value, 2.8, INK, RIGHT, family=SERIF)
    else:
        for i, (label, value) in enumerate(d.others[:9]):
            x, y = 9 + (i % 3) * 39, 106 + (i // 3) * 10.8
            c.text(x, y, 36, label, 2.5, GREY, family=SERIF, italic=True)
            c.text(x, y + 3.2, 36, value, 3.4, INK, family=SERIF)

    c.text(9, 143.5, 35, d.buddy, 3.5, INK, family=SERIF, italic=True)
    c.text(45, 143.5, 21, stars(d.summary.rating), 3.3, HEAT[3], RIGHT)
    c.paragraph(9, 151 - d.lift, 57, d.notes, 2.8, INK, 8, family=SERIF)
