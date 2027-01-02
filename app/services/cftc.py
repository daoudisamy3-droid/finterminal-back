"""Client CFTC Commitments of Traders — API Socrata publique.

Troisième régulateur du dépôt, après la SEC et FINRA.

Accès
-----
`publicreporting.cftc.gov/resource/{jeu}.json` répond **sans clé** (mesuré le
2026-09-17). Un jeton d'application Socrata (`CFTC_APP_TOKEN`) est accepté en
option, dans l'en-tête `X-App-Token` : il ne relève que le plafond de débit
anonyme. Il n'est jamais journalisé.

Budget
------
`CFTC_LIMITER`, propre à ce client — **jamais** `SEC_LIMITER` ni
`FINRA_LIMITER` : autre régulateur, autre politique, autre sanction. Un
positionnement complet coûte **2 requêtes** (un jeu Disaggregated, un jeu
TFF, tous les contrats d'un jeu en une requête `in(...)`), mesurées à 0,76 s
et 0,63 s pour ~3 ans d'historique, puis cachées 6 h.

Contrat d'erreur
----------------
Ce client **ne lève jamais** : `None` + `logger.warning`, comme FRED et la
BCE. Un résultat vide (`[]`) n'est pas une panne — un code inconnu rend 200
avec un tableau vide (mesuré).

Fraîcheur
---------
Données du **mardi**, publiées le **vendredi 15:30 ET**. Mesuré : le rapport
du 2026-09-08 porte `Last-Modified: Fri, 11 Sep 2026 19:30:10 GMT`. Cet
en-tête est relayé tel quel (`dataset_last_modified`) : c'est la date réelle
de mise à jour du jeu, pas une date déduite.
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
    CFTC_APP_TOKEN,
    CFTC_BASE_URL,
    CFTC_RATE_BURST,
    CFTC_RATE_LIMIT_PER_SEC,
)
from app.services import cot_positioning as cot
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

CFTC_LIMITER = RateLimiter(CFTC_RATE_LIMIT_PER_SEC, capacity=CFTC_RATE_BURST)

# Version du payload caché par jeu. Entre dans la clé.
COT_CACHE_VERSION = "v1"

# Profondeur lue : 3 ans de fenêtre de percentile, plus une marge de 60 jours
# pour que la fenêtre soit pleine même quand le dernier rapport a une semaine.
HISTORY_DAYS = cot.PERCENTILE_WINDOW_DAYS + 60
# 17 contrats Disaggregated × ~165 rapports (R161) : 2 800 lignes, sous 5 000.
_ROW_LIMIT = 5000


class CftcClient:
    """Client async de l'API Socrata de la CFTC.

    `limiter` est injectable uniquement pour les tests ; en production tout le
    monde partage `CFTC_LIMITER`.
    """

    def __init__(
        self,
        cache: Cache,
        app_token: str | None = CFTC_APP_TOKEN,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.cache = cache
        self.limiter = limiter or CFTC_LIMITER
        headers = {"Accept": "application/json"}
        if app_token:
            headers["X-App-Token"] = app_token
        self.authenticated = bool(app_token)
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=10.0), headers=headers
        ), "cftc")

    async def close(self) -> None:
        await self.client.aclose()

    async def _fetch_report(
        self, report: str, codes: list[str], today: date
    ) -> dict[str, Any] | None:
        """Lignes d'un rapport pour une liste de codes, ~3 ans. `None` sur panne."""
        start = today - timedelta(days=HISTORY_DAYS)
        cache_key = Cache.build_key(
            "cftc", "cot", COT_CACHE_VERSION, report, ",".join(sorted(codes)),
            start.isoformat(),
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        quoted = ",".join(f"'{c}'" for c in sorted(codes))
        params = {
            "$select": cot.select_fields(report),
            "$where": (
                f"cftc_contract_market_code in({quoted}) AND "
                f"report_date_as_yyyy_mm_dd >= '{start.isoformat()}T00:00:00'"
            ),
            "$order": "report_date_as_yyyy_mm_dd DESC",
            "$limit": _ROW_LIMIT,
        }
        url = f"{CFTC_BASE_URL}/{cot.DATASETS[report]}.json"
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url, params=params)
        except httpx.TimeoutException as e:
            logger.warning("cftc %s timeout: %s", report, type(e).__name__)
            return None
        except httpx.RequestError as e:
            logger.warning("cftc %s erreur réseau: %s", report, type(e).__name__)
            return None
        if resp.status_code != 200:
            logger.warning("cftc %s HTTP %s", report, resp.status_code)
            return None
        try:
            rows = resp.json()
        except Exception:
            logger.warning("cftc %s réponse non JSON", report)
            return None
        if not isinstance(rows, list):
            logger.warning("cftc %s forme inattendue", report)
            return None
        payload = {
            "rows": [r for r in rows if isinstance(r, dict)],
            "dataset_last_modified": resp.headers.get("x-soda2-truth-last-modified")
            or resp.headers.get("last-modified"),
            "truncated": len(rows) >= _ROW_LIMIT,
        }
        await self.cache.set(cache_key, payload, CACHE_TTL["cftc_cot"])
        return payload

    async def get_history(
        self, key: str, today: date | None = None
    ) -> dict[str, Any] | None:
        """Les rapports d'un contrat sur ~3 ans. `None` si son rapport est en panne.

        La requête est CELLE du positionnement complet (tous les codes du même
        rapport) : même clé de cache, donc aucun appel de plus quand la section
        Positionnement a déjà été lue dans les 6 h.
        """
        today = today or date.today()
        contract = next(c for c in cot.CONTRACTS if c.key == key)
        codes = [c.code for c in cot.CONTRACTS if c.report == contract.report]
        try:
            payload = await self._fetch_report(contract.report, codes, today)
        except Exception as e:  # noqa: BLE001 — ce client ne lève jamais
            logger.warning("cftc %s inattendu: %s", contract.report, type(e).__name__)
            return None
        if payload is None:
            return None
        rows = [
            r for r in payload["rows"]
            if r.get("cftc_contract_market_code") == contract.code
        ]
        return {
            "as_of": today.isoformat(),
            "dataset": cot.DATASETS[contract.report],
            "dataset_last_modified": payload.get("dataset_last_modified"),
            "truncated": bool(payload.get("truncated")),
            **cot.build_contract_history(contract, rows, today),
        }

    async def get_positioning(
        self, keys: list[str] | None = None, today: date | None = None
    ) -> dict[str, Any] | None:
        """Positionnement des contrats demandés (tous par défaut).

        Un rapport en panne met ses seuls contrats en `unavailable` ; `None`
        si les deux rapports sont en panne.
        """
        today = today or date.today()
        wanted = [c for c in cot.CONTRACTS if keys is None or c.key in keys]
        by_report: dict[str, list[cot.Contract]] = {}
        for c in wanted:
            by_report.setdefault(c.report, []).append(c)

        reports = list(by_report)
        results = await asyncio.gather(
            *(
                self._fetch_report(r, [c.code for c in by_report[r]], today)
                for r in reports
            ),
            return_exceptions=True,
        )
        fetched: dict[str, dict[str, Any] | None] = {}
        for r, res in zip(reports, results):
            if isinstance(res, BaseException):
                logger.warning("cftc %s inattendu: %s", r, type(res).__name__)
                res = None
            fetched[r] = res
        if reports and all(v is None for v in fetched.values()):
            return None

        contracts: list[dict[str, Any]] = []
        for c in wanted:
            payload = fetched.get(c.report)
            if payload is None:
                contracts.append(
                    {
                        "key": c.key,
                        "label": c.label,
                        "cftc_contract_market_code": c.code,
                        "report": c.report,
                        "status": "unavailable",
                        "unavailable_reason": "report_unreachable",
                    }
                )
                continue
            rows = [
                r for r in payload["rows"]
                if r.get("cftc_contract_market_code") == c.code
            ]
            contracts.append(cot.build_contract_positioning(c, rows, today))

        return {
            "as_of": today.isoformat(),
            "reports": {
                r: {
                    "dataset": cot.DATASETS[r],
                    "category": cot.REPORT_FIELDS[r]["category"],
                    "dataset_last_modified": (fetched[r] or {}).get(
                        "dataset_last_modified"
                    ),
                    "available": fetched[r] is not None,
                    "truncated": bool((fetched[r] or {}).get("truncated")),
                }
                for r in reports
            },
            "contracts": contracts,
        }
