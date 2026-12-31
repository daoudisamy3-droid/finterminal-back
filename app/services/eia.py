"""Client EIA (U.S. Energy Information Administration) — énergie.

Logique pure : `app/services/eia_energy.py`. Décision : `docs/eia-energy.md`.
Mesures : `docs/phase0/eia-energy.md`.

Accès — DEUX SURFACES, ET UNE SEULE DEMANDE UNE CLÉ
---------------------------------------------------
1. **`ir.eia.gov` : PAS DE CLÉ.** Mesuré le 2026-09-17, sans aucun en-tête
   d'authentification : `wpsr/table{1,2,3,4,5,6,7,8,9,11,12,14}.csv` et
   `ngs/wngsr.csv` rendent 200 en 0,33 à 0,40 s. (`table10` et `table13`
   rendent 403 : ils n'existent pas.) C'est le chemin par défaut du service.
2. **`api.eia.gov/v2` : CLÉ OBLIGATOIRE** (`EIA_API_KEY`). Mesuré : sans clé,
   **403** avec `{"error": {"code": "API_KEY_MISSING", "message": "No api_key
   was supplied. Please register for one at
   https://www.eia.gov/opendata/register.php"}}` ; avec une clé fausse, 403
   `API_KEY_INVALID`. Clé absente ⇒ source v2 désactivée, warning au boot, le
   reste du service fonctionne — règle de dégradation gracieuse du dépôt.

   La clé part dans la QUERY STRING, comme la documentation l'exige (« our API
   Key must always appear in the URL; it will not be detected in the HTTP
   headers »). À noter : la mesure CONTREDIT la doc — un appel portant
   seulement `X-Api-Key: <fausse clé>` rend `API_KEY_INVALID` et non
   `API_KEY_MISSING`, donc l'en-tête EST lu. On s'en tient malgré tout au
   contrat documenté, faute de pouvoir vérifier l'en-tête avec une clé VALIDE.
   Conséquence assumée : la clé est dans l'URL, donc **`client.get` reçoit les
   paramètres à part et l'URL complète n'est jamais journalisée.**

Budget
------
`EIA_LIMITER`, propre à ce client — **jamais** `SEC_LIMITER`, `FINRA_LIMITER`
ni `CFTC_LIMITER`. L'EIA ne publie pas de plafond chiffré (sa documentation
dit seulement que les programmes « must throttle the number of the requests
they make per second and per hour »). On se cale bas : 2 req/s, rafale de 10.
La rafale couvre l'appel pétrole complet à froid — 3 CSV + 7 séries v2 — sans
attente, exactement le dimensionnement de `FRED_RATE_BURST` pour les 14 séries
du tableau de bord.

Contrat d'erreur
----------------
Ce client **ne lève jamais** : `None` + `logger.warning`, comme FRED, la BCE,
Finnhub et la CFTC.

Fraîcheur
---------
WPSR : mercredi 10:30 ET. WNGSR : jeudi 10:30 ET, et le fichier l'écrit
lui-même (`Released: … at 10:30 a.m. (eastern time)`), ce qui vérifie la règle
au lieu de la supposer. Mesuré le 2026-09-17 : `Last-Modified` du WPSR =
mercredi 2026-09-16 13:36:17 GMT, du WNGSR = jeudi 2026-09-17 13:41:21 GMT.
Les deux en-têtes sont **relayés tels quels** (`published_at`) ; on ne les
convertit pas en « 10:30 ET », qui serait une heure reconstruite.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    EIA_API_BASE_URL,
    EIA_API_KEY,
    EIA_IR_BASE_URL,
    EIA_RATE_BURST,
    EIA_RATE_LIMIT_PER_SEC,
)
from app.services import eia_energy as energy
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

EIA_LIMITER = RateLimiter(EIA_RATE_LIMIT_PER_SEC, capacity=EIA_RATE_BURST)

# Versions de forme, dans le NAMESPACE de chaque payload caché. Trois payloads
# de formes différentes, trois constantes : bumper l'une ne doit pas prétendre
# que les autres ont changé (doctrine des `*_SHAPE_VERSION`).
WPSR_CACHE_VERSION = "v1"
NGSR_CACHE_VERSION = "v1"
SEASONAL_CACHE_VERSION = "v1"

# Profondeur d'historique demandée à l'API v2 pour la moyenne saisonnière :
# 5 ans pleins, plus 30 jours de marge pour que la fenêtre de la cinquième
# année soit complète même quand le dernier rapport a une semaine.
SEASONAL_HISTORY_DAYS = 365 * energy.SEASONAL_YEARS + 30
# L'API v2 ne rend jamais plus de 5 000 lignes (documenté). 5 ans
# d'hebdomadaire font ~261 points : la troncature est hors d'atteinte, mais
# elle est signalée plutôt que supposée impossible.
V2_ROW_LIMIT = 5000

# D302 : nature d'un échec de lecture d'un rapport. `refused` = le serveur a
# répondu et dit non (mesuré : 403 sur `wpsr/table{1,2,4}.csv` depuis le
# 2026-12-20) ; `unreachable` = tout le reste (délai, réseau, 5xx, corps
# illisible).
FAILURE_REFUSED = "refused"
FAILURE_UNREACHABLE = "unreachable"
REFUSED_STATUSES = frozenset({401, 403})


class EiaClient:
    """Client async de l'EIA : rapports publics (sans clé) + API v2 (avec clé).

    `limiter` est injectable uniquement pour les tests ; en production tout le
    monde partage `EIA_LIMITER`.
    """

    def __init__(
        self,
        cache: Cache,
        api_key: str | None = EIA_API_KEY,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.cache = cache
        self.api_key = api_key
        self.limiter = limiter or EIA_LIMITER
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=10.0),
            # Les CSV de `ir.eia.gov` passent par un 302 vers une URL
            # CloudFront SIGNÉE (mesuré). Sans suivi de redirection, la
            # réponse est un 302 à corps vide — donc un tableau vide servi
            # comme une panne.
            follow_redirects=True,
            headers={"Accept": "text/csv, application/json"},
        ), "eia")

    @property
    def api_v2_enabled(self) -> bool:
        """L'API v2 (historique, donc moyenne 5 ans pétrole) est-elle ouverte ?"""
        return self.api_key is not None

    async def close(self) -> None:
        await self.client.aclose()

    # --- Rapports publics, sans clé -----------------------------------------

    async def _get_text(
        self, url: str, what: str, failures: list[str] | None = None
    ) -> tuple[str, str | None] | None:
        """GET texte décodé en cp1252. `(texte, last_modified)` ou `None`.

        `failures`, s'il est fourni, reçoit la NATURE de l'échec : `refused`
        (401, 403) ou `unreachable` (tout le reste). D302 : un 403 ne se lève
        pas en retentant, une panne si — les confondre a fait lire huit jours
        de refus comme une coupure passagère.
        """
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url)
        except httpx.TimeoutException as e:
            logger.warning("eia %s timeout: %s", what, type(e).__name__)
            if failures is not None:
                failures.append(FAILURE_UNREACHABLE)
            return None
        except httpx.RequestError as e:
            logger.warning("eia %s erreur réseau: %s", what, type(e).__name__)
            if failures is not None:
                failures.append(FAILURE_UNREACHABLE)
            return None
        if resp.status_code != 200:
            logger.warning("eia %s HTTP %s", what, resp.status_code)
            if failures is not None:
                failures.append(
                    FAILURE_REFUSED
                    if resp.status_code in REFUSED_STATUSES
                    else FAILURE_UNREACHABLE
                )
            return None
        # `resp.text` se fierait au charset de l'en-tête — `text/plain` sans
        # charset côté EIA, donc httpx retomberait sur utf-8 et remplacerait
        # l'octet 0x96 par U+FFFD. On décode nous-mêmes, dans l'encodage que
        # la source annonce ailleurs (cf. `eia_energy.CSV_ENCODING`).
        try:
            text = resp.content.decode(energy.CSV_ENCODING)
        except (UnicodeDecodeError, LookupError):
            logger.warning("eia %s décodage %s impossible", what, energy.CSV_ENCODING)
            if failures is not None:
                failures.append(FAILURE_UNREACHABLE)
            return None
        return text, resp.headers.get("last-modified")

    async def get_petroleum_report(
        self, failures: list[str] | None = None
    ) -> dict[str, Any] | None:
        """Weekly Petroleum Status Report : 3 tableaux CSV, sans clé.

        `None` si AUCUN tableau ne répond. Un tableau manquant met ses seules
        métriques en `unavailable` — la réponse ne se referme pas pour un
        tableau sur trois. `failures` reçoit la nature de chaque échec (cf.
        `_get_text`) ; un succès servi par le cache n'en ajoute aucune.

        D302 : depuis le 2026-12-20 ce chemin rend 403 ; la route ne l'appelle
        plus qu'en REPLI de l'API v2.
        """
        cache_key = Cache.build_key("eia", "wpsr", WPSR_CACHE_VERSION)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        numbers = sorted(energy.WPSR_TABLES)
        results = await asyncio.gather(
            *(
                self._get_text(
                    f"{EIA_IR_BASE_URL}/wpsr/"
                    + energy.WPSR_TABLE_URL.format(number=n),
                    f"wpsr/table{n}",
                    failures,
                )
                for n in numbers
            ),
            return_exceptions=True,
        )
        raw: dict[int, dict[str, Any]] = {}
        for number, res in zip(numbers, results):
            if isinstance(res, BaseException):
                logger.warning("eia wpsr/table%s inattendu: %s", number, type(res).__name__)
                if failures is not None:
                    failures.append(FAILURE_UNREACHABLE)
                continue
            if res is None:
                continue
            text, last_modified = res
            raw[number] = {"text": text, "last_modified": last_modified}
        if not raw:
            return None

        payload = {
            "tables": {str(n): raw[n]["last_modified"] for n in sorted(raw)},
            "raw": {str(n): raw[n]["text"] for n in sorted(raw)},
        }
        await self.cache.set(cache_key, payload, CACHE_TTL["eia_petroleum"])
        return payload

    async def get_gas_storage_report(self) -> dict[str, Any] | None:
        """Weekly Natural Gas Storage Report (`ngs/wngsr.csv`), sans clé."""
        cache_key = Cache.build_key("eia", "ngsr", NGSR_CACHE_VERSION)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        res = await self._get_text(f"{EIA_IR_BASE_URL}/ngs/wngsr.csv", "ngs/wngsr")
        if res is None:
            return None
        text, last_modified = res
        payload = {"raw": text, "last_modified": last_modified}
        await self.cache.set(cache_key, payload, CACHE_TTL["eia_gas_storage"])
        return payload

    # --- API v2, avec clé ---------------------------------------------------

    async def get_seasonal_history(
        self,
        metric: energy.PetroleumMetric,
        today: date | None = None,
        *,
        fresh: bool = False,
    ) -> list[tuple[date, float]] | None:
        """5 ans d'observations hebdomadaires d'une série v2. `None` sur panne.

        `fresh` saute la LECTURE du cache, jamais son écriture (D310-3).

        Rend une liste `(date, valeur)` DANS L'UNITÉ DU RAPPORT : la valeur de
        l'API est multipliée par `metric.v2_scale`. La fiche EIA de `WCESTUS1`
        dit « Thousand Barrels », le tableau 4 du même rapport sert des
        MILLIONS de barils — un écart à la moyenne calculé sans cette
        conversion serait faux d'un facteur 1 000, et plausible.
        """
        if metric.v2_series is None or metric.v2_route is None:
            return None
        if self.api_key is None:
            return None
        today = today or date.today()
        start = today - timedelta(days=SEASONAL_HISTORY_DAYS)
        cache_key = Cache.build_key(
            "eia", "seasonal", SEASONAL_CACHE_VERSION,
            metric.v2_series, start.isoformat(),
        )
        cached = None if fresh else await self.cache.get(cache_key)
        if cached is not None:
            return [(date.fromisoformat(d), v) for d, v in cached]

        params = {
            "api_key": self.api_key,
            "frequency": "weekly",
            "data[0]": "value",
            "facets[series][]": metric.v2_series,
            "start": start.isoformat(),
            "end": today.isoformat(),
            "sort[0][column]": "period",
            "sort[0][direction]": "desc",
            "length": V2_ROW_LIMIT,
            "offset": 0,
        }
        url = f"{EIA_API_BASE_URL}/{metric.v2_route}/data/"
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url, params=params)
        except httpx.TimeoutException as e:
            logger.warning("eia v2 %s timeout: %s", metric.v2_series, type(e).__name__)
            return None
        except httpx.RequestError as e:
            logger.warning(
                "eia v2 %s erreur réseau: %s", metric.v2_series, type(e).__name__
            )
            return None
        if resp.status_code != 200:
            # L'URL n'est JAMAIS journalisée : elle porte la clé.
            logger.warning("eia v2 %s HTTP %s", metric.v2_series, resp.status_code)
            return None
        try:
            body = resp.json()
        except Exception:
            logger.warning("eia v2 %s réponse non JSON", metric.v2_series)
            return None
        rows = ((body or {}).get("response") or {}).get("data")
        if not isinstance(rows, list):
            logger.warning("eia v2 %s forme inattendue", metric.v2_series)
            return None

        observations: list[tuple[date, float]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            period = str(row.get("period") or "")[:10]
            value = energy.parse_number(row.get("value"))
            if value is None:
                continue
            try:
                parsed = date.fromisoformat(period)
            except ValueError:
                continue
            observations.append((parsed, round(value * metric.v2_scale, 6)))
        if not observations:
            logger.warning("eia v2 %s aucune observation", metric.v2_series)
            return None
        await self.cache.set(
            cache_key,
            [[d.isoformat(), v] for d, v in observations],
            CACHE_TTL["eia_seasonal"],
        )
        return observations

    async def get_seasonal_histories(
        self, today: date | None = None
    ) -> dict[str, list[tuple[date, float]] | None]:
        """Historiques des métriques qui en ont un. Dict vide sans clé."""
        if self.api_key is None:
            return {}
        metrics = [m for m in energy.PETROLEUM_METRICS if m.v2_series]
        results = await asyncio.gather(
            *(self.get_seasonal_history(m, today) for m in metrics),
            return_exceptions=True,
        )
        out: dict[str, list[tuple[date, float]] | None] = {}
        for metric, res in zip(metrics, results):
            if isinstance(res, BaseException):
                logger.warning(
                    "eia v2 %s inattendu: %s", metric.v2_series, type(res).__name__
                )
                res = None
            out[metric.key] = res
        return out
