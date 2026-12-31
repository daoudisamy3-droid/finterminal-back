"""Client FINRA Query API — short interest bimensuel (Rule 4560).

Première source du projet hors SEC EDGAR. **Source unique** des positions
courtes (aucune autre source publique ne publie les déclarations Rule 4560,
les agrégateurs commerciaux republient ce même dépôt) et des volumes hors
bourse (R41-1, FINRA OTC Transparency : c'est le régulateur qui collecte ces
déclarations, règles 4552 et 6110).

Accès
-----
Le groupe `otcMarket` répond **sans aucune clé** : mesuré en phase 0, `POST`
nu sur `consolidatedShortInterest` rend 200, et 40 requêtes en 10 threads
passent en 4,1 s sans un seul 429.

**Mais `developer.finra.org` documente une clé comme obligatoire** (« An API
Credential is required to make API requests on the FINRA API platform »,
OAuth 2.0, aucun palier anonyme documenté). L'écart doc/réalité est le seul
risque sérieux de cette source. D'où le porteur OAuth **optionnel dès la v1** :
`FINRA_CLIENT_ID` / `FINRA_CLIENT_SECRET` absents ⇒ appel anonyme, présents ⇒
échange client_credentials. Le jour où FINRA ferme l'accès anonyme, il n'y a
qu'à renseigner deux variables d'environnement — pas de refactor.

Pourquoi un endpoint par ticker et pas une ingestion
----------------------------------------------------
Contrairement au 13F, FINRA expose un filtre **centré titre**
(`compareFilters` sur `symbolCode`). Le pré-calcul en base que justifiait
`scripts/refresh_13f.py` — ~8 900 requêtes pour inverser un index
manager-centric — n'a pas d'équivalent ici : mesuré, 2 ans d'historique d'un
ticker tiennent en **une requête de 0,87 s / 20 Ko**, l'historique complet
(207 points, 2017→2026) en 1,89 s. Ingérer coûterait ~577 Mo pour supprimer
moins d'une seconde, et se périmerait en silence — FINRA **révise** des cycles
antérieurs (`revisionFlag`). L'ingestion snapshot (5 requêtes, 9,45 Mo, 8,7 s)
reste en réserve pour un futur filtre screener transversal, qui lui l'exigerait.

Contrat d'erreur
----------------
Ce client **ne lève jamais** — il rend `None` + `logger.warning`, comme
Finnhub/FRED/TwelveData, ce qui suffit à `try_sources_chain` pour dégrader en
200 avec `data` vide.

Une nuance importante : un **HTTP 204** (aucune ligne) n'est PAS un échec.
C'est un ticker sans position courte déclarée sur la fenêtre — un fait, pas
une panne. Il rend une structure vide et valide (`latest: None`, `series: []`),
donc non-`None`, pour que la réponse porte bien `source: "finra"` et pas
`source: "none"`.
"""

from __future__ import annotations

import base64
import logging
import time
from datetime import date, timedelta
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    FINRA_API_BASE_URL,
    FINRA_CLIENT_ID,
    FINRA_CLIENT_SECRET,
    FINRA_RATE_LIMIT_PER_SEC,
    FINRA_TOKEN_URL,
)
from app.services import off_exchange as oe
from app.services import reg_sho_daily as rsd
from app.services import short_interest as si
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

# Budget de débit propre à FINRA. **Jamais `SEC_LIMITER`** : autre régulateur,
# autre politique, autre sanction. Mélanger les deux ferait consommer le budget
# SEC — dont le dépassement se paie d'un ban par IP à déblocage manuel — par
# des requêtes qui n'ont rien à voir avec la SEC.
#
# FINRA documente 1 200 req/min par IP, soit 20 req/s. On reste très en
# dessous : avec un cache de 24 h sur une donnée qui change 24 fois par an, le
# débit réel est de l'ordre d'une requête par ticker consulté et par jour.
FINRA_LIMITER = RateLimiter(FINRA_RATE_LIMIT_PER_SEC)

_DATASET_GROUP = "otcMarket"
_DATASET_SHORT_INTEREST = "consolidatedShortInterest"
_DATASET_WEEKLY_SUMMARY = "weeklySummary"
# Volume short QUOTIDIEN, Reg SHO. Le nom du jeu a été trouvé par sondage : sur
# cinq candidats plausibles, `regShoDaily` répond 200 et les quatre autres 404
# (`regShoDailyShortSale`, `regShoDailyFile`, `dailyShortSaleVolume`, …).
_DATASET_REG_SHO_DAILY = "regShoDaily"

# Plafond de service, lu dans les headers de réponse (`record-max-limit: 5000`,
# `response-payload-max-size: 3mb`). Une série mono-ticker n'en approche pas :
# l'historique intégral plafonne à 207 points.
_MAX_RECORDS = 5000

# Marge de sécurité sur l'expiration du token, pour ne jamais partir avec un
# jeton qui expire pendant le vol.
_TOKEN_EXPIRY_MARGIN_SEC = 60


class FinraService:
    """Client async du FINRA Query API.

    `limiter` est injectable uniquement pour que les tests puissent le
    neutraliser ; en production tout le monde partage `FINRA_LIMITER`.
    """

    # Version de forme du payload caché. À incrémenter dès que la FORME **ou**
    # le CONTENU servi change — sans ça, le correctif ne s'applique qu'aux
    # entrées écrites après le déploiement, et tout ticker déjà chaud continue
    # de servir l'ancienne réponse jusqu'à expiration du TTL.
    _SHORT_INTEREST_CACHE_VERSION = "v1"
    _OFF_EXCHANGE_CACHE_VERSION = "v1"
    _REG_SHO_DAILY_CACHE_VERSION = "v2"

    def __init__(
        self,
        cache: Cache,
        client_id: str | None = FINRA_CLIENT_ID,
        client_secret: str | None = FINRA_CLIENT_SECRET,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.cache = cache
        self.client_id = client_id
        self.client_secret = client_secret
        self.limiter = limiter or FINRA_LIMITER
        self.client = count_calls(httpx.AsyncClient(timeout=20.0), "finra")
        self._token: str | None = None
        self._token_expires_at: float = 0.0

    async def close(self) -> None:
        await self.client.aclose()

    # -- authentification ---------------------------------------------------

    @property
    def authenticated(self) -> bool:
        """Un couple de credentials est-il configuré ?"""
        return bool(self.client_id and self.client_secret)

    async def _access_token(self) -> str | None:
        """Jeton OAuth client_credentials, mémorisé jusqu'à expiration.

        Rend `None` si aucun credential n'est configuré (mode anonyme) **ou**
        si l'échange échoue : dans les deux cas on tente l'appel sans header
        plutôt que d'abandonner, puisque l'accès anonyme fonctionne aujourd'hui.
        """
        if not self.authenticated:
            return None
        if self._token and time.monotonic() < self._token_expires_at:
            return self._token

        basic = base64.b64encode(
            f"{self.client_id}:{self.client_secret}".encode()
        ).decode()
        try:
            await self.limiter.acquire()
            resp = await self.client.post(
                FINRA_TOKEN_URL,
                params={"grant_type": "client_credentials"},
                headers={"Authorization": f"Basic {basic}"},
            )
        except httpx.RequestError as e:
            logger.warning("FINRA : échange de jeton impossible (%s)", e)
            return None

        if resp.status_code >= 400:
            logger.warning(
                "FINRA : échange de jeton refusé (HTTP %s)", resp.status_code
            )
            return None

        try:
            payload = resp.json()
        except ValueError:
            logger.warning("FINRA : réponse de jeton non JSON")
            return None

        token = payload.get("access_token")
        if not token:
            logger.warning("FINRA : réponse de jeton sans access_token")
            return None

        expires_in = int(payload.get("expires_in") or 0)
        self._token = token
        self._token_expires_at = time.monotonic() + max(
            0, expires_in - _TOKEN_EXPIRY_MARGIN_SEC
        )
        return token

    # -- requête ------------------------------------------------------------

    async def _query(
        self, dataset: str, payload: dict[str, Any]
    ) -> list[dict[str, Any]] | None:
        """POST sur un dataset. `[]` sur 204, `None` sur échec réel."""
        url = f"{FINRA_API_BASE_URL}/data/group/{_DATASET_GROUP}/name/{dataset}"
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        token = await self._access_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"

        try:
            await self.limiter.acquire()
            resp = await self.client.post(url, json=payload, headers=headers)
        except httpx.RequestError as e:
            logger.warning("FINRA : erreur réseau sur %s (%s)", dataset, e)
            return None

        # 204 = aucune ligne. C'est une donnée, pas une panne : le ticker n'a
        # simplement rien de déclaré sur la fenêtre demandée.
        if resp.status_code == 204 or not resp.content:
            return []
        if resp.status_code == 429:
            logger.warning("FINRA : quota atteint sur %s", dataset)
            return None
        if resp.status_code >= 400:
            logger.warning(
                "FINRA : HTTP %s sur %s (%s)",
                resp.status_code,
                dataset,
                resp.text[:200],
            )
            return None

        try:
            data = resp.json()
        except ValueError:
            logger.warning("FINRA : réponse non JSON sur %s", dataset)
            return None

        if not isinstance(data, list):
            logger.warning("FINRA : forme inattendue sur %s (%s)", dataset, type(data))
            return None
        return data

    # -- API publique -------------------------------------------------------

    async def get_short_interest(
        self, symbol: str, years: int = 2, today: date | None = None
    ) -> dict[str, Any] | None:
        """Série de short interest d'un ticker. `None` si la source a échoué.

        Le tri côté serveur est **impossible** sans figer les clés de
        partition : l'API répond 400 « Sorting is allowed only if all
        partitions keys are specified in EQUAL CompareFilter ». On borne donc
        par `dateRangeFilters` et on ordonne côté Python — mesuré à 0,87 s pour
        2 ans contre 1,89 s pour l'historique intégral.
        """
        finra_symbol = si.to_finra_symbol(symbol)
        reference = today or date.today()

        cache_key = Cache.build_key(
            "finra",
            "short_interest",
            self._SHORT_INTEREST_CACHE_VERSION,
            finra_symbol,
            str(years),
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        # Borne haute large : le dernier settlement publié est toujours dans le
        # passé (11 à 25 jours), mais une borne à `today` exact serait fragile
        # au décalage de fuseau du serveur.
        start = reference - timedelta(days=int(365.25 * years) + 1)
        end = reference + timedelta(days=1)

        rows = await self._query(
            _DATASET_SHORT_INTEREST,
            {
                "limit": _MAX_RECORDS,
                "compareFilters": [
                    {
                        "fieldName": "symbolCode",
                        "fieldValue": finra_symbol,
                        "compareType": "equal",
                    }
                ],
                "dateRangeFilters": [
                    {
                        "fieldName": "settlementDate",
                        "startDate": start.isoformat(),
                        "endDate": end.isoformat(),
                    }
                ],
            },
        )
        if rows is None:
            return None

        result = si.build_short_interest(
            rows, symbol=symbol, finra_symbol=finra_symbol, today=reference
        )
        await self.cache.set(cache_key, result, CACHE_TTL["short_interest"])
        return result

    async def get_off_exchange_rows(
        self,
        symbol: str,
        weeks: int = oe.DEFAULT_WEEKS,
        detail: bool = False,
        today: date | None = None,
    ) -> dict[str, Any] | None:
        """Lignes hebdomadaires ATS / hors ATS d'un titre. `None` si FINRA a échoué.

        Seules les deux lignes TOTALES sont demandées (`domainFilters` sur
        `summaryTypeCode`) — mesuré le 2026-11-17 à R41-1 : EOG sur 22
        semaines rend 44 lignes, 22 Ko, 0,68 s, contre 797 Ko pour AAPL avec
        les participants (R41-0, C7). Le détail par participant (`detail`) se
        lit pour la seule dernière semaine servie : 59 lignes, 31 Ko sur AAPL.

        La fenêtre lue part de `weeks + 6` semaines en arrière : FINRA publie
        avec 17 à 31 jours de retard selon le palier, et on garde ensuite les
        `weeks` dernières semaines publiées. Un 204 rend `rows: []` — FINRA
        répond pareil sur un symbole inconnu et sur un titre sans ligne (C8).
        """
        reference = today or date.today()
        cache_key = Cache.build_key(
            "finra",
            "off_exchange",
            self._OFF_EXCHANGE_CACHE_VERSION,
            symbol.upper(),
            str(weeks),
            "detail" if detail else "totals",
            reference.isoformat(),
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        start = reference - timedelta(weeks=weeks + 6)
        end = reference + timedelta(days=1)
        symbol_filter = {
            "fieldName": "issueSymbolIdentifier",
            "fieldValue": symbol.upper(),
            "compareType": "equal",
        }
        rows = await self._query(
            _DATASET_WEEKLY_SUMMARY,
            {
                "limit": _MAX_RECORDS,
                "compareFilters": [symbol_filter],
                "domainFilters": [
                    {"fieldName": "summaryTypeCode", "values": list(oe.TOTAL_CODES)}
                ],
                "dateRangeFilters": [
                    {
                        "fieldName": "weekStartDate",
                        "startDate": start.isoformat(),
                        "endDate": end.isoformat(),
                    }
                ],
            },
        )
        if rows is None:
            return None

        participants: list[dict[str, Any]] | None = None
        if detail:
            participants = []
            if rows:
                last_week = max(r["weekStartDate"] for r in rows)
                firm_rows = await self._query(
                    _DATASET_WEEKLY_SUMMARY,
                    {
                        "limit": _MAX_RECORDS,
                        "compareFilters": [
                            symbol_filter,
                            {
                                "fieldName": "weekStartDate",
                                "fieldValue": last_week,
                                "compareType": "equal",
                            },
                        ],
                        "domainFilters": [
                            {
                                "fieldName": "summaryTypeCode",
                                "values": list(oe.PARTICIPANT_CODES),
                            }
                        ],
                    },
                )
                if firm_rows is None:
                    return None
                participants = oe.slim_rows(firm_rows)

        result = {
            "rows": oe.slim_rows(rows),
            "participants": participants,
            "window": {"from": start.isoformat(), "to": reference.isoformat()},
        }
        await self.cache.set(cache_key, result, CACHE_TTL["off_exchange"])
        return result

    async def get_reg_sho_daily(
        self,
        symbol: str,
        sessions: int = rsd.DEFAULT_SESSIONS,
        today: date | None = None,
    ) -> dict[str, Any] | None:
        """Volume short quotidien d'un ticker. `None` si la source a échoué.

        **À la demande, et pas d'ingestion** — pour la raison exacte du short
        interest, et contre celle du 13F : ce jeu expose un filtre centré titre
        (`compareFilters` sur `securitiesInformationProcessorSymbolIdentifier`,
        les deux autres noms de champ essayés rendant 400 « not available in
        this dataset »). Mesuré : un mois en **0,52 à 0,62 s**, l'année
        glissante entière en **2,68 s / 174 Ko reçus / 47 Ko servis**. Ingérer
        pour gagner deux secondes serait le contraire de l'arbitrage du 13F.

        **Le tri reste refusé**, comme sur `consolidatedShortInterest` : 400
        « Sorting is allowed only if all partitions keys are specified in EQUAL
        CompareFilter », `tradeReportDate` étant une clé de partition. On borne
        par `dateRangeFilters` et on ordonne dans `reg_sho_daily`.

        **Demander plus d'un an ne sert à rien et ne coûte rien de plus** :
        mesuré, une fenêtre de trois ans rend les mêmes 252 séances, et une
        requête sans aucune borne de date aussi. La troncature est côté FINRA ;
        le payload la nomme plutôt que de la taire.
        """
        finra_symbol = rsd.to_finra_symbol(symbol)
        reference = today or date.today()
        sessions = max(1, min(int(sessions), rsd.MAX_SESSIONS))

        # Marge sur les jours non ouvrés : 30 séances demandées couvrent ~42
        # jours civils. Sans cette marge, un pont ou une fête rognerait la
        # fenêtre servie sans que personne le voie.
        start = reference - timedelta(days=int(sessions * 1.45) + 7)
        end = reference + timedelta(days=1)

        cache_key = Cache.build_key(
            "finra",
            "reg_sho_daily",
            self._REG_SHO_DAILY_CACHE_VERSION,
            finra_symbol,
            str(sessions),
            start.isoformat(),
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        rows = await self._query(
            _DATASET_REG_SHO_DAILY,
            {
                "limit": _MAX_RECORDS,
                "compareFilters": [
                    {
                        "fieldName": "securitiesInformationProcessorSymbolIdentifier",
                        "fieldValue": finra_symbol,
                        "compareType": "equal",
                    }
                ],
                "dateRangeFilters": [
                    {
                        "fieldName": "tradeReportDate",
                        "startDate": start.isoformat(),
                        "endDate": end.isoformat(),
                    }
                ],
            },
        )
        if rows is None:
            return None

        result = rsd.build_short_volume(
            rows,
            symbol=symbol,
            finra_symbol=finra_symbol,
            sessions=sessions,
            window_start=start,
            window_end=end,
            today=reference,
        )
        await self.cache.set(cache_key, result, CACHE_TTL["reg_sho_daily"])
        return result
