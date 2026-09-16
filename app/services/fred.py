"""Client FRED (St. Louis Fed) — clé gratuite, **120 requêtes par minute par clé**.

Auth : query params ?api_key={key}&file_type=json. Base : https://api.stlouisfed.org/fred
Une valeur d'observation peut être '.' (donnée manquante) : traitée comme None.

Débit : la docstring annonçait « ~10 req/s », chiffre faux. La limite publiée
par la Fed de St. Louis est de 120 requêtes/minute par clé, au-delà de quoi
FRED rend 429. Toutes les requêtes passent par `FRED_LIMITER` (cf.
`app/config.py`, `FRED_RATE_LIMIT_PER_SEC`).

Historique : `series/observations` accepte `observation_start`,
`observation_end`, `units` (transformation calculée par FRED : `pc1` =
glissement annuel en %, `chg` = variation, …) et `frequency` +
`aggregation_method` (agrégation vers une fréquence PLUS BASSE). Les valeurs
admises sont énumérées ici (`FRED_UNITS`, `FRED_FREQUENCIES`,
`FRED_AGGREGATIONS`) et validées par la route avant tout appel. Décision et
mesures : `docs/macro-history.md`, `docs/phase0/macro-history.md`.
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
    FRED_BASE_URL,
    FRED_RATE_BURST,
    FRED_RATE_LIMIT_PER_SEC,
)
from app.exceptions import RateLimitError, SourceUnavailableError
from app.services.macro_enrichment import build_enriched_indicator, parse_iso_date
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

# Budget unique du process pour la clé FRED. Même principe que `SEC_LIMITER` :
# un budget = une instance, partagée par tous les appelants.
FRED_LIMITER = RateLimiter(FRED_RATE_LIMIT_PER_SEC, capacity=FRED_RATE_BURST)

# Version du contenu caché sous les clés d'observations. Entre dans la clé :
# la clé porte désormais les paramètres d'historique, et l'ancien format
# (`observations:{id}:{limit}`) ne doit pas être relu sous le nouveau.
_OBSERVATIONS_CACHE_VERSION = "v2"

# Version du tableau de bord caché par la route (`/macro/us/dashboard`). `v2` :
# chaque indicateur porte `series_id` et `label` (dont celui de `dxy`, qui
# n'est pas l'ICE DXY).
DASHBOARD_CACHE_VERSION = "v2"

# Valeurs admises par `series/observations` (documentation FRED). Une valeur
# hors liste est refusée en 422 par la route, AVANT l'appel : FRED rendrait 400,
# que le client traduit en indisponibilité, donc en `source: "none"` — une
# erreur d'appelant déguisée en panne.
FRED_UNITS: tuple[str, ...] = (
    "lin",  # niveau, sans transformation (défaut FRED)
    "chg",  # variation
    "ch1",  # variation sur un an
    "pch",  # variation en %
    "pc1",  # variation en % sur un an (glissement annuel)
    "pca",  # variation en % annualisée
    "cch",  # variation composée continue
    "cca",  # variation composée continue annualisée
    "log",  # logarithme naturel
)
FRED_FREQUENCIES: tuple[str, ...] = (
    "d", "w", "bw", "m", "q", "sa", "a",
    "wef", "weth", "wew", "wetu", "wem", "wesu", "wesa", "bwew", "bwem",
)
FRED_AGGREGATIONS: tuple[str, ...] = ("avg", "sum", "eop")
# Plafond FRED de `limit` sur `series/observations`.
FRED_MAX_LIMIT: int = 100_000


class FredParameterError(ValueError):
    """FRED a refusé la requête pour un paramètre d'historique (HTTP 400).

    Distincte de `SourceUnavailableError` : ce n'est pas une panne, c'est
    l'appelant qui a demandé une combinaison impossible (typiquement une
    fréquence PLUS haute que celle de la série, `frequency=d` sur un CPI
    mensuel). La route la traduit en 422 avec le message de FRED.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class FredClient:
    """Wrapper async pour l'API FRED."""

    SERIES: dict[str, str] = {
        "FED_FUNDS_RATE": "FEDFUNDS",
        "TREASURY_10Y": "DGS10",
        "TREASURY_2Y": "DGS2",
        "TREASURY_30Y": "DGS30",
        "SPREAD_10Y_2Y": "T10Y2Y",
        "CPI": "CPIAUCSL",
        "CORE_CPI": "CPILFESL",
        "PCE": "PCEPI",
        "GDP": "A191RL1Q225SBEA",
        "UNEMPLOYMENT": "UNRATE",
        "HIGH_YIELD_SPREAD": "BAMLH0A0HYM2",
        # Clé historique conservée (front, schéma MCP) : ce n'est PAS l'ICE
        # DXY. `DTWEXBGS` est l'indice dollar LARGE nominal de la Fed (panier
        # de 26 devises, base janvier 2006 = 100) ; le DXY d'ICE pèse 6 devises
        # dont 57,6 % d'euro et FRED ne le publie pas. Le libellé servi le dit
        # (`LABELS`).
        "DXY": "DTWEXBGS",
        "RETAIL_SALES": "RSAFS",
        "M2": "M2SL",
    }

    # Libellés SERVIS (dashboard et `/series`). Ils décrivent la série
    # réellement interrogée, pas le nom de la clé.
    LABELS: dict[str, str] = {
        "FED_FUNDS_RATE": "Taux effectif des fonds fédéraux (moyenne mensuelle)",
        "TREASURY_10Y": "Rendement du Trésor US à 10 ans",
        "TREASURY_2Y": "Rendement du Trésor US à 2 ans",
        "TREASURY_30Y": "Rendement du Trésor US à 30 ans",
        "SPREAD_10Y_2Y": "Écart de rendement Trésor US 10 ans - 2 ans",
        "CPI": "Indice des prix à la consommation (CPI-U), niveau",
        "CORE_CPI": "CPI hors alimentation et énergie, niveau",
        "PCE": "Indice des prix PCE, niveau",
        "GDP": "Croissance du PIB réel US, taux trimestriel annualisé",
        "UNEMPLOYMENT": "Taux de chômage US",
        "HIGH_YIELD_SPREAD": "Spread ICE BofA US High Yield (OAS)",
        "DXY": (
            "Indice dollar large nominal de la Fed (DTWEXBGS, 26 devises)"
            " — pas l'ICE DXY"
        ),
        "RETAIL_SALES": "Ventes de détail US (millions de $)",
        "M2": "Masse monétaire M2 (milliards de $)",
    }

    def __init__(
        self,
        api_key: str | None,
        cache: Cache,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.api_key = api_key
        self.cache = cache
        # Injectable uniquement pour que les tests neutralisent le budget ;
        # en production, tout le monde partage `FRED_LIMITER`.
        self.limiter = limiter or FRED_LIMITER
        # Timeout 30s (lecture) / 10s (connect) : FRED depuis Railway EU peut
        # dépasser 15s sur la première requête.
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0)
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def _get(
        self,
        endpoint: str,
        params: dict[str, Any],
        cache_namespace: str,
        cache_id: str,
        ttl_key: str,
    ) -> Any:
        if self.api_key is None:
            raise SourceUnavailableError("fred", "clé absente")

        cache_key = Cache.build_key("fred", cache_namespace, cache_id)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        full_params = {**params, "api_key": self.api_key, "file_type": "json"}
        url = f"{FRED_BASE_URL}{endpoint}"
        # Budget de 120 req/min par clé : le limiteur passe AVANT l'appel, et
        # seulement sur un défaut de cache.
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url, params=full_params)
        except httpx.TimeoutException as e:
            raise SourceUnavailableError(
                "fred", f"timeout 30s ({type(e).__name__}: {e!r})"
            )
        except httpx.RequestError as e:
            raise SourceUnavailableError(
                "fred", f"erreur réseau {type(e).__name__}: {e!r}"
            )

        if resp.status_code == 429:
            raise RateLimitError("fred")
        if resp.status_code == 400:
            message = self._error_message(resp)
            # Une clé invalide sort AUSSI en 400 chez FRED (mesuré : « The
            # value for variable api_key is not… ») : c'est une panne de
            # configuration, pas une erreur d'appelant.
            if message and "api_key" not in message:
                raise FredParameterError(message)
            raise SourceUnavailableError("fred", "HTTP 400")
        if resp.status_code in (401, 403):
            raise SourceUnavailableError("fred", f"HTTP {resp.status_code}")
        if resp.status_code >= 500:
            raise SourceUnavailableError("fred", f"HTTP {resp.status_code}")

        try:
            data = resp.json()
        except Exception:
            raise SourceUnavailableError("fred", "réponse non JSON")

        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    @staticmethod
    def _error_message(resp: httpx.Response) -> str | None:
        """`error_message` d'un corps d'erreur FRED, sans jamais lever."""
        try:
            body = resp.json()
        except Exception:
            return None
        if isinstance(body, dict):
            msg = body.get("error_message")
            if isinstance(msg, str) and msg.strip():
                # FRED double ses espaces (« Bad Request.  The value… »).
                return " ".join(msg.split())
        return None

    async def get_series_observations(
        self,
        series_id: str,
        limit: int = 100,
        *,
        observation_start: date | None = None,
        observation_end: date | None = None,
        units: str | None = None,
        frequency: str | None = None,
        aggregation_method: str | None = None,
    ) -> dict | None:
        """Observations brutes FRED, les plus récentes d'abord (`sort_order=desc`).

        Sans paramètre d'historique, la requête est EXACTEMENT celle d'avant
        (`series_id`, `sort_order`, `limit`) : seuls les paramètres fournis
        sont transmis. Tous entrent dans la clé de cache — deux
        transformations d'une même série ne partagent jamais une entrée.

        `None` sur panne (doctrine du client). Lève `FredParameterError` quand
        FRED refuse un paramètre : c'est une erreur d'appelant, pas une panne.
        """
        params: dict[str, Any] = {
            "series_id": series_id,
            "sort_order": "desc",
            "limit": limit,
        }
        if observation_start is not None:
            params["observation_start"] = observation_start.isoformat()
        if observation_end is not None:
            params["observation_end"] = observation_end.isoformat()
        if units is not None:
            params["units"] = units
        if frequency is not None:
            params["frequency"] = frequency
        if aggregation_method is not None:
            params["aggregation_method"] = aggregation_method

        cache_id = ":".join(
            [
                _OBSERVATIONS_CACHE_VERSION,
                series_id,
                str(limit),
                params.get("observation_start", "-"),
                params.get("observation_end", "-"),
                units or "-",
                frequency or "-",
                aggregation_method or "-",
            ]
        )
        try:
            return await self._get(
                "/series/observations",
                params,
                "observations",
                cache_id,
                "macro",
            )
        except FredParameterError:
            raise
        except (SourceUnavailableError, RateLimitError) as e:
            logger.warning(
                "fred observations %s failed: %s: %s",
                series_id,
                type(e).__name__,
                e,
            )
            return None
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "fred observations %s unexpected: %s: %s",
                series_id,
                type(e).__name__,
                str(e) or repr(e),
            )
            return None

    @staticmethod
    def _parse_value(raw: Any) -> float | None:
        """Convertit une valeur FRED en float, '.' -> None."""
        if raw is None:
            return None
        s = str(raw).strip()
        if s in ("", "."):
            return None
        try:
            return float(s)
        except ValueError:
            return None

    async def get_series_latest(self, series_id: str) -> dict | None:
        """Dernière observation VALIDE (skip les '.'). {value, date} ou None."""
        data = await self.get_series_observations(series_id, limit=20)
        if not data:
            return None
        for obs in data.get("observations", []):
            value = self._parse_value(obs.get("value"))
            if value is not None:
                return {"value": value, "date": obs.get("date")}
        return None

    # Séries dont la valeur est déjà un taux / spread / % : variation en pp uniquement.
    _RATE_LIKE: set[str] = {
        "FED_FUNDS_RATE",
        "TREASURY_10Y",
        "TREASURY_2Y",
        "TREASURY_30Y",
        "SPREAD_10Y_2Y",
        "GDP",
        "UNEMPLOYMENT",
        "HIGH_YIELD_SPREAD",
    }

    async def get_series_history(
        self, series_id: str, last_n: int = 400
    ) -> list[tuple[date, float]] | None:
        """Historique parsé (date, value) trié ASC. Skip les valeurs '.' (manquantes)."""
        payload = await self.get_series_observations(series_id, limit=last_n)
        if not payload:
            return None
        history: list[tuple[date, float]] = []
        for obs in payload.get("observations", []):
            value = self._parse_value(obs.get("value"))
            if value is None:
                continue
            d = parse_iso_date(obs.get("date"))
            if d is None:
                continue
            history.append((d, value))
        history.sort(key=lambda x: x[0])
        return history or None

    async def get_macro_dashboard(self) -> dict[str, Any]:
        """Dashboard FRED enrichi : valeurs courantes + 3mo/6mo/1y + history 12 mois.

        Chaque indicateur porte `series_id` et `label` : le nom de la clé
        (`dxy`) ne dit pas ce qui est servi, le libellé si.
        """
        keys = list(self.SERIES.keys())
        results = await asyncio.gather(
            *(self.get_series_history(self.SERIES[k]) for k in keys),
            return_exceptions=True,
        )
        dashboard: dict[str, Any] = {}
        for key, res in zip(keys, results):
            if isinstance(res, Exception) or not res:
                dashboard[key.lower()] = None
                continue
            indicator = build_enriched_indicator(
                res, is_rate_like=(key in self._RATE_LIKE)
            )
            if indicator is not None:
                indicator["series_id"] = self.SERIES[key]
                indicator["label"] = self.LABELS[key]
            dashboard[key.lower()] = indicator
        return dashboard
