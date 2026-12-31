"""Client NY Fed — primary dealers (`/api/pd/`) et portefeuille de titres de la Fed (`/api/soma/`).

Accès
-----
Sans clé. Mesuré à R55-0 (`docs/phase0/primary-dealers.md`) : 57 appels sur
57 en 200, pire latence médiane 0,087 s. Une série = un appel
`/pd/get/{keyid}.json`, qui rend tout son historique (depuis 2013) ; seule la
rupture `SBN2024` est gardée, au cache comme au calcul. L'appel groupé
`/pd/get/latest/SBN2024.json` ne rend que la dernière semaine (et sort en 400
le 2026-11-17) : il ne donne ni la variation ni le percentile.

Budget
------
`NYFED_LIMITER`, propre à ce client. Une réponse complète coûte 19 appels,
chacun caché 6 h (`CACHE_TTL["nyfed_pd"]`).

Contrat d'erreur
----------------
Ce client **ne lève jamais** : une série en panne vaut `None` +
`logger.warning`, et ses seules lignes passent `unavailable`. `None` si les
19 sont en panne.

SOMA (R59-1)
------------
Deux appels à froid (`/soma/summary.json`, puis `/soma/tsy/get/asof/{date}.json`),
mesurés à R59-0 sous 0,06 s chacun ; chacun caché 6 h
(`CACHE_TTL["nyfed_soma"]`), au même budget `NYFED_LIMITER`. Résumé muet →
`None` ; détail muet → le profil d'échéances seul passe `unavailable`.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    NYFED_BASE_URL,
    NYFED_RATE_BURST,
    NYFED_RATE_LIMIT_PER_SEC,
)
from app.services import primary_dealers as pd
from app.services import soma
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

NYFED_LIMITER = RateLimiter(NYFED_RATE_LIMIT_PER_SEC, capacity=NYFED_RATE_BURST)

# Version du payload caché par série. Entre dans la clé.
PD_CACHE_VERSION = "v1"
SOMA_CACHE_VERSION = "v1"


class NyFedClient:
    """Client async de l'API de la NY Fed.

    `limiter` est injectable uniquement pour les tests ; en production tout le
    monde partage `NYFED_LIMITER`.
    """

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or NYFED_LIMITER
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=10.0),
            headers={"Accept": "application/json"},
        ), "nyfed")

    async def close(self) -> None:
        await self.client.aclose()

    async def _fetch_series(self, keyid: str) -> dict[str, float | None] | None:
        """Une série, rupture `SBN2024` seule. `None` sur panne."""
        cache_key = Cache.build_key("nyfed", "pd", PD_CACHE_VERSION, keyid)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        url = f"{NYFED_BASE_URL}/pd/get/{keyid}.json"
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url)
        except httpx.TimeoutException as e:
            logger.warning("nyfed %s timeout: %s", keyid, type(e).__name__)
            return None
        except httpx.RequestError as e:
            logger.warning("nyfed %s erreur réseau: %s", keyid, type(e).__name__)
            return None
        if resp.status_code != 200:
            logger.warning("nyfed %s HTTP %s", keyid, resp.status_code)
            return None
        try:
            rows = resp.json()["pd"]["timeseries"]
        except Exception:
            logger.warning("nyfed %s forme inattendue", keyid)
            return None
        if not isinstance(rows, list):
            logger.warning("nyfed %s forme inattendue", keyid)
            return None
        kept = pd.break_rows(rows)
        if not kept:
            # Un 200 sans aucune semaine de la rupture n'est pas mis en cache :
            # une série vide 6 h durant cacherait un incident passager.
            logger.warning("nyfed %s aucune semaine dans %s", keyid, pd.SERIES_BREAK)
            return kept
        await self.cache.set(cache_key, kept, CACHE_TTL["nyfed_pd"])
        return kept

    async def _get_json(self, url: str, what: str) -> Any | None:
        """Un appel, corps JSON ; `None` sur panne, jamais une exception."""
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url)
        except httpx.TimeoutException as e:
            logger.warning("nyfed %s timeout: %s", what, type(e).__name__)
            return None
        except httpx.RequestError as e:
            logger.warning("nyfed %s erreur réseau: %s", what, type(e).__name__)
            return None
        if resp.status_code != 200:
            logger.warning("nyfed %s HTTP %s", what, resp.status_code)
            return None
        try:
            return resp.json()
        except Exception:
            logger.warning("nyfed %s corps non JSON", what)
            return None

    async def _soma_summary(self) -> dict[str, dict[str, float | None]] | None:
        """Résumé hebdomadaire du SOMA, fenêtre de `soma.WINDOW_START`. `None` sur panne."""
        cache_key = Cache.build_key("nyfed", "soma", SOMA_CACHE_VERSION, "summary")
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        body = await self._get_json(f"{NYFED_BASE_URL}/soma/summary.json", "soma summary")
        try:
            raw = body["soma"]["summary"]  # type: ignore[index]
        except Exception:
            raw = None
        if not isinstance(raw, list):
            if body is not None:
                logger.warning("nyfed soma summary forme inattendue")
            return None
        rows = soma.window_rows(raw)
        if not rows:
            # Un 200 sans date dans la fenêtre n'est pas mis en cache (même
            # règle que les séries des primary dealers).
            logger.warning("nyfed soma summary aucune date depuis %s", soma.WINDOW_START)
            return rows
        await self.cache.set(cache_key, rows, CACHE_TTL["nyfed_soma"])
        return rows

    async def _soma_detail(self, as_of: str) -> list[dict[str, Any]] | None:
        """Détail Trésor ligne à ligne à une date publiée. `None` sur panne."""
        cache_key = Cache.build_key("nyfed", "soma", SOMA_CACHE_VERSION, "tsy", as_of)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        body = await self._get_json(f"{NYFED_BASE_URL}/soma/tsy/get/asof/{as_of}.json", "soma tsy")
        try:
            raw = body["soma"]["holdings"]  # type: ignore[index]
        except Exception:
            raw = None
        if not isinstance(raw, list) or not raw:
            if body is not None:
                logger.warning("nyfed soma tsy %s forme inattendue ou vide", as_of)
            return None
        rows = soma.detail_rows(raw)
        await self.cache.set(cache_key, rows, CACHE_TTL["nyfed_soma"])
        return rows

    async def get_soma(self, today: date | None = None) -> dict[str, Any] | None:
        """Portefeuille de titres de la Fed. `None` si le résumé est muet.

        Deux appels à froid, pas trois : la date du détail est la dernière date
        du résumé, celle contre laquelle le détail se rapproche (R59-0 C6) ;
        `asofdates/latest` n'apporterait qu'une date qui pourrait en différer.
        """
        today = today or date.today()
        rows = await self._soma_summary()
        if not rows:
            return None
        as_of = list(rows)[-1]
        detail = await self._soma_detail(as_of)
        return soma.build_payload(rows, detail, as_of if detail is not None else None, today)

    async def get_positions(self, today: date | None = None) -> dict[str, Any] | None:
        """Les 19 lignes de `primary_dealers.LINES`. `None` si toutes en panne."""
        today = today or date.today()
        results = await asyncio.gather(
            *(self._fetch_series(k) for k in pd.KEYIDS), return_exceptions=True
        )
        series: dict[str, dict[str, float | None] | None] = {}
        for k, res in zip(pd.KEYIDS, results):
            if isinstance(res, BaseException):
                logger.warning("nyfed %s inattendu: %s", k, type(res).__name__)
                res = None
            series[k] = res
        if all(v is None for v in series.values()):
            return None
        return pd.build_payload(series, today)
