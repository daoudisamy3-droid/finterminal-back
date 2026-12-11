"""D143 — après une division, la veille de Yahoo est-elle restée à l'ancienne échelle ?

Mesuré à D143-0 (`docs/phase0/division-veille.md`) : après le premier échange
qui suit une division, certaines cotations servent encore la veille d'AVANT,
non divisée — `BID.VN` −16,5 % au lieu de −1,5 %, `BUCIM.IS` (Istanbul) et
`SPAL.NS` (Inde) aussi ; `SPAL.BO`, même société et même jour, est juste. Le
défaut est par cotation, rien dans le nom ne l'annonce.

Règle R1, retenue sur 6 lectures « non divisée » sur 6, 0 sur 15 « divisée » et
0 sur 30 témoins portant une division fictive de 117 pour 100 : la veille servie
divisée par la dernière clôture quotidienne d'AVANT le jour du dernier échange
vaut le rapport de la division, à 2 % près. La série quotidienne la distingue
d'une vraie chute, que la cotation seule confond.

Ce qui en sort : la veille et la variation à `null` avec leur raison. Rien
n'est recalculé — la variation « corrigée » s'écartait de 1,41 point sur
`SPAL.NS` (V3, seuil 0,5). Pure : aucune lecture ici.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

TOLERANCE = 0.02
# Sous 1,1, une division se confond avec un écart de séance (D143-0, « non jugée »).
SMALLEST_RATIO = math.log(1.1)
# Borne de COÛT, pas une mesure : la règle lit la série et ne dépend pas du jour,
# elle reste juste au-delà. La durée de l'état n'est pas mesurée (V4) ; `BID.VN`
# a servi la veille non divisée jusqu'à deux jours après sa division au moins.
RECHECK_DAYS = 14

RULE = (
    "Veille servie divisée par la dernière clôture quotidienne d'avant le jour du "
    "dernier échange : égale au rapport de la division à 2 % près, elle est restée "
    "à l'ancienne échelle (D143-0, 6 lectures sur 6, aucune fausse alerte sur 45)."
)
NULLED = ("previousClose", "change", "changePercentage")


def _local_day(stamp: float, zone: ZoneInfo):
    return datetime.fromtimestamp(stamp, timezone.utc).astimezone(zone).date()


def latest_split(events: list[dict[str, Any]], traded: float) -> dict[str, Any] | None:
    """La dernière division entrée en vigueur au plus tard au dernier échange."""
    passed = [e for e in events if e.get("at") is not None and e["at"] <= traded]
    return max(passed, key=lambda e: e["at"]) if passed else None


def is_recent(split: dict[str, Any] | None, traded: float) -> bool:
    return split is not None and traded - split["at"] <= RECHECK_DAYS * 86400


def undivided(
    previous: float, traded: float, zone: str, ratio: float, daily: list[list[Any]]
) -> bool | None:
    """R1. `None` : aucune clôture quotidienne d'avant le jour du dernier échange."""
    tz = ZoneInfo(zone)
    day = _local_day(traded, tz)
    closes = [c for stamp, c in daily if c and _local_day(stamp, tz) < day]
    if not closes:
        return None
    return abs(previous / closes[-1] / ratio - 1) <= TOLERANCE


def check(row: dict[str, Any], info: dict[str, Any], events, daily) -> dict[str, Any]:
    """Le bloc `previous_close_check` ; met `NULLED` à `None` sur la ligne si R1 parle.

    `events` : le plan de `get_split_events`, ou une exception (plan illisible).
    `daily` : `[[instant, clôture], …]`, une exception, ou `None` (pas lu : aucune
    division récente).
    """
    traded, zone = info.get("regularMarketTime"), info.get("exchangeTimezoneName")
    previous = row.get("previousClose")
    if isinstance(events, Exception):
        return {"status": "unverifiable", "reason": "split_plan_unreadable"}
    if not traded or not zone or not previous:
        return {"status": "unverifiable", "reason": "quote_not_dated"}
    split = latest_split(events, traded)
    if not is_recent(split, traded):
        return {"status": "no_recent_split"}
    block = {
        "split_day": split["day"][:10],
        "split_ratio": split["ratio"],
        "rule": RULE,
    }
    if abs(math.log(split["ratio"])) < SMALLEST_RATIO:
        return {"status": "ratio_too_small_to_judge", **block}
    if isinstance(daily, Exception) or daily is None:
        return {"status": "unverifiable", "reason": "daily_closes_unreadable", **block}
    verdict = undivided(previous, traded, zone, split["ratio"], daily)
    if verdict is None:
        return {"status": "unverifiable", "reason": "no_daily_close_before_session", **block}
    if not verdict:
        return {"status": "split_adjusted", **block}
    for key in NULLED:
        row[key] = None
    return {"status": "previous_close_not_split_adjusted", **block}


def needs_daily(info: dict[str, Any], events) -> bool:
    """La série quotidienne n'est lue que si une division récente est passée."""
    traded = info.get("regularMarketTime")
    if isinstance(events, Exception) or not traded:
        return False
    split = latest_split(events, traded)
    return is_recent(split, traded) and abs(math.log(split["ratio"])) >= SMALLEST_RATIO
