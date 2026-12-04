"""D87, Phase 0 : ce que la chaîne de `/earnings-calendar` rend quand Finnhub répond vide.

Hors réseau : le VRAI `FinnhubClient` derrière un transport HTTP simulé, la vraie
chaîne (`calendar_route_sources`, `try_sources_chain`) et le vrai
`route_outcome` du panneau. Seul FMP est une doublure.

    python -m scripts.measure_calendrier_reponse_vide

Critère fixé avant lecture : une réponse VIDE de Finnhub et une ERREUR de
Finnhub doivent sortir sous deux raisons différentes. Code de sortie 1 sinon.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date
from typing import Any

import httpx

from app.cache import Cache
from app.exceptions import SourceUnavailableError
from app.routing import try_sources_chain
from app.services.earnings_routes import calendar_route_sources
from app.services.finnhub import FinnhubClient
from app.services.watchlist_calendar import route_outcome

TODAY = date(2026, 12, 4)


class FMPRefuse:
    async def get_earnings_surprises(self, symbol: str) -> Any:
        raise SourceUnavailableError("fmp", "refus")


class FMPVide:
    async def get_earnings_surprises(self, symbol: str) -> Any:
        return []


# (nom, clé Finnhub, statut HTTP, corps, doublure FMP, Finnhub a-t-il répondu ?)
SCENARIOS = (
    ("liste vide, FMP refuse", "k", 200, {"earningsCalendar": []}, FMPRefuse(), True),
    ("liste vide, FMP absent", "k", 200, {"earningsCalendar": []}, None, True),
    ("liste vide, FMP vide", "k", 200, {"earningsCalendar": []}, FMPVide(), True),
    ("HTTP 500, FMP refuse", "k", 500, {}, FMPRefuse(), False),
    ("HTTP 429, FMP refuse", "k", 429, {}, FMPRefuse(), False),
    ("cle absente, FMP refuse", None, 200, {"earningsCalendar": []}, FMPRefuse(), False),
    ("200 sans la liste, FMP refuse", "k", 200, {}, FMPRefuse(), False),
)


async def run_one(key: str | None, status: int, body: Any, fmp: Any) -> tuple[str, Any, str]:
    finnhub = FinnhubClient(api_key=key, cache=Cache())
    await finnhub.client.aclose()
    finnhub.client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json=body))
    )
    try:
        sources, skipped = calendar_route_sources("ARDX", finnhub, fmp, TODAY)
        source, data = await try_sources_chain(sources, "ARDX")
    finally:
        await finnhub.close()
    return source, data, route_outcome(source, data, TODAY, skipped)["unavailable_reason"]


async def main() -> int:
    wrong = []
    for name, key, status, body, fmp, answered in SCENARIOS:
        source, data, reason = await run_one(key, status, body, fmp)
        expected = "not_published" if answered else "source_unavailable"
        # FMP vide reste une réponse, quoi que Finnhub ait fait.
        print(f"{name:32} source={source:8} data={data!r:6} raison={reason:19} attendu={expected}")
        if reason != expected:
            wrong.append(name)
    print(f"ecarts : {len(wrong)} sur {len(SCENARIOS)} -> {wrong}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
