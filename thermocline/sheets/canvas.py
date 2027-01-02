"""Socle des fiches en couleur: un canevas en millimetres et des donnees.

Chaque design est un fichier voisin avec une fonction `draw(c, d)`. Tous sont
dessines pour une page de `W` × `H`; `sheets.draw` les met au format demande.
"""

from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from .. import analytics, dates, sheet
from ..analytics import DiveStats
from ..i18n import T
from ..models import Dive
from ..storage import DiveSummary

W, H = sheet.FICHE_SIZES["A5R"]
"""Page de reference des designs (mm)."""

Point = tuple[float, float]
LEFT, CENTER, RIGHT = "left", "center", "right"

# Plusieurs familles par role: la premiere installee est prise, selon le systeme.
SANS = ("Segoe UI", "Helvetica Neue", "Noto Sans", "DejaVu Sans")
TECH = ("Bahnschrift", "DIN Alternate", "Avenir Next", "Noto Sans")
GEO = ("Century Gothic", "Futura", "Avenir Next", "URW Gothic", "Noto Sans")
SERIF = ("Georgia", "Noto Serif", "DejaVu Serif")
SLAB = ("Rockwell", "American Typewriter", "Roboto Slab", "Georgia", "DejaVu Serif")
HAND = ("Segoe Script", "Bradley Hand", "Noteworthy", "Comic Neue", "Georgia")
PRINT = ("Segoe Print", "Noteworthy", "Comic Neue", "Georgia")


class Color(NamedTuple):
    """Rouge, vert, bleu et opacite, de 0 a 1."""

    red: float
    green: float
    blue: float
    alpha: float = 1.0

    def name(self) -> str:
        return "#" + "".join(f"{round(part * 255):02x}" for part in self[:3])


def tone(value: str | Color) -> Color:
    """`#rrggbb`, ou une couleur deja faite."""
    if isinstance(value, Color):
        return value
    return Color(*(int(value[at:at + 2], 16) / 255 for at in (1, 3, 5)))


def color(value: str, alpha: float = 1.0) -> Color:
    return tone(value)._replace(alpha=alpha)


def mix(stops: Sequence[str], ratio: float) -> Color:
    """Couleur intermediaire le long d'une palette, `ratio` de 0 a 1."""
    at = min(max(ratio, 0.0), 1.0) * (len(stops) - 1)
    index = min(int(at), len(stops) - 2)
    a, b = tone(stops[index]), tone(stops[index + 1])
    return Color(*(x + (y - x) * (at - index) for x, y in zip(a[:3], b[:3])))


@dataclass(frozen=True)
class Gradient:
    """Degrade vertical; les couleurs sont reparties a intervalles egaux."""

    top: float
    bottom: float
    stops: tuple[Color, ...]


Paint = str | Color | Gradient | None
Outline = Sequence[tuple[Sequence[Point], bool]]
"""Contours `(points, ferme)` d'une meme forme; un contour dans un autre y fait un trou."""


class Canvas(ABC):
    """Surface ou tout se donne en millimetres.

    Le PC dessine avec Qt (`ui/qtcanvas.py`); le telephone note les traces
    (`vector.py`), que la page rejoue. Les designs ne voient pas la difference.
    """

    @abstractmethod
    def rect(self, x: float, y: float, w: float, h: float, fill: Paint = None,
             stroke: Paint = None, width: float = 0.2, radius: float = 0.0,
             dash: Sequence[float] | None = None) -> None: ...

    @abstractmethod
    def circle(self, x: float, y: float, r: float, fill: Paint = None, stroke: Paint = None,
               width: float = 0.2, dash: Sequence[float] | None = None) -> None: ...

    @abstractmethod
    def line(self, x1: float, y1: float, x2: float, y2: float, stroke: Paint,
             width: float = 0.2, dash: Sequence[float] | None = None) -> None: ...

    @abstractmethod
    def curve(self, points: Sequence[Point], stroke: Paint, width: float = 0.5,
              dash: Sequence[float] | None = None) -> None: ...

    @abstractmethod
    def shape(self, points: Sequence[Point], fill: Paint, stroke: Paint = None,
              width: float = 0.2) -> None: ...

    @abstractmethod
    def outline(self, rings: Outline, fill: Paint = None, stroke: Paint = None,
                width: float = 0.2) -> None: ...

    # -- zones de dessin: chacune vaut jusqu'au `unclip` qui lui repond

    @abstractmethod
    def clip_outline(self, rings: Outline) -> None: ...

    @abstractmethod
    def clip_circle(self, x: float, y: float, r: float) -> None: ...

    @abstractmethod
    def clip_rect(self, x: float, y: float, w: float, h: float, radius: float = 0.0) -> None: ...

    @abstractmethod
    def unclip(self) -> None: ...

    def clip(self, points: Sequence[Point]) -> None:
        self.clip_outline([(points, True)])

    def vertical(self, y0: float, y1: float, stops: Sequence[str | Color]) -> Gradient:
        return Gradient(y0, y1, tuple(tone(stop) for stop in stops))

    # -- texte

    @abstractmethod
    def width(self, text: str, size: float, **style) -> float: ...

    @abstractmethod
    def text(self, x: float, y: float, w: float, text: str, size: float, ink: Paint = "#000000",
             align: str = LEFT, shrink: bool = True, **style) -> None:
        """Une ligne, `y` en haut; le corps diminue si le texte est trop long."""

    @abstractmethod
    def halo(self, x: float, y: float, text: str, size: float, ink: Paint, halo: Paint,
             **style) -> None:
        """Texte cerne de la couleur du fond; `y` est la ligne de base."""

    def fitted(self, w: float, text: str, size: float, **style) -> float:
        """Corps qui fait tenir le texte dans `w`."""
        needed = self.width(text, size, **style)
        # 65 % au plus: en dessous, on abrege plutot que de rendre illisible.
        return size * max(w / needed * 0.99, 0.65) if needed > w else size

    def paragraph(self, x, y, w, text, size, ink="#000000", lines=4, leading=1.4, **style):
        """Texte coupe en lignes; rend la hauteur utilisee."""
        words, count = text.split(), 0
        while words and count < lines:
            take = 1
            while take < len(words) and self.width(" ".join(words[:take + 1]), size, **style) <= w:
                take += 1
            if count == lines - 1:
                take = len(words)
            self.text(x, y + count * size * leading, w, " ".join(words[:take]), size, ink,
                      shrink=False, **style)
            words, count = words[take:], count + 1
        return count * size * leading


# -- formes ----------------------------------------------------------------


def wave(y: float, height: float, length: float, phase: float = 0.0,
         x0: float = 0.0, x1: float = W) -> list[Point]:
    steps = int((x1 - x0) * 2)
    return [
        (x0 + (x1 - x0) * i / steps,
         y + height * math.sin((x1 - x0) * i / steps / length * math.tau + phase))
        for i in range(steps + 1)
    ]


def fish(c: Canvas, x: float, y: float, size: float, fill, flip: bool = False) -> None:
    """Petit poisson en silhouette, la tete a droite (a gauche si `flip`)."""
    way = -1 if flip else 1
    body = [
        (x + way * size * 0.5 * math.cos(t), y + size * 0.22 * math.sin(t))
        for t in (i / 40 * math.tau for i in range(40))
    ]
    c.shape(body, fill)
    c.shape([(x - way * size * 0.42, y), (x - way * size * 0.75, y - size * 0.22),
             (x - way * size * 0.66, y), (x - way * size * 0.75, y + size * 0.22)], fill)


def bubbles(c: Canvas, x: float, y: float, height: float, stroke, seed: int = 1,
            count: int = 9) -> None:
    rng = random.Random(seed)
    for index in range(count):
        t = index / count
        c.circle(x + rng.uniform(-2.5, 2.5), y - t * height, 0.4 + 1.1 * t * rng.random(),
                 None, stroke, 0.18)


def rays(c: Canvas, spots: Sequence[Point], top: float, bottom: float,
         water: tuple[float, float, Sequence[str]], strength: float) -> None:
    """Rais de lumiere qui s'effacent vers le bas.

    Les couleurs sont melangees d'avance au fond `water`: un degrade
    transparent sort en blanc plein dans le PDF.
    """
    y0, y1, stops = water
    shades = []
    for i in range(13):
        y = top + (bottom - top) * i / 12
        base = mix(stops, (y - y0) / (y1 - y0))
        shades.append(mix((base.name(), "#ffffff"), strength * (1 - i / 12)))
    for x, w in spots:
        c.shape([(x, top), (x + w, top), (x + w * 1.8 - 9, bottom), (x - 14, bottom)],
                c.vertical(top, bottom, shades))


def stars(rating: int) -> str:
    """Note sur cinq; rien tant que le plongeur n'en a pas donne."""
    if not rating:
        return ""
    return "★" * rating + "☆" * (5 - rating)


# -- donnees ---------------------------------------------------------------


class Data:
    """Une plongee prete a dessiner."""

    def __init__(self, summary: DiveSummary, dive: Dive, stats: DiveStats,
                 speed: bool = True, place: Point | None = None) -> None:
        self.summary, self.dive, self.stats = summary, dive, stats
        # Les polices choisies n'ont pas toutes la fleche.
        rows = [(label, value.replace("→", "–"))
                for label, value in sheet.parameters(summary, dive, self.stats)]
        self.keys, self.others = sheet.split_parameters(rows)
        self.title = sheet.title(summary)
        # Sans nom de site, le titre est deja le numero: inutile de le repeter.
        number = summary.number_text
        self.long_number = T("Plongée n° {number}").format(number=number)
        self.number, self.short_number = number, T("N° {number}").format(number=number)
        if self.title == self.long_number:
            self.number = self.short_number = self.long_number = ""
        self.buddy = T("Avec {buddy}").format(buddy=summary.buddy) if summary.buddy else ""
        self.notes = " ".join(sheet.notes(summary).split())
        self.lift = 0.0 if self.buddy or summary.rating else 6.5
        """Remontee des notes quand la ligne du binome est vide (mm)."""
        self.date = dates.long_date(summary.started_at)
        self.hour = f"{summary.started_at:%H:%M}"
        self.water = T("eau douce") if dive.salinity == "fresh" else T("eau de mer")
        self.samples = analytics.effective_samples(dive)
        self.temps = [s for s in self.samples if s.temperature is not None]
        self.cold = min((s.temperature for s in self.temps), default=0.0)
        self.warm = max((s.temperature for s in self.temps), default=1.0)
        self.bands = analytics.time_at_depth(self.samples, dive.sample_interval, 5.0)
        self.rates = [(t, max(r, 0.0)) for t, r in self.stats.ascent_series]
        self.show_speed = speed
        self.place = place
        """Latitude et longitude du site, quand on les connait."""


class Plot:
    """Passe du temps et de la profondeur aux millimetres de la page.

    Avec la vitesse de remontee, le bas du cadre lui est reserve: elle monte
    depuis l'axe du bas, la profondeur descend depuis la surface.
    """

    def __init__(self, d: Data, x: float, y: float, w: float, h: float) -> None:
        self.d, self.x, self.y, self.w, self.h = d, x, y, w, h
        # Une plongee saisie a la main n'a pas de profil: le cadre reste vide.
        self.shown = len(d.samples) > 1
        samples = d.samples if self.shown else []
        self.start = samples[0].time if samples else 0
        self.span = max(samples[-1].time - self.start, 1) if samples else 1
        self.deep = max([s.depth for s in samples], default=0.0) or 1.0
        self.speed = self.shown and d.show_speed and bool(d.rates)
        self.floor = self.deep * (1.32 if self.speed else 1.06)
        self.line = [(self.px(s.time), self.py(s.depth)) for s in samples]
        self.area = [(x, y), *self.line, (x + w, y)] if samples else []
        self.deepest = max(self.line, key=lambda point: point[1], default=(x, y))
        self.limit = analytics.LIMITS.ascent_limit
        fastest = max((rate for _, rate in d.rates), default=0.0)
        self.rate_top = max(math.ceil(fastest / self.limit), 2) * self.limit

    def px(self, time: float) -> float:
        return self.x + (time - self.start) / self.span * self.w

    def py(self, depth: float) -> float:
        return self.y + max(depth, 0.0) / self.floor * self.h

    def ry(self, rate: float) -> float:
        return self.y + self.h * (1 - 0.42 * rate / self.rate_top)

    def depths(self) -> list[float]:
        return [t for t in sheet.ticks(0, self.deep * 1.06) if t and self.shown]

    def minutes(self) -> list[float]:
        return [t for t in sheet.ticks(self.start / 60, (self.start + self.span) / 60, 6)
                if t and self.shown]

    def heat(self, temperature: float | None) -> float:
        """Temperature ramenee entre 0 (la plus froide) et 1."""
        if temperature is None:
            return 0.5
        return (temperature - self.d.cold) / max(self.d.warm - self.d.cold, 1.0)


def heat_curve(c: Canvas, plot: Plot, stops: Sequence[str], width: float = 0.8,
               halo=None) -> None:
    """Profondeur, dont la couleur donne la temperature."""
    if halo is not None:
        c.curve(plot.line, halo, width * 2.1)
    for a, b, sample in zip(plot.line, plot.line[1:], plot.d.samples):
        c.curve([a, b], mix(stops, plot.heat(sample.temperature)), width)


def speed_curve(c: Canvas, plot: Plot, tint, ink, alert, size: float = 2.3,
                **style) -> None:
    """Vitesse de remontee, sur l'axe de droite, avec la limite en tirets."""
    if not plot.speed:
        return
    right, base = plot.x + plot.w, plot.y + plot.h
    shift = analytics.LIMITS.rate_window / 2
    points = [(max(plot.px(t - shift), plot.x), plot.ry(rate)) for t, rate in plot.d.rates]
    wash = tone(tint)
    wash = wash._replace(alpha=wash.alpha * 0.28)
    c.shape([(points[0][0], base), *points, (points[-1][0], base)], wash)
    c.curve(points, tint, 0.35)
    c.line(plot.x, plot.ry(plot.limit), right, plot.ry(plot.limit), alert, 0.25, (1.2, 0.9))
    c.line(plot.x, base, right, base, tint, 0.2)
    for rate in (0.0, plot.limit, plot.rate_top):
        c.text(right + 1, plot.ry(rate) - size * 0.68, 9, f"{rate:g}", size,
               alert if rate == plot.limit else ink, **style)
    c.text(right + 1, plot.ry(plot.rate_top) - size * 2.1, 11, "m/min", size, ink, **style)


def legend(c: Canvas, plot: Plot, y: float, stops: Sequence[str], tint, ink,
           size: float = 2.3, **style) -> None:
    """Cle des courbes: degre de couleur pour la temperature, trait pour la vitesse."""
    x, d = plot.x, plot.d
    if not plot.shown:
        c.text(x, plot.y + plot.h / 2 - 2, plot.w, T("Aucun profil enregistré"), 3.2, ink,
               CENTER, **style)
        return
    if d.temps:
        digits = 0 if d.warm - d.cold >= 3 else 1
        cold, warm = f"{d.cold:.{digits}f} °C", f"{d.warm:.{digits}f} °C"
        c.text(x, y, 14, cold, size, ink, **style)
        x += c.width(cold, size, **style) + 1.2
        for i in range(40):
            c.rect(x + i * 0.5, y + size * 0.45, 0.55, 1.2, mix(stops, i / 39))
        c.text(x + 21.3, y, 14, warm, size, ink, **style)
    if plot.speed:
        name = T("vitesse de remontée")
        wide = c.width(name, size, **style)
        edge = plot.x + plot.w
        c.text(edge - wide - 0.3, y, wide + 1, name, size, ink, shrink=False, **style)
        c.line(edge - wide - 6, y + size * 0.72, edge - wide - 1.8, y + size * 0.72, tint, 0.45)


def depth_bars(c: Canvas, d: Data, x: float, y: float, w: float, h: float,
               paint: Callable[[float], object], ink, size: float = 2.3,
               radius: float = 0.0, **style) -> None:
    """Temps passe par tranche de 5 m, la surface en haut."""
    row = h / max(len(d.bands), 1)
    longest = max((seconds for _, seconds in d.bands), default=1)
    for index, (low, seconds) in enumerate(d.bands):
        top = y + index * row
        middle = top + row / 2 - size * 0.66
        c.text(x, middle, 10, f"{low:.0f}–{low + 5:.0f} m", size, ink, shrink=False, **style)
        long = (w - 20) * seconds / longest
        if seconds:
            c.rect(x + 11, top + row * 0.16, max(long, 0.6), row * 0.68,
                   paint(index / max(len(d.bands) - 1, 1)), radius=min(radius, row * 0.3))
        c.text(x + 12.2 + long, middle, 9, f"{seconds / 60:.0f} min", size, ink,
               shrink=False, **style)
