"""Client Banque mondiale — le classeur « Pink Sheet » des matières premières.

Chantier **Parallèle, lot P14**. Logique pure dans
`app/services/pink_sheet.py`. Mesures : `docs/phase0/parallele-pink-sheet.md`.

Accès
-----
Deux fichiers publics, sans clé et sans compte. **L'URL du classeur n'est PAS
une constante de configuration** — et c'est la décision centrale du lot.

Mesuré le 11/12/2026 : **trois identifiants de document répondent HTTP 200**
avec un classeur valide, le bon type MIME, 89 colonnes et une profondeur
depuis 1960M01. Deux d'entre eux s'arrêtent respectivement à **2024M12 et
2025M12**, soit 24 et 12 mois avant le jour de la mesure. Rien dans la réponse
ne les distingue du courant.

Le relevé initial du chantier avait enregistré « 778 415 octets, HTTP 200, 798
lignes depuis 1960M01 » — exact sur tout, et pourtant **périmé d'un an**. C'est
la règle du dépôt « vérifier ce qui est SERVI, jamais ce qui a été écrit »
rencontrée sur un cas neuf : ici le 200 ne mentait pas sur le fichier, il
mentait sur son actualité.

Donc l'URL est **découverte** à chaque lecture froide sur la page
`WORLDBANK_CMO_PAGE_URL`, qui n'en porte qu'une par classeur. Coût : une
requête de plus (56 Ko). C'est le prix de ne pas servir des prix d'il y a un an.

Fraîcheur
---------
Servie sous **trois formes indépendantes**, parce qu'une seule suffit à se
tromper : `updated_on` lu dans la ligne 4 du classeur
(`Updated on December 02, 2026`), le `Last-Modified` de l'en-tête, et la
dernière période réellement présente. Le `Last-Modified` d'un CDN ne dit rien
du contenu — le millésime 2025 le prouve.

Aucune ingestion
----------------
Même arbitrage qu'au lot P7, et pour une raison mesurée : **la source révise le
passé**. Le classeur livre son propre diff dans la feuille `Mismatch Details`,
qui liste **152 cellules modifiées, dont 142 VIDÉES**, sur des périodes allant
de 2020M09 à 2026M07 — `Barley` et `Sorghum` y perdent **71 cellules chacune**.
Une table ingérée ne serait pas seulement en retard : elle porterait des
valeurs que la source a depuis retirées.

Budget de débit
---------------
`WORLDBANK_LIMITER` **propre** — jamais `SEC_LIMITER`, `FRED_LIMITER`,
`FINRA_LIMITER`, `CFTC_LIMITER`, `EIA_LIMITER`, `MULTPL_LIMITER` ni
`BUNDESBANK_LIMITER`. Aucun plafond n'est publié pour `thedocs.worldbank.org`,
d'où la prudence : la règle « un limiteur par fournisseur » n'admet pas
d'exception de commodité, et une sanction inconnue se traite comme une sanction
sévère.

Contrat d'erreur
----------------
Ce client **ne lève jamais** : `(None, raison)` sur panne, avec un
`logger.warning` qui nomme la cause. Le classeur brut (589 Ko) n'est **jamais**
caché — seul le résultat parsé l'est, comme `atlantafed` ne cache que son
résumé. Un verrou garde la lecture froide : deux requêtes simultanées après
expiration ne téléchargent pas deux fois le classeur.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    WORLDBANK_CMO_PAGE_URL,
    WORLDBANK_RATE_LIMIT_BURST,
    WORLDBANK_RATE_LIMIT_PER_SEC,
)
from app.services import pink_sheet as ps
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

# Version des objets cachés. Entre dans la clé, avec celle de la forme servie.
WORLDBANK_CACHE_VERSION = "v1"

# En-tête générique : jamais les coordonnées de l'utilisateur.
_UA = "FinTerminal-research/1.0"

# Le lien cherché dans la page. On exige le NOM DE FICHIER, pas seulement le
# domaine : la page porte aussi le classeur annuel, et d'autres documents.
_LINK = re.compile(
    r"https://thedocs\.worldbank\.org/[^\s\"'<>]*?/CMO-Historical-Data-Monthly\.xlsx"
)

WORLDBANK_LIMITER = RateLimiter(WORLDBANK_RATE_LIMIT_PER_SEC, capacity=WORLDBANK_RATE_LIMIT_BURST)


class WorldBankClient:
    """Pink Sheet mensuel. Ne lève jamais ; rend `(données, raison)`."""

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or WORLDBANK_LIMITER
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                headers={"User-Agent": _UA}, timeout=90.0, follow_redirects=True
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception as e:  # noqa: BLE001 - fermeture, rien à servir
                logger.warning("worldbank fermeture: %s", type(e).__name__)
            self._client = None

    async def _discover_url(self) -> str | None:
        """L'URL courante du classeur mensuel, lue sur la page d'atterrissage."""
        try:
            await self.limiter.acquire()
            r = await self._http().get(WORLDBANK_CMO_PAGE_URL)
        except Exception as e:  # noqa: BLE001 - nommé, jamais muet
            logger.warning("worldbank page erreur réseau: %s", type(e).__name__)
            return None
        if r.status_code != 200:
            logger.warning("worldbank page HTTP %s", r.status_code)
            return None
        liens = _LINK.findall(r.text)
        if not liens:
            # La page a changé de forme : c'est une panne nommée, pas un vide.
            # On ne retombe PAS sur une URL écrite en dur : elle servirait des
            # prix d'il y a un an sans que rien ne le dise.
            logger.warning(
                "worldbank aucun lien CMO-Historical-Data-Monthly.xlsx dans la page (%s octets)",
                len(r.text),
            )
            return None
        uniques = sorted(set(liens))
        if len(uniques) > 1:
            logger.warning("worldbank %d URL candidates, la première est prise", len(uniques))
        return uniques[0]

    async def _download(self, url: str) -> tuple[int, bytes, str | None] | None:
        try:
            await self.limiter.acquire()
            r = await self._http().get(url)
        except Exception as e:  # noqa: BLE001 - nommé, jamais muet
            logger.warning("worldbank classeur erreur réseau: %s", type(e).__name__)
            return None
        return r.status_code, r.content, r.headers.get("Last-Modified")

    async def get_pink_sheet(self) -> tuple[dict[str, Any] | None, str | None]:
        """Le registre parsé, caché. `(None, raison)` sur panne."""
        key = Cache.build_key(
            "worldbank", "pink_sheet", WORLDBANK_CACHE_VERSION, ps.SHAPE_VERSION
        )
        cached = await self.cache.get(key)
        if cached is not None:
            return cached, None
        async with self._lock:
            cached = await self.cache.get(key)
            if cached is not None:
                return cached, None

            url = await self._discover_url()
            if url is None:
                return None, "url_not_discovered"
            res = await self._download(url)
            if res is None:
                return None, "network_error"
            status, body, last_modified = res
            if status != 200:
                logger.warning("worldbank classeur HTTP %s", status)
                return None, f"http_{status}"
            if not body:
                logger.warning("worldbank classeur vide")
                return None, "empty_body"
            try:
                parsed = await asyncio.to_thread(ps.parse_workbook, body)
            except Exception as e:  # noqa: BLE001 - un classeur déformé est une panne nommée
                logger.warning("worldbank classeur illisible: %s", type(e).__name__)
                return None, "workbook_unreadable"
            if parsed is None:
                return None, "workbook_unexpected_shape"

            parsed = {
                **parsed,
                # La provenance est SERVIE : trois identifiants de document
                # répondent 200 et deux sont périmés d'un an ou deux. Sans
                # l'URL dans le payload, rien ne permet de savoir lequel a
                # répondu.
                "source_url": url,
                "last_modified": last_modified,
                "bytes": len(body),
                "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            await self.cache.set(key, parsed, CACHE_TTL["worldbank_pink_sheet"])
            return parsed, None
