"""Textes qui decrivent une plongee, communs au bureau et au telephone."""

from __future__ import annotations

from dataclasses import dataclass

from . import analytics, dates
from .analytics import DiveStats, Overview, pretty_duration
from .i18n import T, count_label
from .models import Dive
from .storage import DiveSummary, TankSource


@dataclass(frozen=True)
class Card:
    """Une valeur mise en avant, avec une precision en petit."""

    key: str
    label: str
    value: str
    hint: str = ""
    tone: str = ""
    """`warn`, `good`, `muted` ou rien."""


def cards(summary: DiveSummary, dive: Dive, stats: DiveStats) -> list[Card]:
    """Les douze valeurs principales: six sur la plongee, six sur le gaz."""
    limits = analytics.LIMITS
    found: list[Card] = []

    def card(*values: str) -> None:
        found.append(Card(*values))

    # Sans profil, ce qui s'en deduit est inconnu, et non pas nul.
    followed = bool(dive.samples)
    card("max_depth", T("Prof. max"),
        f"{stats.max_depth:.1f} m" if stats.max_depth else "-",
        T("atteinte à {pretty_duration}").format(pretty_duration=pretty_duration(stats.time_to_max_depth))
        if followed else "",
    )
    card("duration", T("Durée"),
        pretty_duration(stats.duration) if stats.duration else "-",
        T("fond {pretty_duration}").format(pretty_duration=pretty_duration(stats.bottom_time)) if stats.bottom_time else "",
    )
    average = stats.avg_depth or dive.avg_depth
    card("avg_depth", T("Prof. moy"), f"{average:.1f} m" if average else "-",
        T("médiane {median_depth:.1f} m").format(median_depth=stats.median_depth) if followed else "",
    )
    coldest = stats.temp_min if stats.temp_min is not None else summary.temp_min
    card("temp", T("Temp. min"), f"{coldest:.1f} °C" if coldest is not None else "-",
        T("max {temp_max:.1f} °C").format(temp_max=stats.temp_max) if stats.temp_max is not None else "",
    )
    card("ascent", T("Remontée max"),
        T("{ascent_rate_max:.1f} m/min").format(ascent_rate_max=stats.ascent_rate_max)
        if followed else "-",
        "" if not followed else T("{duration} au-delà de {limit:.0f} m/min").format(
            duration=pretty_duration(stats.fast_ascent_seconds),
            limit=limits.ascent_limit,
        )
        if stats.fast_ascent_seconds
        else T("dans la limite"),
        "" if not followed else "warn" if stats.ascent_rate_max > limits.ascent_limit else "good",
    )
    card("safety", T("Palier 3-6 m"),
        pretty_duration(stats.safety_stop_seconds)
        if stats.safety_stop_seconds
        else T("aucun") if followed else "-",
        "",
        "good" if stats.safety_stop_seconds >= 180 else "muted",
    )

    card("gas", T("Mélange"),
        dive.gas_label,
        T("{gas_switches} changement(s)").format(gas_switches=stats.gas_switches) if stats.gas_switches else "",
    )
    card("ppo2", T("ppO2 max"),
        T("{max_ppo2:.2f} bar").format(max_ppo2=stats.max_ppo2) if stats.max_ppo2 else "-",
        T("{duration} au-delà de {limit:g} bar").format(
            duration=pretty_duration(stats.mod_exceeded_seconds),
            limit=limits.ppo2_warn,
        )
        if stats.mod_exceeded_seconds
        else "",
        "warn" if stats.max_ppo2 > limits.ppo2_warn else "good",
    )
    card("cns", T("CNS"), f"{stats.cns:.1f} %" if stats.cns else "-")
    card("otu", T("OTU"), f"{stats.otu:.0f}" if stats.otu else "-")
    card("ead", T("Prof. équiv. air"), f"{stats.ead_max:.1f} m" if stats.ead_max is not None else "-"
    )
    measured = summary.tank_source in (TankSource.USER.value, TankSource.DEVICE.value)
    if stats.sac and summary.tank_source == TankSource.DEVICE.value:
        sac_hint = T("{used:.0f} L, pressions mesurées").format(used=stats.gas_used)
    elif stats.sac and measured:
        sac_hint = T("{used:.0f} L consommés").format(used=stats.gas_used)
    else:
        sac_hint = T("bloc à renseigner") if summary.pressures_known else T("pression inconnue")
    card("sac", T("Conso."),
        T("{sac:.1f} L/min").format(sac=stats.sac) if stats.sac else "-",
        sac_hint,
        "" if measured else "muted",
    )
    return found


def profile_rows(dive: Dive, stats: DiveStats) -> list[tuple[str, str]]:
    return [
        (T("Début"), dates.long_datetime(dive.datetime)),
        (T("Fin"), f"{dive.end_datetime:%H:%M}"),
        (T("Durée"), pretty_duration(dive.duration)),
        (T("Mode"), dive.mode.label),
        (T("Profondeur max (entête)"), f"{dive.max_depth:.1f} m"),
        (T("Profondeur max (profil)"), f"{stats.max_depth:.1f} m"),
        (
            T("Profondeur moyenne (entête)"),
            f"{dive.avg_depth:.1f} m" if dive.avg_depth is not None else "-",
        ),
        (T("Profondeur moyenne (profil)"), f"{stats.avg_depth:.1f} m"),
        (T("Profondeur médiane"), f"{stats.median_depth:.1f} m"),
        (T("Temps au fond (> 80 % du max)"), pretty_duration(stats.bottom_time)),
        (T("Temps pour atteindre le fond"), pretty_duration(stats.time_to_max_depth)),
        (T("Durée de la remontée"), pretty_duration(stats.ascent_duration)),
        (T("Palier 3-6 m"), pretty_duration(stats.safety_stop_seconds)),
        (T("Vitesse de descente max"), T("{descent_rate_max:.1f} m/min").format(descent_rate_max=stats.descent_rate_max)),
        (T("Vitesse de descente moyenne"), T("{descent_rate_avg:.1f} m/min").format(descent_rate_avg=stats.descent_rate_avg)),
        (T("Vitesse de remontée max"), T("{ascent_rate_max:.1f} m/min").format(ascent_rate_max=stats.ascent_rate_max)),
        (T("Vitesse de remontée moyenne"), T("{ascent_rate_avg:.1f} m/min").format(ascent_rate_avg=stats.ascent_rate_avg)),
        (
            T("Temps en remontée trop rapide"),
            pretty_duration(stats.fast_ascent_seconds),
        ),
        (T("Cumul descendu"), f"{stats.total_descent:.0f} m"),
        (T("Cumul remonté"), f"{stats.total_ascent:.0f} m"),
        (T("Aller-retours verticaux (> 4 m)"), str(stats.yoyo_count)),
        (T("Intégrale profondeur-temps"), T("{depth_profile_area:.0f} m.min").format(depth_profile_area=stats.depth_profile_area)),
        (
            T("Température"),
            T("{temp_min:.1f} à {temp_max:.1f} °C (moyenne {temp_avg:.1f} °C)").format(temp_min=stats.temp_min, temp_max=stats.temp_max, temp_avg=stats.temp_avg)
            if stats.temp_avg is not None
            else "-",
        ),
        (
            T("Température au plus profond"),
            f"{stats.temp_at_max_depth:.1f} °C"
            if stats.temp_at_max_depth is not None
            else "-",
        ),
        (
            T("Thermocline"),
            T("vers {thermocline_depth:.1f} m").format(thermocline_depth=stats.thermocline_depth)
            if stats.thermocline_depth
            else T("non marquée"),
        ),
    ]


def gas_rows(
    summary: DiveSummary, dive: Dive, stats: DiveStats, gradient_factor: int
) -> list[tuple[str, str]]:
    limits = analytics.LIMITS
    rows: list[tuple[str, str]] = []
    for index, mix in enumerate(dive.gasmixes, start=1):
        rows.append(
            (
                T("Mélange {index}").format(index=index),
                T("{label} — MOD 1,4 : {mod_1_4:.1f} m · MOD 1,6 : {mod_1_6:.1f} m").format(label=mix.label, mod_1_4=mix.mod_1_4, mod_1_6=mix.mod_1_6),
            )
        )
    rows += [
        (T("Changements de gaz"), str(stats.gas_switches)),
        (T("ppO2 minimale"), T("{min_ppo2:.2f} bar").format(min_ppo2=stats.min_ppo2) if stats.min_ppo2 else "-"),
        (T("ppO2 maximale"), T("{max_ppo2:.2f} bar").format(max_ppo2=stats.max_ppo2) if stats.max_ppo2 else "-"),
        (
            T("Temps au-delà de {limit:g} bar").format(limit=limits.ppo2_warn),
            pretty_duration(stats.mod_exceeded_seconds),
        ),
        (
            T("Temps au-delà de {limit:g} bar").format(limit=limits.ppo2_max),
            pretty_duration(stats.mod_critical_seconds),
        ),
        (T("Charge CNS"), f"{stats.cns:.1f} %"),
        (T("OTU"), f"{stats.otu:.0f}"),
        (
            T("Profondeur équivalente air max"),
            f"{stats.ead_max:.1f} m" if stats.ead_max is not None else "-",
        ),
        (T("Pression atmosphérique"), T("{atmospheric:.3f} bar").format(atmospheric=dive.atmospheric) if dive.atmospheric is not None else "-"),
        (T("Eau"), T("douce") if dive.salinity == "fresh" else T("mer")),
    ]
    if summary.tank_volume:
        suffix = {
            TankSource.USER.value: "",
            TankSource.DEVICE.value: T(" (mesuré par l'ordinateur)"),
        }.get(summary.tank_source, T(" (valeur par défaut)"))
        rows += [
            (T("Bloc"), f"{summary.tank_volume:.1f} L{suffix}"),
            (
                T("Pressions"),
                summary.pressure_label,
            ),
            (T("Gaz consommé"), f"{stats.gas_used:.0f} L" if stats.gas_used else "-"),
            (T("Consommation (SAC)"), T("{sac:.1f} L/min").format(sac=stats.sac) if stats.sac else "-"),
        ]
    profile = stats.deco
    rows += [
        (T("— Modèle ZH-L16C —"), T("facteur de gradient {value} %").format(value=gradient_factor)),
        (T("Sursaturation maximale"), T("{max_loading:.1f} % de la M-value").format(max_loading=profile.max_loading)),
        (
            T("Compartiment directeur"),
            T("n° {index} ({halflife:g} min)").format(
                index=profile.leading_compartment + 1,
                halflife=profile.leading_halflife,
            ),
        ),
        (
            T("Plafond théorique max"),
            f"{profile.max_ceiling:.1f} m" if profile.max_ceiling else T("aucun"),
        ),
        (T("Temps avec plafond"), pretty_duration(profile.deco_seconds)),
        (
            T("Désaturation estimée"),
            T("{pretty_duration} (retour à 2 % de l'équilibre)").format(pretty_duration=pretty_duration(profile.desaturation_minutes * 60))
            if profile.desaturation_minutes
            else "-",
        ),
    ]
    return rows


def conditions_rows(summary: DiveSummary) -> list[tuple[str, str]]:
    """Conditions notees par le plongeur; ce qui n'est pas connu est omis."""
    rows = [
        (T("Visibilité"), f"{summary.visibility:g} m" if summary.visibility is not None else ""),
        (T("Courant"), summary.drift_label),
        (T("Lestage"), f"{summary.weight:g} kg" if summary.weight is not None else ""),
        (T("Combinaison"), summary.suit),
        (T("Vu sous l'eau"), summary.species),
        (T("Exercices validés"), summary.exercises),
    ]
    return [(label, value) for label, value in rows if value]


def device_rows(summary: DiveSummary, dive: Dive) -> list[tuple[str, str]]:
    return [
        (T("Ordinateur"), dive.device_model),
        (T("Numéro de série"), dive.device_serial),
        (T("Intervalle d'échantillonnage"), f"{dive.sample_interval} s"),
        (T("Échantillons enregistrés"), str(len(dive.samples))),
        (T("Échantillons utiles"), str(len(analytics.effective_samples(dive)))),
        (
            T("Unités de l'ordinateur"),
            T("métriques") if dive.units_metric else T("impériales"),
        ),
        (T("Réglages (brut)"), f"0x{dive.settings:04X}"),
        (T("Empreinte matérielle"), dive.fingerprint),
        (T("Identifiant interne"), summary.uid),
        (T("Taille de l'enregistrement"), T("{len} octets").format(len=len(dive.raw))),
        (T("Note"), f"{summary.rating} / 5" if summary.rating else "-"),
        (T("Binôme"), summary.buddy or "-"),
    ]


def records_rows(
    overview: Overview, rows: list[DiveSummary]
) -> list[tuple[str, str]]:
    def describe(summary: DiveSummary | None, value: str) -> str:
        if summary is None:
            return "-"
        place = summary.site or T("plongée n° {number}").format(number=summary.number_text)
        return f"{value} · {place} · {summary.started_at:%d/%m/%Y}"

    ordered = sorted(rows, key=lambda s: s.started_at)
    gaps: list[tuple[int, DiveSummary]] = []
    for previous, current in zip(ordered, ordered[1:]):
        gap = analytics.surface_interval(previous, current)
        if gap is not None and gap < 6 * 3600:
            gaps.append((gap, current))

    out = [
        (
            T("Plus profonde"),
            describe(overview.deepest, overview.deepest.depth_label)
            if overview.deepest
            else "-",
        ),
        (
            T("Plus longue"),
            describe(overview.longest, overview.longest.duration_label)
            if overview.longest
            else "-",
        ),
        (
            T("Eau la plus froide"),
            describe(
                overview.coldest,
                f"{overview.coldest.temp_min:.1f} °C"
                if overview.coldest and overview.coldest.temp_min is not None
                else "-",
            ),
        ),
        (
            T("Eau la plus chaude"),
            describe(
                overview.warmest,
                f"{overview.warmest.temp_max:.1f} °C"
                if overview.warmest and overview.warmest.temp_max is not None
                else "-",
            ),
        ),
        (
            T("Première plongée"),
            dates.long_date(overview.first.started_at) if overview.first else "-",
        ),
        (
            T("Dernière plongée"),
            dates.long_date(overview.last.started_at) if overview.last else "-",
        ),
        (T("Profondeur maximale moyenne"), f"{overview.avg_max_depth:.1f} m"),
        (T("Cumul des profondeurs max"), f"{overview.total_descent:.0f} m"),
        (T("Temps immergé total"), overview.total_duration_label),
        (T("Durée moyenne"), pretty_duration(overview.avg_duration)),
        (T("Jours consécutifs (record)"), str(overview.longest_streak)),
        (
            T("Journée la plus chargée"),
            count_label(
                overview.busiest_day[1],
                "{count} plongée le {date:%d/%m/%Y}",
                "{count} plongées le {date:%d/%m/%Y}",
                date=overview.busiest_day[0],
            )
            if overview.busiest_day
            else "-",
        ),
        (T("Modes utilisés"), ", ".join(f"{m} ({n})" for m, n in overview.modes)),
        (T("Mélanges utilisés"), ", ".join(f"{g} ({n})" for g, n in overview.gases)),
        (
            T("Plongées successives"),
            T("{len} avec moins de 6 h d'intervalle").format(len=len(gaps))
            + (
                T(" · plus court : {pretty_duration}").format(pretty_duration=pretty_duration(min((g for g, _ in gaps))))
                if gaps
                else ""
            ),
        ),
    ]
    if overview.per_year:
        out.append(
            (
                T("Par année"),
                ", ".join(f"{year} : {count}" for year, count in overview.per_year),
            )
        )
    if overview.per_site:
        out.append(
            (
                T("Sites les plus plongés"),
                ", ".join(
                    f"{site} ({count})" for site, count in overview.per_site[:5]
                ),
            )
        )
    return out
