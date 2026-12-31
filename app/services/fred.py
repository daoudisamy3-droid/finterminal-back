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

from app.cache import Cache, payload_exceeds
from app.config import (
    MAX_CACHED_PAYLOAD_BYTES,
    CACHE_TTL,
    FRED_BASE_URL,
    FRED_RATE_BURST,
    FRED_RATE_LIMIT_PER_SEC,
)
from app.exceptions import RateLimitError, SourceUnavailableError
from app.services import macro_extended as mx
from app.services.macro_enrichment import (
    MOMENTUM_SERIES,
    build_enriched_indicator,
    build_momentum,
    parse_iso_date,
    shift_months,
)
from app.services.rate_limiter import RateLimiter
from app.services.defauts import journaliser_exception
from app.services.source_calls import count_calls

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
# n'est pas l'ICE DXY). `v3` : `retail_sales` porte `momentum_3m_vs_12m`
# (10b-1). Le bump ne coûte aucun appel FRED : les observations ont leur
# propre clé. Les groupes de `/extended` ne sont PAS bumpés pour l'élan de
# `cycle` : leur version est partagée avec le calendrier et les millésimes,
# qu'un bump ferait relire chez FRED ; le champ y paraît en 12 h au plus.
DASHBOARD_CACHE_VERSION = "v3"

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

# Version des payloads étendus cachés : groupes de `/macro/us/extended`,
# courbe, liquidité nette, calendrier. Entre dans chaque clé.
EXTENDED_CACHE_VERSION = "v2"  # D300 : onze etiquettes d'unite changent dans un payload CACHE

# Profondeur lue pour le tableau de bord et les groupes étendus. 400 points :
# ~1,6 an de quotidien, 7,7 ans d'hebdomadaire, 33 ans de mensuel — assez pour
# les variations à 12 mois et pour la courbe « il y a un an ». Même valeur que
# le tableau de bord historique : les deux partagent donc leurs entrées de
# cache sur les séries communes (DGS2, DGS10, DGS30, T10Y2Y, BAMLH0A0HYM2).
DASHBOARD_HISTORY_POINTS = 400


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

    # Clés du tableau de bord HISTORIQUE (`/macro/us/dashboard`), figées :
    # le registre étendu s'ajoute à `SERIES` sans entrer dans ce payload, dont
    # la forme ne change pas.
    CORE_SERIES: dict[str, str] = {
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

    # Registre complet servi par `/macro/us/series/{key}` : les 14 clés
    # historiques plus le registre étendu (`app/services/macro_extended.py`).
    SERIES: dict[str, str] = {
        **CORE_SERIES,
        **{k: spec.series_id for k, spec in mx.EXTENDED_SERIES.items()},
    }

    # Libellés SERVIS (dashboard et `/series`). Ils décrivent la série
    # réellement interrogée, pas le nom de la clé.
    CORE_LABELS: dict[str, str] = {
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
    LABELS: dict[str, str] = {
        **CORE_LABELS,
        **{k: spec.label for k, spec in mx.EXTENDED_SERIES.items()},
    }

    # Avertissements servis avec une série (`note`), aujourd'hui la licence
    # ICE : 3 ans d'historique maximum sur les séries ICE BofA.
    NOTES: dict[str, str] = {
        k: spec.note
        for k, spec in {**mx.EXTENDED_SERIES, **mx.CORE_IN_GROUPS}.items()
        if spec.note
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
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0)
        ), "fred")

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
        use_cache: bool = True,
        fresh: bool = False,
    ) -> Any:
        """`use_cache=False` : l'appelant cache lui-même sa réponse PROJETÉE
        (`series/search`, dont le corps brut pèse jusqu'à 89 Ko pour 100
        lignes et ne dirait pas son heure de lecture).

        `fresh` saute la LECTURE seulement, et garde l'écriture (D310-3)."""
        if self.api_key is None:
            raise SourceUnavailableError("fred", "clé absente")

        cache_key = Cache.build_key("fred", cache_namespace, cache_id)
        if use_cache and not fresh:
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

        if use_cache:
            trop = payload_exceeds(data, MAX_CACHED_PAYLOAD_BYTES)
            if trop is None:
                await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
            else:
                logger.info(
                    "fred : %s non mis en cache (%d octets > plafond %d)",
                    cache_key,
                    trop,
                    MAX_CACHED_PAYLOAD_BYTES,
                )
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
        ttl_key: str = "macro",
        fresh: bool = False,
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
                ttl_key,
                fresh=fresh,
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
            # D288 : un NameError sortait d'ici en WARNING, exactement comme une
            # coupure de FRED. Mesuré, et c'est ce défaut-ci qui a coûté
            # quarante-quatre échecs de test pour une ligne d'import.
            journaliser_exception(logger, e, "fred observations %s", series_id)
            return None

    async def get_series_info(self, series_id: str, ttl_key: str = "macro") -> dict | None:
        """Fiche de la série (`/series`) : `last_updated`, fréquence, unités.

        Sert à dater une valeur par la mise à jour de FRED, jamais par l'heure
        de lecture (GDPNow, `docs/phase0/gdpnow.md` §6). `None` sur panne.
        """
        try:
            payload = await self._get(
                "/series",
                {"series_id": series_id},
                "series_info",
                f"v1:{series_id}",
                ttl_key,
            )
        except (SourceUnavailableError, RateLimitError, FredParameterError) as e:
            logger.warning("fred series %s failed: %s: %s", series_id, type(e).__name__, e)
            return None
        except Exception as e:  # noqa: BLE001
            journaliser_exception(logger, e, "fred series %s", series_id)  # D288
            return None
        rows = payload.get("seriess") if isinstance(payload, dict) else None
        first = rows[0] if isinstance(rows, list) and rows else None
        return first if isinstance(first, dict) else None

    async def search_series(self, q: str, *, limit: int, order_by: str) -> Any:
        """Corps brut de `series/search` (R27-1), SANS cache : la route cache
        la réponse projetée. Exactement la requête mesurée par R27-0
        (`search_text`, `order_by`, `limit`, rien d'autre).

        Lève `SourceUnavailableError`, `RateLimitError` ou `FredParameterError`
        — la route les traduit, elle seule sait ce qu'elle sert à la place.
        """
        return await self._get(
            "/series/search",
            {"search_text": q, "order_by": order_by, "limit": limit},
            "series_search",
            "-",
            "macro_search",
            use_cache=False,
        )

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

    async def get_series_latest(
        self, series_id: str, *, fresh: bool = False
    ) -> dict | None:
        """Dernière observation VALIDE (skip les '.'). {value, date} ou None."""
        data = await self.get_series_observations(series_id, limit=20, fresh=fresh)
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
        self,
        series_id: str,
        last_n: int = DASHBOARD_HISTORY_POINTS,
        *,
        ttl_key: str = "macro",
        observation_start: date | None = None,
        observation_end: date | None = None,
    ) -> list[tuple[date, float]] | None:
        """Historique parsé (date, value) trié ASC. Skip les valeurs '.' (manquantes).

        `ttl_key` n'entre pas dans la clé de cache : deux appelants qui lisent
        la même série avec les mêmes paramètres partagent l'entrée.
        """
        payload = await self.get_series_observations(
            series_id,
            limit=last_n,
            ttl_key=ttl_key,
            observation_start=observation_start,
            observation_end=observation_end,
        )
        return self._parse_history(payload)

    @classmethod
    def _parse_history(
        cls, payload: dict | None
    ) -> list[tuple[date, float]] | None:
        if not payload:
            return None
        history: list[tuple[date, float]] = []
        for obs in payload.get("observations", []):
            value = cls._parse_value(obs.get("value"))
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
        keys = list(self.CORE_SERIES.keys())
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
                if self.SERIES[key] in MOMENTUM_SERIES:
                    indicator["momentum_3m_vs_12m"] = build_momentum(
                        indicator["history_12mo"], self.SERIES[key]
                    )
            dashboard[key.lower()] = indicator
        return dashboard

    # --- Macro étendue ------------------------------------------------------

    async def _history_for_key(self, key: str) -> list[tuple[date, float]] | None:
        """Historique d'une clé du registre, au TTL de sa fréquence mesurée."""
        spec = mx.spec_for(key)
        ttl_key = mx.ttl_key_for(spec) if spec else "macro"
        return await self.get_series_history(self.SERIES[key], ttl_key=ttl_key)

    async def get_extended_group(self, group: str) -> dict[str, Any]:
        """Un groupe de `/macro/us/extended` : indicateurs enrichis + statut.

        Une série en panne sort à `null` sans faire tomber le groupe. Le
        groupe `liquidity` porte en plus `net_liquidity`, calculée sur des
        mercredis alignés (cf. `macro_extended.compute_net_liquidity`).
        """
        keys = mx.GROUPS[group]
        results = await asyncio.gather(
            *(self._history_for_key(k) for k in keys), return_exceptions=True
        )
        indicators: dict[str, Any] = {}
        histories: dict[str, list[tuple[date, float]]] = {}
        for key, res in zip(keys, results):
            if isinstance(res, BaseException) or not res:
                indicators[key.lower()] = None
                continue
            histories[key] = res
            spec = mx.spec_for(key)
            indicator = mx.build_group_indicator(res, spec)  # type: ignore[arg-type]
            if indicator is not None:
                indicator["label"] = self.LABELS[key]
            indicators[key.lower()] = indicator

        if group == "liquidity":
            indicators["net_liquidity"] = self._net_liquidity_from(histories)
        return {
            "label": mx.GROUP_LABELS[group],
            "status": mx.group_status(indicators),
            "indicators": indicators,
        }

    @staticmethod
    def _net_liquidity_from(
        histories: dict[str, list[tuple[date, float]]],
    ) -> dict[str, Any] | None:
        parts = [
            histories.get("FED_BALANCE_SHEET"),
            histories.get("TGA_WEDNESDAY"),
            histories.get("RRP_ON"),
        ]
        if any(not p for p in parts):
            return None
        points, skipped = mx.compute_net_liquidity(*parts)  # type: ignore[arg-type]
        if not points:
            return None
        return mx.build_net_liquidity_indicator(points, skipped)

    async def get_net_liquidity(
        self, observation_start: date
    ) -> dict[str, Any] | None:
        """Série longue de liquidité nette depuis `observation_start`.

        Trois appels (un par composante), chacun caché sous sa propre clé.
        `None` si une composante manque : une soustraction à deux termes
        n'est pas une liquidité nette.
        """
        parts = [
            ("FED_BALANCE_SHEET", "macro_weekly"),
            ("TGA_WEDNESDAY", "macro_weekly"),
            ("RRP_ON", "macro"),
        ]
        results = await asyncio.gather(
            *(
                self.get_series_history(
                    self.SERIES[key],
                    last_n=FRED_MAX_LIMIT,
                    ttl_key=ttl,
                    observation_start=observation_start,
                )
                for key, ttl in parts
            ),
            return_exceptions=True,
        )
        if any(isinstance(r, BaseException) or not r for r in results):
            return None
        points, skipped = mx.compute_net_liquidity(*results)  # type: ignore[arg-type]
        return {
            "label": "Liquidité nette de la Fed (bilan - TGA - ON RRP)",
            "unit": mx.NET_LIQUIDITY_UNIT,
            "frequency": "weekly",
            "method": mx.NET_LIQUIDITY_METHOD,
            "component_series": dict(mx.NET_LIQUIDITY_SERIES),
            "observation_start": observation_start.isoformat(),
            "count": len(points),
            "dates_skipped": skipped,
            "points": points,
        }

    async def get_curve(self, requested: date | None = None) -> dict[str, Any] | None:
        """Courbe des taux à une date (défaut : dernière séance) et comparaisons.

        Sans date, lit les mêmes entrées de cache que le groupe `rates` (400
        points). Avec une date, lit une fenêtre bornée [date - 13 mois, date]
        pour chaque maturité — 14 appels à froid, chacun caché.
        """
        tenors = (*mx.CURVE_TENORS, *mx.REAL_CURVE_TENORS)
        keys = [k for _, k, _ in tenors]
        if requested is None:
            coros = [self._history_for_key(k) for k in keys]
        else:
            start = shift_months(requested, 13)
            coros = [
                self.get_series_history(
                    self.SERIES[k],
                    last_n=FRED_MAX_LIMIT,
                    observation_start=start,
                    observation_end=requested,
                )
                for k in keys
            ]
        results = await asyncio.gather(*coros, return_exceptions=True)
        histories = {
            k: r
            for k, r in zip(keys, results)
            if not isinstance(r, BaseException) and r
        }
        curve = mx.build_curve(histories, requested)
        if curve is not None:
            curve["series"] = {
                "nominal": {t: self.SERIES[k] for t, k, _ in mx.CURVE_TENORS},
                "real": {t: self.SERIES[k] for t, k, _ in mx.REAL_CURVE_TENORS},
            }
        return curve

    async def get_release_dates(
        self, start: date, end: date
    ) -> dict[str, Any] | None:
        """Dates de publication FRED entre `start` et `end`, TOUTES releases.

        `releases/dates` avec `include_release_dates_with_no_data=true` : sans
        ce drapeau, FRED exclut précisément les dates FUTURES. La fenêtre passe
        par `realtime_start`/`realtime_end`. Pagination par 1 000 lignes,
        plafonnée à `CALENDAR_MAX_PAGES` ; au-delà, `truncated` le dit.

        `None` sur panne (doctrine du client).
        """
        rows: list[dict[str, Any]] = []
        total: int | None = None
        for page in range(mx.CALENDAR_MAX_PAGES):
            params: dict[str, Any] = {
                "realtime_start": start.isoformat(),
                "realtime_end": end.isoformat(),
                "include_release_dates_with_no_data": "true",
                "order_by": "release_date",
                "sort_order": "asc",
                "limit": mx.CALENDAR_PAGE_SIZE,
                "offset": page * mx.CALENDAR_PAGE_SIZE,
            }
            cache_id = ":".join(
                [EXTENDED_CACHE_VERSION, start.isoformat(), end.isoformat(), str(page)]
            )
            try:
                payload = await self._get(
                    "/releases/dates",
                    params,
                    "release_dates",
                    cache_id,
                    "macro_calendar",
                )
            except (SourceUnavailableError, RateLimitError, FredParameterError) as e:
                logger.warning(
                    "fred releases/dates failed: %s: %s", type(e).__name__, e
                )
                return None
            except Exception as e:  # noqa: BLE001
                journaliser_exception(logger, e, "fred releases/dates")  # D288
                return None
            if not isinstance(payload, dict):
                return None
            batch = [b for b in (payload.get("release_dates") or []) if isinstance(b, dict)]
            rows.extend(batch)
            try:
                total = int(payload.get("count"))
            except (TypeError, ValueError):
                total = None
            if total is None or len(rows) >= total or not batch:
                break
        truncated = total is not None and len(rows) < total
        return {"rows": rows, "count": total, "truncated": truncated}

    async def get_realtime_observations(
        self,
        series_id: str,
        *,
        realtime_start: date,
        observation_start: date,
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        """Toutes les valeurs publiées d'une série depuis `realtime_start` (ALFRED).

        `series/observations` avec `realtime_start`/`realtime_end=9999-12-31` :
        une ligne par valeur et par intervalle de validité, le début de
        l'intervalle étant le millésime qui l'a publiée (R61-1). Un seul appel,
        `limit` au plafond FRED ; une réponse dont `count` dépasse les lignes
        rendues est refusée (`truncated`), jamais servie en partie — la Phase 0
        a perdu 28 millésimes sur 40 à un plafond muet de l'export CSV.

        `(lignes, None)` ou `(None, raison)`.
        """
        params: dict[str, Any] = {
            "series_id": series_id,
            "realtime_start": realtime_start.isoformat(),
            "realtime_end": "9999-12-31",
            "observation_start": observation_start.isoformat(),
            "sort_order": "asc",
            "limit": FRED_MAX_LIMIT,
        }
        cache_id = ":".join(
            [EXTENDED_CACHE_VERSION, series_id, realtime_start.isoformat(), observation_start.isoformat()]
        )
        try:
            payload = await self._get(
                "/series/observations", params, "realtime", cache_id, "macro"
            )
        except (SourceUnavailableError, RateLimitError, FredParameterError) as e:
            logger.warning(
                "fred realtime %s failed: %s: %s", series_id, type(e).__name__, e
            )
            return None, "fred_unavailable"
        except Exception as e:  # noqa: BLE001
            journaliser_exception(logger, e, "fred realtime %s", series_id)  # D288
            return None, "fred_unavailable"
        if not isinstance(payload, dict):
            return None, "fred_unavailable"
        rows = [r for r in (payload.get("observations") or []) if isinstance(r, dict)]
        try:
            total = int(payload.get("count"))
        except (TypeError, ValueError):
            total = None
        if total is not None and total > len(rows):
            return None, "truncated"
        if not rows:
            return None, "no_rows"
        return rows, None
