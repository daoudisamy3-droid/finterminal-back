"""Client Cboe — règlement des futures VIX, cotations différées, historique du SKEW (R23-1).

Accès
-----
Trois fichiers publics, sans clé, qu'aucune documentation Cboe ne décrit
(`docs/phase0/vix-structure.md` §0) : c'est le « non officiel » de la feuille.
Lus en Phase 0 par une session `curl_cffi` (Chrome 124), la seule forme de
lecture mesurée ; ce client garde la même, construite paresseusement comme
celle de `yahoo_discovery`. La joignabilité depuis Railway n'a pas été mesurée :
un refus s'y lit au premier appel servi, en `unavailable_reason`.

Contrat d'erreur
----------------
Ce client **ne lève jamais** : chaque lecture rend `None` sur panne, avec un
`logger.warning`, et le bloc concerné sort `unavailable` avec sa raison. Une
panne d'un bloc ne retire pas les deux autres.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime, timezone
from typing import Any

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    CBOE_QUOTE_URL,
    CBOE_RATE_BURST,
    CBOE_RATE_LIMIT_PER_SEC,
    CBOE_SETTLEMENT_URL,
    CBOE_SKEW_HISTORY_URL,
)
from app.services import vix_structure as vx
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

CBOE_LIMITER = RateLimiter(CBOE_RATE_LIMIT_PER_SEC, capacity=CBOE_RATE_BURST)

# Version des objets cachés. Entre dans la clé.
CBOE_CACHE_VERSION = "v1"


class CboeClient:
    """Lecture des trois fichiers Cboe. `limiter` injectable pour les tests."""

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or CBOE_LIMITER
        self._session: Any = None

    def _curl(self) -> Any:
        if self._session is None:
            from curl_cffi import requests as curl_requests

            self._session = curl_requests.Session(impersonate="chrome124")
        return self._session

    async def close(self) -> None:
        if self._session is not None:
            try:
                self._session.close()
            except Exception as e:  # noqa: BLE001 - fermeture, rien à servir
                logger.warning("cboe fermeture: %s", type(e).__name__)

    async def _get(self, url: str) -> tuple[int, str] | None:
        """`(statut, corps)`, ou `None` si la requête n'aboutit pas."""
        await self.limiter.acquire()

        def _fetch() -> tuple[int, str]:
            r = self._curl().get(url, timeout=20, allow_redirects=True)
            return r.status_code, r.text

        try:
            return await asyncio.to_thread(_fetch)
        except Exception as e:  # noqa: BLE001 - nommé, jamais muet
            logger.warning("cboe erreur réseau: %s", type(e).__name__)
            return None

    async def _cached(self, key: str, ttl: int, read):
        cached = await self.cache.get(key)
        if cached is not None:
            return cached
        value = await read()
        if value is not None:
            await self.cache.set(key, value, ttl)
        return value

    async def settlement_rows(self, day: date) -> list[dict[str, str]] | None:
        """Lignes `VX` du règlement de `day` ; `[]` jour sans séance ; `None` panne."""

        async def read():
            res = await self._get(CBOE_SETTLEMENT_URL.format(d=day.isoformat()))
            if res is None or res[0] != 200:
                if res is not None:
                    logger.warning("cboe règlement %s HTTP %s", day, res[0])
                return None
            rows = vx.parse_settlement(res[1])
            if rows is None:
                logger.warning("cboe règlement %s forme inattendue", day)
            return rows

        key = Cache.build_key("cboe", "settlement", CBOE_CACHE_VERSION, day.isoformat())
        return await self._cached(key, CACHE_TTL["cboe_settlement"], read)

    async def quote(self, symbol: str) -> dict[str, Any] | None:
        async def read():
            res = await self._get(CBOE_QUOTE_URL.format(s=symbol))
            if res is None or res[0] != 200:
                if res is not None:
                    logger.warning("cboe cotation %s HTTP %s", symbol, res[0])
                return None
            try:
                body = json.loads(res[1])
            except ValueError:
                logger.warning("cboe cotation %s réponse non JSON", symbol)
                return None
            return body if isinstance(body, dict) else None

        key = Cache.build_key("cboe", "quote", CBOE_CACHE_VERSION, symbol)
        return await self._cached(key, CACHE_TTL["cboe_quotes"], read)

    async def skew_history(self) -> dict[str, Any]:
        async def read():
            res = await self._get(CBOE_SKEW_HISTORY_URL)
            if res is None or res[0] != 200:
                if res is not None:
                    logger.warning("cboe historique SKEW HTTP %s", res[0])
                return None
            points = vx.parse_skew_history(res[1])
            if points is None:
                logger.warning("cboe historique SKEW forme inattendue")
                return None
            return vx.build_skew_history(points)

        key = Cache.build_key("cboe", "skew_history", CBOE_CACHE_VERSION)
        block = await self._cached(key, CACHE_TTL["cboe_skew_history"], read)
        return block if block is not None else vx.build_skew_history(None)

    async def curve(self, now: datetime) -> dict[str, Any]:
        sessions = vx.last_closed_session(now)
        session, previous = sessions["session"], sessions["previous"]
        if session is None:
            return vx.unavailable_curve(None, sessions["unavailable_reason"])
        rows, previous_rows = await asyncio.gather(
            self.settlement_rows(session), self.settlement_rows(previous)
        )
        if rows is None:
            return vx.unavailable_curve(session, "source_unavailable")
        return vx.build_curve(session, rows, previous_rows, previous)

    async def get_volatility(self, now: datetime | None = None) -> dict[str, Any]:
        """Courbe, sept cotations et un an de SKEW ; chaque bloc avec son statut."""
        now = now or datetime.now(timezone.utc)
        curve, skew, *bodies = await asyncio.gather(
            self.curve(now),
            self.skew_history(),
            *(self.quote(symbol) for symbol, _ in vx.INDICES),
        )
        indices = [
            vx.build_index(symbol, label, body)
            for (symbol, label), body in zip(vx.INDICES, bodies)
        ]
        return {
            "shape_version": vx.SHAPE_VERSION,
            "as_of": now.isoformat(),
            "curve": curve,
            "indices": indices,
            "skew_history": skew,
        }
