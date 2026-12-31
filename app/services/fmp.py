"""Service Financial Modeling Prep (FMP).

Toutes les méthodes publiques sont async, passent par _get qui gère :
le cache, les erreurs HTTP, et la traduction en exceptions custom.

Note : depuis le 31 août 2025, les endpoints /api/v3/ et /api/v4/ sont
dépréciés pour tout compte récent. On attaque exclusivement /stable/.
Le ticker passe en query string (`symbol=...`) et non plus dans l'URL.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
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
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

# Motifs lisibles pour les statuts d'erreur qu'une simple valeur numérique
# rendrait opaques dans une table de refus lue des mois plus tard.
_ERROR_REASONS: dict[int, str] = {
    400: "requête refusée (HTTP 400)",
    402: "plan insuffisant (HTTP 402 Payment Required)",
    403: "accès refusé par le plan (HTTP 403)",
    405: "méthode refusée (HTTP 405)",
    410: "endpoint retiré (HTTP 410)",
}

# Statuts qui décrivent l'ABONNEMENT et non l'état du service. Chacun est
# reproductible à l'identique tant que le plan ne change pas, donc chacun est
# mis en cache négatif. 401 n'y est PAS : une clé invalide est une panne de
# CONFIGURATION, et la figer six heures ferait survivre l'erreur à sa
# correction.
_PLAN_REFUSAL_STATUSES: frozenset[int] = frozenset({400, 402, 403, 405, 410})

# Les trois espèces de non-réponse, et la clé de TTL de chacune. Elles ne se
# mélangent jamais — c'est tout l'intérêt de les nommer plutôt que de compter
# un seul « échec » :
#
# | espèce        | ce que FMP a dit                    | rappeler FMP ?  |
# |---------------|-------------------------------------|-----------------|
# | `refused`     | 400/402/403/405/410, `Error Message`| inutile 6 h     |
# | `not_found`   | 404 — symbole inconnu de FMP        | inutile 6 h     |
# | `empty`       | 200 avec un corps vide              | inutile 1 h     |
#
# Et ce qui N'ENTRE JAMAIS dans cette table : erreur réseau, timeout, 429,
# 5xx, corps non-JSON. Ce sont des PANNES — elles disent l'état du service à
# un instant, pas ce que le plan autorise. Les cacher transformerait une
# coupure de trente secondes en source éteinte pendant six heures, et rien
# dans la réponse ne dirait pourquoi.
_NEGATIVE_KINDS: dict[str, str] = {
    "refused": "fmp_refusal",
    "not_found": "fmp_not_found",
    "empty": "fmp_empty",
}


class FMPService:
    """Wrapper async pour l'API Financial Modeling Prep (endpoints /stable/)."""

    def __init__(self, api_key: str | None, cache: Cache) -> None:
        self.api_key = api_key
        self.cache = cache
        self.client = count_calls(httpx.AsyncClient(timeout=15.0), "fmp")

    async def close(self) -> None:
        """Ferme le client httpx."""
        await self.client.aclose()

    # --- Cache négatif ------------------------------------------------------

    @staticmethod
    def negative_key(cache_namespace: str, symbol: str | None, endpoint: str) -> str:
        """Clé du cache négatif, dans un SOUS-NAMESPACE `neg` bien à part.

        `fmp:NEG:{NAMESPACE}:{SYMBOLE}` ne peut pas entrer en collision avec la
        clé positive `fmp:{NAMESPACE}:{SYMBOLE}` : un segment de plus, et le
        segment est réservé. Sans ce segment, un refus écrit sous la clé du
        succès serait relu comme une réponse — le pire des deux mondes.

        La granularité est celle du REFUS mesuré : par (endpoint, symbole), et
        non par endpoint. FMP refuse `analyst-estimates` sur EOG et le sert sur
        ADBE le même jour (mesuré le 2026-09-18) ; un cache par endpoint
        éteindrait la source pour tout le monde sur le refus d'un seul titre.
        """
        return Cache.build_key("fmp", "neg", cache_namespace, symbol or endpoint)

    async def _remember_refusal(
        self,
        cache_namespace: str,
        symbol: str | None,
        endpoint: str,
        *,
        kind: str,
        reason: str,
        http_status: int | None,
    ) -> None:
        """Enregistre une non-réponse REPRODUCTIBLE. Jamais une panne.

        L'appelant est seul juge de l'espèce : cette méthode ne devine rien et
        n'est appelée que depuis les branches où la nature du refus est
        établie. Une panne n'a aucun chemin vers ici — c'est une propriété du
        code appelant, pas un test défensif posé ici.
        """
        ttl_key = _NEGATIVE_KINDS[kind]
        await self.cache.set(
            self.negative_key(cache_namespace, symbol, endpoint),
            {
                "kind": kind,
                "reason": reason,
                "http_status": http_status,
                "endpoint": endpoint,
                "at": datetime.now(timezone.utc).isoformat(),
            },
            CACHE_TTL[ttl_key],
        )

    @staticmethod
    def _replay_refusal(entry: dict[str, Any], endpoint: str) -> Exception:
        """Rejoue une non-réponse mémorisée SOUS SA PROPRE ESPÈCE.

        Le contrat rendu à l'appelant est exactement celui qu'il aurait eu de
        FMP : `TickerNotFoundError` sur un 404, `DataIncompleteError` sur un
        corps vide, `SourceUnavailableError` sur un refus de plan. Rejouer les
        trois sous une seule exception ferait mentir les chaînes de routing —
        `try_sources` distingue « au moins une source a dit introuvable » de
        « toutes ont échoué » pour choisir entre 404 et 503.

        Le motif porte la marque `cache négatif` : un refus relu ne doit pas se
        lire dans les logs comme un appel sortant qui aurait eu lieu.
        """
        kind = entry.get("kind")
        status = entry.get("http_status")
        reason = entry.get("reason") or "refus mémorisé"
        marked = f"{reason} (cache négatif, refus du {entry.get('at')})"
        if kind == "not_found":
            return TickerNotFoundError(http_status=status)
        if kind == "empty":
            return DataIncompleteError(http_status=status)
        return SourceUnavailableError("fmp", marked, http_status=status)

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

        **Le cache négatif suit la MÊME asymétrie**, et pour la même raison :
        `bypass_cache` saute la lecture du refus mémorisé, jamais son écriture.
        Le job de snapshot doit pouvoir constater lui-même qu'un refus tient
        encore ; l'API, elle, n'a aucune raison de le revérifier vingt fois par
        heure.
        """
        if self.api_key is None:
            raise SourceUnavailableError("fmp", "clé absente")

        cache_key = Cache.build_key("fmp", cache_namespace, symbol or endpoint)
        if not bypass_cache:
            cached = await self.cache.get(cache_key)
            if cached is not None:
                return cached
            # Le cache négatif est lu APRÈS le positif : un succès mémorisé
            # doit toujours l'emporter sur un refus plus ancien, et l'inverse
            # ferait dépendre la réponse de l'ordre des deux écritures.
            refusal = await self.cache.get(
                self.negative_key(cache_namespace, symbol, endpoint)
            )
            if isinstance(refusal, dict):
                logger.info(
                    "FMP %s/%s : refus mémorisé (%s), aucun appel émis",
                    endpoint,
                    symbol or "-",
                    refusal.get("kind"),
                )
                raise self._replay_refusal(refusal, endpoint)

        full_params = {**params, "apikey": self.api_key}
        url = FMP_BASE_URL + endpoint
        try:
            resp = await self.client.get(url, params=full_params)
        except httpx.RequestError as e:
            # PANNE, jamais un refus : rien n'est mémorisé. Une coupure de
            # trente secondes ne doit pas éteindre la source six heures.
            raise SourceUnavailableError("fmp", f"erreur réseau : {e}")

        status = resp.status_code
        if status == 429:
            # Quota atteint : l'état d'un instant, pas ce que le plan autorise.
            raise RateLimitError("fmp", http_status=status)
        if status == 401:
            # Clé invalide = panne de CONFIGURATION. Mémoriser un 401 ferait
            # survivre l'erreur à la correction de la variable.
            raise SourceUnavailableError("fmp", "clé invalide", http_status=status)
        if status == 404:
            await self._remember_refusal(
                cache_namespace,
                symbol,
                endpoint,
                kind="not_found",
                reason="symbole inconnu de FMP (HTTP 404)",
                http_status=status,
            )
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
            if status in _PLAN_REFUSAL_STATUSES:
                await self._remember_refusal(
                    cache_namespace,
                    symbol,
                    endpoint,
                    kind="refused",
                    reason=reason,
                    http_status=status,
                )
            # Tout le reste (5xx, statuts inconnus) est une PANNE : on lève
            # sans rien mémoriser.
            raise SourceUnavailableError("fmp", reason, http_status=status)

        try:
            data = resp.json()
        except Exception:
            # Un corps non-JSON sous un statut de succès est un accident de
            # transport (page d'erreur d'un proxy, réponse tronquée), pas un
            # refus de plan : rien n'est mémorisé.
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
            # Un `Error Message` est un refus APPLICATIF servi sous un statut
            # de succès : « Legacy Endpoint », « Restricted Endpoint », plan
            # insuffisant. Il est reproductible tant que le plan ne change pas,
            # donc il se mémorise — c'est le cas le plus coûteux du dépôt,
            # parce que rien dans le statut HTTP ne le signale.
            await self._remember_refusal(
                cache_namespace,
                symbol,
                endpoint,
                kind="refused",
                reason=error_message,
                http_status=status,
            )
            raise SourceUnavailableError("fmp", error_message)

        if not data or (isinstance(data, list) and len(data) == 0):
            # Réponse RÉUSSIE sans donnée : le statut est celui du succès, pas
            # un code de refus inventé. C'est ce qui sépare `empty` de
            # `refused` dans la table des captures — et c'est pourquoi les deux
            # ont un TTL différent (1 h contre 6 h).
            await self._remember_refusal(
                cache_namespace,
                symbol,
                endpoint,
                kind="empty",
                reason="réponse vide (HTTP 200 sans donnée)",
                http_status=status,
            )
            raise DataIncompleteError(http_status=status)

        # Un succès EFFACE le refus mémorisé, et ce n'est pas une précaution
        # décorative. Les deux TTL n'ont aucune raison d'être ordonnés : le
        # positif de `quote` vaut 60 s, le négatif 6 h. Sans cet effacement, un
        # succès obtenu par `bypass_cache` (le job de snapshot) serait suivi,
        # 60 s plus tard, du rejeu d'un refus que la source ne fait plus — une
        # source vivante éteinte par sa propre mémoire.
        await self.cache.delete(self.negative_key(cache_namespace, symbol, endpoint))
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

    async def get_quote(self, symbol: str, *, bypass_cache: bool = False) -> Any:
        return await self._get(
            "/stable/quote",
            {"symbol": symbol},
            "quote",
            "quote",
            symbol,
            bypass_cache=bypass_cache,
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
