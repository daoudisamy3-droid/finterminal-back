"""D68 et D69 : ce que le cache des détenteurs garde quand une lecture tombe. Hors réseau.

La vraie `get_holders`, le vrai `YFinanceService`, un cache en mémoire qui note
les TTL. Trois pannes : une erreur qui remonte (délai), une vraie erreur HTTP de
`curl_cffi` (sans `response` attachée, donc non avalée par `yfinance`), et une
base qui lève pendant la lecture 13F.

D68 simulait l'erreur HTTP avec une `response` factice et concluait que
`yfinance` l'avalait : la vraie `raise_for_status` n'en attache pas.

    python -m scripts.measure_holders_panne_cache
"""

from __future__ import annotations

import asyncio

from curl_cffi.requests import Response
from yfinance.scrapers.holders import Holders

from app.services.holders import get_holders
from app.services.yfinance_service import YFinanceService


class MemoryCache:
    def __init__(self) -> None:
        self.ttl: dict[str, int] = {}

    async def get(self, key: str):
        return None

    async def set(self, key: str, value, ttl: int) -> None:
        self.ttl[key] = ttl


def _timeout(self):
    raise TimeoutError("delai depasse")


def _http_500(self):
    response = Response()
    response.ok = False
    response.status_code = 500
    response.reason = "Internal Server Error"
    response.raise_for_status()


def _empty_answer(self):
    return {"quoteSummary": {"result": [{}]}}


def _broken_session():
    raise ConnectionError("base injoignable")


async def main() -> None:
    original = Holders._fetch
    cases = (
        ("delai depasse", _timeout, None),
        ("HTTP 500", _http_500, None),
        ("base en panne", _empty_answer, _broken_session),
    )
    for name, fetch, session_factory in cases:
        Holders._fetch = fetch
        cache = MemoryCache()
        service = YFinanceService(cache)
        # Le profil est coupé : seules les jambes détenteurs sont mesurées.
        service.get_info = lambda symbol: asyncio.sleep(0, result={})
        payload = await get_holders("EOG", cache, service, session_factory)
        data = payload["data"]
        print(
            f"{name}: top_holders={len(data['top_holders'])} "
            f"raison={data['breadth_unavailable_reason']}"
        )
        for key, ttl in sorted(cache.ttl.items()):
            print(f"  garde {ttl} s : {key}")
        if not cache.ttl:
            print("  rien en cache")
    Holders._fetch = original


if __name__ == "__main__":
    asyncio.run(main())
