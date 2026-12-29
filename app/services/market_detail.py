"""Le moteur commun des vues détaillées : un secteur (R79), un indice (R89-1c), une devise (R89-2d).

Module PUR : il reçoit les séances déjà lues, les routes les lisent.

## Pourquoi ce module existe

R79 a livré la vue détaillée d'un secteur, et R89-1c devait livrer celle d'un
indice. Mesuré en relisant `sector_detail.build` : **tout son calcul est
générique** — il ne reçoit qu'un symbole et des séances, et rien dans les
rendements mensuels, les rendements glissants, les baisses, la saisonnalité ou
la distribution ne connaît les ETF. Seul l'ASSEMBLAGE final était propre aux
secteurs, sur quatre champs.

Recopier le module aurait donné deux implémentations du même calcul, qui
divergeraient un jour sur un cas limite sans qu'aucun test ne casse — ce que le
dépôt interdit déjà pour la reconstruction du rendement total : « interdiction
de recopier la reconstruction ailleurs ». D'où une extraction, et non un frère.

**La garantie qui autorise cette extraction** : le payload des secteurs est
inchangé AU BIT PRÈS, ordre des clés compris. Vérifié AU MOMENT DE
L'EXTRACTION par empreinte sha256 sur les onze ETF × deux bases de clôture,
relevée avant puis après sur les 1 187 fins de mois de `^GSPC` : **22
payloads, 0 écart**. Ce contrôle-là n'est pas rejouable — le code d'avant
n'existe plus — et il n'est donc PAS dans la suite : le compte rendu est dans
la PR. Ce que `tests/test_market_detail.py` verrouille pour la suite, c'est
l'ordre des clés, l'égalité des blocs calculés entre les deux familles, et
l'absence de calcul recopié dans l'un des deux modules.

## Ce que le moteur ne décide PAS

Quatre champs restent à l'appelant, parce qu'ils ne veulent pas dire la même
chose d'une famille à l'autre :

- **la taxonomie** (`gics_sector` pour un secteur, `index_name` pour un indice) ;
- **la base de clôture** — et c'est le piège que R89-1 avait repéré d'avance :
  un ETF sectoriel ajusté porte « rendement, distributions réinvesties », un
  indice de prix porte « cours de l'indice, dividendes non réinvestis ». Servir
  la première mention sur `^GSPC` serait une affirmation fausse dans une API ;
- **la note de saisonnalité**, qui cite la population réellement testée ;
- **les routes voisines** de `related`.
"""

from __future__ import annotations

import statistics
from datetime import date
from typing import Any

from app.services.risk_metrics import drawdown_block, underwater_weekly
from app.services.sector_performance import clean_rows

SOURCE = "yfinance"
HISTORY_PERIOD = "max"
ROLLING_YEARS: tuple[int, ...] = (1, 3, 5, 10)
#: R89-1b — dit CE QUI EST SERVI, puisque ce n'est pas ce qui est calculé.
#: Même règle que `history_sampling` de la macro : « une sparkline hebdomadaire
#: étiquetée quotidienne serait un graphique faux ».
SAMPLING_ANNUAL = (
    "une fin d'année civile par point, plus le mois le plus récent ; les "
    "statistiques (min, médiane, max, négatifs, latest) restent calculées sur "
    "tous les mois, voir months_computed"
)
REASON_INSUFFICIENT_HISTORY = "insufficient_history"

MONTH_DEFINITION = (
    "dernière séance du mois sur dernière séance du mois précédent ; mois "
    "entiers seulement, ni le mois de cotation ni le mois en cours"
)


def month_label(index: int) -> str:
    return f"{(index - 1) // 12:04d}-{(index - 1) % 12 + 1:02d}"


def month_index(day: date) -> int:
    return day.year * 12 + day.month


def series(
    points: list[list[Any]], frequency: str, unit: str, source: str = SOURCE
) -> dict[str, Any]:
    """Une série et ce qu'il faut pour la lire seule : début, source, fréquence.

    `source` est un paramètre depuis R89-2d : une devise se lit à la BCE, et
    chaque série d'un payload BCE qui porterait `"yfinance"` mentirait.
    """
    return {
        "source": source,
        "frequency": frequency,
        "unit": unit,
        "first": points[0][0] if points else None,
        "last": points[-1][0] if points else None,
        "n": len(points),
        "points": points,
    }


def _extreme(points: list[list[Any]], pick: Any) -> dict[str, Any] | None:
    if not points:
        return None
    month, value = pick(points, key=lambda p: p[1])
    return {"month": month, "value_pct": value}


def annual_last(points: list[list[Any]]) -> list[list[Any]]:
    """Un point par fin d'année civile, PLUS le mois le plus récent, toujours.

    R89-1b. Quatre horizons glissants servis au mois pèsent **52 % de la
    réponse** et portent `^GSPC` à 172 922 octets, contre un plafond de
    102 400 : c'est le seul bloc dont la granularité mensuelle n'est pas le
    sujet du champ — un rendement annualisé sur dix ans ne change pas de sens
    d'un mois à l'autre.

    **Le dernier mois est gardé en plus de la dernière fin d'année**, et ce
    n'est pas un ornement : sans lui, une lecture de novembre finirait sur
    décembre de l'an passé, soit un rendement vieux de onze mois servi sous un
    champ `latest` qui promet le contraire. Même défaut que les dates « à
    venir » du calendrier de dividendes, qui portaient la dernière date connue.

    La règle est **uniforme, sans seuil d'ancienneté** : un seuil donnerait
    deux formes au même champ selon l'indice, et « une règle unique appliquée
    partout n'a pas de jour de bascule ».
    """
    if not points:
        return []
    gardes = [p for p in points if p[0][5:7] == "12"]
    if not gardes or gardes[-1][0] != points[-1][0]:
        gardes.append(points[-1])
    return gardes


def rolling(ends: dict[int, float], years: int, source: str = SOURCE) -> dict[str, Any]:
    """Rendement annualisé sur `years` ans, à chaque fin de mois qui a son départ.

    **Les cinq statistiques sont calculées sur TOUS les mois, jamais sur les
    points servis**, et c'est le point bloquant de R89-1b : le pire rendement
    glissant à dix ans lu sur 97 décembres n'est pas le pire des 1 158 mois.
    Les calculer sur la série échantillonnée changerait leur sens sans rien
    dire. `months_computed` porte le compte réel, à côté du `n` des points
    servis, pour que l'écart se lise dans le payload.
    """
    points = [
        [month_label(i), round(((close / ends[i - 12 * years]) ** (1 / years) - 1) * 100, 4)]
        for i, close in ends.items()
        if i - 12 * years in ends
    ]
    values = [v for _, v in points]
    return {
        **series(annual_last(points), "annual_last", "% par an", source),
        "sampling": SAMPLING_ANNUAL,
        "months_computed": len(points),
        "latest": {"month": points[-1][0], "value_pct": points[-1][1]} if points else None,
        "min": _extreme(points, min),
        "median_pct": round(statistics.median(values), 4) if values else None,
        "max": _extreme(points, max),
        "negative": sum(v < 0 for v in values),
        "unavailable_reason": None if points else REASON_INSUFFICIENT_HISTORY,
    }


def seasonality(returns: dict[int, float], note: str) -> dict[str, Any]:
    """Les douze mois du calendrier, et la note qui dit ce que ça vaut.

    `note` est un PARAMÈTRE parce qu'elle cite la population réellement testée :
    onze ETF pour R79, douze indices pour R89. Une note héritée nommerait une
    population qu'on n'a pas mesurée.
    """
    rows = []
    for month in range(1, 13):
        values = [v for i, v in returns.items() if (i - 1) % 12 + 1 == month]
        rows.append({
            "month": month,
            "n": len(values),
            "mean_pct": round(statistics.fmean(values), 4) if values else None,
            "median_pct": round(statistics.median(values), 4) if values else None,
            "min_pct": round(min(values), 4) if values else None,
            "max_pct": round(max(values), 4) if values else None,
            "negative": sum(v < 0 for v in values),
        })
    return {"months": rows, "note": note}


def distribution(points: list[list[Any]], values: list[float]) -> dict[str, Any]:
    enough = len(values) >= 2
    quartiles = statistics.quantiles(values, n=4, method="inclusive") if enough else [None] * 3
    return {
        "of": "monthly_returns",
        "n": len(values),
        "mean_pct": round(statistics.fmean(values), 4) if values else None,
        "standard_deviation_pct": round(statistics.stdev(values), 4) if enough else None,
        "min": _extreme(points, min),
        "q1_pct": round(quartiles[0], 4) if enough else None,
        "median_pct": round(quartiles[1], 4) if enough else None,
        "q3_pct": round(quartiles[2], 4) if enough else None,
        "max": _extreme(points, max),
        "negative": sum(v < 0 for v in values),
        "unavailable_reason": None if enough else REASON_INSUFFICIENT_HISTORY,
    }


def drawdown_section(levels: dict[date, float], source: str = SOURCE) -> dict[str, Any]:
    """Le bloc `drawdown` : pire baisse, baisse courante, courbe hebdomadaire.

    Sorti de `compute` pour R89-2d : une devise sert DEUX blocs de baisses
    (chaque devise contre l'autre), et le second doit être calculé par le même
    code que le premier, pas par une copie.
    """
    drawdown = drawdown_block(levels)
    for key in ("max_drawdown_pct", "current_drawdown_pct"):
        if drawdown[key] is not None:
            drawdown[key] = round(drawdown[key], 4)
    drawdown["underwater"] = {
        **series([[d, round(v, 4)] for d, v in underwater_weekly(levels)], "weekly", "%", source),
        "rule": "pire baisse de la semaine ISO, datée de sa dernière séance",
    }
    return drawdown


def compute(
    symbol: str,
    bars: list[dict[str, Any]],
    partial_last: str | None,
    seasonality_note: str,
    source: str = SOURCE,
) -> dict[str, Any] | None:
    """Les blocs COMMUNS d'une vue détaillée ; `None` si aucune séance complète.

    `partial_last` est la séance en cours nommée par `partial_candles` : sa
    clôture est écartée, mais elle prouve que le mois d'avant est fini.

    L'appelant assemble le payload servi : il ajoute sa taxonomie, sa base de
    clôture et ses routes voisines, et il CHOISIT L'ORDRE DES CLÉS. C'est ce qui
    permet au payload des secteurs de rester identique au bit près.
    """
    rows, dropped = clean_rows(bars)
    newest = month_index(rows[-1][0]) if rows else 0
    excluded = None
    if rows and partial_last and rows[-1][0].isoformat() == partial_last:
        excluded = partial_last
        rows = rows[:-1]
    if not rows:
        return None

    start, base = rows[0]
    as_of, last_close = rows[-1]
    levels = {day: close / base * 100 for day, close in rows}
    month_last: dict[int, tuple[date, float]] = {month_index(day): (day, close) for day, close in rows}
    ends = {i: close for i, (_, close) in month_last.items() if i < newest}
    returns = {i: (close / ends[i - 1] - 1) * 100 for i, close in ends.items() if i - 1 in ends}
    return_points = [[month_label(i), round(v, 4)] for i, v in returns.items()]
    missing = [month_label(i) for i in range(min(ends) + 1, max(ends) + 1) if i not in returns] if ends else []

    running = None
    if month_index(as_of) == newest and newest - 1 in ends:
        running = {
            "month": month_label(newest),
            "as_of": as_of.isoformat(),
            "return_pct": round((last_close / ends[newest - 1] - 1) * 100, 4),
        }

    drawdown = drawdown_section(levels, source)

    return {
        "symbol": symbol,
        "first_session": start.isoformat(),
        "as_of": as_of.isoformat(),
        "sessions": len(rows),
        "excluded_partial": excluded,
        "dropped_rows": dropped,
        "level": {
            **series(
                [[month_last[i][0].isoformat(), round(levels[month_last[i][0]], 4)] for i in ends],
                "monthly", "base 100 à la première séance", source,
            ),
            "latest": {"date": as_of.isoformat(), "level": round(levels[as_of], 4)},
        },
        "monthly_returns": {
            **series(return_points, "monthly", "%", source),
            "missing_months": missing,
        },
        "running_month": running,
        "rolling_returns": {f"{y}y": rolling(ends, y, source) for y in ROLLING_YEARS},
        "drawdown": drawdown,
        "seasonality": seasonality(returns, seasonality_note),
        "distribution": distribution(return_points, list(returns.values())),
    }
