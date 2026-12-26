# -*- coding: utf-8 -*-
"""D252 / C4 — combien de requetes HTTP UN appel yfinance emet-il vraiment ?

Le critere : a un pour un, un limiteur pose sur NOS appels suffit. Au-dela, il
ne suffit pas, et le lot doit le dire plutot que de poser un limiteur qui
rassure sans borner.
"""
from __future__ import annotations

import asyncio

from app.cache import Cache
from app.services.yfinance_service import YFinanceService


class _CacheMuet(Cache):
    def __init__(self) -> None:
        self.redis = None

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        return None


async def main() -> None:
    service = YFinanceService(_CacheMuet())
    emises: list[str] = []

    # yfinance n'appelle PAS forcement `session.request` : il passe par `get`
    # et `post`. Une premiere mesure n'instrumentait que `request` et a compte
    # ZERO requete sur trois appels qui ont pourtant repondu -- un faux zero,
    # exactement le piege que ce lot documente par ailleurs.
    for verbe in ("request", "get", "post"):
        vrai = getattr(service.session, verbe, None)
        if vrai is None:
            continue

        def fabrique(v, f):
            def compte(*a, **kw):
                url = kw.get("url") or (a[1] if v == "request" and len(a) > 1 else (a[0] if a else "?"))
                emises.append(f"{v.upper()} {str(url).split('?')[0]}")
                return f(*a, **kw)
            return compte

        setattr(service.session, verbe, fabrique(verbe, vrai))

    try:
        for nom, appel in (
            ("get_quote_snapshot('AAPL')", lambda: service.get_quote_snapshot("AAPL")),
            ("get_history('AAPL','1mo','1d')", lambda: service.get_history("AAPL", "1mo", "1d")),
            ("get_financials('AAPL')", lambda: service.get_financials("AAPL")),
        ):
            emises.clear()
            try:
                await appel()
            except Exception as e:  # noqa: BLE001
                print(f"  {nom:<34} {type(e).__name__}: {e}")
                continue
            print(f"  {nom:<34} NOS appels : 1   requetes HTTP emises : {len(emises)}")
            for u in emises:
                print(f"      {u}")
    finally:
        await service.close()


asyncio.run(main())
