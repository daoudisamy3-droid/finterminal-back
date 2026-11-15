"""Régime macro — inflation et liquidité : une coordonnée, jamais un régime (lot 10c).

`CLAUDE.md` n'est pas versionné : les décisions de ce module sont dans
`docs/phase0/regime-inflation-liquidite.md` (rejouable par
`python -m scripts.measure_regime_inflation_liquidite`).

Arbitrage `#204`, option A : **aucun seuil, aucun régime étiqueté**. Chaque
série sert sa valeur, sa date et son percentile historique — celui de
`multpl.describe_position`, pour que deux percentiles du dépôt se comparent.
Un percentile de 89 n'est ni « inflation élevée » ni un signal.

TROIS DÉCISIONS QUE LA MESURE A IMPOSÉES
----------------------------------------

**1. La transformation se lit dans le registre.** `SeriesSpec.rate_like` : un
taux se percentile en niveau ; un indice de prix ou un stock en dollars se
percentile en variation annuelle — sinon il serait toujours en haut de sa
propre histoire. Les clés de `FredClient.CORE_SERIES` et la liquidité nette
n'ont pas de `SeriesSpec` : ce sont des niveaux, donc en variation.

**2. La base est FIGÉE par axe, et servie avec le percentile.** La règle de la
Phase 0 §0.3 (au moins 10 franchissements montants de la médiane pour chaque
série sur la fenêtre commune) a tranché le 2026-11-15 : **inflation sur la
fenêtre commune depuis le 2003-01-02** (le premier point des points morts ;
`CORE_CPI` y compte 10 épisodes tout juste), **liquidité sur toute l'histoire
de chaque série** (`M2` : 2 épisodes depuis 2015). La règle n'est PAS rejouée à
chaque requête : un épisode de plus ou de moins ferait basculer la base, et
mesuré, **la base déplace le même chiffre de 30 points** (sous-jacente de
septembre 2026 : 76ᵉ depuis 2003, 45ᵉ depuis 1958) sans aucune information
nouvelle. Les épisodes restent servis, et `few_episodes` dit quand une série
passe sous 10 sur sa base.

**3. Une variation annuelle absente est nommée, jamais comblée.** FRED ne
publie aucun CPI d'octobre 2025, donc octobre 2026 n'a pas de variation
annuelle alors que son niveau existe. La position servie est la dernière qui
existe, avec SA date, et `latest_unavailable_reason` le dit.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Mapping, Sequence

from app.services.macro_extended import EXTENDED_SERIES
from app.services.multpl import describe_position

#: Les dix séries de la Phase 0 §0.1, par axe, avec leur identifiant FRED et
#: leur fréquence native. `NET_LIQUIDITY` est `WALCL − WDTGAL − RRPONTSYD` par
#: `compute_net_liquidity`, que l'appelant calcule.
SERIES: dict[str, tuple[str, str, str]] = {
    "CPI": ("inflation", "CPIAUCSL", "monthly"),
    "CORE_CPI": ("inflation", "CPILFESL", "monthly"),
    "PCE": ("inflation", "PCEPI", "monthly"),
    "BREAKEVEN_5Y": ("inflation", "T5YIE", "daily"),
    "BREAKEVEN_10Y": ("inflation", "T10YIE", "daily"),
    "FORWARD_INFLATION_5Y5Y": ("inflation", "T5YIFR", "daily"),
    "NET_LIQUIDITY": ("liquidity", "WALCL-WDTGAL-RRPONTSYD", "weekly"),
    "FED_BALANCE_SHEET": ("liquidity", "WALCL", "weekly"),
    "RESERVES": ("liquidity", "WRESBAL", "weekly"),
    "M2": ("liquidity", "M2SL", "monthly"),
}

AXES: dict[str, tuple[str, ...]] = {
    axis: tuple(k for k, (a, _s, _f) in SERIES.items() if a == axis)
    for axis in ("inflation", "liquidity")
}

#: Phase 0 §0.3 : seuil d'épisodes écrit avant de compter.
MIN_EPISODES = 10

BASE_COMMON = "common_window"
BASE_FULL = "full_history"

#: Décision 2. Un axe absent d'ici se percentile sur toute l'histoire.
COMMON_WINDOW_START: dict[str, date] = {"inflation": date(2003, 1, 2)}

#: Sans `SeriesSpec` : niveaux d'indice ou de stock (décision 1).
_NOT_IN_REGISTRY = {"CPI", "CORE_CPI", "PCE", "M2", "NET_LIQUIDITY"}

REASON_NO_OBSERVATION = "no_observation"
REASON_NO_ANNUAL_CHANGE = "no_annual_change"
REASON_EMPTY_BASE = "no_point_in_base"
REASON_YEAR_AGO_MISSING = "year_ago_observation_missing"


def rate_like(key: str) -> bool:
    if key in _NOT_IN_REGISTRY:
        return False
    return EXTENDED_SERIES[key].rate_like


def annual_change(
    obs: Sequence[tuple[date, float]], frequency: str
) -> list[tuple[date, float]]:
    """Variation annuelle en %, contre la date d'il y a un an EXACTE ou rien.

    Mensuelle : même mois l'année d'avant ; hebdomadaire : t − 364 jours, même
    jour de semaine. Une valeur absente à l'une des deux dates écarte le point.
    """
    by = dict(obs)
    out: list[tuple[date, float]] = []
    for d, v in obs:
        if frequency == "monthly":
            prev_d = d.replace(year=d.year - 1)
        elif frequency == "weekly":
            prev_d = d - timedelta(days=364)
        else:
            raise ValueError(frequency)
        prev = by.get(prev_d)
        if prev is None or prev == 0:
            continue
        out.append((d, round(100.0 * (v / prev - 1.0), 6)))
    return out


def episodes(values: Sequence[float], median: float) -> int:
    """Franchissements montants de la médiane (Phase 0 §0.3).

    Un point égal à la médiane ne change pas le côté.
    """
    side = 0
    count = 0
    for v in values:
        s = 1 if v > median else (-1 if v < median else 0)
        if s == 0:
            continue
        if s == 1 and side == -1:
            count += 1
        side = s
    return count


def _empty_row(key: str, reason: str, latest: date | None) -> dict[str, Any]:
    _axis, fred_id, freq = SERIES[key]
    return {
        "fred_id": fred_id,
        "frequency": freq,
        "quantity": "level" if rate_like(key) else "annual_change_pct",
        "value": None,
        "date": None,
        "percentile": None,
        "base": None,
        "first_date": None,
        "n": None,
        "episodes": None,
        "few_episodes": None,
        "latest_observation_date": latest.isoformat() if latest else None,
        "latest_unavailable_reason": None,
        "unavailable_reason": reason,
    }


def describe_series(key: str, raw: Sequence[tuple[date, float]]) -> dict[str, Any]:
    axis, _fred_id, freq = SERIES[key]
    raw = sorted(raw)
    if not raw:
        return _empty_row(key, REASON_NO_OBSERVATION, None)
    latest = raw[-1][0]
    transformed = raw if rate_like(key) else annual_change(raw, freq)
    if not transformed:
        return _empty_row(key, REASON_NO_ANNUAL_CHANGE, latest)
    start = COMMON_WINDOW_START.get(axis)
    base_name = BASE_COMMON if start else BASE_FULL
    base = [(d, v) for d, v in transformed if start is None or d >= start]
    if not base:
        return _empty_row(key, REASON_EMPTY_BASE, latest)
    last_d, last_v = base[-1]
    pos = describe_position(
        [{"date": d.isoformat(), "value": v} for d, v in base], last_v
    )
    n_episodes = episodes([v for _d, v in base], pos["median"])
    row = _empty_row(key, "", latest)
    row.update(
        value=last_v,
        date=last_d.isoformat(),
        percentile=pos["percentile"],
        base=base_name,
        first_date=pos["first_date"],
        n=pos["n"],
        episodes=n_episodes,
        few_episodes=n_episodes < MIN_EPISODES,
        latest_unavailable_reason=(
            REASON_YEAR_AGO_MISSING if last_d < latest else None
        ),
        unavailable_reason=None,
    )
    return row


def describe_axes(
    raw: Mapping[str, Sequence[tuple[date, float]]],
) -> dict[str, Any]:
    """Les deux axes. `raw` porte les NIVEAUX bruts par clé de `SERIES` ; une
    clé absente est une série muette, servie `null` avec sa raison."""
    out: dict[str, Any] = {}
    for axis, keys in AXES.items():
        start = COMMON_WINDOW_START.get(axis)
        out[axis] = {
            "base": BASE_COMMON if start else BASE_FULL,
            "shared_base": start is not None,
            "common_window_start": start.isoformat() if start else None,
            "min_episodes": MIN_EPISODES,
            "series": {k: describe_series(k, raw.get(k, ())) for k in keys},
        }
    return out
