# -*- coding: utf-8 -*-
"""D251 / C3 bis — ce que COUTE le retrait du cache brut, en appels SEC.

Deux sequences froides identiques (`fundamentals_long` puis `quarters_10q`),
l'une avec le cache du brut, l'autre sans. On COMPTE les appels reseau.
"""
from __future__ import annotations

import asyncio
import os

from app.cache import Cache
from app.services.edgar import EDGARService

SYMBOLE = "EOG"


class _CacheMemoire(Cache):
    """Les caches PARSES fonctionnent ; seul le brut est pilote par le drapeau."""

    def __init__(self) -> None:
        self.redis = None
        self.store: dict = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value


async def sequence(cacher_le_brut: bool) -> tuple[int, int]:
    service = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], _CacheMemoire())
    appels = {"n": 0}
    vrai_get = service._get
    # On compte le RESEAU, pas les invocations de `_get` : la moitie d'entre
    # elles peut etre un hit de cache, et les confondre a fait dire « +0 appel »
    # a une premiere mesure. C'est le client httpx qu'il faut instrumenter.
    vrai_client_get = service.client.get

    async def compte_reseau(url, **kw):
        appels["n"] += 1
        return await vrai_client_get(url, **kw)

    service.client.get = compte_reseau  # type: ignore[assignment]

    async def saute(url, ns, cid, ttl, params=None, skip_cache=False):
        if ns.startswith("companyfacts") and not cacher_le_brut:
            skip_cache = True
        return await vrai_get(url, ns, cid, ttl, params=params, skip_cache=skip_cache)

    service._get = saute  # type: ignore[assignment]
    try:
        for appel in (service.get_fundamentals_long, service.get_quarters_10q):
            try:
                await appel(SYMBOLE)
            except Exception as e:  # noqa: BLE001
                print(f"    {appel.__name__} : {type(e).__name__} {e}")
        entrees = len(service.cache.store)  # type: ignore[attr-defined]
        octets = sum(len(str(v)) for v in service.cache.store.values())  # type: ignore[attr-defined]
    finally:
        await service.close()
    print(f"  cache du brut = {cacher_le_brut} : {appels['n']} appels RESEAU, "
          f"{entrees} entrees, {octets/1_048_576:.2f} Mio en cache")
    return appels["n"], octets


async def main() -> None:
    print(f"Sequence froide sur {SYMBOLE} : fundamentals_long puis quarters_10q")
    avec, oct_avec = await sequence(True)
    sans, oct_sans = await sequence(False)
    print()
    print(f"  appels SEC : {avec} -> {sans}  (+{sans - avec})")
    print(f"  Redis      : {oct_avec/1_048_576:.2f} Mio -> {oct_sans/1_048_576:.2f} Mio "
          f"({100 * (1 - oct_sans / max(oct_avec, 1)):.1f} % de moins)")


asyncio.run(main())
