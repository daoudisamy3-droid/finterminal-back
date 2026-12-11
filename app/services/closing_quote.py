"""D147-1 — la séance close sans clôture, complétée par la cotation qui la clôt.

Mesuré en D147-0 (`docs/phase0/veille-sans-cours.md`) : le matin, avant
l'ouverture européenne, Yahoo sert la ligne de la veille avec son volume et
sans clôture — et la série ajustée sans aucun des quatre prix, yfinance tirant
son facteur de la clôture (`AIXA.DE`, 10/12 : indicateurs arrêtés au 09/12).
32 titres sur 68, huit places européennes, aucun en Asie ni à New York. La
cotation qui clôt la séance — datée du jour de la séance, à la cloche publiée
ou après (règle de D91) — égale la ligne écrite ensuite dans 23 cas sur 23,
pour chacun des quatre prix.

Rejoué par cette fonction sur TOUT le gel, les six titres lus avant les
critères compris : clôture juste 26 cas sur 26. Un plus bas diffère
(`MC.PA`, 386,75 contre 386,50 écrit ensuite), mais c'est la SOURCE qui l'a
révisé : sa propre ligne cotée portait 386,75 au même instant. Ouverture, plus
haut et plus bas de la cotation égalent ceux de la ligne cotée lue dans la même
minute, 182 lectures sur 182 : la cotation ne sert rien que la série cotée ne
serve déjà, elle rend à la série ajustée ce que yfinance lui a retiré.

Trois gardes, toutes avant d'écrire un prix :

- **la place est une des huit mesurées** ; ailleurs rien n'est jugé ;
- **la ligne est la dernière séance close** de la place, au calendrier publié,
  et la cotation la clôt ;
- **la cotation porte le volume de la ligne**, à l'unité : 158 lectures sur 158
  au gel. Un écart dit une autre séance, ou une division que la série porte
  déjà et la cotation pas encore (D144).

Sur une série ajustée, un coupon détaché après la séance peut déjà rebaser sa
ligne, jamais la cotation : non mesuré, donc refusé.

Seule une ligne SANS CLÔTURE fait lire la cotation, et seuls ses prix absents
sont écrits. Rien n'est inventé : un prix que ces gardes ne prouvent pas reste
`null`, et la ligne dit pourquoi (`closing_quote_check`). Seule la dernière
ligne est lue ; la fenêtre où la source retire la ligne (08:08 à 08:24 UTC au
gel) n'est pas couverte.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import pandas as pd

# Les huit places où la Phase 0 a vu la ligne trouée et jugé la cotation :
# code `exchange` de Yahoo -> calendrier publié.
MEASURED_PLACES: dict[str, str] = {
    "GER": "XETR",
    "PAR": "XPAR",
    "LSE": "XLON",
    "AMS": "XAMS",
    "MIL": "XMIL",
    "MCE": "XMAD",
    "EBS": "XSWX",
    "STO": "XSTO",
}

QUOTE_FIELDS: dict[str, str] = {
    "Open": "regularMarketOpen",
    "High": "regularMarketDayHigh",
    "Low": "regularMarketDayLow",
    "Close": "regularMarketPrice",
}

RULE = (
    "la derniere seance close de la place, sans cloture, prend ses prix absents de "
    "la cotation datee de ce jour a la cloche publiee ou apres, de meme volume (D147-0)"
)


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _missing(row: Mapping[str, Any]) -> list[str]:
    """Les prix absents, ou à 0 : jamais une cotation (même règle que D121)."""
    return [k for k in QUOTE_FIELDS if not _finite(row.get(k))]


def last_row_holed(rows: Sequence[Mapping[str, Any]]) -> bool:
    """La dernière ligne est-elle sans clôture ? Seul cas où la cotation est lue."""
    return bool(rows) and not _finite(rows[-1].get("Close"))


def _row_day(row: Mapping[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(row.get("Date"))[:10])
    except ValueError:
        return None


def last_closed_session(mic: str, now: datetime) -> tuple[date, datetime] | None:
    """(séance, cloche UTC) : la dernière séance close à `now`. `None` hors bornes."""
    calendar = xcals.get_calendar(mic)
    stamp = pd.Timestamp(now.astimezone(timezone.utc).date())
    start, end = stamp - pd.Timedelta(days=12), stamp + pd.Timedelta(days=1)
    if start < calendar.first_session or end > calendar.last_session:
        return None
    for session in reversed(calendar.sessions_in_range(start, end)):
        bell = calendar.session_close(session).to_pydatetime()
        if bell <= now:
            return session.date(), bell
    return None


def _epoch(value: Any) -> datetime | None:
    number = _finite(value)
    return datetime.fromtimestamp(number, tz=timezone.utc) if number else None


def _verdict(
    row: Mapping[str, Any], info: Mapping[str, Any] | None, adjusted: bool, now: datetime
) -> tuple[str | None, dict[str, Any]]:
    """(raison du refus ou `None`, faits lus) pour une dernière ligne sans clôture."""
    facts: dict[str, Any] = {"session": None, "session_close": None, "quote_time": None}
    if info is None or any(not _finite(info.get(QUOTE_FIELDS[k])) for k in _missing(row)):
        return "quote_unreadable", facts
    mic = MEASURED_PLACES.get(str(info.get("exchange")))
    if mic is None:
        return "place_not_measured", facts
    closed = last_closed_session(mic, now)
    quoted_at = _epoch(info.get("regularMarketTime"))
    try:
        tz = ZoneInfo(str(info.get("exchangeTimezoneName")))
    except (KeyError, ValueError):
        tz = None
    if closed is None or quoted_at is None or tz is None:
        return "quote_unreadable", facts
    day, bell = closed
    facts.update(session=day.isoformat(), session_close=bell.isoformat(),
                 quote_time=quoted_at.isoformat())
    if _row_day(row) != day:
        return "row_not_last_closed_session", facts
    if quoted_at.astimezone(tz).date() != day:
        return "quote_not_dated_session", facts
    if quoted_at < bell:
        return "quote_before_session_close", facts
    volume, quoted_volume = _finite(row.get("Volume")), _finite(info.get("regularMarketVolume"))
    if volume is None or volume != quoted_volume:
        return "volume_differs", facts
    if adjusted:
        detached = _epoch(info.get("exDividendDate"))
        if detached is not None and day < detached.astimezone(tz).date() <= now.astimezone(tz).date():
            return "dividend_after_session", facts
    return None, facts


def fill_last_closed_session(
    rows: Sequence[Mapping[str, Any]],
    info: Mapping[str, Any] | None,
    *,
    adjusted: bool,
    now: datetime,
) -> list[dict[str, Any]]:
    """La série, sa dernière ligne sans clôture complétée ou nommée. Intacte sinon.

    `info` : le `.info` de yfinance lu au même instant, `None` s'il a levé.
    `adjusted` : la série est-elle rebasée des coupons (`auto_adjust=True`).
    """
    out = [dict(row) for row in rows]
    if not last_row_holed(out):
        return out
    last = out[-1]
    missing = _missing(last)
    reason, facts = _verdict(last, info, adjusted, now)
    # Refusé, les prix restent tels que la source les sert (NaN, `null` au JSON) :
    # les appelants lisent déjà cette forme, `None` en serait une seconde.
    if reason is None:
        for key in missing:
            last[key] = float(info[QUOTE_FIELDS[key]])  # type: ignore[index]
    last["corrected_fields"] = {
        **(last.get("corrected_fields") or {}),
        **dict.fromkeys(missing, "unavailable" if reason else "closing_quote"),
    }
    last["closing_quote_check"] = {
        "status": "unavailable" if reason else "filled",
        "reason": reason,
        "rule": RULE,
        **facts,
    }
    return out
