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

**3. `last_trade_time` est l'heure de New York sans fuseau.** 16:15:01 pour le
VIX, clôture `XCBF` à 21:15 UTC (§5.5) ; `timestamp` est l'heure de la
RÉPONSE, pas de la donnée, et n'est pas servi comme telle. La conversion en UTC
est faite ici et nommée.

**4. Aucune pente qualifiée.** Contango et backwardation ne sont pas écrits :
la courbe se sert, elle ne se juge pas (§4).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import pandas as pd

SHAPE_VERSION = "v1"
CALENDAR = "XCBF"
NEW_YORK = ZoneInfo("America/New_York")

# `VX/X6` : mensuelle. `VX47/X6` : hebdomadaire (numéro de semaine avant le `/`).
MONTHLY_SYMBOL = re.compile(r"^VX/[FGHJKMNQUVXZ]\d$")
SETTLEMENT_HEADER = "Product,Symbol,Expiration Date,Price"

WEEKLY_EXCLUDED_REASON = "weekly_contracts_copy_a_monthly_price"

# Les sept cotations différées lues en Phase 0 (§5.6), dans cet ordre.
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


# --- Cotations ----------------------------------------------------------------


def new_york_to_utc(raw: Any) -> str | None:
    """`2026-11-16T16:15:01` (New York, sans fuseau) -> ISO UTC, ou `None`."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        naive = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    if naive.tzinfo is not None:
        return naive.astimezone(timezone.utc).isoformat()
    return naive.replace(tzinfo=NEW_YORK).astimezone(timezone.utc).isoformat()


def build_index(symbol: str, label: str, body: Any) -> dict[str, Any]:
    """Une cotation différée ; `body` est le JSON rendu, ou `None` si muet."""
    base = {"symbol": symbol, "label": label}
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        return {**base, "status": "unavailable", "unavailable_reason": "source_unavailable",
                "value": None, "change": None, "change_pct": None, "prev_close": None,
                "last_trade_time_utc": None, "last_trade_time_new_york": None}
    value = _number(data.get("current_price"))
    raw_time = data.get("last_trade_time")
    return {
        **base,
        "status": "ok" if value is not None else "unavailable",
        "unavailable_reason": None if value is not None else "no_price",
        "value": value,
        "change": _number(data.get("price_change")),
        "change_pct": _number(data.get("price_change_percent")),
        "prev_close": _number(data.get("prev_day_close")),
        "last_trade_time_utc": new_york_to_utc(raw_time),
        "last_trade_time_new_york": raw_time if isinstance(raw_time, str) else None,
    }


# --- Historique du SKEW -------------------------------------------------------


def parse_skew_history(text: str | None) -> list[tuple[date, float]] | None:
    """`DATE,SKEW` puis `MM/JJ/AAAA,valeur` ; `None` si ce n'est pas le fichier."""
    if text is None:
        return None
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines or not lines[0].upper().startswith("DATE,SKEW"):
        return None
    points = []
    for ln in lines[1:]:
        parts = ln.split(",")
        if len(parts) < 2:
            continue
        try:
            d = datetime.strptime(parts[0], "%m/%d/%Y").date()
        except ValueError:
            continue
        value = _number(parts[1])
        if value is not None:
            points.append((d, value))
    points.sort()
    return points


def build_skew_history(points: list[tuple[date, float]] | None) -> dict[str, Any]:
    """Un an de SKEW finissant à la dernière ligne du fichier.

    Le fichier n'a pas la séance du jour avant la nuit (§5.6) : sa dernière
    date est servie (`history_last_date`), jamais supposée égale à la cotation.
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
