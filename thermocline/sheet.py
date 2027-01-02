"""Contenu de la fiche imprimee d'une plongee, sans dependre de Qt.

Le dessin est dans `ui/printing.py`; ici on choisit ce qui merite de figurer
sur une petite page et comment graduer les axes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .analytics import DiveStats, pretty_duration
from .i18n import T
from .models import Dive
from .storage import DiveSummary, TankSource

#: Feuilles de papier, en millimetres (largeur, hauteur).
PAPER_SIZES: dict[str, tuple[float, float]] = {
    "A6": (105.0, 148.0),
    "A5": (148.0, 210.0),
    "A4": (210.0, 297.0),
}

#: Formats de fiche. `A5R` est un A5 un peu reduit: il se glisse dans une
#: pochette ou un carnet A5, et tient par deux sur une feuille A4.
FICHE_SIZES: dict[str, tuple[float, float]] = {
    "A6": PAPER_SIZES["A6"],
    "A5R": (132.0, 190.0),
    "A5": PAPER_SIZES["A5"],
    "A4": PAPER_SIZES["A4"],
}
DEFAULT_FICHE = "A5R"
MAX_ROWS = 12
"""Valeurs qui tiennent sur une fiche."""


#: Designs de fiche: le classique en noir et blanc, puis ceux de `sheets/`.
DESIGNS = ("classique", "aquarelle", "lagon", "abysses", "retro", "maree", "grandbleu")
DEFAULT_DESIGN = "aquarelle"


@dataclass(frozen=True)
class Look:
    """Apparence choisie dans la boite d'impression."""

    design: str = "classique"
    speed: bool = True
    """Vitesse de remontee sous le profil."""
    map: bool = True
    """Globe et carte, quand la position du site est connue."""

    @property
    def colored(self) -> bool:
        return self.design != "classique"


def design_name(name: str) -> str:
    """Design demande, ou celui par defaut si le reglage est inconnu."""
    return name if name in DESIGNS else DEFAULT_DESIGN


def fiche_name(name: str) -> str:
    """Format demande, ou celui par defaut si le reglage est inconnu."""
    return name if name in FICHE_SIZES else DEFAULT_FICHE


def fiche_label(name: str) -> str:
    """`A5 réduit (13,2 × 19 cm)`: ce qu'affiche la liste des formats."""
    width, height = (f"{side / 10:g}" for side in FICHE_SIZES[name])
    title = T("A5 réduit") if name == "A5R" else name
    return f"{title}  ({width} × {height} cm)"


def tiling(fiche: str, paper: str) -> tuple[int, int, bool]:
    """Colonnes, rangees et orientation paysage pour remplir une feuille.

    A6 sur A4 donne quatre fiches, A5 sur A4 deux, a leur vraie taille.
    """
    width, height = FICHE_SIZES[fiche]
    short, long = PAPER_SIZES[paper]
    portrait = (int(short // width), int(long // height))
    landscape = (int(long // width), int(short // height))
    if landscape[0] * landscape[1] > portrait[0] * portrait[1]:
        return (*landscape, True)
    return (*portrait, False)


def papers_for(fiche: str) -> list[tuple[str, int]]:
    """Feuilles possibles pour un format de fiche, et fiches par feuille."""
    # Un format maison n'existe pas en papier: il faut le decouper.
    found = [(fiche, 1)] if fiche in PAPER_SIZES else []
    for paper in PAPER_SIZES:
        columns, rows, _ = tiling(fiche, paper)
        if paper != fiche and columns * rows > 1:
            found.append((paper, columns * rows))
    return found


def title(summary: DiveSummary) -> str:
    if summary.training and not summary.site:
        return T("Entraînement")
    return summary.site or T("Plongée n° {number}").format(
        number=summary.number_text
    )


def parameters(
    summary: DiveSummary, dive: Dive, stats: DiveStats
) -> list[tuple[str, str]]:
    """Couples `(libelle, valeur)`; ce qui n'est pas connu est omis.

    Le bloc suppose par defaut n'est pas imprime: sur le papier, rien ne
    distinguerait plus une hypothese d'une mesure.
    """
    end = summary.ended_at
    average = stats.avg_depth or summary.avg_depth
    low = stats.temp_min if stats.temp_min is not None else summary.temp_min
    high = stats.temp_max if stats.temp_max is not None else summary.temp_max

    rows: list[tuple[str, str]] = [
        (T("Prof. max"), f"{stats.max_depth:.1f} m" if stats.max_depth else "-"),
        (T("Durée"), pretty_duration(stats.duration) if stats.duration else "-"),
    ]
    if average:
        rows.append((T("Prof. moy"), f"{average:.1f} m"))
    if low is not None:
        rows.append((T("Temp. min"), f"{low:.1f} °C"))
    if high is not None:
        rows.append((T("Temp. max"), f"{high:.1f} °C"))
    if stats.duration:
        rows.append((T("Heures"), f"{summary.started_at:%H:%M} – {end:%H:%M}"))
    if dive.gasmixes:
        rows.append((T("Mélange"), dive.gas_label))
    if stats.max_ppo2:
        rows.append((T("ppO2 max"), T("{max_ppo2:.2f} bar").format(max_ppo2=stats.max_ppo2)))
    if dive.samples:
        rows.append((
            T("Remontée max"),
            T("{ascent_rate_max:.1f} m/min").format(ascent_rate_max=stats.ascent_rate_max),
        ))
        rows.append((
            T("Palier 3-6 m"),
            pretty_duration(stats.safety_stop_seconds)
            if stats.safety_stop_seconds
            else T("aucun"),
        ))
    if summary.tank_source in (TankSource.USER.value, TankSource.DEVICE.value):
        if summary.pressure_start > summary.pressure_end > 0:
            rows.append((T("Pression"), summary.pressure_label))
        if stats.sac:
            rows.append((T("Conso."), T("{sac:.1f} L/min").format(sac=stats.sac)))
    if summary.visibility is not None:
        rows.append((T("Visibilité"), f"{summary.visibility:g} m"))
    if summary.drift:
        rows.append((T("Courant"), summary.drift_label))
    if summary.weight is not None:
        rows.append((T("Lestage"), f"{summary.weight:g} kg"))
    if summary.suit:
        rows.append((T("Combinaison"), summary.suit))
    # La page a douze places: ce qui s'y lit le moins laisse la sienne.
    for label in (T("ppO2 max"), T("Temp. max"), T("Mélange"), T("Palier 3-6 m")):
        if len(rows) > MAX_ROWS:
            rows = [row for row in rows if row[0] != label]
    return rows


def notes(summary: DiveSummary) -> str:
    """Commentaire imprime, suivi de ce que le plongeur a vu et valide."""
    parts = [summary.notes.strip()]
    if summary.species:
        parts.append(T("Vu : {species}").format(species=summary.species))
    if summary.exercises:
        parts.append(T("Exercices : {exercises}").format(exercises=summary.exercises))
    return "\n".join(part for part in parts if part)


def split_parameters(
    rows: list[tuple[str, str]],
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Separe les trois valeurs imprimees en grand du reste."""
    keys = (T("Prof. max"), T("Durée"), T("Temp. min"))
    return [r for r in rows if r[0] in keys], [r for r in rows if r[0] not in keys]


def ticks(low: float, high: float, target: int = 5) -> list[float]:
    """Graduations rondes (pas de 1, 2, 5 × 10^n) comprises dans [low, high]."""
    span = high - low
    if span <= 0 or target < 1:
        return [low]
    raw = span / target
    power = 10.0 ** math.floor(math.log10(raw))
    step = next((m * power for m in (1, 2, 5) if m * power >= raw), 10 * power)
    first = math.ceil(low / step - 1e-9)
    last = math.floor(high / step + 1e-9)
    return [round(index * step, 6) for index in range(first, last + 1)]


def peaks(
    series: list[tuple[float, float]], floor: float, spacing: float
) -> list[tuple[float, float]]:
    """Maximums locaux d'au moins `floor`, a annoter sur une courbe.

    Un maximum compte si la courbe redescend ensuite de la moitie de `floor`:
    une simple ondulation n'en est pas un. Deux pics a moins de `spacing` se
    chevaucheraient: le plus haut l'emporte.
    """
    drop = floor / 2
    found: list[tuple[float, float]] = []
    top: tuple[float, float] | None = None
    low = 0.0
    for point in series:
        value = point[1]
        if top is None:
            low = min(low, value)
            if value - low >= drop:
                top = point
        elif value > top[1]:
            top = point
        elif top[1] - value >= drop:
            found.append(top)
            top, low = None, value
    if top is not None:
        found.append(top)
    found = [peak for peak in found if peak[1] >= floor]
    kept: list[tuple[float, float]] = []
    for peak in sorted(found, key=lambda peak: -peak[1]):
        if all(abs(peak[0] - other[0]) >= spacing for other in kept):
            kept.append(peak)
    return sorted(kept)
