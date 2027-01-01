"""PERF : le bandeau répond avec le dernier instantané et rafraîchit derrière.

Mesuré en production le 2027-01-01 : `/markets/indices` 22,25 s à froid,
0,13 s chaud ; le cache frais vit 300 s. Ces tests fixent les trois règles de
`app/routes/markets.py` : dernière copie servie marquée `stale`, un seul
calcul par famille à la fois, et le rafraîchissement de fond EN FILE.
"""

import asyncio
from types import SimpleNamespace

from app.routes import markets
from app.services.yfinance_service import YFinanceService
from tests.conftest import FakeCache


class _DictCache(FakeCache):
    enabled = True

    def __init__(self):
        self.store: dict[str, object] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value
        self.ttls[key] = ttl


class _Yahoo:
    def __init__(self, delay: float = 0.0):
        self.calls: list[dict] = []
        self.delay = delay

    async def snap(self, **kwargs):
        self.calls.append(kwargs)
        await asyncio.sleep(self.delay)
        return {"GOLD": {"price": 1.0, "price_time": "2027-01-01T00:00:00Z"}}


def _request(cache, yahoo):
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(cache=cache, yfinance=yahoo))
    )


def _fresh_key(kind):
    return FakeCache.build_key("markets", f"snapshot_{markets._SNAPSHOT_CACHE_VERSION}", kind)


def test_cold_call_computes_once_and_writes_both_keys():
    async def scenario():
        markets._INFLIGHT.clear()
        cache, yahoo = _DictCache(), _Yahoo(delay=0.05)
        req = _request(cache, yahoo)
        # Deux appelants simultanés (le bandeau et la relance du front) : un seul calcul.
        a, b = await asyncio.gather(
            markets._resolve_snapshot(req, "commodities", "snap", "none"),
            markets._resolve_snapshot(req, "commodities", "snap", "none"),
        )
        return cache, yahoo, a, b

    cache, yahoo, a, b = asyncio.run(scenario())
    assert len(yahoo.calls) == 1
    assert yahoo.calls[0] == {}  # premier calcul : en parallèle, le client attend
    assert a["data"] == b["data"] and a["cached"] is False
    assert cache.ttls[markets._last_key("commodities")] == 24 * 3600


def test_expired_fresh_key_serves_last_copy_and_refreshes_in_file():
    async def scenario():
        markets._INFLIGHT.clear()
        cache, yahoo = _DictCache(), _Yahoo(delay=0.05)
        cache.store[markets._last_key("indices")] = {
            "source": "yfinance",
            "data": {"SPX": {"price": 2.0}},
        }
        req = _request(cache, yahoo)
        out = await markets._resolve_snapshot(req, "indices", "snap", "none")
        # Réponse immédiate : le calcul de fond n'a même pas démarré.
        assert yahoo.calls == []
        await asyncio.sleep(0)
        assert yahoo.calls == [{"sequential": True}]
        again = await markets._resolve_snapshot(req, "indices", "snap", "none")
        await asyncio.gather(*markets._INFLIGHT.values())
        after = await markets._resolve_snapshot(req, "indices", "snap", "none")
        return yahoo, out, again, after

    yahoo, out, again, after = asyncio.run(scenario())
    assert out == {"source": "yfinance", "data": {"SPX": {"price": 2.0}}, "cached": True, "stale": True}
    assert again["stale"] is True
    # Un seul rafraîchissement malgré deux appels pendant qu'il tournait.
    assert yahoo.calls == [{"sequential": True}]
    # Une fois fini, la clé fraîche répond, sans marque `stale`.
    assert after["data"] == {"GOLD": {"price": 1.0, "price_time": "2027-01-01T00:00:00Z"}}
    assert "stale" not in after


def test_sequential_snapshot_keeps_one_symbol_in_flight():
    svc = YFinanceService(cache=FakeCache())
    in_flight = {"now": 0, "max": 0}

    async def enriched(symbol):
        in_flight["now"] += 1
        in_flight["max"] = max(in_flight["max"], in_flight["now"])
        await asyncio.sleep(0.01)
        in_flight["now"] -= 1
        if symbol == "BAD":
            raise RuntimeError("boom")
        return {"symbol": symbol}

    svc.get_yahoo_quote_enriched = enriched  # type: ignore[assignment]
    mapping = {"A": "AAA", "B": "BAD", "C": "CCC"}
    out = asyncio.run(svc._market_snapshot(mapping, sequential=True))
    assert in_flight["max"] == 1
    assert out == {"A": {"symbol": "AAA"}, "B": None, "C": {"symbol": "CCC"}}

    in_flight["max"] = 0
    asyncio.run(svc._market_snapshot(mapping))
    assert in_flight["max"] == 3  # le mode par défaut reste parallèle


# --- Vol commun par clé dans `_get_or_fetch` -------------------------------


class _SlowInfoService(YFinanceService):
    """`_safe_call` compté et ralenti : la lecture Yahoo sans réseau."""

    def __init__(self, cache):
        super().__init__(cache=cache)
        self.reads = 0

    async def _safe_call(self, fn):
        self.reads += 1
        await asyncio.sleep(0.02)
        return fn()


def test_concurrent_misses_on_one_key_share_one_read():
    async def scenario():
        svc = _SlowInfoService(_DictCache())
        outs = await asyncio.gather(
            *(svc._get_or_fetch("KO", "info", "profile", lambda: {"symbol": "KO"}) for _ in range(5)),
            svc._get_or_fetch("PEP", "info", "profile", lambda: {"symbol": "PEP"}),
        )
        return svc, outs

    svc, outs = asyncio.run(scenario())
    assert svc.reads == 2  # une lecture par CLÉ, pas par appelant
    assert outs[:5] == [{"symbol": "KO"}] * 5 and outs[5] == {"symbol": "PEP"}
    assert svc._inflight_fetches == {}


def test_fresh_read_never_joins_another_read():
    async def scenario():
        svc = _SlowInfoService(_DictCache())
        await asyncio.gather(
            svc._get_or_fetch("KO", "info", "profile", lambda: {"symbol": "KO"}),
            svc._get_or_fetch("KO", "info", "profile", lambda: {"symbol": "KO"}, fresh=True),
        )
        return svc

    assert asyncio.run(scenario()).reads == 2


def test_a_failed_read_reaches_every_waiter_and_is_not_kept():
    async def scenario():
        svc = _SlowInfoService(_DictCache())

        def boom():
            raise RuntimeError("yahoo muet")

        outs = await asyncio.gather(
            *(svc._get_or_fetch("KO", "info", "profile", boom) for _ in range(3)),
            return_exceptions=True,
        )
        again = await svc._get_or_fetch("KO", "info", "profile", lambda: {"symbol": "KO"})
        return svc, outs, again

    svc, outs, again = asyncio.run(scenario())
    assert all(isinstance(o, RuntimeError) for o in outs)
    assert svc.reads == 2 and again == {"symbol": "KO"}


def test_last_cancelled_waiter_cancels_the_read():
    async def scenario():
        svc = _SlowInfoService(_DictCache())
        t = asyncio.ensure_future(svc._get_or_fetch("KO", "info", "profile", lambda: {"symbol": "KO"}))
        await asyncio.sleep(0.005)
        inner = next(iter(svc._inflight_fetches.values()))["task"]
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        await asyncio.sleep(0)
        return inner

    assert asyncio.run(scenario()).cancelled()
