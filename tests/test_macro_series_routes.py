"""Routes `/macro/{us,eu}/series/{key}` et `/macro/{us,eu}/dashboard`.

Monte le routeur macro sur une application minimale, sans `lifespan` ni base :
les clients FRED et BCE réels, branchés sur un `httpx.MockTransport`. Ce qui
est verrouillé ici :

- les défauts sont inchangés (120 points, aucun paramètre d'historique émis) ;
- les paramètres d'historique partent chez la source ;
- toute valeur invalide sort en **422 avant l'appel** — jamais en
  `source: "none"`, qui la déguiserait en panne ;
- les libellés servis disent ce qu'est la série (`DXY` ≠ ICE DXY, taux
  directeur BCE = DFR) ;
- les clés de cache des tableaux de bord portent leur version.

**L'horloge des routes macro est FIGÉE ici** (`_frozen_clock`). Le cas « date de
début dans le futur » se juge contre un jour, et `parametrize` évalue ses valeurs
à la COLLECTE : un `date.today() + 1 jour` calculé là était comparé, à la
REQUÊTE, à un aujourd'hui qui avait pu changer entre-temps. Un run qui enjambe
minuit rendait alors 200 au lieu de 422 **et laissait partir l'appel sortant que
ces tests existent pour interdire**. Figé, le test ne lit plus l'horloge du tout.
"""

from __future__ import annotations

import typing
from datetime import date, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import macro as macro_routes
from app.routes.macro import router
from app.services import fred as fred_module
from app.services.ecb import EcbClient
from app.services.fred import FredClient
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

# Jour de l'horloge figée : celui des données de ce fichier (`FRED_OBS`, le SDMX
# de la BCE). N'importe quel jour ferait l'affaire ; celui-là évite d'en inventer
# un second.
CLOCK_DAY = date(2026, 9, 16)
# Le LENDEMAIN de l'horloge — l'intention épinglée, pas un numéro. Il est dans le
# PASSÉ réel, donc ces cas ne peuvent pas passer sans l'horloge figée.
FUTURE_DAY = (CLOCK_DAY + timedelta(days=1)).isoformat()


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fige l'UNIQUE horloge de `app/routes/macro.py`.

    Les cinq lectures du module passent par `today_local` : il n'y a pas d'autre
    horloge à figer, donc pas de chemin qui resterait sur le temps réel.
    """
    monkeypatch.setattr(macro_routes, "today_local", lambda: CLOCK_DAY)


class RecordingCache(FakeCache):
    def __init__(self) -> None:
        self.read: list[str] = []
        self.written: list[str] = []

    async def get(self, key: str) -> Any:
        self.read.append(key)
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.written.append(key)


def _sdmx(observations: list[tuple[str, float]]) -> dict:
    return {
        "dataSets": [
            {
                "series": {
                    "0": {
                        "observations": {
                            str(i): [v] for i, (_, v) in enumerate(observations)
                        }
                    }
                }
            }
        ],
        "structure": {
            "dimensions": {
                "observation": [
                    {"id": "TIME_PERIOD", "values": [{"id": d} for d, _ in observations]}
                ]
            }
        },
    }


FRED_OBS = {
    "units": "lin",
    "observations": [
        {"realtime_start": "2026-09-16", "realtime_end": "2026-09-16",
         "date": "2026-09-14", "value": "4.97"},
        {"realtime_start": "2026-09-16", "realtime_end": "2026-09-16",
         "date": "2026-09-11", "value": "4.96"},
    ],
}


class Harness:
    """Application minimale + trace des requêtes sortantes."""

    def __init__(self, fred_handler=None, ecb_handler=None) -> None:
        self.fred_requests: list[httpx.Request] = []
        self.ecb_requests: list[httpx.Request] = []
        self.cache = RecordingCache()

        def fred(request: httpx.Request) -> httpx.Response:
            self.fred_requests.append(request)
            if fred_handler is not None:
                return fred_handler(request)
            return httpx.Response(200, json=FRED_OBS)

        def ecb(request: httpx.Request) -> httpx.Response:
            self.ecb_requests.append(request)
            if ecb_handler is not None:
                return ecb_handler(request)
            return httpx.Response(200, json=_sdmx([("2026-09-16", 2.5)]))

        fred_client = FredClient(
            api_key="test",
            cache=FakeCache(),
            limiter=RateLimiter(10_000, capacity=10_000),
        )
        attach_mock(fred_client, fred)
        ecb_client = EcbClient(cache=FakeCache())
        attach_mock(ecb_client, ecb)

        app = FastAPI()
        app.include_router(router)
        app.state.fred = fred_client
        app.state.ecb = ecb_client
        app.state.cache = self.cache
        self.client = TestClient(app)


# --- US : défauts inchangés ---------------------------------------------------


def test_us_default_call_sends_the_old_request_and_labels_the_series():
    h = Harness()
    resp = h.client.get("/api/v1/macro/us/series/TREASURY_10Y")

    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "fred"
    assert body["series"] == "TREASURY_10Y"
    assert body["series_id"] == "DGS10"
    assert body["label"] == FredClient.LABELS["TREASURY_10Y"]
    assert body["data"] == FRED_OBS["observations"]
    assert body["count"] == 2
    assert body["params"] == {
        "observation_start": None,
        "observation_end": None,
        "units": "lin",
        "frequency": None,
        "aggregation_method": None,
        "limit": 120,
        "sort_order": "desc",
    }
    params = h.fred_requests[0].url.params
    assert set(params.keys()) == {"series_id", "sort_order", "limit", "api_key", "file_type"}
    assert params["limit"] == "120"


def test_us_route_still_upper_cases_the_key():
    h = Harness()
    assert h.client.get("/api/v1/macro/us/series/cpi").status_code == 200


def test_us_unknown_key_is_still_a_400():
    h = Harness()
    resp = h.client.get("/api/v1/macro/us/series/ZZZZ")
    assert resp.status_code == 400
    assert "Clés valides" in resp.json()["detail"]
    assert h.fred_requests == []


def test_dxy_is_served_with_its_honest_label():
    h = Harness()
    body = h.client.get("/api/v1/macro/us/series/DXY").json()
    assert body["series_id"] == "DTWEXBGS"
    assert "pas l'ICE DXY" in body["label"]


# --- US : historique long -----------------------------------------------------


def test_observation_start_without_limit_serves_the_whole_interval():
    """Un tri descendant limité à 120 ignorerait la date demandée sans le dire."""
    h = Harness()
    body = h.client.get(
        "/api/v1/macro/us/series/TREASURY_10Y",
        params={"observation_start": "2000-01-01"},
    ).json()

    params = h.fred_requests[0].url.params
    assert params["observation_start"] == "2000-01-01"
    assert params["limit"] == str(fred_module.FRED_MAX_LIMIT)
    assert body["params"]["observation_start"] == "2000-01-01"
    assert body["params"]["limit"] == fred_module.FRED_MAX_LIMIT


def test_every_history_param_is_forwarded():
    h = Harness()
    resp = h.client.get(
        "/api/v1/macro/us/series/CPI",
        params={
            "observation_start": "2010-01-01",
            "observation_end": "2020-12-31",
            "units": "pc1",
            "frequency": "q",
            "aggregation_method": "eop",
            "limit": 40,
        },
    )
    assert resp.status_code == 200
    params = h.fred_requests[0].url.params
    assert params["series_id"] == "CPIAUCSL"
    assert params["observation_start"] == "2010-01-01"
    assert params["observation_end"] == "2020-12-31"
    assert params["units"] == "pc1"
    assert params["frequency"] == "q"
    assert params["aggregation_method"] == "eop"
    assert params["limit"] == "40"
    assert resp.json()["params"]["units"] == "pc1"


@pytest.mark.parametrize(
    "params",
    [
        {"units": "zzz"},
        {"units": "PC1"},
        {"frequency": "hourly"},
        {"aggregation_method": "median", "frequency": "m"},
        {"aggregation_method": "avg"},  # sans frequency : FRED l'ignorerait
        {"observation_start": "2000-13-01"},
        {"observation_start": "hier"},
        {"observation_end": "2020/01/01"},
        {"observation_start": "2020-01-01", "observation_end": "2019-12-31"},
        {"observation_start": FUTURE_DAY},
        {"limit": 0},
        {"limit": fred_module.FRED_MAX_LIMIT + 1},
        {"limit": "beaucoup"},
    ],
)
def test_invalid_us_params_are_refused_before_calling_fred(params):
    h = Harness()
    resp = h.client.get("/api/v1/macro/us/series/CPI", params=params)
    assert resp.status_code == 422
    assert h.fred_requests == []


def test_the_future_guard_bounds_on_the_day_itself_and_reads_the_injected_clock():
    """La borne est `>`, pas `>=` — et les deux routes lisent la MÊME horloge.

    Le jour de l'horloge passe, son lendemain est refusé. Les deux moitiés sont
    nécessaires : seule la seconde dépend de l'horloge injectée (le lendemain de
    `CLOCK_DAY` est dans le passé réel), seule la première distingue `>` de `>=`.
    """
    h = Harness()
    today = CLOCK_DAY.isoformat()

    us = "/api/v1/macro/us/series/CPI"
    assert h.client.get(us, params={"observation_start": today}).status_code == 200
    assert h.client.get(us, params={"observation_start": FUTURE_DAY}).status_code == 422

    eu = "/api/v1/macro/eu/series/HICP"
    assert h.client.get(eu, params={"start_period": today}).status_code == 200
    assert h.client.get(eu, params={"start_period": FUTURE_DAY}).status_code == 422


def test_a_combination_fred_refuses_comes_back_as_422_with_its_message():
    def handler(request):
        return httpx.Response(
            400,
            json={
                "error_code": 400,
                "error_message": "Bad Request.  Variable frequency is not valid.",
            },
        )

    h = Harness(fred_handler=handler)
    resp = h.client.get("/api/v1/macro/us/series/CPI", params={"frequency": "d"})
    assert resp.status_code == 422
    assert "Variable frequency is not valid" in resp.json()["detail"]


def test_a_fred_outage_still_degrades_to_200_none():
    h = Harness(fred_handler=lambda r: httpx.Response(503))
    resp = h.client.get(
        "/api/v1/macro/us/series/CPI", params={"units": "pc1"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "none"
    assert body["data"] == []
    assert body["label"] == FredClient.LABELS["CPI"]


def test_no_fred_client_degrades_to_200_none():
    h = Harness()
    h.client.app.state.fred = None
    body = h.client.get("/api/v1/macro/us/series/CPI").json()
    assert body["source"] == "none"
    assert body["data"] == []


def test_the_route_literals_match_the_client_tuples():
    """Les `Literal` de la route et les tuples du client ne doivent pas diverger."""
    assert typing.get_args(macro_routes.FredUnits) == fred_module.FRED_UNITS
    assert typing.get_args(macro_routes.FredFrequency) == fred_module.FRED_FREQUENCIES
    assert typing.get_args(macro_routes.FredAggregation) == fred_module.FRED_AGGREGATIONS


# --- EU -----------------------------------------------------------------------


def test_eu_default_call_is_unchanged_and_labelled():
    h = Harness()
    resp = h.client.get("/api/v1/macro/eu/series/HICP")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "ecb"
    assert body["series_id"] == "HICP.M.U2.N.000000.4D0.ANR"
    assert body["label"] == EcbClient.LABELS["HICP"]
    assert body["params"] == {"start_period": None, "limit": 120}
    assert "dataSets" in body["data"]
    assert dict(h.ecb_requests[0].url.params) == {"lastNObservations": "120"}


def test_eu_policy_rate_is_the_deposit_facility():
    h = Harness()
    body = h.client.get("/api/v1/macro/eu/series/ECB_MAIN_RATE").json()
    assert body["series_id"] == "FM.D.U2.EUR.4F.KR.DFR.LEV"
    assert h.ecb_requests[0].url.path.endswith("/FM/D.U2.EUR.4F.KR.DFR.LEV")
    mrr = h.client.get("/api/v1/macro/eu/series/ECB_MRR").json()
    assert mrr["series_id"] == "FM.D.U2.EUR.4F.KR.MRR_FR.LEV"


def test_eu_start_period_without_limit_sends_no_last_n():
    h = Harness()
    body = h.client.get(
        "/api/v1/macro/eu/series/ECB_MAIN_RATE",
        params={"start_period": "1999-01-01"},
    ).json()
    assert dict(h.ecb_requests[0].url.params) == {"startPeriod": "1999-01-01"}
    assert body["params"] == {"start_period": "1999-01-01", "limit": None}


def test_eu_start_period_with_limit_sends_both():
    h = Harness()
    h.client.get(
        "/api/v1/macro/eu/series/HICP",
        params={"start_period": "2020-01-01", "limit": 12},
    )
    assert dict(h.ecb_requests[0].url.params) == {
        "startPeriod": "2020-01-01",
        "lastNObservations": "12",
    }


@pytest.mark.parametrize(
    "params",
    [
        {"start_period": "2000-01"},
        {"start_period": "zzz"},
        {"start_period": FUTURE_DAY},
        {"limit": 0},
        {"limit": macro_routes.ECB_MAX_LIMIT + 1},
    ],
)
def test_invalid_eu_params_are_refused_before_calling_the_ecb(params):
    h = Harness()
    resp = h.client.get("/api/v1/macro/eu/series/HICP", params=params)
    assert resp.status_code == 422
    assert h.ecb_requests == []


def test_eu_unknown_key_is_still_a_400():
    h = Harness()
    assert h.client.get("/api/v1/macro/eu/series/CPI").status_code == 400


def test_eu_outage_degrades_to_200_none():
    h = Harness(ecb_handler=lambda r: httpx.Response(500))
    body = h.client.get("/api/v1/macro/eu/series/HICP").json()
    assert body["source"] == "none"
    assert body["data"] is None
    assert body["series_id"] == "HICP.M.U2.N.000000.4D0.ANR"


# --- Tableaux de bord : clés versionnées, libellés ----------------------------


def test_us_dashboard_cache_key_carries_its_version_and_labels():
    h = Harness(
        fred_handler=lambda r: httpx.Response(
            200, json={"observations": [{"date": "2026-09-11", "value": "118.2"}]}
        )
    )
    body = h.client.get("/api/v1/macro/us/dashboard").json()
    assert h.cache.read == ["fred:DASHBOARD:V3"]
    assert h.cache.written == ["fred:DASHBOARD:V3"]
    assert body["data"]["dxy"]["label"] == FredClient.LABELS["DXY"]
    assert body["data"]["dxy"]["series_id"] == "DTWEXBGS"


def test_eu_dashboard_cache_key_carries_its_version_and_both_rates():
    def handler(request):
        if request.url.path.endswith("KR.DFR.LEV"):
            return httpx.Response(200, json=_sdmx([("2026-09-16", 2.5)]))
        if request.url.path.endswith("MRR_FR.LEV"):
            return httpx.Response(200, json=_sdmx([("2026-09-16", 2.65)]))
        return httpx.Response(500)

    h = Harness(ecb_handler=handler)
    body = h.client.get("/api/v1/macro/eu/dashboard").json()
    # `v4` : les `change_*_pct` du HICP passent à `null` (D49) ; sans bump, le
    # tableau de bord caché continuerait de servir le +90,47 %. `v5` : PIB et
    # chômage lisent `I10` (D55) ; un tableau caché servirait encore le 1er
    # trimestre 2026.
    assert h.cache.read == ["ecb:DASHBOARD:V5"]
    assert h.cache.written == ["ecb:DASHBOARD:V5"]
    # La clé lue par le front (`ecb_main_rate`) sert la DFR.
    assert body["data"]["ecb_main_rate"]["value"] == 2.5
    assert "DFR" in body["data"]["ecb_main_rate"]["label"]
    assert body["data"]["ecb_mrr"]["value"] == 2.65
