"""Helpers purs pour l'enrichissement des quotes marchés (yfinance).

Fonctions stdlib uniquement, donc testables sans dépendance externe.
Format de sortie de `build_enriched_quote` :
    {symbol, name, price, change, percent_change, currency,
     perf_5d_pct, perf_1mo_pct, perf_ytd_pct,
     high_52w, low_52w, position_in_52w_pct,
     sparkline_30d, previous_close}
"""

from __future__ import annotations

from typing import Sequence


def _year_of(date_str: str) -> int | None:
    try:
        return int(str(date_str)[:4])
    except (ValueError, TypeError):
        return None


def compute_perf_n_back(closes: Sequence[float], n: int) -> float | None:
    """Variation % entre closes[-(n+1)] et closes[-1].

    Si l'historique disponible est < n+1, prend le plus ancien comme base.
    Retourne None si insuffisant (<2) ou base nulle.
    """
    if not closes or len(closes) < 2:
        return None
    last = closes[-1]
    idx = max(0, len(closes) - 1 - n)
    base = closes[idx]
    if not base:
        return None
    return (last - base) / base * 100.0


def compute_perf_ytd(closes: list[tuple[str, float]]) -> float | None:
    """closes : list (date_iso, value) triés ASC. Variation depuis 1er jan année courante."""
    if not closes:
        return None
    last_date_str, last_val = closes[-1]
    last_year = _year_of(last_date_str)
    if last_year is None:
        return None
    base: float | None = None
    for d, v in closes:
        if _year_of(d) == last_year:
            base = v
            break
    if not base:
        return None
    return (last_val - base) / base * 100.0


def compute_52w_position(price: float, high: float, low: float) -> float | None:
    if price is None or high is None or low is None or high <= low:
        return None
    return (price - low) / (high - low) * 100.0


def build_enriched_quote(
    symbol: str,
    closes: list[tuple[str, float]],
    currency: str | None,
) -> dict | None:
    """Construit la quote enrichie à partir d'une liste (date_iso, close) triée ASC."""
    if not closes:
        return None
    last_date, last = closes[-1]
    prev = closes[-2][1] if len(closes) >= 2 else last
    change = last - prev
    percent_change = (change / prev * 100.0) if prev else None
    values = [v for _, v in closes]
    high_52w = max(values)
    low_52w = min(values)
    pos = compute_52w_position(last, high_52w, low_52w)
    sparkline = values[-30:]
    return {
        "symbol": symbol,
        "name": symbol,
        "price": last,
        "change": change,
        "percent_change": percent_change,
        "currency": currency,
        "perf_5d_pct": compute_perf_n_back(values, 5),
        "perf_1mo_pct": compute_perf_n_back(values, 22),
        "perf_ytd_pct": compute_perf_ytd(closes),
        "high_52w": high_52w,
        "low_52w": low_52w,
        "position_in_52w_pct": pos,
        "sparkline_30d": sparkline,
        "previous_close": prev,
    }
