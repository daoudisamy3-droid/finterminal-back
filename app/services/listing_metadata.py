"""Bloc `listing` de `/profile` : place, fuseau et première séance (R33-1).

Le profil prend FMP en tête, et FMP ne sert ni fuseau ni première séance —
seulement `ipoDate`, qui est une date d'introduction et pas une première
cotation (`docs/phase0/metadonnees-cotation.md`, 0 titre US sur 3). Le bloc lit
donc `.info` de yfinance, À CÔTÉ de `data` : sur la voie yfinance il est déjà
en main (aucun appel), sur la voie FMP il coûte un `get_info`, caché 7 jours
et partagé avec les autres routes qui lisent le profil.

Mesuré le 2026-11-17 (§ R33-1) : `.info` porte les deux champs sur 10 titres
US sur 10, et la première séance convertie dans le fuseau de la place égale la
première bougie quotidienne servie sur 13 titres sur 13. **La conversion se
fait dans le fuseau de la place, jamais en UTC** : BHP.AX ouvre le 1988-01-29 à
Sydney, le 28 en UTC. Sans fuseau servi, aucune date : le deviner du suffixe
est interdit.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.exceptions import (
    DataIncompleteError,
    SourceUnavailableError,
    TickerNotFoundError,
)

logger = logging.getLogger(__name__)

SOURCE = "yfinance_info"
DATE_BASIS = "exchange_local_date"

# Raisons d'un bloc `null`, une par cause.
REASON_NOT_SERVED = "not_served_by_source"
REASON_SOURCE_UNAVAILABLE = "source_unavailable"
REASON_NOT_FOUND = "not_found_by_source"

# Raisons d'une première séance `null` alors que le bloc est servi.
NO_TIMEZONE = "no_exchange_timezone"
UNKNOWN_TIMEZONE = "unknown_timezone"


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def listing_block(info: Any) -> tuple[dict[str, Any] | None, str | None]:
    """`(bloc, None)` ou `(None, raison)` depuis un `.info` brut. Pur."""
    info = info if isinstance(info, dict) else {}
    exchange = _text(info.get("fullExchangeName"))
    tz_name = _text(info.get("exchangeTimezoneName"))
    ms = info.get("firstTradeDateMilliseconds")
    if exchange is None and tz_name is None and ms is None:
        return None, REASON_NOT_SERVED

    block: dict[str, Any] = {
        "source": SOURCE,
        "exchange": exchange,
        "exchange_timezone": tz_name,
        "first_trade_date": None,
        "first_trade_date_basis": DATE_BASIS,
    }
    reason: str | None = None
    if ms is None:
        reason = REASON_NOT_SERVED
    elif tz_name is None:
        reason = NO_TIMEZONE
    else:
        try:
            zone = ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, ValueError):
            reason = UNKNOWN_TIMEZONE
        else:
            block["first_trade_date"] = (
                datetime.fromtimestamp(int(ms) / 1000, tz=zone).date().isoformat()
            )
    if reason is not None:
        block["first_trade_date_unavailable_reason"] = reason
    return block, None


async def read_listing(
    symbol: str, payload: dict[str, Any], yfsvc: Any
) -> tuple[dict[str, Any] | None, str | None]:
    """Le bloc pour une réponse de `/profile` déjà routée.

    Ne lève pas sur les refus connus de yfinance : le profil reste servi. Toute
    autre exception remonte, un défaut inconnu ne se déguise pas en absence.
    """
    if payload.get("source") == "yfinance":
        return listing_block(payload.get("data"))
    try:
        info = await yfsvc.get_info(symbol)
    except TickerNotFoundError:
        return None, REASON_NOT_FOUND
    except (SourceUnavailableError, DataIncompleteError) as e:
        logger.info("listing %s : yfinance indisponible (%s)", symbol, e)
        return None, REASON_SOURCE_UNAVAILABLE
    return listing_block(info)
