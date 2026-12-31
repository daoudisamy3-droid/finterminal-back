"""D310-3 — la sonde profonde de `/health` ne dit jamais « ok » depuis un cache.

Mesuré le 2026-12-31 par D310-0 (`docs/phase0/d310-echecs-sources.md`, M5) :
`yfinance` répondait en 2,5 ms (cache `profile` de 7 jours) et `eia` en 1 ms
(Redis lu avant l'appel). Relu dans le code en livrant : les SEPT sondes lisent
un cache avant la source — FMP et Finnhub et TwelveData (`quote`), FRED
(`observations`), BCE (`latest`) aussi, simplement froids ce jour-là. Un Yahoo
en panne depuis six jours sortait donc `ok: true`.

Le banc : chaque client est le VRAI, son cache rend une réponse périmée pour
toute clé, et sa source est en panne. Avant le correctif, sept `ok: true` ;
après, sept `ok: false`. Puis l'inverse : source vivante, la réponse fraîche
réécrit le cache (la sonde saute la LECTURE, jamais l'écriture).
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import SourceUnavailableError
from app.services import eia_energy
from app.services.ecb import EcbClient
from app.services.eia import EiaClient
from app.services.finnhub import FinnhubClient
from app.services.fmp import FMPService
from app.services.fred import FredClient
from app.services.rate_limiter import RateLimiter
from app.services.twelvedata import TwelveDataClient
from app.services.yfinance_service import YFinanceService

# Une réponse PÉRIMÉE mais bien formée, par espace de noms : celle qu'une
# lecture du cache rendrait, et qui suffisait à sortir `ok: true`.
_PERIME: dict[str, Any] = {
    "fmp": [{"symbol": "AAPL", "price": 1.0}],
    "yfinance": {"symbol": "AAPL", "shortName": "Apple"},
    "finnhub": {"c": 1.0},
    "fred": {"observations": [{"date": "2026-12-01", "value": "4.33"}]},
    "twelvedata": {"symbol": "AAPL", "close": "1.0"},
    "ecb": {"value": 2.0, "date": "2026-12"},
    "eia": [["2026-12-18", 423.309]],
}


class _CachePerime:
    """Rend la réponse périmée de son espace de noms pour TOUTE clé."""

    def __init__(self) -> None:
        self.lues: list[str] = []
        self.ecrites: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        self.lues.append(key)
        return _PERIME.get(key.split(":", 1)[0])

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.ecrites[key] = value

    async def delete(self, key: str) -> None:
        return None

    async def ping(self) -> bool:
        return True


def _limiteur() -> RateLimiter:
    return RateLimiter(1000.0, capacity=1000)


def _clients(cache: _CachePerime, handler) -> dict[str, Any]:
    transport = httpx.MockTransport(handler)
    services: dict[str, Any] = {
        "fmp": FMPService("k", cache),
        "finnhub": FinnhubClient("k", cache),
        "fred": FredClient("k", cache, limiter=_limiteur()),
        "twelvedata": TwelveDataClient("k", cache, limiter=_limiteur()),
        "ecb": EcbClient(cache, limiter=_limiteur()),
        "eia": EiaClient(cache, api_key="k", limiter=_limiteur()),
    }
    for svc in services.values():
        svc.client = httpx.AsyncClient(transport=transport)
    services["yfinance"] = YFinanceService(cache, limiter=_limiteur())
    return services


def _health(services: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> dict:
    import app.routes.health as health_module
    from app.routes.health import router as health_router

    monkeypatch.setattr(health_module, "engine", None)
    app = FastAPI()
    app.include_router(health_router)
    for name, svc in services.items():
        setattr(app.state, name, svc)
    return TestClient(app).get("/api/v1/health?deep=true").json()["deep_checks"]


def test_une_source_en_panne_sort_ok_false_meme_avec_un_cache_plein(monkeypatch):
    def panne(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="en panne")

    cache = _CachePerime()
    services = _clients(cache, panne)

    async def yahoo_en_panne(func, *args, **kwargs):
        raise SourceUnavailableError("yfinance", "en panne")

    monkeypatch.setattr(services["yfinance"], "_safe_call", yahoo_en_panne)

    checks = _health(services, monkeypatch)

    assert set(checks) == set(_PERIME), checks
    assert {nom: c["ok"] for nom, c in checks.items()} == dict.fromkeys(_PERIME, False)
    # Aucune sonde n'a même LU le cache : c'est la lecture qui mentait.
    assert cache.lues == []


def test_une_source_vivante_sort_ok_true_et_rechauffe_le_cache(monkeypatch):
    """Sauter la lecture, garder l'écriture : la sonde ne coûte rien aux pages."""
    observation = {
        "fmp": [{"symbol": "AAPL", "price": 250.0}],
        "finnhub": {"c": 250.0},
        "fred": {"observations": [{"date": "2026-12-01", "value": "3.88"}]},
        "twelvedata": {"symbol": "AAPL", "close": "250.0"},
    }

    def vivante(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if "financialmodelingprep" in host:
            return httpx.Response(200, json=observation["fmp"])
        if "finnhub" in host:
            return httpx.Response(200, json=observation["finnhub"])
        if "stlouisfed" in host:
            return httpx.Response(200, json=observation["fred"])
        if "twelvedata" in host:
            return httpx.Response(200, json=observation["twelvedata"])
        if "ecb" in host:
            return httpx.Response(
                200,
                json={
                    "dataSets": [
                        {"series": {"0:0:0:0:0:0:0": {"observations": {"0": [2.0]}}}}
                    ],
                    "structure": {
                        "dimensions": {
                            "observation": [{"values": [{"id": "2026-12-17"}]}]
                        }
                    },
                },
            )
        if "eia.gov" in host:
            return httpx.Response(
                200,
                json={"response": {"data": [{"period": "2026-12-25", "value": "420000"}]}},
            )
        return httpx.Response(404)

    cache = _CachePerime()
    services = _clients(cache, vivante)

    async def yahoo_vivant(func, *args, **kwargs):
        return {"symbol": "AAPL", "shortName": "Apple Inc."}

    monkeypatch.setattr(services["yfinance"], "_safe_call", yahoo_vivant)

    checks = _health(services, monkeypatch)

    assert {nom: c["ok"] for nom, c in checks.items()} == dict.fromkeys(_PERIME, True)
    assert cache.lues == []
    ecrits = {cle.split(":", 1)[0] for cle in cache.ecrites}
    assert ecrits == set(_PERIME), cache.ecrites


def test_le_brut_commercial_reste_la_serie_sondee():
    """La sonde EIA lit la série qui date le rapport pétrole servi (D302)."""
    assert eia_energy.PETROLEUM_METRICS[0].v2_series == "WCESTUS1"
