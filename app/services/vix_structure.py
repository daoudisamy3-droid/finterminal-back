"""Structure par terme des futures VIX, SKEW et indices Cboe — la forme servie (R23-1).

Fonctions PURES : aucune requête, aucune horloge implicite. Le client
(`app/services/cboe.py`) lit les fichiers, ce module les transcrit. Chaque
décision ci-dessous vient d'une mesure de `docs/phase0/vix-structure.md`.

**1. La courbe vient du fichier de règlement, mensuelles seules.** Le fichier
`settlement/csv?dt=` et l'historique par contrat donnent les mêmes prix (écart
0,0 sur 9 contrats sur 9, §5.2) : une requête au lieu de neuf. Les
hebdomadaires sont ÉCARTÉES : 5 sur 5 recopient le prix d'une mensuelle (§5.3),
les servir fabriquerait cinq points de courbe.

**2. Le fichier ne porte pas sa date : elle vient du calendrier `XCBF`.**
Demandé pour un jour pas encore réglé, il rend la veille à l'identique et sans
le dire (§5.4). La date servie est donc la dernière séance `XCBF` dont la
clôture est PASSÉE, jamais la date du jour ni une date tirée du contenu. Et
parce qu'entre la clôture (21:15 UTC) et la publication le fichier peut encore
rendre la veille, il est comparé au fichier de la séance précédente : deux
contenus identiques veulent dire « pas encore réglé », et c'est la séance
précédente qui est servie, avec `settlement_pending`.

**3. Les indices sont des CLÔTURES quotidiennes (D53).** Les cotations différées
refusent depuis le 2026-11-27 (403) et un refus ne se contourne pas ; les
fichiers `<S>_History.csv` publics répondent. Ils ne portent aucune heure : seule
la séance est servie. Une ligne datée d'un jour sans séance `XCBF` close (le VIX
en portait une au 26/11, Thanksgiving) n'est pas une clôture
(`docs/phase0/vix-clotures.md`).

**4. Aucune pente qualifiée.** Contango et backwardation ne sont pas écrits :
la courbe se sert, elle ne se juge pas (§4).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

import exchange_calendars as xcals
import pandas as pd

SHAPE_VERSION = "v2"
CALENDAR = "XCBF"

# `VX/X6` : mensuelle. `VX47/X6` : hebdomadaire (numéro de semaine avant le `/`).
MONTHLY_SYMBOL = re.compile(r"^VX/[FGHJKMNQUVXZ]\d$")
SETTLEMENT_HEADER = "Product,Symbol,Expiration Date,Price"

WEEKLY_EXCLUDED_REASON = "weekly_contracts_copy_a_monthly_price"

# Les sept indices servis, dans cet ordre (§5.6).
INDICES: tuple[tuple[str, str], ...] = (
    ("VIX", "Cboe Volatility Index (30 jours)"),
    ("VIX9D", "Cboe S&P 500 9-Day Volatility Index"),
    ("VIX3M", "Cboe S&P 500 3-Month Volatility Index"),
    ("VIX6M", "Cboe S&P 500 6-Month Volatility Index"),
    ("VVIX", "Cboe VIX of VIX Index"),
    ("SKEW", "Cboe SKEW Index"),
    ("VIX1D", "Cboe S&P 500 1-Day Volatility Index"),
)

# Un an de SKEW : 252 points mesurés, 9 295 o compacts (§5.7).
SKEW_HISTORY_DAYS = 365


def _number(raw: Any) -> float | None:
    """Un nombre fini, ou `None`. Un booléen n'est pas un nombre."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        value = float(raw)
    elif isinstance(raw, str) and raw.strip():
        try:
            value = float(raw.strip())
        except ValueError:
            return None
    else:
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return value


# --- Séance -------------------------------------------------------------------


def last_closed_session(now: datetime) -> dict[str, Any]:
    """La dernière séance `XCBF` close à `now`, et la précédente.

    Hors bornes du calendrier : `None` nommé, jamais une date devinée.
    """
    cal = xcals.get_calendar(CALENDAR)
    minute = pd.Timestamp(now).tz_convert("UTC") if now.tzinfo else pd.Timestamp(now, tz="UTC")
    if not cal.first_minute <= minute <= cal.last_minute:
        return {"session": None, "previous": None, "close_utc": None,
                "unavailable_reason": "outside_calendar_bounds"}
    day = pd.Timestamp(minute.date())
    session = day if cal.is_session(day) else cal.date_to_session(day, direction="previous")
    if cal.session_close(session) > minute:
        session = cal.previous_session(session)
    previous = cal.previous_session(session)
    return {
        "session": session.date(),
        "previous": previous.date(),
        "close_utc": cal.session_close(session).tz_convert("UTC").isoformat(),
        "unavailable_reason": None,
    }


# --- Fichier de règlement -----------------------------------------------------


def parse_settlement(text: str | None) -> list[dict[str, str]] | None:
    """Les lignes `VX` du fichier, telles quelles ; `None` si ce n'est pas le fichier.

    Un fichier réduit à son en-tête rend `[]` : c'est un jour sans séance
    (dimanche, Labor Day, §5.4), pas une panne.
    """
    if text is None:
        return None
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines or not lines[0].startswith(SETTLEMENT_HEADER):
        return None
    rows = []
    for ln in lines[1:]:
        parts = ln.split(",")
        if len(parts) < 4 or parts[0] != "VX":
            continue
        rows.append({"symbol": parts[1], "expiry": parts[2], "price": parts[3]})
    return rows


def build_curve(
    session: date,
    rows: list[dict[str, str]],
    previous_rows: list[dict[str, str]] | None,
    previous_session: date,
) -> dict[str, Any]:
    """La courbe des mensuelles à `session`.

    `previous_rows` est le fichier de la séance précédente : identique à
    `rows`, il dit que `session` n'est pas encore réglée (§5.4), et la courbe
    servie est alors celle de `previous_session`.
    """
    # Fichier précédent illisible : le retard ne se détecte pas, il se dit
    # (`None`), et la séance demandée est servie.
    pending = None if previous_rows is None else (bool(rows) and rows == previous_rows)
    served = previous_session if pending else session
    monthly, weekly = [], 0
    for r in rows:
        if not MONTHLY_SYMBOL.match(r["symbol"]):
            weekly += 1
            continue
        try:
            expiry = date.fromisoformat(r["expiry"])
        except ValueError:
            expiry = None
        monthly.append({
            "symbol": r["symbol"],
            "expiry": expiry.isoformat() if expiry else None,
            "days_to_expiry": (expiry - served).days if expiry else None,
            "settlement": _number(r["price"]),
        })
    monthly.sort(key=lambda c: (c["expiry"] is None, c["expiry"] or ""))
    return {
        "status": "ok" if monthly else "unavailable",
        "unavailable_reason": None if monthly else "no_monthly_contract",
        "session_date": served.isoformat(),
        "requested_session_date": session.isoformat(),
        "settlement_pending": pending,
        "calendar": CALENDAR,
        "contracts": monthly,
        "weekly_excluded": weekly,
        "weekly_excluded_reason": WEEKLY_EXCLUDED_REASON if weekly else None,
    }


def unavailable_curve(session: date | None, reason: str) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "unavailable_reason": reason,
        "session_date": None,
        "requested_session_date": session.isoformat() if session else None,
        "settlement_pending": None,
        "calendar": CALENDAR,
        "contracts": [],
        "weekly_excluded": None,
        "weekly_excluded_reason": None,
    }


# --- Clôtures des indices -----------------------------------------------------


def parse_daily_closes(text: str | None, symbol: str) -> list[tuple[date, float]] | None:
    """`DATE,…,CLOSE` ou `DATE,<symbole>` ; `None` si ce n'est pas le fichier.

    Une ligne sans clôture numérique est sautée, jamais lue comme zéro.
    """
    if text is None:
        return None
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines:
        return None
    header = lines[0].upper().split(",")
    column = next((header.index(c) for c in ("CLOSE", symbol) if c in header), None)
    if header[0] != "DATE" or column is None:
        return None
    points = []
    for ln in lines[1:]:
        parts = ln.split(",")
        if len(parts) <= column:
            continue
        try:
            d = datetime.strptime(parts[0], "%m/%d/%Y").date()
        except ValueError:
            continue
        value = _number(parts[column])
        if value is not None:
            points.append((d, value))
    points.sort()
    return points


def _is_closed_session(cal: Any, day: date, now: pd.Timestamp) -> bool:
    stamp = pd.Timestamp(day)
    if not cal.first_session <= stamp <= cal.last_session:
        return False
    return cal.is_session(stamp) and cal.session_close(stamp) <= now


def build_index(
    symbol: str, label: str, points: list[tuple[date, float]] | None, now: datetime
) -> dict[str, Any]:
    """La dernière clôture de séance à `now`, et la variation contre la précédente."""
    cal = xcals.get_calendar(CALENDAR)
    minute = pd.Timestamp(now).tz_convert("UTC")
    last: list[tuple[date, float]] = []
    for d, v in reversed(points or []):
        if _is_closed_session(cal, d, minute):
            last.append((d, v))
            if len(last) == 2:
                break
    reason = "source_unavailable" if points is None else (None if last else "no_rows")
    session, value = last[0] if last else (None, None)
    prev_session, prev = last[1] if len(last) > 1 else (None, None)
    change = None if prev is None else round(value - prev, 2)
    return {
        "symbol": symbol,
        "label": label,
        "status": "ok" if last else "unavailable",
        "unavailable_reason": reason,
        "value_kind": "daily_close",
        "value": None if value is None else round(value, 2),
        "session_date": session.isoformat() if session else None,
        "change": change,
        "change_pct": round(change / prev * 100, 2) if change is not None and prev else None,
        "prev_close": None if prev is None else round(prev, 2),
        "prev_session_date": prev_session.isoformat() if prev_session else None,
    }


# --- Historique du SKEW -------------------------------------------------------


def build_skew_history(points: list[tuple[date, float]] | None) -> dict[str, Any]:
    """Un an de SKEW finissant à la dernière ligne du fichier.

    Le fichier n'a pas la séance du jour avant la nuit (§5.6) : sa dernière
    date est servie (`history_last_date`), jamais supposée égale au jour lu.
    """
    if not points:
        return {"status": "unavailable",
                "unavailable_reason": "source_unavailable" if points is None else "no_rows",
                "history_last_date": None, "window_days": SKEW_HISTORY_DAYS, "points": []}
    last = points[-1][0]
    start = last - timedelta(days=SKEW_HISTORY_DAYS)
    return {
        "status": "ok",
        "unavailable_reason": None,
        "history_last_date": last.isoformat(),
        "window_days": SKEW_HISTORY_DAYS,
        "points": [{"date": d.isoformat(), "value": round(v, 2)} for d, v in points if d > start],
    }
