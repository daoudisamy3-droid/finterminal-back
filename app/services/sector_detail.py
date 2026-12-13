"""Un secteur en détail, lu sur son ETF SPDR depuis sa cotation (R79).

Protocole et mesures : `docs/phase0/detail-secteur.md`. Module PUR : il reçoit
les séances déjà lues, la route `/markets/sector-performance/{symbol}` les lit.

Ce que la Phase 0 a tranché, et que ce module applique :

- **les mois viennent des séances** (C1 : identiques aux bougies `1mo` de Yahoo à
  0,0002 point près) : une seule lecture sert la courbe et les baisses ;
- **un mois n'est entier que si la série porte une séance d'un mois postérieur**
  (C2) : le mois de cotation (décembre 1998, amputé) ne sert que de départ, le
  mois en cours sort à part dans `running_month` ;
- **ni asymétrie ni aplatissement** (C3 : erreur-type de 1,03 sur XLE, pour 1,0) ;
- **la saisonnalité est servie avec ce qu'elle vaut** (C4 : un ETF sur onze
  s'écarte du hasard au seuil de 5 %, ce que onze essais produisent souvent).

Aucun classement, aucun mot de jugement : des nombres datés.
"""

from __future__ import annotations

import statistics
from datetime import date
from typing import Any

from app.services.risk_metrics import drawdown_block, underwater_weekly
from app.services.sector_performance import BASIS, PANEL, clean_rows

SOURCE = "yfinance"
HISTORY_PERIOD = "max"
ROLLING_YEARS: tuple[int, ...] = (1, 3, 5, 10)
REASON_INSUFFICIENT_HISTORY = "insufficient_history"

SEASONALITY_NOTE = (
    "Moyennes passées, mois par mois du calendrier. Mesuré le 2026-12-13 sur les "
    "onze ETF, au seuil de 5 % : ces écarts entre mois ne se distinguent du "
    "hasard que pour un seul (XLB), et onze essais au hasard en donnent souvent "
    "un. Ils ne disent rien du prochain mois."
)


def _month(index: int) -> str:
    return f"{(index - 1) // 12:04d}-{(index - 1) % 12 + 1:02d}"


def _index(day: date) -> int:
    return day.year * 12 + day.month


def _series(points: list[list[Any]], frequency: str, unit: str) -> dict[str, Any]:
    """Une série et ce qu'il faut pour la lire seule : début, source, fréquence."""
    return {
        "source": SOURCE,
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


def _rolling(ends: dict[int, float], years: int) -> dict[str, Any]:
    """Rendement annualisé sur `years` ans, à chaque fin de mois qui a son départ."""
    points = [
        [_month(i), round(((close / ends[i - 12 * years]) ** (1 / years) - 1) * 100, 4)]
        for i, close in ends.items()
        if i - 12 * years in ends
    ]
    values = [v for _, v in points]
    return {
        **_series(points, "monthly", "% par an"),
        "latest": {"month": points[-1][0], "value_pct": points[-1][1]} if points else None,
        "min": _extreme(points, min),
        "median_pct": round(statistics.median(values), 4) if values else None,
        "max": _extreme(points, max),
        "negative": sum(v < 0 for v in values),
        "unavailable_reason": None if points else REASON_INSUFFICIENT_HISTORY,
    }


def _seasonality(returns: dict[int, float]) -> dict[str, Any]:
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
    return {"months": rows, "note": SEASONALITY_NOTE}


def _distribution(points: list[list[Any]], values: list[float]) -> dict[str, Any]:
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


def build(
    symbol: str,
    bars: list[dict[str, Any]],
    partial_last: str | None,
    close_basis: str | None,
) -> dict[str, Any] | None:
    """Le bloc `data` de la route ; `None` si aucune séance complète n'est lisible.

    `partial_last` est la séance en cours nommée par `partial_candles` : sa
    clôture est écartée, mais elle prouve que le mois d'avant est fini.
    """
    rows, dropped = clean_rows(bars)
    newest = _index(rows[-1][0]) if rows else 0
    excluded = None
    if rows and partial_last and rows[-1][0].isoformat() == partial_last:
        excluded = partial_last
        rows = rows[:-1]
    if not rows:
        return None

    start, base = rows[0]
    as_of, last_close = rows[-1]
    levels = {day: close / base * 100 for day, close in rows}
    month_last: dict[int, tuple[date, float]] = {_index(day): (day, close) for day, close in rows}
    ends = {i: close for i, (_, close) in month_last.items() if i < newest}
    returns = {i: (close / ends[i - 1] - 1) * 100 for i, close in ends.items() if i - 1 in ends}
    return_points = [[_month(i), round(v, 4)] for i, v in returns.items()]
    missing = [_month(i) for i in range(min(ends) + 1, max(ends) + 1) if i not in returns] if ends else []

    running = None
    if _index(as_of) == newest and newest - 1 in ends:
        running = {
            "month": _month(newest),
            "as_of": as_of.isoformat(),
            "return_pct": round((last_close / ends[newest - 1] - 1) * 100, 4),
        }

    drawdown = drawdown_block(levels)
    for key in ("max_drawdown_pct", "current_drawdown_pct"):
        if drawdown[key] is not None:
            drawdown[key] = round(drawdown[key], 4)
    drawdown["underwater"] = {
        **_series([[d, round(v, 4)] for d, v in underwater_weekly(levels)], "weekly", "%"),
        "rule": "pire baisse de la semaine ISO, datée de sa dernière séance",
    }

    adjusted = close_basis == "source_adj_close"
    return {
        "symbol": symbol,
        "gics_sector": PANEL[symbol],
        "first_session": start.isoformat(),
        "as_of": as_of.isoformat(),
        "sessions": len(rows),
        "excluded_partial": excluded,
        "dropped_rows": dropped,
        "basis": BASIS if adjusted else None,
        "basis_unavailable_reason": None if adjusted
        else f"close_basis_not_adjusted:{close_basis}",
        "month_definition": (
            "dernière séance du mois sur dernière séance du mois précédent ; mois "
            "entiers seulement, ni le mois de cotation ni le mois en cours"
        ),
        "level": {
            **_series(
                [[month_last[i][0].isoformat(), round(levels[month_last[i][0]], 4)] for i in ends],
                "monthly", "base 100 à la première séance",
            ),
            "latest": {"date": as_of.isoformat(), "level": round(levels[as_of], 4)},
        },
        "monthly_returns": {
            **_series(return_points, "monthly", "%"),
            "missing_months": missing,
        },
        "running_month": running,
        "rolling_returns": {f"{y}y": _rolling(ends, y) for y in ROLLING_YEARS},
        "drawdown": drawdown,
        "seasonality": _seasonality(returns),
        "distribution": _distribution(return_points, list(returns.values())),
        "related": {
            "recent_performance_and_weight": "/api/v1/markets/sector-performance",
            "sector_fundamentals": "/api/v1/markets/sector-fundamentals",
            "sp500_valuation_history": "/api/v1/markets/valuation-history",
        },
    }
