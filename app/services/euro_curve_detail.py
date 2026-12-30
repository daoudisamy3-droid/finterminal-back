"""La courbe zone euro en détail, par maturité et par variante (R89-5c).

Logique pure, sans réseau : la route `/macro/eu/curve/{variante}/{clé}/detail`
lit l'historique BCE entier (depuis le 2004-09-06) et passe ici des séries
déjà parsées. Mesures et décisions : `docs/phase0/detail-serie-niveau-autres.md`
(R89-5, critères C0 à C6, partie BCE).

Le gabarit est celui des taux de R89-4b (`macro_level_detail`), dont les
briques sont reprises telles quelles — variations, extrêmes, trous,
échantillonnage, suites sous zéro. Ce que la Phase 0 a tranché pour la BCE :

- **C1** : 19 séries sur 22 sont passées sous zéro (le 3 ans AAA à -1,0021 le
  2020-03-09) : toute variation se sert en POINTS, jamais en %.
- **C2a** : 3 séries sur 22 seulement (15, 20 et 30 ans AAA) changent de plus
  de 25 points de centile selon la fenêtre : UN seul rang, sur tout
  l'historique — et non les deux rangs des taux américains.
- **C4** : sur les quatre écarts, le compte naïf des suites sous zéro dépasse
  deux fois le compte fusionné à 20 séances : la fusion est retenue. **Aucune
  récession n'est datée** à la suite d'un épisode : aucune datation des
  récessions de la zone euro n'est lue, et l'indicateur NBER est américain.
- **C5** : 39 443 octets pour la plus lourde (AAA 3 mois, à la semaine) ;
  40 944 sous l'enveloppe servie, rejouée sur l'export BCE du 2026-12-30.

Une clé est une maturité de `euro_curve.CURVE_TENORS` ou un des deux écarts
de `euro_curve.CURVE_SPREADS`, recalculé aux seules séances communes, six
décimales — la règle de `euro_curve._spreads`, sur tout l'historique.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.services import euro_curve as ec
from app.services import macro_level_detail as mld
from app.services import unit_labels

Rows = list[tuple[date, float]]

SOURCE = "ecb"

#: Première séance du flux `YC`, mesurée et uniforme sur les 22 séries.
FIRST_SESSION = date(2004, 9, 6)

TENOR_TYPES: dict[str, str] = {label: data_type for label, data_type, _ in ec.CURVE_TENORS}
TENOR_YEARS: dict[str, float] = {label: years for label, _, years in ec.CURVE_TENORS}
SPREADS: dict[str, tuple[str, str]] = {name: (lt, st) for name, lt, st in ec.CURVE_SPREADS}

#: Les 13 clés servies par variante : onze maturités puis deux écarts.
KEYS: tuple[str, ...] = (*TENOR_TYPES, *SPREADS)
VARIANTS: tuple[str, ...] = tuple(ec.RATING_VARIANTS)

UNIT = "percent_per_annum"

RANK_RULE = mld.RANK_RULE_FULL
RANK_NOTE = (
    "Un seul rang, sur tout l'historique depuis 2004 : 3 maturités sur 22 "
    "seulement (15, 20 et 30 ans AAA) changent de plus de 25 points de "
    "centile selon la fenêtre (mesuré le 2026-12-30). Au bord, nommé : le "
    "10 ans AAA était au 72,7e centile depuis 2004 et au 97,6e sur dix ans. "
    "Un rang dit où est la valeur dans son passé, pas ce qu'elle annonce."
)

EPISODES_NOTE = (
    "Épisodes sous zéro : deux suites de séances sous zéro séparées par au plus "
    "20 séances au-dessus n'en font qu'une (AAA 10 ans - 3 mois : 12 suites, 3 "
    "épisodes, mesuré le 2026-12-30). Servis à partir de 20 séances sous zéro. "
    "AUCUNE récession n'est datée à leur suite : aucune datation des récessions "
    "de la zone euro n'est lue ici, et l'indicateur NBER est américain."
)


def is_spread(key: str) -> bool:
    return key in SPREADS


def tenors_for(key: str) -> tuple[str, ...]:
    """Les maturités à lire pour une clé : elle-même, ou les deux bornes d'un écart."""
    return SPREADS[key] if is_spread(key) else (key,)


def series_key(variant: str, tenor: str) -> str:
    return ec.series_key(variant, TENOR_TYPES[tenor])


def spread_rows(long: Rows, short: Rows) -> Rows:
    """Écart aux seules séances communes, six décimales comme `euro_curve._spreads`.

    Une séance où l'une des deux maturités manque n'est pas servie : jamais
    une valeur d'un autre jour.
    """
    by = dict(short)
    return [(d, round(v - by[d], 6)) for d, v in long if d in by]


def episodes_below_zero(rows: Rows) -> dict[str, Any]:
    """C4 — épisodes fusionnés d'un écart, sans récession datée."""
    naive = mld.runs_below_zero(rows, 0)
    merged = mld.runs_below_zero(rows, mld.MERGE_GAP_SESSIONS)
    last_index = len(rows) - 1
    episodes: list[dict[str, Any]] = []
    for a, b in merged:
        below = sum(1 for _, v in rows[a:b + 1] if v < 0)
        if below < mld.MIN_EPISODE_SESSIONS:
            continue
        episodes.append({
            "start": rows[a][0].isoformat(),
            "end": rows[b][0].isoformat(),
            "sessions_below_zero": below,
            # La dernière séance servie est encore sous zéro : la fin n'est pas connue.
            "ongoing": b == last_index,
        })
    return {
        "merge_gap_sessions": mld.MERGE_GAP_SESSIONS,
        "min_sessions": mld.MIN_EPISODE_SESSIONS,
        "runs_count": len(naive),
        "merged_count": len(merged),
        "recessions_dated": False,
        "note": EPISODES_NOTE,
        "episodes": episodes,
    }


def label_for(variant: str, key: str) -> str:
    base = ec.RATING_VARIANTS[variant]["label"]
    if is_spread(key):
        long_t, short_t = SPREADS[key]
        return f"{base} — écart {_tenor_fr(long_t)} - {_tenor_fr(short_t)}"
    return f"{base} — {_tenor_fr(key)}"


def _tenor_fr(tenor: str) -> str:
    n, unit = tenor[:-1], tenor[-1]
    return f"{n} mois" if unit == "M" else f"{n} an" if n == "1" else f"{n} ans"


def build(variant: str, key: str, histories: dict[str, Rows]) -> dict[str, Any] | None:
    """La vue détaillée d'une maturité (ou d'un écart) d'une variante.

    `histories` : `{maturité: [(date, valeur)]}` pour les maturités de
    `tenors_for(key)`. Une maturité manquante, ou un écart sans séance
    commune : `None`, la route le dit — jamais un écart sur une seule borne.
    """
    needed = tenors_for(key)
    if any(not histories.get(t) for t in needed):
        return None
    if is_spread(key):
        rows = spread_rows(sorted(histories[needed[0]]), sorted(histories[needed[1]]))
        unit = unit_labels.difference_unit(UNIT)
    else:
        rows = sorted(histories[key])
        unit = UNIT
    if not rows:
        return None
    last_day, last = rows[-1]
    points = mld.sample_weekly_last(rows)
    return {
        "key": key,
        "variant": variant,
        "instrument": ec.RATING_VARIANTS[variant]["instrument"],
        "series_keys": [series_key(variant, t) for t in needed],
        "label": label_for(variant, key),
        "kind": "spread" if is_spread(key) else "tenor",
        "years": None if is_spread(key) else TENOR_YEARS[key],
        "spread_of": list(needed) if is_spread(key) else None,
        "unit": unit,
        "change_unit": unit_labels.difference_unit(unit),
        "change_pct_unavailable_reason": mld.PCT_RATE_LIKE,
        "frequency": "daily",
        "method": dict(ec.CURVE_METHOD),
        "first_date": rows[0][0].isoformat(),
        "last_date": last_day.isoformat(),
        "last_value": last,
        "values": len(rows),
        "sampling": "weekly_last",
        "points": [[d.isoformat(), v] for d, v in points],
        "gaps": mld.gaps(rows, "daily"),
        "changes": mld.changes_in_points(rows),
        "extremes": mld.extremes(rows),
        "percentile_rule": RANK_RULE,
        "percentile_note": RANK_NOTE,
        "percentile": mld.ranks_for(RANK_RULE, rows),
        "episodes_below_zero": episodes_below_zero(rows) if is_spread(key) else None,
    }
