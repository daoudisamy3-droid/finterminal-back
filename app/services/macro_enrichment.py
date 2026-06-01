"""Helpers purs pour l'enrichissement des séries macro (FRED/ECB).

Fournit pour chaque indicateur :
    value, date,
    value_3mo_ago / 6mo / 1y,
    change_*_abs (delta),
    change_*_pct (None si série rate-like : taux, %, spreads),
    history_12mo: [{date, value}, ...]
"""

from __future__ import annotations

import calendar
from datetime import date, datetime
from typing import Iterable


def parse_ecb_period(period_str: str | None) -> date | None:
    """Convertit une étiquette de période SDMX-JSON en date.

    Gère : "YYYY-MM-DD" (daily), "YYYY-MM" (monthly), "YYYY-Qn" (quarterly), "YYYY" (annual).
    Pour les périodes non quotidiennes, renvoie le 1er jour de la période.
    """
    if not period_str:
        return None
    s = str(period_str).strip()
    if "-Q" in s:
        try:
            y, q = s.split("-Q")
            month = (int(q) - 1) * 3 + 1
            return date(int(y), month, 1)
        except (ValueError, IndexError):
            return None
    if len(s) == 10:
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None
    if len(s) == 7:
        try:
            return date.fromisoformat(s + "-01")
        except ValueError:
            return None
    if len(s) == 4:
        try:
            return date(int(s), 1, 1)
        except ValueError:
            return None
    return None


def parse_iso_date(value: str | date | datetime | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def shift_months(d: date, months: int) -> date:
    """Recule de N mois en bornant au dernier jour du mois si nécessaire."""
    y = d.year
    m = d.month - months
    while m <= 0:
        m += 12
        y -= 1
    while m > 12:
        m -= 12
        y += 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, day)


def find_value_at_or_before(
    history: list[tuple[date, float]], target: date
) -> tuple[date, float] | None:
    """`history` trié ASC. Retourne la dernière (d, v) avec d <= target, sinon None."""
    best: tuple[date, float] | None = None
    for d, v in history:
        if d <= target:
            best = (d, v)
        else:
            break
    return best


def build_enriched_indicator(
    history: Iterable[tuple[date, float]],
    is_rate_like: bool,
) -> dict | None:
    """Construit un indicateur enrichi à partir de la série brute.

    `history` : itérable de (date, value), valeurs déjà filtrées non-null.
    `is_rate_like` : True pour les taux/spreads/% (variation en pp uniquement → pct = null).
    """
    items = sorted(history, key=lambda x: x[0])
    if not items:
        return None
    last_date, last_val = items[-1]
    out: dict = {"value": last_val, "date": last_date.isoformat()}

    for label, months in (("3mo", 3), ("6mo", 6), ("1y", 12)):
        target = shift_months(last_date, months)
        ref = find_value_at_or_before(items, target)
        if ref is None:
            out[f"value_{label}_ago"] = None
            out[f"change_{label}_abs"] = None
            out[f"change_{label}_pct"] = None
            continue
        ref_val = ref[1]
        out[f"value_{label}_ago"] = ref_val
        out[f"change_{label}_abs"] = last_val - ref_val
        if is_rate_like or ref_val == 0:
            out[f"change_{label}_pct"] = None
        else:
            out[f"change_{label}_pct"] = (last_val - ref_val) / ref_val * 100.0

    one_year_ago = shift_months(last_date, 12)
    out["history_12mo"] = [
        {"date": d.isoformat(), "value": v}
        for d, v in items
        if d >= one_year_ago
    ]
    return out
