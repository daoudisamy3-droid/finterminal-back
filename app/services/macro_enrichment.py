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
from datetime import date, datetime, timedelta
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


def is_weekly(items: list[tuple[date, float]]) -> bool:
    """Série hebdomadaire : les huit derniers écarts valent tous 6 à 8 jours.

    Un quotidien ouvré a des écarts de 1 à 3 jours, un mensuel de 28 à 31 : aucun
    ne passe ce critère (D231, mesuré sur FRED le 2026-12-20).
    """
    gaps = [(b[0] - a[0]).days for a, b in zip(items[-9:], items[-8:])]
    return len(gaps) == 8 and all(6 <= g <= 8 for g in gaps)


def find_reference(
    items: list[tuple[date, float]], target: date, weekly: bool
) -> tuple[date, float] | None:
    """Observation de référence : à ou avant la cible, sauf série hebdomadaire.

    Hebdomadaire, la cible tombe presque toujours entre deux mercredis : « à ou
    avant » prenait la semaine d'avant, soit 371 jours pour « 1 an » (D231).
    On prend l'observation la plus proche, la plus ancienne en cas d'égalité.
    """
    if not weekly:
        return find_value_at_or_before(items, target)
    if not items or target < items[0][0] - timedelta(days=3):
        return None
    return min(items, key=lambda p: (abs((p[0] - target).days), p[0]))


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
    weekly = is_weekly(items)

    for label, months in (("3mo", 3), ("6mo", 6), ("1y", 12)):
        target = shift_months(last_date, months)
        ref = find_reference(items, target, weekly)
        out[f"ref_date_{label}"] = ref[0].isoformat() if ref else None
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


# Lot 10b-1 : l'élan 3 mois contre 12 mois, sur ces trois séries seulement.
# Mesuré à 10b-0 sur 322 mois (`docs/phase0/regime-croissance.md`) : le niveau
# moyen 3 mois contre 12 dit autre chose que les variations déjà affichées sur
# l'emploi (sens minoritaire 19,25 % des mois) et la production (31,37 %) ; le
# rythme mensuel moyen, lui, se déduit de l'écran à 99-100 %, il est servi à
# côté parce que les ventes n'affichent pas leur variation 3 mois.
MOMENTUM_SERIES: frozenset[str] = frozenset({"PAYEMS", "INDPRO", "RSAFS"})
MOMENTUM_NOTES: dict[str, str] = {
    "RSAFS": (
        "Ventes en dollars courants : la hausse des prix pousse leur niveau. "
        "De 2000-01 à 2026-10, la moyenne 3 mois a dépassé celle de 12 mois "
        "sur 92,86 % des mois (mesuré le 2026-12-01, lot 10b-0)."
    ),
}
_MOMENTUM_MONTHS = 13  # 12 variations mensuelles = 13 niveaux consécutifs


def _month_index(d: date) -> int:
    return d.year * 12 + d.month


def build_momentum(history_12mo: list[dict], series_id: str) -> dict:
    """Moyenne des niveaux 3 mois contre 12, et rythme mensuel moyen 3 contre 12.

    Lit les 13 derniers points de `history_12mo` (déjà servi). Un mois manquant
    dans la fenêtre rend tout `null` avec sa raison : une moyenne sur des mois
    non consécutifs ne serait plus « les 3 derniers mois ». Ni seuil ni
    étiquette.
    """
    window = history_12mo[-_MOMENTUM_MONTHS:]
    out: dict = {
        "window_start": window[0]["date"] if window else None,
        "window_end": window[-1]["date"] if window else None,
        "level_avg_3m": None,
        "level_avg_12m": None,
        "level_avg_gap_pct": None,
        "monthly_change_avg_3m_pct": None,
        "monthly_change_avg_12m_pct": None,
        "unavailable_reason": None,
    }
    if series_id in MOMENTUM_NOTES:
        out["note"] = MOMENTUM_NOTES[series_id]
    dates = [parse_iso_date(p["date"]) for p in window]
    levels = [p["value"] for p in window]
    if not window or None in dates:
        out["unavailable_reason"] = "fewer_than_13_months"
        return out
    # `history_12mo` coupe à un an : un mois manquant y laisse 12 points, pas 13.
    span = _month_index(dates[-1]) - _month_index(dates[0])  # type: ignore[arg-type]
    if span != len(window) - 1:
        out["unavailable_reason"] = "month_missing_in_window"
        return out
    if len(window) < _MOMENTUM_MONTHS:
        out["unavailable_reason"] = "fewer_than_13_months"
        return out
    if any(v is None or v <= 0 for v in levels):
        out["unavailable_reason"] = "non_positive_level"
        return out
    avg3 = sum(levels[-3:]) / 3
    avg12 = sum(levels[-12:]) / 12
    monthly = [levels[k] / levels[k - 1] - 1 for k in range(1, _MOMENTUM_MONTHS)]
    out["level_avg_3m"] = avg3
    out["level_avg_12m"] = avg12
    out["level_avg_gap_pct"] = (avg3 / avg12 - 1) * 100.0
    out["monthly_change_avg_3m_pct"] = sum(monthly[-3:]) / 3 * 100.0
    out["monthly_change_avg_12m_pct"] = sum(monthly) / 12 * 100.0
    return out
