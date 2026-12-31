"""Client European Central Bank Statistical Data Warehouse.

Gratuit, illimité, sans clé API. SDMX-JSON via header Accept.
Doc : https://data.ecb.europa.eu/help/api/data
Base : https://data-api.ecb.europa.eu/service/data/{flowRef}/{seriesKey}

Taux directeur : depuis mars 2024 le taux qui PILOTE le marché monétaire est
celui de la facilité de dépôt (DFR), plus celui des opérations principales de
refinancement (MRR), qui n'en est plus qu'un plafond de corridor. La clé
`ECB_MAIN_RATE` (« taux directeur », lue par le front) pointe donc sur la DFR ;
la MRR reste servie sous `ECB_MRR`. Décision : `docs/macro-history.md`.

Historique : `startPeriod` est transmis tel quel à l'API SDMX. Mesuré : il se
COMBINE avec `lastNObservations` en rendant les N dernières observations
postérieures à la date — d'où l'absence de `lastNObservations` quand un
`start_period` est demandé sans limite explicite.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any

import httpx

from app.cache import Cache, payload_exceeds
from app.config import (
    CACHE_TTL,
    ECB_RATE_BURST,
    ECB_RATE_LIMIT_PER_SEC,
    MAX_CACHED_PAYLOAD_BYTES,
)
from app.services.euro_curve import CURVE_CACHE_VERSION
from app.services.rate_limiter import RateLimiter
from app.services.macro_enrichment import (
    build_enriched_indicator,
    parse_ecb_period,
)
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

# Budget de débit PROPRE — D252 (F64). Jamais `SEC_LIMITER`,
# `BUNDESBANK_LIMITER` ni celui d'un autre hôte : « un limiteur par
# fournisseur, aucune exception de commodité ». Le « pourquoi 2 et 22 » est
# argumenté en commentaire dans `app/config.py` — en résumé : le DÉBIT est
# repris de la Bundesbank, seul précédent du dépôt pour cette classe de
# source, et la RAFALE est mesurée (22 appels, la courbe euro servie dans ses
# deux variantes), de sorte qu'aucune page réellement servie n'attende.
ECB_LIMITER = RateLimiter(ECB_RATE_LIMIT_PER_SEC, capacity=ECB_RATE_BURST)

# Version des entrées cachées par série (`latest`, `obs`, `history`). Passée à
# `v2` quand `ECB_MAIN_RATE` a changé de série (MRR -> DFR) : l'ancienne clé
# portait le NOM de la clé, donc une entrée écrite avant le déploiement aurait
# continué de servir la MRR sous l'étiquette DFR jusqu'à expiration. Les clés
# portent désormais aussi l'identifiant SDMX complet : un futur changement de
# série invalide le cache par construction.
_SERIES_CACHE_VERSION = "v2"

# Version du tableau de bord caché par la route (`/macro/eu/dashboard`). `v2` :
# `ecb_main_rate` sert la DFR, `ecb_mrr` apparaît, chaque indicateur porte
# `series_id` et `label`. `v3` : `hicp` change de série (flux `ICP` figé à
# 2025-12 -> flux `HICP`, vivant) ; sans bump, un tableau de bord caché
# servirait encore l'inflation de décembre 2025. `v4` : les `change_*_pct` de
# `hicp` passent à `null`. `v5` : `gdp_eur` et `unemployment_eur` changent de
# zone (`I9` -> `I10`).
DASHBOARD_CACHE_VERSION = "v5"

_ECB_BASE_URL = "https://data-api.ecb.europa.eu/service/data"

# Séries dont la valeur est déjà un taux / % / spread : variation en points
# uniquement (pas de change_*_pct). `HICP` en est : la série servie est un
# glissement annuel, et son pourcentage annonçait +90,47 % là où l'inflation
# passait de 2,1 à 4,0 % (mesuré le 2026-11-27, D49).
_RATE_LIKE_SERIES_ECB: set[str] = {
    "HICP",
    "ECB_MAIN_RATE",
    "ECB_MRR",
    "GDP_EUR",
    "UNEMPLOYMENT_EUR",
    "EURIBOR_3M",
    "ESTR",
}


class EcbClient:
    """Wrapper async pour l'API ECB SDW (SDMX-JSON)."""

    # SERIES key = flowRef + "." + clé complète (sera splittée sur le 1er '.')
    SERIES: dict[str, str] = {
        # Taux directeur BCE = taux de la facilité de dépôt (DFR), le taux
        # pilote depuis 2024. Clé conservée : le front la lit comme « Taux
        # directeur ». Elle pointait sur la MRR jusqu'au 2026-09-16.
        "ECB_MAIN_RATE": "FM.D.U2.EUR.4F.KR.DFR.LEV",
        # Taux des opérations principales de refinancement (MRR), conservé en
        # second : plafond du corridor, DFR + 15 pb depuis septembre 2024.
        "ECB_MRR": "FM.D.U2.EUR.4F.KR.MRR_FR.LEV",
        # Inflation zone euro (IPCH), glissement annuel. Flux `HICP` depuis
        # le 2026-09-17 : TOUT le flux `ICP` (`ICP.M.U2.N.000000.4.ANR` et
        # ses 34 voisines) s'arrête à 2025-12, mesuré. Le flux `HICP` (DSD
        # `ECB_ICP3`) porte la même mesure, rebasée, jusqu'à 2026-08
        # (3,2 %), depuis 1991-01. Sur les 348 mois communs, 25 diffèrent
        # d'un dixième de point (révisions du rebasage), aucun de plus.
        "HICP": "HICP.M.U2.N.000000.4D0.ANR",
        # PIB et chômage : zone euro à composition FIXE, 21 pays (`I10`).
        # Mesuré le 2026-11-27 : l'ancienne zone à 20 (`I9`) arrête le PIB à
        # 2026-Q1, `I10` va à 2026-Q3, même profondeur (1996, 2000).
        # `U2` (composition changeante) répond 404 sur le PIB. Au prochain
        # élargissement, le code change à nouveau.
        # `docs/phase0/zone-euro-composition.json`.
        # PIB zone euro (Quarterly GDP, growth rate)
        "GDP_EUR": "MNA.Q.Y.I10.W2.S1.S1.B.B1GQ._Z._Z._Z.EUR.LR.GY",
        # Chômage zone euro
        "UNEMPLOYMENT_EUR": "LFSI.M.I10.S.UNEHRT.TOTAL0.15_74.T",
        # Euribor 3 mois
        "EURIBOR_3M": "FM.M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA",
        # €STR (Euro Short-Term Rate)
        "ESTR": "EST.B.EU000A2X2A25.WT",
    }

    # Libellés SERVIS (dashboard et `/series`) : ils décrivent la série
    # réellement interrogée, pas le nom de la clé.
    LABELS: dict[str, str] = {
        "ECB_MAIN_RATE": "Taux directeur BCE : facilité de dépôt (DFR)",
        "ECB_MRR": "Taux des opérations principales de refinancement BCE (MRR)",
        "HICP": "Inflation zone euro (IPCH), glissement annuel (flux HICP d'Eurostat)",
        "GDP_EUR": "Croissance du PIB réel zone euro à 21 pays, glissement annuel",
        "UNEMPLOYMENT_EUR": "Taux de chômage zone euro à 21 pays",
        "EURIBOR_3M": "Euribor 3 mois (moyenne mensuelle)",
        "ESTR": "€STR (taux au jour le jour)",
    }

    # Taux de référence quotidiens du flux `EXR` : la devise cotée pour 1 EUR.
    # Délibérément HORS de SERIES : `get_macro_dashboard_eu` itère sur SERIES,
    # et un taux de change n'est pas un indicateur du dashboard macro. L'y
    # mettre changerait la forme d'un payload servi par un autre endpoint.
    #
    # **La devise est un PARAMÈTRE, plus une constante de module**, et le coût
    # de ce passage a été mesuré avant d'être payé : la BCE publie l'EUR/BRL
    # sur le MÊME flux, avec la même clé de série à une lettre près
    # (`EXR.D.BRL.EUR.SP00.A`, vérifié le 2026-09-18 à 5,8857), donc le
    # parseur, la forme de cache et le TTL sont inchangés. Seule la clé de
    # série bouge. Mesures : `docs/phase0/b3-univers-capitalisation.md` §2.2.
    FX_REFERENCE_SERIES: str = "EXR.D.{currency}.EUR.SP00.A"

    # Conservée : `scripts/extract_risk_fixtures.py` et `tests/test_risk_network.py`
    # l'épinglent, et c'est l'identifiant SDMX exact que le bloc risque sert.
    FX_EURUSD_SERIES: str = "EXR.D.USD.EUR.SP00.A"

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        # D252 (F64) : budget PROPRE. `limiter` n'est injectable que pour les
        # tests, comme `SEC_LIMITER` ; en production tout le monde partage
        # `ECB_LIMITER`.
        self.limiter = limiter or ECB_LIMITER
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            headers={"Accept": "application/json"},
        ), "ecb")

    async def close(self) -> None:
        await self.client.aclose()

    @staticmethod
    def _split_series(full_key: str) -> tuple[str, str]:
        flow, _, key = full_key.partition(".")
        return flow, key

    async def _fetch_raw(
        self,
        full_key: str,
        last_n: int | None = None,
        *,
        params: dict[str, Any] | None = None,
    ) -> dict | None:
        flow, key = self._split_series(full_key)
        url = f"{_ECB_BASE_URL}/{flow}/{key}"
        query: dict[str, Any] = dict(params or {})
        if last_n is not None:
            query["lastNObservations"] = last_n
        try:
            # D252 (F64) — LE SEUL POINT DE SORTIE DU CLIENT, et c'est ce qui
            # rend ce budget vérifiable : un test compte les appels à
            # `self.client.get` dans ce module et exige qu'il n'y en ait qu'un.
            # Un second point de sortie serait un appel hors budget, et aucun
            # test fonctionnel ne le dirait.
            await self.limiter.acquire()
            resp = await self.client.get(url, params=query)
        except httpx.TimeoutException as e:
            logger.warning(
                "ecb %s timeout: %s: %s", full_key, type(e).__name__, e
            )
            return None
        except httpx.RequestError as e:
            logger.warning(
                "ecb %s network error: %s: %s",
                full_key,
                type(e).__name__,
                e or repr(e),
            )
            return None

        if resp.status_code >= 400:
            logger.warning(
                "ecb %s HTTP %s", full_key, resp.status_code
            )
            return None

        try:
            return resp.json()
        except Exception:
            logger.warning("ecb %s réponse non JSON", full_key)
            return None

    @staticmethod
    def _parse_latest(payload: dict | None) -> dict | None:
        """Extrait la dernière observation valide d'une réponse SDMX-JSON."""
        if not payload:
            return None
        try:
            dataset = payload.get("dataSets", [])
            if not dataset:
                return None
            series_map = dataset[0].get("series", {})
            if not series_map:
                return None
            series = next(iter(series_map.values()))
            observations = series.get("observations", {})
            if not observations:
                return None
            time_dim = (
                payload.get("structure", {})
                .get("dimensions", {})
                .get("observation", [])
            )
            time_values = time_dim[0].get("values", []) if time_dim else []
        except (AttributeError, IndexError, TypeError):
            return None

        try:
            sorted_keys = sorted(observations.keys(), key=lambda k: int(k), reverse=True)
        except (TypeError, ValueError):
            sorted_keys = list(observations.keys())[::-1]

        for k in sorted_keys:
            entry = observations.get(k) or []
            if not entry:
                continue
            value = entry[0]
            if value is None:
                continue
            try:
                idx = int(k)
                date_label = (
                    time_values[idx].get("id") if 0 <= idx < len(time_values) else None
                )
            except (ValueError, AttributeError):
                date_label = None
            try:
                return {"value": float(value), "date": date_label}
            except (TypeError, ValueError):
                continue
        return None

    async def get_series_latest(
        self, series_key: str, *, fresh: bool = False
    ) -> dict | None:
        """Dernière valeur d'une série ECB. None si indisponible.

        `fresh` saute la LECTURE du cache, jamais son écriture (D310-3)."""
        full = self.SERIES.get(series_key.upper())
        if full is None:
            logger.warning("ecb série inconnue : %s", series_key)
            return None

        cache_key = Cache.build_key(
            "ecb", "latest", _SERIES_CACHE_VERSION, series_key, full
        )
        cached = None if fresh else await self.cache.get(cache_key)
        if cached is not None:
            return cached

        payload = await self._fetch_raw(full, last_n=10)
        result = self._parse_latest(payload)
        if result is not None:
            await self.cache.set(cache_key, result, CACHE_TTL["macro"])
        return result

    async def get_series_observations(
        self,
        series_key: str,
        last_n: int | None = 120,
        *,
        start_period: date | None = None,
    ) -> dict | None:
        """Observations brutes (SDMX-JSON) d'une série ECB.

        `start_period` borne le début (`startPeriod`). `last_n` à `None` ne
        transmet pas `lastNObservations` : avec un `start_period`, c'est ce qui
        rend TOUT l'historique depuis la date.
        """
        full = self.SERIES.get(series_key.upper())
        if full is None:
            return None
        start_id = start_period.isoformat() if start_period is not None else "-"
        last_id = str(last_n) if last_n is not None else "-"
        cache_key = Cache.build_key(
            "ecb", "obs", _SERIES_CACHE_VERSION, series_key, full, last_id, start_id
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        params: dict[str, Any] = {}
        if start_period is not None:
            params["startPeriod"] = start_period.isoformat()
        payload = await self._fetch_raw(full, last_n=last_n, params=params)
        if payload is not None:
            trop = payload_exceeds(payload, MAX_CACHED_PAYLOAD_BYTES)
            if trop is None:
                await self.cache.set(cache_key, payload, CACHE_TTL["macro"])
            else:
                logger.info(
                    "ecb : %s non mis en cache (%d octets > plafond %d)",
                    cache_key,
                    trop,
                    MAX_CACHED_PAYLOAD_BYTES,
                )
        return payload

    @staticmethod
    def _parse_history(payload: dict | None) -> list[tuple[date, float]] | None:
        """Toutes les observations non-null d'une réponse SDMX-JSON, triées ASC.

        `None` si la charge est inexploitable ; liste vide si elle est valide
        mais ne porte aucune observation utilisable.
        """
        if not payload:
            return None
        try:
            series_map = payload["dataSets"][0].get("series", {})
            if not series_map:
                return None
            observations = next(iter(series_map.values())).get("observations", {})
            time_dim = (
                payload.get("structure", {})
                .get("dimensions", {})
                .get("observation", [])
            )
            time_values = time_dim[0].get("values", []) if time_dim else []
        except (KeyError, IndexError, StopIteration, TypeError):
            return None

        history: list[tuple[date, float]] = []
        for k, entry in observations.items():
            if not entry:
                continue
            v = entry[0]
            if v is None:
                continue
            try:
                idx = int(k)
            except (ValueError, TypeError):
                continue
            if not (0 <= idx < len(time_values)):
                continue
            period = parse_ecb_period(time_values[idx].get("id"))
            if period is None:
                continue
            try:
                history.append((period, float(v)))
            except (ValueError, TypeError):
                continue
        history.sort(key=lambda x: x[0])
        return history

    async def get_reference_rates(
        self, currency: str, start: date, end: date, *, ttl: int | None = None
    ) -> dict[str, float] | None:
        """Taux de référence BCE quotidiens (`currency` pour 1 EUR), bornés par dates.

        Rendus en `{date ISO: taux}` — sérialisable tel quel, donc cachable.
        `None` si la série est indisponible : l'appelant décide quoi en faire,
        le client ECB ne lève jamais (cf. CLAUDE.md).

        Le fixing est arrêté à la concertation de 14:15 CET et publié vers
        16:00 CET. Il précède donc la clôture XETRA (17:30 CET) et surtout la
        clôture US (22:00 CET). L'approximation est assumée et mesurée dans
        `etape0_fx.md` : +0,64 point de volatilité annualisée sur la ligne EUR,
        contre un spot aligné sur les US. Ce qu'elle achète : un taux **figé**,
        là où la barre yfinance du jour bouge d'une requête à l'autre.

        **La clé de cache de l'EUR/USD ne change pas.** `build_key` uppercase
        ses parts, donc `"eur" + "usd"` rend exactement le `EURUSD` d'avant :
        généraliser la méthode n'invalide aucune entrée déjà écrite, et le
        dépôt ne bumpe pas un cache dont le contenu ne change pas.
        """
        code = currency.strip().upper()
        cache_key = Cache.build_key(
            "ecb", "fx", "eur" + code, start.isoformat(), end.isoformat()
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        payload = await self._fetch_raw(
            self.FX_REFERENCE_SERIES.format(currency=code),
            params={"startPeriod": start.isoformat(), "endPeriod": end.isoformat()},
        )
        history = self._parse_history(payload)
        if not history:
            return None

        rates = {d.isoformat(): v for d, v in history}
        await self.cache.set(cache_key, rates, ttl or CACHE_TTL["fx_reference"])
        return rates

    async def get_reference_history(
        self, currency: str, *, ttl: int = 3600
    ) -> dict[str, float] | None:
        """TOUT l'historique des taux de référence d'une devise (pour 1 EUR), depuis 1999.

        **Sans `startPeriod` ni `endPeriod`, et c'est la raison d'être de cette
        méthode** — mesuré le 2026-12-29 (R89-2d) sur les sept devises du panel :
        l'adresse SANS borne répond en **0,95 à 1,66 s**, même demandée pour la
        première fois ; la même série bornée (1999 à la veille) en **16 à 41 s**,
        CSV comme JSON, au-delà des 30 s de ce client. Une borne de fin qui
        change chaque jour rend chaque lecture froide. `get_reference_rates`
        garde ses bornes : ses appelants lisent quelques semaines.

        Rendus en `{date ISO: taux}` ; `None` si la série est indisponible.
        Environ 1,1 Mo reçus, 7 166 fixings gardés (190 Ko en cache).
        """
        code = currency.strip().upper()
        cache_key = Cache.build_key("ecb", "fx_history", code)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        payload = await self._fetch_raw(self.FX_REFERENCE_SERIES.format(currency=code))
        history = self._parse_history(payload)
        if not history:
            return None
        rates = {d.isoformat(): v for d, v in history}
        trop = payload_exceeds(rates, MAX_CACHED_PAYLOAD_BYTES)
        if trop is None:
            await self.cache.set(cache_key, rates, ttl)
        else:
            logger.info("ecb : %s non mis en cache (%d octets)", cache_key, trop)
        return rates

    async def get_eurusd_reference_rates(
        self, start: date, end: date, *, ttl: int | None = None
    ) -> dict[str, float] | None:
        """Taux de référence EUR/USD quotidiens (USD pour 1 EUR), bornés par dates.

        Conservée telle quelle : c'est la porte du bloc risque
        (`app/services/risk.py`), et la renommer aurait fait diverger la mesure
        de change de `/portfolio/risk` pour une raison de style.
        """
        return await self.get_reference_rates("USD", start, end, ttl=ttl)

    async def get_series_history(
        self, series_key: str, last_n: int = 400
    ) -> list[tuple[date, float]] | None:
        """Historique parsé (date, value) trié ASC, filtré non-null. None si KO."""
        full = self.SERIES.get(series_key.upper())
        if full is None:
            return None
        cache_key = Cache.build_key(
            "ecb", "history", _SERIES_CACHE_VERSION, series_key, full, last_n
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            try:
                return [(date.fromisoformat(d), float(v)) for d, v in cached]
            except (ValueError, TypeError):
                pass

        payload = await self._fetch_raw(full, last_n=last_n)
        history = self._parse_history(payload)
        if history is None:
            return None
        if history:
            await self.cache.set(
                cache_key,
                [[d.isoformat(), v] for d, v in history],
                CACHE_TTL["macro"],
            )
        return history or None

    # --- Séries de COURBE, hors du registre du tableau de bord --------------
    #
    # `SERIES` et les séries de courbe sont deux ensembles distincts, et les
    # confondre coûterait 22 appels par chargement de tableau de bord :
    # `get_macro_dashboard_eu` **itère sur `SERIES`**, donc y ranger les 11
    # maturités × 2 variantes de notation le ferait passer de 7 à 29 appels
    # sortants pour une page qui n'en affiche que sept. C'est exactement
    # l'écart `SERIES` / `CORE_SERIES` que `fred.py` a dû creuser, vu une
    # seconde fois ; le registre de courbe vit dans `app/services/euro_curve.py`
    # et les clés y sont construites par `series_key`.

    @staticmethod
    def curve_cache_key(full_key: str, start: date, end: date) -> str:
        """Clé de cache d'une série de courbe, bornée par ses deux dates.

        Porte **l'identifiant SDMX complet** comme les clés par série depuis la
        PR #99 — un futur changement de série invalide le cache par
        construction — **plus** la version de forme propre à la famille courbe.
        """
        return Cache.build_key(
            "ecb",
            "curve",
            CURVE_CACHE_VERSION,
            full_key,
            start.isoformat(),
            end.isoformat(),
        )

    async def get_curve_series_history(
        self, full_key: str, start: date, end: date
    ) -> list[tuple[date, float]] | None:
        """Historique d'une série de courbe, désignée par sa clé SDMX complète.

        Ne passe PAS par `SERIES` : la courbe n'est pas un indicateur du
        tableau de bord, et l'y inscrire changerait la forme d'un payload servi
        par un autre endpoint.

        **Bornée par dates, jamais par `lastNObservations`** : le piège est
        documenté en tête de module pour `startPeriod`, et la cohérence de
        méthode avec le client Bundesbank — où le compte cache la moitié de
        l'historique sans rien dire — vaut mieux qu'une économie de paramètre.
        """
        cache_key = self.curve_cache_key(full_key, start, end)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            try:
                return [(date.fromisoformat(d), float(v)) for d, v in cached]
            except (TypeError, ValueError):
                pass
        payload = await self._fetch_raw(
            full_key,
            params={"startPeriod": start.isoformat(), "endPeriod": end.isoformat()},
        )
        history = self._parse_history(payload)
        if not history:
            return None
        await self.cache.set(
            cache_key,
            [[d.isoformat(), v] for d, v in history],
            CACHE_TTL["macro"],
        )
        return history

    async def get_macro_dashboard_eu(self) -> dict[str, Any]:
        """Dashboard zone euro enrichi : valeurs courantes + 3mo/6mo/1y + history 12 mois."""
        keys = list(self.SERIES.keys())
        results = await asyncio.gather(
            *(self.get_series_history(k) for k in keys),
            return_exceptions=True,
        )
        out: dict[str, Any] = {}
        for k, r in zip(keys, results):
            if isinstance(r, Exception) or not r:
                out[k.lower()] = None
                continue
            indicator = build_enriched_indicator(
                r, is_rate_like=(k in _RATE_LIKE_SERIES_ECB)
            )
            if indicator is not None:
                indicator["series_id"] = self.SERIES[k]
                indicator["label"] = self.LABELS[k]
            out[k.lower()] = indicator
        return out
