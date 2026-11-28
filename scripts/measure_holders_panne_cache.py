"""D68 : ce que le cache des détenteurs garde quand Yahoo tombe. Hors réseau.

La vraie `get_holders`, le vrai `YFinanceService`, un cache en mémoire qui note
les TTL. Deux pannes : une erreur qui remonte (délai, quota) et une erreur HTTP,
que la bibliothèque `yfinance` avale elle-même.

    python -m scripts.measure_holders_panne_cache
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from curl_cffi.requests.exceptions import HTTPError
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
    raise HTTPError("500", response=SimpleNamespace(text="erreur"))


async def main() -> None:
    original = Holders._fetch
    for name, fetch in (("delai depasse", _timeout), ("HTTP 500", _http_500)):
        Holders._fetch = fetch
        cache = MemoryCache()
        service = YFinanceService(cache)
        # Le profil est coupé : seules les deux jambes détenteurs sont mesurées.
        service.get_info = lambda symbol: asyncio.sleep(0, result={})
        payload = await get_holders("EOG", cache, service)
        data = payload["data"]
        print(
            f"{name}: top_holders={len(data['top_holders'])} "
            f"top_mutual_funds={len(data['top_mutual_funds'])}"
        )
        for key, ttl in sorted(cache.ttl.items()):
            print(f"  garde {ttl} s : {key}")
        if not cache.ttl:
            print("  rien en cache")
    Holders._fetch = original


if __name__ == "__main__":
    asyncio.run(main())
