"""Ce que raconte le carnet: souvenirs, caps, binomes, sites et bilan d'une annee.

Tout se calcule depuis la liste des plongees, sans rien enregistrer. Les
entrainements (fosses, piscines) n'entrent dans aucun compte de plongees; ils
apparaissent a part chez les binomes et sur les sites.
"""

from __future__ import annotations

import datetime as _dt
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from . import dates, places
from .analytics import pretty_duration
from .i18n import T, count_label
from .storage import DiveSummary

MEMORY_DAYS = 3
"""Ecart accepte pour dire « il y a un an »."""
REMINDER_DAYS = 45
"""Delai avant une echeance a partir duquel on la rappelle."""
CAPS = (1, 10, 25, 50, 75, 100, 150, 200, 250, 300, 400, 500, 750, 1000)
DEPTH_CAPS = (20, 30, 40, 50, 60)
HOUR_CAPS = (10, 25, 50, 100, 200, 300, 500, 1000)

_NAMES = re.compile(r"\s*(?:[,;/&+\n]|\bet\b|\band\b)\s*", re.IGNORECASE)


def plain(text: str) -> str:
    """Sans accents, majuscules ni espaces en trop, pour comparer deux noms."""
    letters = unicodedata.normalize("NFKD", " ".join(text.split()).casefold())
    return "".join(letter for letter in letters if not unicodedata.combining(letter))


def names(buddy: str) -> list[str]:
    """`Maya, Léo et Sam` donne trois noms."""
    found: dict[str, str] = {}
    for name in _NAMES.split(buddy):
        if name.strip():
            found.setdefault(plain(name), name.strip())
    return list(found.values())


def _place(row: DiveSummary) -> str:
    return row.site or T("plongée n° {number}").format(number=row.number_text)


def _oldest_first(rows: Iterable[DiveSummary]) -> list[DiveSummary]:
    return sorted(rows, key=lambda row: row.started_at)


# -- binomes et sites --------------------------------------------------------


@dataclass
class Group:
    """Plongees faites avec une personne, ou sur un site."""

    name: str
    rows: list[DiveSummary] = field(default_factory=list)
    """De la plus recente a la plus ancienne, entrainements compris."""
    aliases: set[str] = field(default_factory=set)
    """Autres ecritures du meme nom, normalisees."""

    @property
    def dives(self) -> list[DiveSummary]:
        return [row for row in self.rows if not row.training]

    @property
    def count_text(self) -> str:
        dives, others = len(self.dives), len(self.rows) - len(self.dives)
        parts = []
        if dives or not others:
            parts.append(count_label(dives, "{count} plongée", "{count} plongées"))
        if others:
            parts.append(count_label(others, "{count} entraînement", "{count} entraînements"))
        return " · ".join(parts)

    @property
    def last(self) -> DiveSummary:
        return self.rows[0]

    @property
    def seconds(self) -> int:
        return sum(row.duration for row in self.rows)

    def places(self) -> list[tuple[str, int]]:
        return Counter(row.site for row in self.rows if row.site).most_common()

    def people(self) -> list[tuple[str, int]]:
        return [(group.name, len(group.rows)) for group in companions(self.rows)]


def _groups(pairs: Iterable[tuple[str, str, DiveSummary]]) -> list[Group]:
    """Reunit des triplets `(cle, nom, plongee)`; les groupes les plus fournis d'abord."""
    found: dict[str, Group] = {}
    for key, name, row in pairs:
        group = found.setdefault(key, Group(name))
        group.rows.append(row)
        group.aliases.add(plain(name))
    for group in found.values():
        group.rows.sort(key=lambda row: row.started_at, reverse=True)
    return sorted(
        found.values(), key=lambda group: (len(group.rows), group.last.started_at), reverse=True
    )


def companions(rows: Iterable[DiveSummary]) -> list[Group]:
    return _groups(
        (plain(name), name, row) for row in rows for name in names(row.buddy)
    )


def sites(rows: Iterable[DiveSummary]) -> list[Group]:
    """Deux noms places au meme endroit sont le meme site."""
    known = places.positions()

    def key(name: str) -> str:
        spot = known.get(" ".join(name.split()).casefold())
        return str(spot) if spot else plain(name)

    return _groups((key(row.site), row.site, row) for row in rows if row.site.strip())


def find(groups: Iterable[Group], name: str) -> Group | None:
    wanted = plain(name)
    return next((group for group in groups if wanted in group.aliases), None)


def _average(values: Iterable[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return sum(known) / len(known) if known else None


def seasons(group: Group) -> list[tuple[int, float | None, float | None, int]]:
    """Par mois deja plonge: `(mois, temperature au fond, visibilite, plongees)`."""
    months = sorted({row.started_at.month for row in group.rows})
    found = []
    for month in months:
        rows = [row for row in group.rows if row.started_at.month == month]
        found.append((
            month, _average(row.temp_min for row in rows),
            _average(row.visibility for row in rows), len(rows),
        ))
    return found


def group_facts(group: Group) -> list[tuple[str, str]]:
    """Resume d'un binome ou d'un site; ce qui n'est pas connu est omis."""
    deepest = max(row.max_depth for row in group.rows)
    visibility = _average(row.visibility for row in group.rows)
    colds = [row.temp_min for row in group.rows if row.temp_min is not None]
    facts = [
        (T("Plongées"), group.count_text),
        (T("Dernière sortie"), dates.short_date(group.last.started_at)),
        (T("Première sortie"), dates.short_date(group.rows[-1].started_at)),
        (T("Temps sous l'eau"), pretty_duration(group.seconds) if group.seconds else ""),
        (T("Plus profonde"), f"{deepest:.1f} m" if deepest else ""),
        (T("Température au fond"),
         " – ".join(dict.fromkeys(f"{value:.0f}" for value in (min(colds), max(colds)))) + " °C"
         if colds else ""),
        (T("Visibilité moyenne"), f"{visibility:.0f} m" if visibility is not None else ""),
    ]
    return [(label, value) for label, value in facts if value]


def month_rows(group: Group) -> list[tuple[str, str]]:
    """`("juillet", "18 °C · visibilité 9 m · 3 plongées")`."""
    return [
        (dates.month_name(month), " · ".join(part for part in (
            f"{cold:.0f} °C" if cold is not None else "",
            T("visibilité {value:.0f} m").format(value=sight) if sight is not None else "",
            count_label(count, "{count} sortie", "{count} sorties"),
        ) if part))
        for month, cold, sight, count in seasons(group)
    ]


# -- souvenirs et caps -------------------------------------------------------


@dataclass
class Memory:
    text: str
    row: DiveSummary


def memories(rows: Iterable[DiveSummary], today: _dt.date) -> list[Memory]:
    """Plongees faites a cette date, a quelques jours pres, les annees passees."""
    found: dict[int, tuple[int, DiveSummary]] = {}
    for row in rows:
        day = row.started_at.date()
        for years in (today.year - day.year, today.year - day.year + 1, today.year - day.year - 1):
            if years < 1:
                continue
            # Le 29 fevrier n'existe pas tous les ans.
            shifted = _dt.date(day.year + years, day.month, 1) + _dt.timedelta(days=day.day - 1)
            gap = abs((today - shifted).days)
            if gap <= MEMORY_DAYS and gap < found.get(years, (99, row))[0]:
                found[years] = (gap, row)
    return [
        Memory(
            count_label(years, "Il y a un an : {place}", "Il y a {count} ans : {place}", place=_place(row)),
            row,
        )
        for years, (_, row) in sorted(found.items())
    ]


@dataclass
class Milestone:
    title: str
    row: DiveSummary


def milestones(rows: Iterable[DiveSummary]) -> list[Milestone]:
    """Caps franchis, du plus recent au plus ancien."""
    found: list[Milestone] = []
    deepest, seconds, previous = 0.0, 0, 0
    hour_done = False
    for row in _oldest_first(row for row in rows if not row.training):
        caps = [cap for cap in CAPS if previous < cap <= row.number]
        if caps:
            # Un carnet repris au numero 30 n'a pas franchi 10 et 25 ce jour-la.
            if caps[-1] == row.number:
                found.append(Milestone(
                    T("Première plongée") if row.number == 1
                    else T("{number}e plongée").format(number=row.number), row))
            previous = row.number
        depths = [cap for cap in DEPTH_CAPS if deepest < cap <= row.max_depth]
        if depths:
            found.append(Milestone(
                T("Première fois sous {depth} m").format(depth=depths[-1]), row))
        deepest = max(deepest, row.max_depth)
        if row.duration >= 3600 and not hour_done:
            hour_done = True
            found.append(Milestone(T("Première plongée d'une heure"), row))
        hours = [cap for cap in HOUR_CAPS if seconds < cap * 3600 <= seconds + row.duration]
        if hours:
            found.append(Milestone(T("{hours} heures sous l'eau").format(hours=hours[-1]), row))
        seconds += row.duration
    return found[::-1]


def next_milestone(rows: Iterable[DiveSummary]) -> tuple[int, int] | None:
    """`(cap, plongees restantes)`."""
    done = max((row.number for row in rows if not row.training), default=0)
    cap = next((cap for cap in CAPS if cap > done), None)
    return (cap, cap - done) if cap and done else None


def next_text(rows: Iterable[DiveSummary]) -> str:
    found = next_milestone(rows)
    if found is None:
        return ""
    return count_label(
        found[1], "Plus qu'une plongée avant la {cap}e",
        "Plus que {count} plongées avant la {cap}e", cap=found[0])


# -- echeances ---------------------------------------------------------------


@dataclass
class Reminder:
    key: str
    text: str
    late: bool


def deadline_labels() -> dict[str, str]:
    return {
        "medical_until": T("Certificat médical"),
        "licence_until": T("Licence et assurance"),
        "gear_until": T("Révision du matériel"),
    }


def parse_day(text: str) -> _dt.date | None:
    try:
        return _dt.date.fromisoformat(text)
    except ValueError:
        return None


def deadline_text(until: _dt.date, today: _dt.date) -> str:
    days = (until - today).days
    when = dates.short_date(until)
    if days < 0:
        return T("date dépassée depuis le {date}").format(date=when)
    if days == 0:
        return T("c'est aujourd'hui")
    return count_label(days, "demain ({date})", "dans {count} jours ({date})", date=when)


def reminders(diver: dict[str, str], today: _dt.date) -> list[Reminder]:
    """Echeances proches ou depassees."""
    found = []
    for key, label in deadline_labels().items():
        until = parse_day(diver.get(key, ""))
        if until and (until - today).days <= REMINDER_DAYS:
            found.append(Reminder(key, T("{label} : {text}").format(
                label=label, text=deadline_text(until, today)), until < today))
    return found


# -- lestage ------------------------------------------------------------------


def weight_hint(rows: Iterable[DiveSummary], current: DiveSummary) -> str:
    """Le dernier lestage dans la meme eau, avec la meme combinaison si possible."""
    known = [
        row for row in rows
        if row.weight is not None and row.uid != current.uid and row.salinity == current.salinity
        and row.started_at < current.started_at
    ]
    same = [row for row in known if current.suit and plain(row.suit) == plain(current.suit)]
    row = max(same or known, key=lambda row: row.started_at, default=None)
    if row is None:
        return ""
    water = T("eau douce") if row.salinity == "fresh" else T("eau de mer")
    text = T("La dernière fois en {water} : {weight:g} kg").format(water=water, weight=row.weight)
    return f"{text}, {row.suit}" if row.suit else text


# -- formation ----------------------------------------------------------------


def exercises(rows: Iterable[DiveSummary]) -> list[DiveSummary]:
    """Plongees et fosses ou un exercice a ete valide, la plus recente d'abord."""
    return _oldest_first(row for row in rows if row.exercises)[::-1]


# -- bilan d'une annee --------------------------------------------------------


@dataclass
class Review:
    """Une annee de plongee, prete a afficher ou a dessiner."""

    year: int
    dives: int
    seconds: int
    months: list[int]
    """Plongees de janvier a decembre."""
    deepest: DiveSummary | None
    longest: DiveSummary | None
    coldest: DiveSummary | None
    places: list[tuple[str, int]]
    new_places: int
    people: list[tuple[str, int]]
    milestones: list[Milestone]

    @property
    def time_text(self) -> str:
        hours, rest = divmod(self.seconds, 3600)
        return f"{hours} h {rest // 60:02d}"

    def facts(self) -> list[tuple[str, str]]:
        facts = [
            (T("Plongées"), str(self.dives)),
            (T("Temps sous l'eau"), self.time_text if self.seconds else ""),
            (T("Plus profonde"),
             f"{self.deepest.max_depth:.1f} m · {_place(self.deepest)}" if self.deepest else ""),
            (T("Plus longue"),
             f"{pretty_duration(self.longest.duration)} · {_place(self.longest)}"
             if self.longest else ""),
            (T("Eau la plus froide"),
             f"{self.coldest.temp_min:.0f} °C · {_place(self.coldest)}" if self.coldest else ""),
            (T("Sites"), count_label(
                self.new_places, "{total}, dont {count} nouveau", "{total}, dont {count} nouveaux",
                total=len(self.places)) if self.new_places else str(len(self.places) or "")),
            (T("Binôme le plus fidèle"),
             f"{self.people[0][0]} ({self.people[0][1]})" if self.people else ""),
        ]
        return [(label, value) for label, value in facts if value]


def years(rows: Iterable[DiveSummary]) -> list[int]:
    return sorted({row.started_at.year for row in rows if not row.training}, reverse=True)


def review(rows: Iterable[DiveSummary], year: int) -> Review:
    everything = _oldest_first(row for row in rows if not row.training)
    mine = [row for row in everything if row.started_at.year == year]
    older = sites(row for row in everything if row.started_at.year < year)
    here = sites(mine)
    new = sum(find(older, group.name) is None for group in here)

    def best(value: Callable[[DiveSummary], float]) -> DiveSummary | None:
        return max((row for row in mine if value(row)), key=value, default=None)

    return Review(
        year=year, dives=len(mine), seconds=sum(row.duration for row in mine),
        months=[sum(row.started_at.month == month for row in mine) for month in range(1, 13)],
        deepest=best(lambda row: row.max_depth), longest=best(lambda row: row.duration),
        coldest=min((row for row in mine if row.temp_min is not None),
                    key=lambda row: row.temp_min or 0, default=None),
        places=[(group.name, len(group.rows)) for group in here], new_places=new,
        people=[(group.name, len(group.rows)) for group in companions(mine)],
        milestones=[item for item in milestones(everything) if item.row.started_at.year == year],
    )
