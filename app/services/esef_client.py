"""R91 — client de `filings.xbrl.org` et de GLEIF. Ne lève jamais.

DEUX FOURNISSEURS, DONC DEUX LIMITEURS, et la règle n'admet pas d'exception de
commodité : `ESEF_LIMITER` pour `filings.xbrl.org`, `GLEIF_LIMITER` pour
`api.gleif.org`. Jamais celui de la SEC, de FINRA, de la CFTC, de la Bundesbank
ni de Dartmouth. **Aucun des deux ne chiffre de plafond** — la page « about »
de `filings.xbrl.org` se réserve seulement d'en poser — donc on reste prudent :
1 req/s, rafale 2. On ne mesure pas un fournisseur en le martelant.

EN-TÊTE GÉNÉRIQUE, ET AUCUNE COORDONNÉE. R80 relève que le site « demande un
contact aux usagers réguliers » et laissait la décision ouverte. Elle est
tranchée ici : un contact n'est pas exigé pour lire, et une adresse personnelle
n'appartient pas à une requête sortante.

Logique pure : `app/services/esef_filings.py`.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    ESEF_FILINGS_URL,
    ESEF_RATE_LIMIT_BURST,
    ESEF_RATE_LIMIT_PER_SEC,
    GLEIF_RATE_LIMIT_BURST,
    GLEIF_RATE_LIMIT_PER_SEC,
    GLEIF_RECORDS_URL,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

ESEF_LIMITER = RateLimiter(ESEF_RATE_LIMIT_PER_SEC, capacity=ESEF_RATE_LIMIT_BURST)
GLEIF_LIMITER = RateLimiter(GLEIF_RATE_LIMIT_PER_SEC, capacity=GLEIF_RATE_LIMIT_BURST)

#: Version de forme dans la clé de cache : ce payload a une forme propre, donc
#: une constante propre, comme toutes les familles cachées du dépôt.
SHAPE_VERSION = "v1"

#: Champs repris d'un dépôt. On ne recopie pas l'objet JSON:API entier : il
#: porte des liens de pagination et des relations qui ne servent rien ici.
_FIELDS = ("period_end", "country", "date_added", "published", "error_count")


class EsefClient:
    """Lit les dépôts ESEF d'un émetteur et sa juridiction. Ne lève jamais."""

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None,
                 gleif_limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or ESEF_LIMITER
        self.gleif_limiter = gleif_limiter or GLEIF_LIMITER
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            # En-tête générique : ni navigateur imité, ni coordonnées.
            self._client = count_calls(httpx.AsyncClient(
                headers={"User-Agent": "FinTerminal-research/1.0"},
                timeout=60.0,
                follow_redirects=True,
            ), "esef_client")
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception as e:  # noqa: BLE001 - fermeture, rien à servir
                logger.warning("esef fermeture: %s", type(e).__name__)
            self._client = None

    async def _lire(self, url: str, limiter: RateLimiter,
                    params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        try:
            await limiter.acquire()
            r = await self._http().get(url, params=params)
        except Exception as e:  # noqa: BLE001 - nommé, jamais muet
            logger.warning("esef erreur réseau %s: %s", url, type(e).__name__)
            return None
        if r.status_code != 200:
            # 404 sur /entities n'est PAS une panne : c'est un émetteur absent.
            logger.info("esef %s -> %s", url, r.status_code)
            return None
        try:
            return r.json()
        except Exception as e:  # noqa: BLE001
            logger.warning("esef corps illisible %s: %s", url, type(e).__name__)
            return None

    async def jurisdiction(self, lei: str) -> str | None:
        """La juridiction de l'émetteur, par GLEIF.

        **Le préfixe de l'ISIN ne la donne PAS**, et c'est mesuré : Rio Tinto plc
        dépose en `GB` et porte l'ISIN `US7672041008` (un ADR). Une juridiction
        déduite du préfixe aurait classé un déposant britannique en américain,
        donc en « pays absent de l'index », donc en trou inventé.
        """
        donnees = await self._lire(f"{GLEIF_RECORDS_URL}/{lei}", self.gleif_limiter)
        if not isinstance(donnees, dict):
            return None
        entite = (((donnees.get("data") or {}).get("attributes") or {}).get("entity") or {})
        code = entite.get("jurisdiction")
        return code.upper() if isinstance(code, str) and code else None

    async def lei_from_isin(self, isin: str) -> tuple[str | None, str | None]:
        """Le LEI d'un ISIN, par GLEIF. Rend `(lei, raison_si_absent)`.

        Un ISIN peut designer plusieurs fiches LEI (ADR, classes d'actions) :
        on ne sert alors AUCUN LEI plutot que le premier venu, et la raison le
        dit. Choisir arbitrairement servirait les depots d'une entite pour une
        autre, ce qui ne se verrait pas — le payload serait bien forme.
        """
        donnees = await self._lire(
            GLEIF_RECORDS_URL, self.gleif_limiter, {"filter[isin]": isin}
        )
        if not isinstance(donnees, dict) or not isinstance(donnees.get("data"), list):
            return None, "gleif_unreachable"
        fiches = donnees["data"]
        if not fiches:
            return None, "isin_not_in_gleif"
        codes = {f.get("id") for f in fiches if isinstance(f, dict) and f.get("id")}
        if len(codes) != 1:
            return None, "isin_maps_to_several_leis"
        return codes.pop(), None

    async def filings(self, lei: str) -> list[dict[str, Any]] | None:
        """Les dépôts indexés pour ce LEI, ou `None` si la source est muette.

        `None` et `[]` ne veulent pas dire la même chose : `[]` est une réponse
        de la source, `None` est l'absence de réponse. Les confondre ferait
        passer une panne pour un émetteur sans dépôt.
        """
        donnees = await self._lire(
            f"{ESEF_FILINGS_URL}/filings", self.limiter,
            {"filter[entity.identifier]": lei, "page[size]": 100},
        )
        if not isinstance(donnees, dict) or not isinstance(donnees.get("data"), list):
            return None
        lignes = []
        for item in donnees["data"]:
            attrs = item.get("attributes") if isinstance(item, dict) else None
            if not isinstance(attrs, dict):
                continue
            ligne = {k: attrs.get(k) for k in _FIELDS}
            ligne["report_url"] = attrs.get("report_url") or attrs.get("package_url")
            ligne["json_url"] = attrs.get("json_url")
            lignes.append(ligne)
        return lignes

    async def get(self, lei: str) -> tuple[dict[str, Any] | None, str | None]:
        """Juridiction et dépôts, cachés ensemble. Rend `(None, raison)`."""
        key = Cache.build_key("esef", "filings", SHAPE_VERSION, lei)
        async with self._lock:
            cached = await self.cache.get(key)
            if cached is not None:
                return cached, None
            depots = await self.filings(lei)
            if depots is None:
                return None, "source_unreachable"
            # La juridiction n'est demandée qu'une fois les dépôts connus :
            # un appel de moins quand la source est déjà muette.
            lu = {"filings": depots, "jurisdiction": await self.jurisdiction(lei)}
            await self.cache.set(key, lu, CACHE_TTL["esef_filings"])
            return lu, None
