"""Client Atlanta Fed — le classeur du modèle GDPNow (R24-1b).

Accès
-----
Un fichier public, sans clé : `ATLANTAFED_GDPNOW_XLSX_URL`, 11 Mo. Lu en Phase 0
par `curl_cffi` (Chrome 124), la seule lecture mesurée ; ce client garde la
même session paresseuse que `cboe`. Le classeur n'est JAMAIS caché : seul
`gdpnow.summarize` l'est (quelques Ko), sous `CACHE_TTL["gdpnow_workbook"]`.

Un verrou garde la lecture froide : deux requêtes simultanées après expiration
ne téléchargent pas deux fois 11 Mo. Téléchargement et lecture `openpyxl`
passent dans un fil, pour ne pas bloquer la boucle 3,6 s.

Contrat d'erreur
----------------
Ce client **ne lève jamais** : `None` sur panne, avec un `logger.warning` qui
nomme la cause, et la route sert la valeur FRED sans les blocs du classeur.
Une panne n'est jamais cachée.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from app.cache import Cache
from app.config import ATLANTAFED_GDPNOW_XLSX_URL, CACHE_TTL
from app.services import gdpnow as g

logger = logging.getLogger(__name__)

# Version des objets cachés. Entre dans la clé, avec celle de la forme servie.
# v2 (D125) : une évolution lue sur un seul bloc reste six heures en cache.
ATLANTAFED_CACHE_VERSION = "v2"


class AtlantaFedClient:
    def __init__(self, cache: Cache) -> None:
        self.cache = cache
        self._session: Any = None
        self._lock = asyncio.Lock()

    def _curl(self) -> Any:
        if self._session is None:
            from curl_cffi import requests as curl_requests

            self._session = curl_requests.Session(impersonate="chrome124")
        return self._session

    async def close(self) -> None:
        if self._session is not None:
            try:
                self._session.close()
            except Exception as e:  # noqa: BLE001 - fermeture, rien à servir
                logger.warning("atlantafed fermeture: %s", type(e).__name__)

    async def _download(self) -> tuple[int, bytes, str | None] | None:
        """`(statut, corps, Last-Modified)`, ou `None` si la requête n'aboutit pas."""

        def _fetch() -> tuple[int, bytes, str | None]:
            r = self._curl().get(ATLANTAFED_GDPNOW_XLSX_URL, timeout=60, allow_redirects=True)
            return r.status_code, r.content, r.headers.get("Last-Modified")

        try:
            return await asyncio.to_thread(_fetch)
        except Exception as e:  # noqa: BLE001 - nommé, jamais muet
            logger.warning("atlantafed erreur réseau: %s", type(e).__name__)
            return None

    async def gdpnow_summary(self) -> dict[str, Any] | None:
        """Palmarès, évolution, précision et erreur par position ; `None` sur panne."""
        key = Cache.build_key("atlantafed", "gdpnow", ATLANTAFED_CACHE_VERSION, g.SHAPE_VERSION)
        cached = await self.cache.get(key)
        if cached is not None:
            return cached
        async with self._lock:
            cached = await self.cache.get(key)
            if cached is not None:
                return cached
            res = await self._download()
            if res is None:
                return None
            status, body, last_modified = res
            if status != 200:
                logger.warning("atlantafed classeur HTTP %s", status)
                return None
            try:
                parsed = await asyncio.to_thread(g.parse_workbook, body)
            except Exception as e:  # noqa: BLE001 - un onglet déformé est une panne nommée
                logger.warning("atlantafed classeur illisible: %s", type(e).__name__)
                return None
            if parsed is None:
                logger.warning("atlantafed classeur forme inattendue (%s octets)", len(body))
                return None
            summary = {
                **g.summarize(parsed),
                "last_modified": last_modified,
                "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            await self.cache.set(key, summary, CACHE_TTL["gdpnow_workbook"])
            return summary
