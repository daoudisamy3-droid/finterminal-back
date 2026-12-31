"""Risque géopolitique (GPR de Caldara et Iacoviello) — R69-1.

Décision : `docs/risque-geopolitique.md`. Mesures :
`docs/phase0/risque-geopolitique.md`. Licence CC BY : les auteurs sont cités
dans chaque réponse.

Deux fichiers Stata publics, sans clé, un par fréquence : un mensuel en panne ne
retire pas le quotidien. **Le mensuel ne se reconstruit pas depuis le
quotidien** (écart jusqu'à 12,8 % sur un mois complet) : les deux sont servis
tels quels.

À la requête, sans ingestion : 0,9 s à froid pour les deux fichiers (mesuré).
Ne lève jamais : `(None, raison)` sur panne.
"""

from __future__ import annotations

import asyncio
import io
import logging
from datetime import datetime, timezone
from typing import Any

import httpx
import pandas as pd

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    GPR_DAILY_URL,
    GPR_MONTHLY_URL,
    GPR_PAGE_URL,
    GPR_RATE_LIMIT_BURST,
    GPR_RATE_LIMIT_PER_SEC,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

LABEL = "Risque géopolitique (GPR, Caldara et Iacoviello)"
CITATION = (
    "Caldara, Dario et Matteo Iacoviello (2022), « Measuring Geopolitical Risk », "
    "American Economic Review 112(4)"
)
SHAPE_VERSION = "v1"
URLS = {"daily": GPR_DAILY_URL, "monthly": GPR_MONTHLY_URL}

# Colonne de la date, puis nom servi → colonne du fichier.
_COLUMNS = {
    "daily": ("date", {"gpr": "GPRD", "gpr_acts": "GPRD_ACT", "gpr_threats": "GPRD_THREAT"}),
    "monthly": (
        "month",
        {
            "gpr": "GPR", "gpr_acts": "GPRA", "gpr_threats": "GPRT",
            "gprh": "GPRH", "gprh_acts": "GPRHA", "gprh_threats": "GPRHT",
        },
    ),
}
# Deux indices, deux bases : les libellés que les fichiers portent eux-mêmes.
_BASES = {"gpr": "1985-2019 = 100", "gprh": "1900-2019 = 100"}

DEFAULT_POINTS = {"daily": 90, "monthly": 120}
# Tout le mensuel depuis 1900 tient sous le plafond MCP de 200 Ko (testé) :
# 198 740 octets à quatre décimales, d'où les deux décimales servies.
MAX_POINTS = 1600

# Budget propre : le site des auteurs ne publie aucun plafond.
GPR_LIMITER = RateLimiter(GPR_RATE_LIMIT_PER_SEC, capacity=GPR_RATE_LIMIT_BURST)


def parse(body: bytes, frequency: str) -> dict[str, Any] | None:
    """Les lignes du fichier, datées et triées. `None` si la forme est inattendue."""
    date_column, columns = _COLUMNS[frequency]
    try:
        frame = pd.read_stata(io.BytesIO(body))
        frame = frame[[date_column, *columns.values()]].dropna(subset=[date_column])
        frame = frame.sort_values(date_column)
        dates = [d.date() for d in frame[date_column]]
    except Exception as e:  # noqa: BLE001 - un fichier déformé est une panne nommée
        logger.warning("gpr %s illisible: %s", frequency, type(e).__name__)
        return None
    if not dates:
        return None
    values = {
        name: [None if pd.isna(v) else round(float(v), 2) for v in frame[source]]
        for name, source in columns.items()
    }
    rows = [
        {"date": d.isoformat(), **{name: column[i] for name, column in values.items()}}
        for i, d in enumerate(dates)
    ]
    return {
        "rows": rows,
        "missing_days": (dates[-1] - dates[0]).days + 1 - len(set(dates)) if frequency == "daily" else None,
    }


def select(parsed: dict[str, Any], frequency: str, points: int | None = None) -> dict[str, Any]:
    """La fenêtre demandée, coupée APRÈS le cache, avec la source et ses auteurs."""
    rows = parsed["rows"]
    asked = points or DEFAULT_POINTS[frequency]
    served = rows[-asked:]
    bases = _BASES if frequency == "monthly" else {"gpr": _BASES["gpr"]}
    return {
        "label": LABEL,
        "frequency": frequency,
        "base": bases,
        "latest": rows[-1],
        "history": served,
        "window": {
            "points_requested": asked,
            "points_served": len(served),
            "observations_available": len(rows),
            "truncated": len(served) < len(rows),
        },
        "coverage": {
            "first_date": rows[0]["date"],
            "last_date": rows[-1]["date"],
            "missing_days": parsed["missing_days"],
        },
        "citation": CITATION,
        "license": "CC BY",
        "source_page": GPR_PAGE_URL,
        "source_url": URLS[frequency],
        "last_modified": parsed.get("last_modified"),
        "read_at": parsed.get("read_at"),
    }


class GprClient:
    """Lit un fichier des auteurs par fréquence. Ne lève jamais."""

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or GPR_LIMITER
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            # En-tête générique : ni navigateur imité, ni coordonnées.
            self._client = count_calls(httpx.AsyncClient(
                headers={"User-Agent": "FinTerminal-research/1.0"},
                timeout=60.0,
                follow_redirects=True,
            ), "gpr")
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception as e:  # noqa: BLE001 - fermeture, rien à servir
                logger.warning("gpr fermeture: %s", type(e).__name__)
            self._client = None

    async def _download(self, url: str) -> tuple[int, bytes, str | None] | None:
        try:
            await self.limiter.acquire()
            r = await self._http().get(url)
        except Exception as e:  # noqa: BLE001 - nommé, jamais muet
            logger.warning("gpr erreur réseau: %s", type(e).__name__)
            return None
        return r.status_code, r.content, r.headers.get("Last-Modified")

    async def get(self, frequency: str) -> tuple[dict[str, Any] | None, str | None]:
        key = Cache.build_key("gpr", frequency, SHAPE_VERSION)
        async with self._lock:
            cached = await self.cache.get(key)
            if cached is not None:
                return cached, None
            answer = await self._download(URLS[frequency])
            if answer is None:
                return None, "network_error"
            status, body, last_modified = answer
            if status != 200:
                logger.warning("gpr %s HTTP %s", frequency, status)
                return None, f"http_{status}"
            parsed = await asyncio.to_thread(parse, body, frequency)
            if parsed is None:
                return None, "file_unexpected_shape"
            parsed = {
                **parsed,
                "last_modified": last_modified,
                "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            await self.cache.set(key, parsed, CACHE_TTL["gpr"])
            return parsed, None
