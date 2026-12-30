"""Un taux, un taux réel ou un écart de crédit en détail (R89-4b).

Logique pure, sans réseau : la route `/macro/us/series/{clé}/detail` lit FRED
et passe ici des historiques déjà parsés. Mesures et décisions :
`docs/phase0/detail-serie-niveau.md` (R89-4, critères C0 à C7).

Ce n'est PAS `market_detail.compute` : ce moteur sert des PRIX (rendement
mensuel, baisse depuis le plus haut). Un taux est un NIVEAU — 5 % → 5,5 %
n'est pas « +10 % », c'est « +0,5 point », et la baisse d'un taux depuis son
plus haut ne décrit la perte de personne. Ce que la Phase 0 a tranché :

- **C1** : 13 séries sur 37 passent à zéro ou dessous ; toute variation de la
  famille se sert donc en POINTS, même pour celles qui n'y passent pas, pour
  qu'un écran ne mélange pas deux unités.
- **C2** : 13 séries sur 26 de vingt ans et plus ont un rang du jour qui
  change de plus de 25 points de centile selon la fenêtre (le 10 ans : 46,7ᵉ
  depuis 1962, 98,8ᵉ sur dix ans). Les DEUX rangs se servent, fenêtre nommée.
- **C3** : sur les deux écarts de courbe, les épisodes sous zéro se fusionnent
  à 20 séances (10 ans - 2 ans : 44 suites naïves, 14 épisodes), et chaque
  épisode d'au moins 20 séances porte le premier début de récession NBER qui
  le suit. Un fait daté du passé : ni moyenne des délais, ni extrapolation.
- **C4** : les moyennes mensuelles `GS10`, `AAA`, `BAA` collent à la moyenne
  des séances à 0,02 point sur 100 % des mois communs ; elles prolongent
  l'historique AVANT le premier jour quotidien, dans un bloc séparé.
- **C5** : le 10 ans moins l'inflation sur un an est à 0,65 point médian du
  taux réel des TIPS : bloc à part, nommé « calcul », jamais « taux réel ».
- **C6** : à la semaine pour une quotidienne, 70 074 octets au plus lourd.

R89-5b étend la vue aux 40 « autres séries » (liquidité, cycle hors NBER,
stress, profits, incertitude), mesurées par `docs/phase0/detail-serie-niveau-autres.md`
(R89-5, critères C0 à C6). Trois changements, et seulement pour elles :

- **C1** : la variation se sert dans l'UNITÉ DE LA SÉRIE (personnes, dollars,
  points d'indice ; en points pour une série `rate_like`), et en % à côté
  seulement si toute l'histoire est strictement positive — 3 séries sur 32
  touchent zéro (ON RRP, dette souveraine, réglementation financière).
- **C2** : 4 séries sur 41 seulement changent de plus de 25 points de centile
  selon la fenêtre : UN seul rang, sur tout l'historique. Et aucun pour les
  7 séries de tendance (au 90ᵉ centile 8 fins d'année sur 10 ou plus).
- **C3** : 7 séries sur 11 sont révisées au-delà de 0,25 fois la variation
  d'une période (emplois : 4,41) ; leur vue sert la date de première
  publication de la dernière valeur et la révision mesurée.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.services import unit_labels
from app.services.macro_extended import GROUPS, SeriesSpec

Rows = list[tuple[date, float]]

SOURCE = "fred"

#: Les 37 clés mesurées par R89-4 : des taux, servis avec deux rangs.
RATES_PANEL: tuple[str, ...] = (*GROUPS["rates"], *GROUPS["real_rates"], *GROUPS["credit"])

#: Les 40 clés de R89-5 : tout le registre hors taux, hors matières premières
#: (des PRIX, servis par `markets_commodity_detail`) et hors indicateur NBER —
#: un 0/1 dont le « rang centile » (72ᵉ) ne dit rien ; sa vue est la liste des
#: récessions datées, que les épisodes des écarts de courbe servent déjà.
LEVEL_GROUPS: tuple[str, ...] = (
    "liquidity", "cycle", "stress", "profits", "uncertainty", "uncertainty_topics",
)
NOT_A_LEVEL: frozenset[str] = frozenset({"NBER_RECESSION"})
LEVELS_PANEL: tuple[str, ...] = tuple(
    k for g in LEVEL_GROUPS for k in GROUPS[g] if k not in NOT_A_LEVEL
)

PANEL: tuple[str, ...] = (*RATES_PANEL, *LEVELS_PANEL)

#: C1 — l'unité d'une variation d'un TAUX, dérivée et non recopiée. Les autres
#: séries passent par `unit_labels.difference_unit(spec.unit)`, qui rend la
#: même chose pour un taux.
CHANGE_UNIT = unit_labels.difference_unit("percent")
CHANGES_MONTHS: dict[str, int] = {"1m": 1, "3m": 3, "1y": 12, "5y": 60, "10y": 120}

#: C1 de R89-5 — pourquoi une série n'a pas de variation en %.
PCT_RATE_LIKE = "rate_like"
PCT_NOT_STRICTLY_POSITIVE = "history_not_strictly_positive"

#: C2 — la fenêtre courte du second rang (taux seulement).
RECENT_WINDOW_MONTHS = 120

#: C2b de R89-5 — au 90ᵉ centile de leur passé 8 fins d'année sur 10 ou plus
#: (2016-2025, mesuré le 2026-12-30). Liste mesurée, pas règle recalculée : le
#: rang d'une fin d'année dépend de l'histoire connue à cette date.
TREND_SERIES: frozenset[str] = frozenset({
    "NONFARM_PAYROLLS", "INDUSTRIAL_PRODUCTION", "CORPORATE_PROFITS_AFTER_TAX",
    "CORPORATE_PROFITS_ADJUSTED", "POLICY_UNCERTAINTY_NEWS",
    "GLOBAL_UNCERTAINTY_GDP", "GLOBAL_UNCERTAINTY_PPP",
})
RANK_RULE_TWO = "two_windows"
RANK_RULE_FULL = "full_history"
RANK_RULE_NONE = "trend_series"
RANK_NOTES: dict[str, str] = {
    RANK_RULE_TWO: (
        "Deux rangs, depuis l'origine et sur dix ans : sur les taux, 13 séries "
        "sur 26 de vingt ans et plus changent de plus de 25 points de centile "
        "selon la fenêtre (mesuré le 2026-12-30)."
    ),
    RANK_RULE_FULL: (
        "Un seul rang, sur tout l'historique : 4 séries sur 41 seulement "
        "changent de plus de 25 points de centile selon la fenêtre (mesuré le "
        "2026-12-30). Un rang dit où est la valeur dans son passé, pas ce "
        "qu'elle annonce."
    ),
    RANK_RULE_NONE: (
        "Aucun rang : série de tendance, au-dessus de 90 % de son passé à 8 "
        "fins d'année sur 10 ou plus de 2016 à 2025 (mesuré le 2026-12-30). "
        "Son rang dirait seulement qu'elle a grandi ; les variations et le "
        "plus haut daté restent servis."
    ),
}

#: C3 de R89-5 — révisions mesurées dans ALFRED, valeurs datées de 2025, entre
#: le millésime du 2025-12-30 et celui du 2026-12-29. `ratio` = révision
#: médiane / variation médiane d'une période (2015-2025), en valeur absolue,
#: dans l'unité de la série. Seules les séries au-delà de 0,25.
REVISION_VINTAGES: tuple[str, str] = ("2025-12-30", "2026-12-29")
REVISIONS_MEASURED: dict[str, dict[str, Any]] = {
    "NONFARM_PAYROLLS": {"compared": 11, "changed": 11, "median_abs_revision": 961.0,
                         "median_abs_step": 218.0, "ratio": 4.41,
                         "max_abs_revision": {"date": "2025-11-01", "value": 1103.0}},
    "CAPACITY_UTILIZATION": {"compared": 11, "changed": 11, "median_abs_revision": 0.9316,
                             "median_abs_step": 0.3312, "ratio": 2.81,
                             "max_abs_revision": {"date": "2025-01-01", "value": 1.3033}},
    "JOB_OPENINGS": {"compared": 10, "changed": 10, "median_abs_revision": 302.5,
                     "median_abs_step": 250.0, "ratio": 1.21,
                     "max_abs_revision": {"date": "2025-10-01", "value": 500.0}},
    "INDUSTRIAL_PRODUCTION": {"compared": 11, "changed": 11, "median_abs_revision": 0.4427,
                              "median_abs_step": 0.3939, "ratio": 1.12,
                              "max_abs_revision": {"date": "2025-11-01", "value": 1.3524}},
    "QUITS_RATE": {"compared": 10, "changed": 6, "median_abs_revision": 0.1,
                   "median_abs_step": 0.1, "ratio": 1.0,
                   "max_abs_revision": {"date": "2025-03-01", "value": 0.1}},
    "CORPORATE_PROFITS_ADJUSTED": {"compared": 3, "changed": 3, "median_abs_revision": 22.144,
                                   "median_abs_step": 55.626, "ratio": 0.4,
                                   "max_abs_revision": {"date": "2025-01-01", "value": 27.017}},
    "CORPORATE_PROFITS_AFTER_TAX": {"compared": 3, "changed": 3, "median_abs_revision": 23.945,
                                    "median_abs_step": 75.496, "ratio": 0.32,
                                    "max_abs_revision": {"date": "2025-04-01", "value": 24.544}},
}
REVISIONS_NOTE = (
    "Valeurs récentes révisables : sur les valeurs datées de 2025, la révision "
    "médiane entre le millésime du 2025-12-30 et celui du 2026-12-29 vaut "
    "`ratio` fois la variation médiane d'une période à la suivante (mesuré "
    "dans ALFRED le 2026-12-30). Une variation sur une période lue juste après "
    "publication peut changer de signe. Rien n'est corrigé ici : la série est "
    "servie telle que FRED la publie aujourd'hui."
)

MISSING_NOTE = (
    "Dates que FRED liste sans valeur (« . »), jamais comblées : jours fériés "
    "pour une quotidienne, périodes où la série n'était pas publiée sinon (ON "
    "RRP : facilité fermée ou inutilisée ; confiance du Michigan : publiée par "
    "trimestre avant 1978)."
)

#: C3 — seulement les deux écarts de courbe. La même règle découpe aussi la
#: prime de terme (9 épisodes) et l'écart Aaa (2), qui ne sont pas des
#: inversions de courbe : la Phase 0 les a nommées et écartées.
CURVE_SPREADS: frozenset[str] = frozenset({"SPREAD_10Y_2Y", "SPREAD_10Y_3M"})
MERGE_GAP_SESSIONS = 20
MIN_EPISODE_SESSIONS = 20
RECESSION_SERIES = "USREC"
EPISODES_NOTE = (
    "Épisodes sous zéro : deux suites de séances sous zéro séparées par au plus "
    "20 séances au-dessus n'en font qu'une (10 ans - 2 ans : 44 suites, 14 "
    "épisodes, mesuré le 2026-12-30). Servis à partir de 20 séances sous zéro. "
    "La récession suivante est le premier mois où l'indicateur NBER (USREC) "
    "passe de 0 à 1 APRÈS le mois du début de l'épisode : un fait daté du "
    "passé, ni une prévision ni une moyenne. Un épisode commencé PENDANT une "
    "récession (`starts_during_recession`) a pour suivante celle d'après "
    "(1981-12 : 104 mois)."
)

#: C4 — moyenne mensuelle longue, par clé quotidienne.
LONG_MONTHLY: dict[str, str] = {"TREASURY_10Y": "GS10", "MOODYS_AAA": "AAA", "MOODYS_BAA": "BAA"}
LONG_MONTHLY_NOTE = (
    "Moyenne mensuelle publiée par FRED, servie seulement AVANT le premier jour "
    "de la série quotidienne et jamais recousue à elle : sur les mois communs, "
    "elle colle à la moyenne des séances à 0,02 point près sur 100 % des mois "
    "(pire écart 0,013 point, mesuré le 2026-12-30)."
)

#: C5 — le calcul approché, servi sur la seule vue du taux réel à 10 ans.
APPROX_REAL_KEY = "TIPS_10Y"
APPROX_REAL_SERIES: tuple[str, str] = ("GS10", "CPIAUCSL")
APPROX_REAL_LABEL = "10 ans moins inflation sur un an, calcul"
APPROX_REAL_NOTE = (
    "CALCUL, pas un taux réel : moyenne mensuelle du 10 ans (GS10) moins le "
    "glissement sur un an des prix à la consommation (CPIAUCSL). Sur 285 mois "
    "depuis 2003, il s'écarte du taux réel des TIPS de 0,65 point en médiane "
    "(9 mois sur 10 sous 2,68 points) : à lire à part, jamais sur la même "
    "échelle que le TIPS."
)

#: C0 — un écart entre deux valeurs au-delà duquel l'historique a un TROU, pas
#: un jour férié. Le 20 ans s'arrête du 1986-12-31 au 1993-10-01 (2 466 jours).
GAP_DAYS: dict[str, int] = {"daily": 31, "weekly": 31, "monthly": 62, "quarterly": 184}


def months_back(day: date, months: int) -> date:
    y, m = divmod(day.year * 12 + day.month - 1 - months, 12)
    m += 1
    for dd in (day.day, 30, 29, 28):
        try:
            return date(y, m, dd)
        except ValueError:
            continue
    raise ValueError(day)


def value_at_or_before(rows: Rows, day: date) -> tuple[date, float] | None:
    best = None
    for d, v in rows:
        if d > day:
            break
        best = (d, v)
    return best


def changes_in_points(rows: Rows, *, with_pct: bool = False) -> dict[str, Any]:
    """Variation sur chaque horizon, avec la valeur et la date de départ.

    `change` est une différence, dans l'unité de la série (des points pour un
    taux). `with_pct` ajoute `change_pct` — seulement pour une série dont
    toute l'histoire est strictement positive (C1 de R89-5), sinon la clé n'y
    est pas. `None` quand l'historique ne remonte pas jusque-là — jamais la
    première valeur à la place, qui servirait une variation sur une autre durée.
    """
    last_day, last = rows[-1]
    out: dict[str, Any] = {}
    for name, months in CHANGES_MONTHS.items():
        then = value_at_or_before(rows, months_back(last_day, months))
        if then is None:
            out[name] = None
            continue
        out[name] = {
            "from_date": then[0].isoformat(),
            "from_value": then[1],
            "change": round(last - then[1], 4),
        }
        if with_pct:
            out[name]["change_pct"] = round((last / then[1] - 1) * 100, 2)
    return out


def pct_unavailable_reason(spec: SeriesSpec, rows: Rows) -> str | None:
    """C1 de R89-5 : pourquoi pas de variation en %, ou `None` si elle se sert.

    Lu sur l'histoire servie, pas sur une liste : l'ON RRP (0,0 le
    2019-11-25) et les deux incertitudes à zéros réels sortent ici.
    """
    if spec.rate_like:
        return PCT_RATE_LIKE
    if min(v for _, v in rows) <= 0:
        return PCT_NOT_STRICTLY_POSITIVE
    return None


def percentile_rank(values: list[float], value: float) -> float:
    """Part des valeurs inférieures ou égales, en points de centile (0-100)."""
    return round(100.0 * sum(v <= value for v in values) / len(values), 2)


def percentiles(rows: Rows) -> dict[str, Any]:
    """C2 — les deux rangs de la dernière valeur, chacun avec sa base."""
    last_day, last = rows[-1]
    since = months_back(last_day, RECENT_WINDOW_MONTHS)
    recent = [(d, v) for d, v in rows if d > since]
    full = {
        "rank": percentile_rank([v for _, v in rows], last),
        "since": rows[0][0].isoformat(),
        "values": len(rows),
    }
    if rows[0][0] > since:
        # Moins de dix ans d'histoire : le second rang serait le premier.
        last_10y = None
    else:
        last_10y = {
            "rank": percentile_rank([v for _, v in recent], last),
            "since": recent[0][0].isoformat(),
            "values": len(recent),
        }
    return {"full": full, "last_10y": last_10y}


def rank_rule(key: str) -> str:
    """C2 : deux rangs pour un taux, un seul pour un niveau, aucun pour une tendance."""
    if key in RATES_PANEL:
        return RANK_RULE_TWO
    if key in TREND_SERIES:
        return RANK_RULE_NONE
    return RANK_RULE_FULL


def ranks_for(rule: str, rows: Rows) -> dict[str, Any] | None:
    if rule == RANK_RULE_NONE:
        return None
    ranks = percentiles(rows)
    return ranks if rule == RANK_RULE_TWO else {"full": ranks["full"]}


def first_publication(realtime_rows: list[dict[str, Any]], last_day: date) -> dict[str, Any]:
    """C3 — quand la dernière valeur a paru, et combien de fois depuis.

    `realtime_rows` : lignes ALFRED de la dernière observation, une par
    millésime qui l'a publiée ou révisée. La première publication est le plus
    petit `realtime_start` ; aucune ligne pour cette date : bloc absent, dit.
    """
    starts = sorted(
        r["realtime_start"] for r in realtime_rows
        if r.get("date") == last_day.isoformat() and r.get("realtime_start")
        and r.get("value") not in (None, ".")
    )
    if not starts:
        return {"unavailable_reason": "no_vintage_for_last_value"}
    # Une ligne ALFRED par valeur publiée : 1 = jamais révisée depuis.
    return {"first_published": starts[0], "published_values": len(starts)}


def revisions(key: str, last_day: date, realtime_rows: list[dict[str, Any]] | None,
              reason: str | None) -> dict[str, Any] | None:
    """C3 — le bloc des séries révisées : `null` pour les autres."""
    measured = REVISIONS_MEASURED.get(key)
    if measured is None:
        return None
    last = (
        first_publication(realtime_rows, last_day) if realtime_rows
        else {"unavailable_reason": reason or "source_unavailable"}
    )
    return {
        "last_value": last,
        "measured": {**measured, "vintages": list(REVISION_VINTAGES), "year": "2025"},
        "note": REVISIONS_NOTE,
    }


def extremes(rows: Rows) -> dict[str, Any]:
    """Plus haut et plus bas datés ; à égalité, la première date."""
    high = max(rows, key=lambda r: r[1])
    low = min(rows, key=lambda r: r[1])
    return {
        "max": {"date": high[0].isoformat(), "value": high[1]},
        "min": {"date": low[0].isoformat(), "value": low[1]},
    }


def gaps(rows: Rows, frequency: str) -> list[dict[str, Any]]:
    """Trous de l'historique : deux valeurs plus espacées que la fréquence ne le permet.

    Nommés, jamais comblés : un graphique ne doit pas relier les deux bords.
    """
    limit = GAP_DAYS.get(frequency, 31)
    return [
        {"from": a[0].isoformat(), "to": b[0].isoformat(), "days": (b[0] - a[0]).days}
        for a, b in zip(rows, rows[1:])
        if (b[0] - a[0]).days > limit
    ]


def sample_weekly_last(rows: Rows) -> Rows:
    """Dernière valeur de chaque semaine ISO (`rows` trié ASC)."""
    out: dict[tuple[int, int], tuple[date, float]] = {}
    for d, v in rows:
        out[d.isocalendar()[:2]] = (d, v)
    return list(out.values())


def runs_below_zero(rows: Rows, merge_gap: int) -> list[tuple[int, int]]:
    """Indices [début, fin] des suites sous zéro ; deux suites séparées par au
    plus `merge_gap` séances au-dessus de zéro n'en font qu'une (0 = naïf)."""
    runs: list[tuple[int, int]] = []
    start = None
    for i, (_, v) in enumerate(rows):
        if v < 0 and start is None:
            start = i
        if v >= 0 and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(rows) - 1))
    merged: list[list[int]] = []
    for a, b in runs:
        if merged and a - merged[-1][1] - 1 <= merge_gap:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def recession_starts(usrec: Rows) -> list[str]:
    """Mois (AAAA-MM) où l'indicateur NBER passe de 0 à 1."""
    return [b[0].isoformat()[:7] for a, b in zip(usrec, usrec[1:]) if a[1] == 0 and b[1] == 1]


def _month_index(month: str) -> int:
    return int(month[:4]) * 12 + int(month[5:7])


def episodes_below_zero(rows: Rows, usrec: Rows | None) -> dict[str, Any]:
    """C3 — épisodes fusionnés d'un écart de courbe, et la récession qui a suivi.

    `usrec` absent : les épisodes restent servis, la récession suivante sort à
    `null` et `recessions_read` le dit — une absence de lecture n'est pas une
    absence de récession.
    """
    naive = runs_below_zero(rows, 0)
    merged = runs_below_zero(rows, MERGE_GAP_SESSIONS)
    starts = recession_starts(usrec) if usrec else None
    in_recession = {d.isoformat()[:7] for d, v in usrec if v == 1} if usrec else set()
    last_index = len(rows) - 1
    episodes: list[dict[str, Any]] = []
    for a, b in merged:
        below = sum(1 for _, v in rows[a:b + 1] if v < 0)
        if below < MIN_EPISODE_SESSIONS:
            continue
        start = rows[a][0].isoformat()
        nxt = None
        if starts is not None:
            nxt = next((s for s in starts if s > start[:7]), None)
        episodes.append({
            "start": start,
            "end": rows[b][0].isoformat(),
            "sessions_below_zero": below,
            # La dernière séance servie est encore sous zéro : la fin n'est pas connue.
            "ongoing": b == last_index,
            "starts_during_recession": start[:7] in in_recession if usrec else None,
            "next_recession_start": nxt,
            "months_to_next_recession": (
                _month_index(nxt) - _month_index(start[:7]) if nxt else None
            ),
        })
    return {
        "merge_gap_sessions": MERGE_GAP_SESSIONS,
        "min_sessions": MIN_EPISODE_SESSIONS,
        "runs_count": len(naive),
        "merged_count": len(merged),
        "recessions_read": starts is not None,
        "recession_series": RECESSION_SERIES,
        "last_recession_month": usrec[-1][0].isoformat()[:7] if usrec else None,
        "note": EPISODES_NOTE,
        "episodes": episodes,
    }


def monthly_long(series_id: str, monthly: Rows, first_daily: date) -> dict[str, Any]:
    """C4 — la moyenne mensuelle AVANT le premier mois quotidien, rien après."""
    cut = first_daily.replace(day=1)
    points = [[d.isoformat()[:7], v] for d, v in monthly if d < cut]
    return {
        "series_id": series_id,
        "label": "moyenne mensuelle",
        "first_month": points[0][0] if points else None,
        "months": len(points),
        "note": LONG_MONTHLY_NOTE,
        "points": points,
    }


def approx_real_rate(gs10: Rows, cpi: Rows) -> dict[str, Any]:
    """C5 — GS10 moins le glissement annuel de CPIAUCSL, mois par mois.

    Un mois sans l'un des deux (ou sans le prix d'il y a un an) n'est pas
    servi : jamais une inflation reportée d'un autre mois.
    """
    cpi_by = {d.isoformat()[:7]: v for d, v in cpi}
    points: list[list[Any]] = []
    for d, v in gs10:
        m = d.isoformat()[:7]
        prev = f"{int(m[:4]) - 1:04d}{m[4:]}"
        if m in cpi_by and prev in cpi_by and cpi_by[prev]:
            points.append([m, round(v - (cpi_by[m] / cpi_by[prev] - 1) * 100, 4)])
    return {
        "label": APPROX_REAL_LABEL,
        "series_ids": list(APPROX_REAL_SERIES),
        "unit": "percent",
        "first_month": points[0][0] if points else None,
        "months": len(points),
        "note": APPROX_REAL_NOTE,
        "points": points,
    }


def _unread(reason: str) -> dict[str, Any]:
    return {"unavailable_reason": reason}


def build(
    key: str,
    spec: SeriesSpec,
    label: str,
    rows: Rows,
    *,
    usrec: Rows | None = None,
    monthly: Rows | None = None,
    gs10: Rows | None = None,
    cpi: Rows | None = None,
    missing: int | None = None,
    realtime: list[dict[str, Any]] | None = None,
    realtime_reason: str | None = None,
) -> dict[str, Any] | None:
    """La vue détaillée d'une clé du panel, sur son historique FRED entier.

    Les blocs annexes ne concernent que certaines clés ; une clé qui n'en a
    pas sert `null` sans raison, une clé dont la lecture annexe a échoué sert
    `{"unavailable_reason": "source_unavailable"}` — les deux absences ne se
    confondent pas. `missing` : les dates que FRED liste sans valeur.
    `realtime` : les lignes ALFRED de la dernière valeur (séries révisées).
    """
    if not rows:
        return None
    rows = sorted(rows)
    last_day, last = rows[-1]
    pct_reason = pct_unavailable_reason(spec, rows)
    rule = rank_rule(key)
    sampling = "weekly_last" if spec.frequency == "daily" else "native"
    points = sample_weekly_last(rows) if sampling == "weekly_last" else rows

    episodes = None
    if key in CURVE_SPREADS:
        episodes = episodes_below_zero(rows, usrec)

    long_block = None
    if key in LONG_MONTHLY:
        long_block = (
            monthly_long(LONG_MONTHLY[key], sorted(monthly), rows[0][0])
            if monthly else _unread("source_unavailable")
        )

    approx = None
    if key == APPROX_REAL_KEY:
        approx = (
            approx_real_rate(sorted(gs10), sorted(cpi))
            if gs10 and cpi else _unread("source_unavailable")
        )

    return {
        "key": key,
        "series_id": spec.series_id,
        "label": label,
        "group": spec.group,
        "unit": spec.unit,
        "change_unit": unit_labels.difference_unit(spec.unit),
        "change_pct_unavailable_reason": pct_reason,
        "frequency": spec.frequency,
        "first_date": rows[0][0].isoformat(),
        "last_date": last_day.isoformat(),
        "last_value": last,
        "values": len(rows),
        "missing_values": None if missing is None else {"count": missing, "note": MISSING_NOTE},
        "note": spec.note,
        "sampling": sampling,
        "points": [[d.isoformat(), v] for d, v in points],
        "gaps": gaps(rows, spec.frequency),
        "changes": changes_in_points(rows, with_pct=pct_reason is None),
        "extremes": extremes(rows),
        "percentile_rule": rule,
        "percentile_note": RANK_NOTES[rule],
        "percentile": ranks_for(rule, rows),
        "revisions": revisions(key, last_day, realtime, realtime_reason),
        "episodes_below_zero": episodes,
        "monthly_long": long_block,
        "approx_real_rate": approx,
    }


def is_complete(data: dict[str, Any]) -> bool:
    """Vrai si aucun bloc annexe n'a manqué sa lecture : seul ce payload se cache.

    Un bloc manqué se relit à l'appel suivant au lieu d'être figé six heures.
    """
    episodes = data.get("episodes_below_zero")
    if episodes is not None and not episodes["recessions_read"]:
        return False
    revs = data.get("revisions")
    if revs is not None and "unavailable_reason" in revs["last_value"]:
        return False
    return all(
        not (isinstance(data.get(b), dict) and "unavailable_reason" in data[b])
        for b in ("monthly_long", "approx_real_rate")
    )
