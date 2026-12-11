"""D144 — la série quotidienne est-elle déjà divisée sans porter sa division ?

Mesuré à D144-0 (`docs/phase0/division-serie.md`) : le jour d'une division, Yahoo
divise les clôtures de la série AVANT que sa colonne `Stock Splits` ne porte la
division. `quality.load_prices` lit les deux dans la même série (D136) : la
capitalisation de `RC` est sortie à 725 M$ pour 80 M$ le 08/12, gardée 24 h. Le
11/12 à 03:48 UTC, `BLNK`, `CETX`, `CYPH` et `JDZG` étaient dans cet état avant
l'ouverture de New York.

La règle refuse le prix, elle ne le corrige pas : une division annoncée n'a pas
toujours divisé la série (`DPR.VN`, `DUB.AX`), et une série divisée peut n'avoir
aucune division annoncée (`AFX.VN`). Tenue sur trois critères fixés avant
lecture : T1, 0 refus sur 103 témoins américains (lus en séance ; l'avant-séance
n'est pas couverte) ; T2, 7 lectures fautives refusées sur 7 ; T3, 0 refus sur
128 lectures où la série porte sa division. Pure : aucune lecture ici.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

# Sous 1,1, une division se confond avec un écart de séance (D143-0, « non jugée »).
# C'est aussi le seuil auquel T1 a été tenu.
SMALLEST_RATIO = math.log(1.1)

RULES = {
    "cotation": (
        "La clôture de la série au jour du dernier échange s'écarte du cours coté d'un "
        "rapport d'au moins 1,1, et la série ne porte aucune division depuis : elle a été "
        "divisée avant de porter sa division (D144-0)."
    ),
    "plan": (
        "Le plan des divisions en porte une postérieure à la dernière clôture de la "
        "série, que la série ne porte pas encore (D144-0)."
    ),
}


def _traded(quote: dict[str, Any] | None) -> tuple[str, float] | None:
    """Jour (à la place) et cours du dernier échange coté."""
    q = quote or {}
    if not all(q.get(k) for k in ("regularMarketPrice", "regularMarketTime", "exchangeTimezoneName")):
        return None
    at = datetime.fromtimestamp(q["regularMarketTime"], timezone.utc)
    return str(at.astimezone(ZoneInfo(q["exchangeTimezoneName"])).date()), float(q["regularMarketPrice"])


def refusal(
    records: list[dict[str, Any]],
    quote: dict[str, Any] | None,
    events: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    """Pourquoi le prix de cette série est refusé, ou `None` s'il est servi.

    `records` : les lignes de `get_history` (`Date`, `Close`, `Stock Splits`).
    `quote` : `get_quote_snapshot`, ou `None` s'il n'a pas été lu — seule la
    règle « plan » joue alors. `events` : `get_split_events`, ou `None` — seule
    la règle « cotation » joue.
    """
    closes = {
        str(r["Date"])[:10]: float(r["Close"])
        for r in records
        if r.get("Close") and r["Close"] == r["Close"]
    }
    carried = {str(r["Date"])[:10] for r in records if r.get("Stock Splits")}
    if not closes:
        return None
    last_close = max(closes)
    for event in events or []:
        day = str(event["day"])[:10]
        if day > last_close and day not in carried:
            return {"rule": "plan", "rule_text": RULES["plan"], "split_day": day,
                    "split_ratio": event.get("ratio"), "series_end": last_close}
    traded = _traded(quote)
    if traded is None or any(day > traded[0] for day in carried) or traded[0] not in closes:
        return None
    if abs(math.log(closes[traded[0]] / traded[1])) < SMALLEST_RATIO:
        return None
    return {"rule": "cotation", "rule_text": RULES["cotation"], "traded_day": traded[0],
            "traded_price": traded[1], "series_close": closes[traded[0]]}
