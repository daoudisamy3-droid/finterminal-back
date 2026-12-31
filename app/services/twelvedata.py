"""Client TwelveData (plan gratuit : 800 crédits/jour, 8 requêtes/minute).

Auth : query param ?apikey={key}. Base : https://api.twelvedata.com
Snapshots (indices/forex/commodities) parallélisés et robustes aux échecs
partiels : un symbole qui rate n'empêche pas les autres.

## Budget de débit : `TD_LIMITER`, et il manquait

Le dépôt a un limiteur par fournisseur à quota publié — `SEC_LIMITER`,
`FINRA_LIMITER`, `CFTC_LIMITER`, `FRED_LIMITER`, `EIA_LIMITER`. TwelveData
était le seul à publier un plafond (**8 requêtes/minute**) sans budget câblé.
Ça tenait tant que la source ne servait qu'un `/quote` unitaire en troisième
repli ; ça ne tenait plus dès que `get_time_series` entrait dans une chaîne.

Dimensionnement : cf. `TWELVEDATA_RATE_LIMIT_PER_SEC` dans `app/config.py` —
pire cas GCRA sur 60 s = `rafale + débit × 60` = 4 + 4 = **8**, le plafond à la
requête près.

**Le limiteur borne la MINUTE, jamais le JOUR.** Les 800 crédits quotidiens
sont tenus par deux choses qui ne sont pas lui : TwelveData est **dernier**
dans chacune de ses chaînes (il n'est appelé que si tout le reste a échoué), et
son OHLCV quotidien est caché 24 h. Un snapshot d'indices coûte 13 crédits, un
`/time_series` en coûte 1.

## Ce qui a été RETIRÉ, et la mesure qui l'a décidé

`get_news` interrogeait `/quote` — pas un endpoint news, `/quote` — et rendait
`[]` quoi qu'il arrive (`return [] if result is None else []`). Mesuré le
2026-09-18 en production sur `/ticker/AIXA.DE/news` et `/ticker/RIO.L/news` :
`{"source":"twelvedata","data":[],...}`. Deux défauts pour le prix d'un : un
crédit brûlé par appel, et un **nom de source posé sur une liste vide**, ce que
`tests/test_source_never_lies.py` interdit partout ailleurs. La méthode est
supprimée et TwelveData sort de la chaîne `news` : la même requête rend
désormais `source: "none"`, ce qui est la vérité.

`get_statistics` est supprimée aussi : jamais appelée, et `/statistics` est
vraisemblablement hors plan gratuit (`AUDIT_DATA.md` §2.6). Écrire un client
pour un endpoint qu'on n'a jamais pu sonder, c'est documenter une supposition.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    TWELVEDATA_BASE_URL,
    TWELVEDATA_RATE_BURST,
    TWELVEDATA_RATE_LIMIT_PER_SEC,
)
from app.exceptions import RateLimitError, SourceUnavailableError
from app.services.rate_limiter import RateLimiter
from app.services.defauts import journaliser_exception
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

# UNE instance pour tout le process, comme `SEC_LIMITER` : un budget partagé
# n'existe que si tous les appelants passent par le même objet. Injectable dans
# `TwelveDataClient.__init__` pour que les tests puissent le neutraliser — et
# pour ça seulement.
TD_LIMITER = RateLimiter(
    rate_per_sec=TWELVEDATA_RATE_LIMIT_PER_SEC, capacity=TWELVEDATA_RATE_BURST
)


class TwelveDataClient:
    """Wrapper async pour l'API TwelveData."""

    INDICES: dict[str, str] = {
        "SP500": "SPX", "NASDAQ": "IXIC", "DOW": "DJI", "RUSSELL2000": "RUT", "VIX": "VIX",
        "CAC40": "CAC", "DAX": "DAX", "FTSE100": "UKX", "EURO_STOXX_50": "SX5E",
        "NIKKEI": "N225", "HANG_SENG": "HSI", "KOSPI": "KS11", "ASX200": "AXJO",
    }

    FOREX: list[str] = [
        "EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "USD/CAD", "AUD/USD",
        "EUR/GBP", "EUR/JPY", "EUR/CHF",
    ]

    COMMODITIES: dict[str, str] = {
        "GOLD": "XAU/USD", "SILVER": "XAG/USD", "WTI": "WTI/USD", "BRENT": "BRENT/USD",
        "NATGAS": "NG/USD", "COPPER": "HG/USD", "WHEAT": "ZW/USD",
    }

    def __init__(
        self,
        api_key: str | None,
        cache: Cache,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.api_key = api_key
        self.cache = cache
        # En prod tout le monde partage `TD_LIMITER`. L'injection n'existe que
        # pour les tests, exactement comme `EDGARService(limiter=...)`.
        self.limiter = limiter or TD_LIMITER
        self.client = count_calls(httpx.AsyncClient(timeout=15.0), "twelvedata")

    async def close(self) -> None:
        await self.client.aclose()

    async def _get(
        self,
        endpoint: str,
        params: dict[str, Any],
        cache_namespace: str,
        cache_id: str,
        ttl_key: str,
        *,
        fresh: bool = False,
    ) -> Any:
        """`fresh` saute la LECTURE du cache, jamais son écriture (D310-3)."""
        if self.api_key is None:
            raise SourceUnavailableError("twelvedata", "clé absente")

        cache_key = Cache.build_key("twelvedata", cache_namespace, cache_id)
        cached = None if fresh else await self.cache.get(cache_key)
        if cached is not None:
            return cached

        full_params = {**params, "apikey": self.api_key}
        url = f"{TWELVEDATA_BASE_URL}{endpoint}"
        # Le jeton se prend APRÈS la lecture du cache : une entrée chaude ne
        # doit rien consommer d'un budget qui ne compte que les appels
        # SORTANTS. C'est le même ordre que `EDGARService._get`.
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url, params=full_params)
        except httpx.RequestError as e:
            raise SourceUnavailableError("twelvedata", f"erreur réseau : {e}")

        if resp.status_code == 429:
            raise RateLimitError("twelvedata")
        if resp.status_code in (401, 403):
            raise SourceUnavailableError("twelvedata", "clé invalide")
        if resp.status_code >= 400:
            raise SourceUnavailableError(
                "twelvedata", f"HTTP {resp.status_code}", http_status=resp.status_code
            )

        try:
            data = resp.json()
        except Exception:
            raise SourceUnavailableError("twelvedata", "réponse non JSON")

        # TwelveData signale les erreurs applicatives via {"status": "error", ...}
        if isinstance(data, dict) and data.get("status") == "error":
            message = data.get("message", "erreur API")
            if "limit" in str(message).lower() or data.get("code") == 429:
                raise RateLimitError("twelvedata")
            code = data.get("code")
            raise SourceUnavailableError(
                "twelvedata", str(message), http_status=code if isinstance(code, int) else None
            )

        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    async def _safe(self, coro_factory, label: str) -> Any:
        try:
            return await coro_factory()
        except (SourceUnavailableError, RateLimitError) as e:
            logger.warning("twelvedata %s failed: %s", label, e)
            return None
        except Exception as e:  # noqa: BLE001
            journaliser_exception(logger, e, "twelvedata %s", label)  # D288
            return None

    async def get_quote(self, symbol: str, *, fresh: bool = False) -> dict | None:
        return await self._safe(
            lambda: self._get(
                "/quote", {"symbol": symbol}, "quote", symbol, "quote", fresh=fresh
            ),
            f"quote {symbol}",
        )

    # Profondeur demandée par défaut au repli OHLCV quotidien. 5 000 est le
    # plafond du plan gratuit ; 1 250 séances valent ~5 ans, soit la fenêtre la
    # plus longue que le dépôt calcule (`/volatility`, `min_sessions_garch`
    # = 1 000). Demander `max` n'existe pas chez TwelveData — `outputsize` est
    # obligatoire et son défaut d'API vaut 30, ce qui aurait servi six semaines
    # sous une famille qui promet un historique.
    DEFAULT_OUTPUTSIZE: int = 1250
    MAX_OUTPUTSIZE: int = 5000

    async def get_time_series(
        self, symbol: str, interval: str = "1day", outputsize: int | None = None
    ) -> dict | None:
        """Série OHLCV TwelveData. Premier repli RÉEL sur les prix.

        **Forme mesurée** le 2026-09-18 (clé `demo`, AAPL, `1day`) :

        ```json
        {"meta": {"symbol": "AAPL", "interval": "1day", "currency": "USD",
                  "exchange_timezone": "America/New_York", "exchange": "NASDAQ",
                  "mic_code": "XNGS", "type": "Common Stock"},
         "values": [{"datetime": "2026-09-17", "open": "334.76999",
                     "high": "338.34000", "low": "330.17999",
                     "close": "337", "volume": "36632800"}, ...],
         "status": "ok"}
        ```

        Trois traits qu'aucune documentation ne remplace, et que le normalizer
        doit connaître : les valeurs sont des **chaînes** (`"close":"337"`, les
        zéros de queue ne sont pas garantis), l'ordre est **descendant**
        (le plus récent d'abord), et il n'y a **ni `Dividends` ni
        `Stock Splits`**. Traduction dans
        `normalize.twelvedata_time_series_to_ohlcv`.
        """
        size = self.DEFAULT_OUTPUTSIZE if outputsize is None else outputsize
        size = max(1, min(int(size), self.MAX_OUTPUTSIZE))
        return await self._safe(
            lambda: self._get(
                "/time_series",
                {"symbol": symbol, "interval": interval, "outputsize": size},
                "time_series",
                f"{symbol}:{interval}:{size}",
                "ohlcv_daily",
            ),
            f"time_series {symbol}",
        )

    async def time_series_attempt(
        self, params: dict[str, str], outputsize: int
    ) -> tuple[dict | None, int | None]:
        """Une série quotidienne, et POURQUOI elle manque quand elle manque.

        20-2 : `get_time_series` rend `None` pour un refus du symbole comme
        pour une panne de réseau, et le contrôle des clôtures doit les
        distinguer — un titre que TwelveData ne couvre pas n'est pas une
        source muette. Rend `(payload, None)` ou `(None, http_status)` ;
        `http_status` vaut `None` pour une panne sans statut (réseau, clé
        absente, débit). Mesuré le 2026-12-27 : un symbole refusé sort en
        HTTP 404. `params` porte `symbol` et, au besoin, `mic_code`.
        """
        size = max(1, min(int(outputsize), self.MAX_OUTPUTSIZE))
        cache_id = ":".join([*(params[k] for k in sorted(params)), "1day", str(size)])
        try:
            payload = await self._get(
                "/time_series",
                {**params, "interval": "1day", "outputsize": size},
                "time_series",
                cache_id,
                "ohlcv_daily",
            )
        except (SourceUnavailableError, RateLimitError) as e:
            logger.warning("twelvedata time_series %s failed: %s", params, e)
            return None, getattr(e, "http_status", None)
        except Exception as e:  # noqa: BLE001
            journaliser_exception(logger, e, "twelvedata time_series %s", params)  # D288
            return None, None
        return payload, None

    async def _snapshot(self, mapping: dict[str, str]) -> dict[str, Any]:
        labels = list(mapping.keys())
        results = await asyncio.gather(
            *(self.get_quote(mapping[k]) for k in labels),
            return_exceptions=True,
        )
        out: dict[str, Any] = {}
        for label, res in zip(labels, results):
            out[label] = None if isinstance(res, Exception) else res
        return out

    async def get_index_snapshot(self) -> dict[str, Any]:
        return await self._snapshot(self.INDICES)

    async def get_forex_snapshot(self) -> dict[str, Any]:
        return await self._snapshot({pair: pair for pair in self.FOREX})

    async def get_commodities_snapshot(self) -> dict[str, Any]:
        return await self._snapshot(self.COMMODITIES)
