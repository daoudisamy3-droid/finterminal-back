"""Service Financial Modeling Prep (FMP).

Toutes les méthodes publiques sont async, passent par _get qui gère :
le cache, les erreurs HTTP, et la traduction en exceptions custom.

Note : depuis le 31 août 2025, les endpoints /api/v3/ et /api/v4/ sont
dépréciés pour tout compte récent. On attaque exclusivement /stable/.
Le ticker passe en query string (`symbol=...`) et non plus dans l'URL.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.cache import Cache
from app.config import CACHE_TTL, FMP_BASE_URL
from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)

logger = logging.getLogger(__name__)

# Motifs lisibles pour les statuts d'erreur qu'une simple valeur numérique
# rendrait opaques dans une table de refus lue des mois plus tard.
_ERROR_REASONS: dict[int, str] = {
    400: "requête refusée (HTTP 400)",
    402: "plan insuffisant (HTTP 402 Payment Required)",
    405: "méthode refusée (HTTP 405)",
    410: "endpoint retiré (HTTP 410)",
}


class FMPService:
    """Wrapper async pour l'API Financial Modeling Prep (endpoints /stable/)."""

    def __init__(self, api_key: str | None, cache: Cache) -> None:
        self.api_key = api_key
        self.cache = cache
        self.client = httpx.AsyncClient(timeout=15.0)

    async def close(self) -> None:
        """Ferme le client httpx."""
        await self.client.aclose()

    async def _get(
        self,
        endpoint: str,
        params: dict[str, Any],
        cache_namespace: str,
        ttl_key: str,
        symbol: str | None = None,
        bypass_cache: bool = False,
    ) -> Any:
        """Appel FMP avec cache, traduction d'erreurs et abandon sur legacy.

        `bypass_cache` saute la LECTURE et conserve l'ÉCRITURE. L'asymétrie est
        délibérée, et c'est tout l'intérêt du drapeau :

        - le job de snapshot voit toujours la donnée fraîche, là où le TTL
          `fundamentals` de 7 jours lui ferait relire Redis six jours sur sept
          et écrire six copies identiques sous six dates différentes — un faux
          vert parfait, la table se remplissant sans que rien ne soit frais ;
        - les 20 autres endpoints ne changent pas de comportement, le défaut
          restant `False` ;
        - le job RÉCHAUFFE le cache pour tout le monde : l'API sert au pire une
          donnée de 24 h au lieu de 7 jours, gratuitement.

        Baisser le TTL aurait touché 20 endpoints qui n'ont rien demandé et
        multiplié par 7 leur consommation du budget partagé de 250 appels/jour.
        """
        if self.api_key is None:
            raise SourceUnavailableError("fmp", "clé absente")

        cache_key = Cache.build_key("fmp", cache_namespace, symbol or endpoint)
        if not bypass_cache:
            cached = await self.cache.get(cache_key)
            if cached is not None:
                return cached

        full_params = {**params, "apikey": self.api_key}
        url = FMP_BASE_URL + endpoint
        try:
            resp = await self.client.get(url, params=full_params)
        except httpx.RequestError as e:
            raise SourceUnavailableError("fmp", f"erreur réseau : {e}")

        status = resp.status_code
        if status == 429:
            raise RateLimitError("fmp", http_status=status)
        if status in (401, 403):
            raise SourceUnavailableError("fmp", "clé invalide", http_status=status)
        if status == 404:
            raise TickerNotFoundError(http_status=status)
        # TOUT autre statut d'erreur, et pas seulement les 5xx.
        #
        # Le 402 tombait ici avant : non traité, il continuait jusqu'à
        # `resp.json()`, échouait sur un corps non-JSON, et un refus
        # PARFAITEMENT FORMÉ ressortait en « réponse non JSON ». Mesuré au
        # premier run du snapshot d'estimations : 50 refus de plan enregistrés
        # comme des réponses malformées (§11.2). Un statut d'erreur se lit
        # avant de tenter de désérialiser un corps qui n'a aucune raison d'être
        # du JSON.
        if status >= 400:
            reason = _ERROR_REASONS.get(status, f"HTTP {status}")
            raise SourceUnavailableError("fmp", reason, http_status=status)

        try:
            data = resp.json()
        except Exception:
            raise SourceUnavailableError(
                "fmp", "réponse non JSON", http_status=status
            )

        if isinstance(data, dict) and "Error Message" in data:
            error_message = data["Error Message"]
            if "Legacy Endpoint" in error_message or "legacy" in error_message.lower():
                logger.error(
                    "FMP legacy endpoint detected, abandon source: %s (endpoint=%s)",
                    error_message,
                    endpoint,
                )
            else:
                logger.warning(
                    "FMP a retourné une erreur (endpoint=%s) : %s",
                    endpoint,
                    error_message,
                )
            raise SourceUnavailableError("fmp", error_message)

        if not data or (isinstance(data, list) and len(data) == 0):
            # Réponse RÉUSSIE sans donnée : le statut est celui du succès, pas
            # un code de refus inventé. C'est ce qui sépare `empty` de
            # `refused` dans la table des captures.
            raise DataIncompleteError(http_status=status)

        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    async def get_profile(self, symbol: str) -> Any:
        return await self._get(
            "/stable/profile",
            {"symbol": symbol},
            "profile",
            "profile",
            symbol,
        )

    async def get_quote(self, symbol: str) -> Any:
        return await self._get(
            "/stable/quote",
            {"symbol": symbol},
            "quote",
            "quote",
            symbol,
        )

    async def get_historical_prices(self, symbol: str) -> Any:
        return await self._get(
            "/stable/historical-price-eod/full",
            {"symbol": symbol},
            "ohlcv",
            "ohlcv_daily",
            symbol,
        )

    async def get_historical_chart(self, symbol: str, interval: str) -> Any:
        """Bougies intraday FMP. interval supporté ici : 1hour, 4hour."""
        if interval not in ("1hour", "4hour"):
            raise ValueError(f"Unsupported interval: {interval}")
        return await self._get(
            f"/stable/historical-chart/{interval}/{symbol}",
            {},
            f"intraday_{interval}",
            "ohlcv_intraday",
            symbol,
        )

    async def get_income_statement(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            "/stable/income-statement",
            {"symbol": symbol, "period": period, "limit": limit},
            f"income_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_balance_sheet(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            "/stable/balance-sheet-statement",
            {"symbol": symbol, "period": period, "limit": limit},
            f"balance_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_cash_flow(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            "/stable/cash-flow-statement",
            {"symbol": symbol, "period": period, "limit": limit},
            f"cashflow_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_ratios(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            "/stable/ratios",
            {"symbol": symbol, "period": period, "limit": limit},
            f"ratios_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_key_metrics(
        self, symbol: str, period: str = "annual", limit: int = 10
    ) -> Any:
        return await self._get(
            "/stable/key-metrics",
            {"symbol": symbol, "period": period, "limit": limit},
            f"key_metrics_{period}_{limit}",
            "fundamentals",
            symbol,
        )

    async def get_analyst_estimates(
        self, symbol: str, *, bypass_cache: bool = False
    ) -> Any:
        return await self._get(
            "/stable/analyst-estimates",
            {"symbol": symbol, "period": "annual", "page": 0, "limit": 10},
            "analyst_estimates",
            "fundamentals",
            symbol,
            bypass_cache=bypass_cache,
        )

    async def get_earnings_surprises(self, symbol: str) -> Any:
        """Publications passées ET à venir. TTL `earnings_dates`, pas `fundamentals`.

        Le namespace passe de `earnings` à `earnings_v2` avec le TTL : sans ce
        changement de clé, les entrées déjà écrites garderaient leurs 7 jours
        et le passage « estimée → confirmée » du panneau calendrier resterait
        invisible jusqu'à une semaine après le déploiement.
        """
        return await self._get(
            "/stable/earnings",
            {"symbol": symbol},
            "earnings_v2",
            "earnings_dates",
            symbol,
        )

    async def get_dividends_history(self, symbol: str) -> Any:
        return await self._get(
            "/stable/dividends",
            {"symbol": symbol},
            "dividends",
            "fundamentals",
            symbol,
        )

    async def get_splits_history(self, symbol: str) -> Any:
        return await self._get(
            "/stable/splits",
            {"symbol": symbol},
            "splits",
            "fundamentals",
            symbol,
        )

    async def get_insider_trading(self, symbol: str) -> Any:
        return await self._get(
            "/stable/insider-trading/search",
            {"symbol": symbol, "page": 0, "limit": 100},
            "insider_trading",
            "fundamentals",
            symbol,
        )

    async def get_institutional_positions_summary(
        self, symbol: str, year: int, quarter: int
    ) -> Any:
        """Agrégat 13F pour un trimestre donné. Lève DataIncomplete si liste vide."""
        return await self._get(
            "/stable/institutional-ownership/symbol-positions-summary",
            {"symbol": symbol, "year": year, "quarter": quarter},
            f"institutional_positions_summary_{year}_{quarter}",
            "holders",
            symbol,
        )

    async def get_news(self, symbol: str, limit: int = 20) -> Any:
        return await self._get(
            "/stable/news/stock",
            {"symbols": symbol, "limit": limit},
            f"news_{limit}",
            "news",
            symbol,
        )

    async def get_price_target(self, symbol: str) -> Any:
        return await self._get(
            "/stable/price-target-consensus",
            {"symbol": symbol},
            "price_target",
            "fundamentals",
            symbol,
        )

    async def get_grades_consensus(self, symbol: str) -> Any:
        return await self._get(
            "/stable/grades-consensus",
            {"symbol": symbol},
            "grades_consensus",
            "analyst_grades",
            symbol,
        )
