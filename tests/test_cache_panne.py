"""D157 : un Redis qui tombe PENDANT que le service tourne doit se voir."""

from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.cache as cache_module
import app.routes.health as health_module
from app.cache import Cache


class _Redis:
    """Client Redis doublé : `panne` le fait lever, `muet` le fait ne jamais répondre."""

    def __init__(self, panne: bool = False, muet: bool = False) -> None:
        self.panne = panne
        self.muet = muet

    async def _appel(self) -> None:
        if self.muet:
            await asyncio.sleep(60)
        if self.panne:
            raise ConnectionError("connexion refusée")

    async def ping(self) -> bool:
        await self._appel()
        return True

    async def get(self, key: str) -> None:
        await self._appel()

    async def setex(self, key: str, ttl: int, value: str) -> None:
        await self._appel()

    async def delete(self, key: str) -> None:
        await self._appel()


def _cache(client: _Redis, enabled: bool = True) -> Cache:
    cache = Cache()
    cache._client = client
    cache.enabled = enabled
    return cache


def _health(monkeypatch, cache: Cache) -> dict:
    # `engine` à None : ni Postgres ni fraîcheur, seul le bloc cache est lu.
    monkeypatch.setattr(health_module, "engine", None)
    app = FastAPI()
    app.include_router(health_module.router)
    app.state.cache = cache
    response = TestClient(app).get(health_module.router.prefix)
    assert response.status_code == 200
    return response.json()["cache"]


def _warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
            and r.name == "app.cache"]


def test_health_dit_redis_tombe_apres_le_demarrage(monkeypatch):
    cache = _cache(_Redis(panne=True))

    assert _health(monkeypatch, cache) == {"redis_connected": False}


def test_health_dit_redis_present(monkeypatch):
    assert _health(monkeypatch, _cache(_Redis())) == {"redis_connected": True}


def test_un_redis_muet_ne_retient_pas_health(monkeypatch):
    monkeypatch.setattr(cache_module, "PING_TIMEOUT_SECONDS", 0.05)

    assert _health(monkeypatch, _cache(_Redis(muet=True))) == {"redis_connected": False}


def test_une_serie_d_erreurs_n_avertit_qu_une_fois(caplog):
    cache = _cache(_Redis(panne=True))

    async def scenario() -> None:
        await cache.get("a")
        await cache.set("b", 1, 60)
        await cache.delete("c")
        await cache.get("d")

    asyncio.run(scenario())

    assert len(_warnings(caplog)) == 1


def test_une_nouvelle_panne_apres_un_retour_avertit_de_nouveau(caplog):
    client = _Redis(panne=True)
    cache = _cache(client)

    async def scenario() -> None:
        await cache.get("a")
        client.panne = False
        await cache.get("a")
        client.panne = True
        await cache.get("a")

    asyncio.run(scenario())

    assert len(_warnings(caplog)) == 2


def test_une_valeur_illisible_n_est_pas_une_panne_de_redis(caplog):
    class _Corrompu(_Redis):
        async def get(self, key: str) -> str:
            return "{pas du json"

    cache = _cache(_Corrompu())

    assert asyncio.run(cache.get("a")) is None
    assert _warnings(caplog) == []


def test_un_redis_absent_au_demarrage_se_rallume_au_premier_health(monkeypatch):
    client = _Redis(panne=True)
    monkeypatch.setattr(cache_module, "REDIS_URL", "redis://double")
    monkeypatch.setattr(cache_module.aioredis, "from_url", lambda *a, **k: client)
    cache = Cache()
    asyncio.run(cache.connect())
    assert cache.enabled is False

    client.panne = False

    assert _health(monkeypatch, cache) == {"redis_connected": True}
    assert cache.enabled is True
