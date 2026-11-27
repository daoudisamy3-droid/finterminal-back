"""Tests du client ECB (parsing SDMX-JSON, dashboard zone euro)."""

import asyncio
from datetime import date

import httpx
import pytest

from app.services import ecb as ecb_module
from app.services.ecb import EcbClient
from tests.conftest import FakeCache, attach_mock


def _run(coro):
    return asyncio.run(coro)


def _sdmx_response(observations: list[tuple[str, float | None]]) -> dict:
    """Construit une réponse SDMX-JSON minimale à partir d'une liste (date, value)."""
    obs_map: dict[str, list] = {}
    values: list[dict] = []
    for i, (label, val) in enumerate(observations):
        obs_map[str(i)] = [val, 0, 0]
        values.append({"id": label, "name": label})
    return {
        "header": {},
        "dataSets": [{"series": {"0:0:0:0:0:0:0": {"observations": obs_map}}}],
        "structure": {
            "dimensions": {
                "observation": [{"id": "TIME_PERIOD", "values": values}]
            }
        },
    }


def _client(handler) -> EcbClient:
    c = EcbClient(cache=FakeCache())
    attach_mock(c, handler)
    return c


def test_parse_latest_picks_last_non_null():
    payload = _sdmx_response(
        [("2026-03-15", 4.25), ("2026-04-15", 4.50), ("2026-05-15", None)]
    )
    res = EcbClient._parse_latest(payload)
    # Trie par index décroissant ; "2" est le plus récent mais None, donc "1" gagne.
    assert res == {"value": 4.50, "date": "2026-04-15"}


def test_parse_latest_returns_none_on_empty():
    assert EcbClient._parse_latest(None) is None
    assert EcbClient._parse_latest({}) is None
    assert EcbClient._parse_latest({"dataSets": []}) is None


def test_get_series_latest_ok():
    payload = _sdmx_response([("2026-04-15", 4.50)])

    def handler(request: httpx.Request) -> httpx.Response:
        # URL : /service/data/FM/D.U2.EUR.4F.KR.DFR.LEV
        assert request.url.path.endswith("/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV")
        return httpx.Response(200, json=payload)

    c = _client(handler)
    res = _run(c.get_series_latest("ECB_MAIN_RATE"))
    assert res == {"value": 4.50, "date": "2026-04-15"}


def test_get_series_latest_unknown_returns_none():
    c = _client(lambda r: httpx.Response(200, json={}))
    assert _run(c.get_series_latest("DOES_NOT_EXIST")) is None


def test_http_error_returns_none():
    c = _client(lambda r: httpx.Response(500, json={}))
    assert _run(c.get_series_latest("HICP")) is None


def test_dashboard_partial_failure():
    main_rate_payload = _sdmx_response(
        [
            ("2025-04-15", 3.50),
            ("2025-10-15", 3.00),
            ("2026-01-15", 2.50),
            ("2026-04-15", 4.50),
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("KR.DFR.LEV"):
            return httpx.Response(200, json=main_rate_payload)
        return httpx.Response(500, json={})

    c = _client(handler)
    dash = _run(c.get_macro_dashboard_eu())
    assert dash["hicp"] is None
    assert dash["gdp_eur"] is None
    assert set(dash.keys()) == {k.lower() for k in EcbClient.SERIES}
    enriched = dash["ecb_main_rate"]
    assert enriched is not None
    assert enriched["value"] == 4.50
    assert enriched["date"] == "2026-04-15"
    # rate-like : change_*_pct doit être null
    assert enriched["change_1y_pct"] is None
    # value_1y_ago doit retrouver 3.50 (avril 2025)
    assert enriched["value_1y_ago"] == 3.50
    assert enriched["change_1y_abs"] == 1.0
    assert "history_12mo" in enriched
    assert enriched["series_id"] == "FM.D.U2.EUR.4F.KR.DFR.LEV"
    assert enriched["label"] == EcbClient.LABELS["ECB_MAIN_RATE"]
    assert dash["ecb_mrr"] is None


class RecordingCache(FakeCache):
    def __init__(self) -> None:
        self.keys: list[str] = []

    async def set(self, key, value, ttl):
        self.keys.append(key)


# --- Taux directeur : DFR en tête, MRR conservée ------------------------------


def test_the_policy_rate_key_serves_the_deposit_facility():
    """Le taux pilote de la BCE est la DFR ; la MRR n'est qu'un plafond de corridor."""
    assert EcbClient.SERIES["ECB_MAIN_RATE"] == "FM.D.U2.EUR.4F.KR.DFR.LEV"
    assert EcbClient.SERIES["ECB_MRR"] == "FM.D.U2.EUR.4F.KR.MRR_FR.LEV"
    assert "DFR" in EcbClient.LABELS["ECB_MAIN_RATE"]
    assert "MRR" in EcbClient.LABELS["ECB_MRR"]


def test_every_series_has_a_served_label():
    assert set(EcbClient.LABELS) == set(EcbClient.SERIES)


def test_mrr_is_still_served_and_rate_like():
    payload = _sdmx_response([("2025-09-16", 2.40), ("2026-09-16", 2.65)])

    def handler(request):
        if request.url.path.endswith("MRR_FR.LEV"):
            return httpx.Response(200, json=payload)
        return httpx.Response(500, json={})

    dash = _run(_client(handler).get_macro_dashboard_eu())
    assert dash["ecb_mrr"]["value"] == 2.65
    assert dash["ecb_mrr"]["change_1y_pct"] is None
    assert dash["ecb_mrr"]["series_id"] == "FM.D.U2.EUR.4F.KR.MRR_FR.LEV"
    assert dash["ecb_main_rate"] is None


def test_series_cache_keys_carry_a_version_and_the_sdmx_id():
    """Sans ça, une entrée MRR écrite sous `ECB_MAIN_RATE` survivrait au changement."""
    cache = RecordingCache()
    payload = _sdmx_response([("2026-09-16", 2.5)])
    c = EcbClient(cache=cache)
    attach_mock(c, lambda r: httpx.Response(200, json=payload))
    _run(c.get_series_latest("ECB_MAIN_RATE"))
    _run(c.get_series_observations("ECB_MAIN_RATE"))
    _run(c.get_series_history("ECB_MAIN_RATE"))
    assert len(cache.keys) == 3
    for key in cache.keys:
        assert ":V2:ECB_MAIN_RATE:FM.D.U2.EUR.4F.KR.DFR.LEV" in key
    assert ecb_module.DASHBOARD_CACHE_VERSION == "v5"


@pytest.mark.parametrize("key", ["GDP_EUR", "UNEMPLOYMENT_EUR"])
def test_activity_series_read_the_euro_area_of_21(key):
    """Mesuré le 2026-11-27 (D55) : `I9` arrête le PIB à 2026-Q1, `I10` va à Q3.

    Les deux indicateurs lisent la même zone, et le libellé servi la dit.
    """
    assert ".I10." in EcbClient.SERIES[key]
    assert "21 pays" in EcbClient.LABELS[key]


def test_hicp_is_a_rate_so_its_change_is_served_in_points_only():
    """Servi le 2026-11-27 : 2,1 -> 4,0 % annoncé `change_1y_pct` 90,47.

    La série est un glissement annuel : son écart est en points, un
    pourcentage de ce taux n'est pas une inflation.
    """
    payload = _sdmx_response(
        [("2025-10", 2.1), ("2026-07", 2.9), ("2026-10", 4.0)]
    )

    def handler(request):
        if "/HICP/" in request.url.path:
            return httpx.Response(200, json=payload)
        return httpx.Response(500, json={})

    hicp = _run(_client(handler).get_macro_dashboard_eu())["hicp"]
    assert hicp["value_1y_ago"] == 2.1
    assert hicp["change_1y_abs"] == pytest.approx(1.9)
    assert hicp["change_1y_pct"] is None
    assert hicp["change_3mo_pct"] is None


# --- Historique long : startPeriod -------------------------------------------


def _capture():
    seen: list[httpx.Request] = []
    payload = _sdmx_response([("2026-09-16", 2.5)])

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=payload)

    return seen, handler


def test_default_observations_request_is_unchanged():
    seen, handler = _capture()
    _run(_client(handler).get_series_observations("HICP"))
    assert dict(seen[0].url.params) == {"lastNObservations": "120"}


def test_start_period_without_limit_sends_no_last_n():
    """Mesuré : `startPeriod` + `lastNObservations` rend les N DERNIERS points."""
    seen, handler = _capture()
    _run(
        _client(handler).get_series_observations(
            "ECB_MAIN_RATE", last_n=None, start_period=date(1999, 1, 1)
        )
    )
    assert dict(seen[0].url.params) == {"startPeriod": "1999-01-01"}


def test_start_period_with_limit_sends_both():
    seen, handler = _capture()
    _run(
        _client(handler).get_series_observations(
            "HICP", last_n=10, start_period=date(2020, 1, 1)
        )
    )
    assert dict(seen[0].url.params) == {
        "startPeriod": "2020-01-01",
        "lastNObservations": "10",
    }


def test_observation_cache_key_carries_the_start_period():
    cache = RecordingCache()
    c = EcbClient(cache=cache)
    attach_mock(c, _capture()[1])
    _run(c.get_series_observations("HICP", last_n=None, start_period=date(2000, 1, 1)))
    _run(c.get_series_observations("HICP"))
    assert len(set(cache.keys)) == 2
    assert cache.keys[0].endswith(":-:2000-01-01")
    assert cache.keys[1].endswith(":120:-")


# --- HICP : flux vivant ---------------------------------------------------------


def test_hicp_reads_the_live_hicp_flow_not_the_frozen_icp_one():
    """Mesuré le 2026-09-17 : tout `ICP.M.*.ANR` s'arrête à 2025-12.

    `HICP.M.U2.N.000000.4D0.ANR` porte la même mesure jusqu'à 2026-08
    (3,2 %). Le flux est lu sur le premier segment : l'URL doit viser
    `/HICP/M.U2.N.000000.4D0.ANR`.
    """
    assert EcbClient.SERIES["HICP"] == "HICP.M.U2.N.000000.4D0.ANR"
    assert EcbClient._split_series(EcbClient.SERIES["HICP"]) == (
        "HICP",
        "M.U2.N.000000.4D0.ANR",
    )
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=_sdmx_response([("2026-08", 3.2)]))

    c = _client(handler)
    latest = _run(c.get_series_latest("HICP"))
    assert latest == {"value": 3.2, "date": "2026-08"}
    assert seen[0].url.path.endswith("/service/data/HICP/M.U2.N.000000.4D0.ANR")


# --- La devise du flux EXR est un PARAMÈTRE, plus une constante --------------


def test_the_reference_rate_series_is_built_from_the_currency():
    """`EXR.D.{currency}.EUR.SP00.A` — une lettre de clé sépare l'USD du BRL.

    Mesuré le 2026-09-18 : la BCE sert EUR/BRL à 5,8857 sur le MÊME flux, avec
    le même parseur et la même forme de cache. Le coût de la généralisation est
    donc celui d'un format de chaîne, et c'est ce qui l'a fait retenir contre
    une seconde source de change.
    """
    assert EcbClient.FX_REFERENCE_SERIES.format(currency="USD") == (
        EcbClient.FX_EURUSD_SERIES
    )
    assert EcbClient.FX_REFERENCE_SERIES.format(currency="BRL") == (
        "EXR.D.BRL.EUR.SP00.A"
    )


def test_the_currency_reaches_the_url_and_nothing_else_moves():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=_sdmx_response([("2026-09-18", 5.8857)]))

    c = _client(handler)
    rates = _run(c.get_reference_rates("brl", date(2026, 9, 14), date(2026, 9, 18)))
    assert rates == {"2026-09-18": 5.8857}
    assert seen[0].url.path.endswith("/service/data/EXR/D.BRL.EUR.SP00.A")
    assert dict(seen[0].url.params) == {
        "startPeriod": "2026-09-14",
        "endPeriod": "2026-09-18",
    }


def test_the_eurusd_cache_key_is_UNCHANGED_by_the_generalisation():
    """`build_key` uppercase ses parts : `"eur" + "usd"` rend le `EURUSD` d'avant.

    Le dépôt ne bumpe pas un cache dont le contenu ne change pas. Une clé neuve
    aurait invalidé toutes les entrées de change du bloc risque pour une raison
    de refactoring.
    """
    cache = RecordingCache()
    c = EcbClient(cache=cache)
    attach_mock(c, lambda r: httpx.Response(200, json=_sdmx_response([("2026-09-18", 1.146)])))
    _run(c.get_eurusd_reference_rates(date(2026, 9, 14), date(2026, 9, 18)))
    assert cache.keys == ["ecb:FX:EURUSD:2026-09-14:2026-09-18"]

    cache_brl = RecordingCache()
    c2 = EcbClient(cache=cache_brl)
    attach_mock(c2, lambda r: httpx.Response(200, json=_sdmx_response([("2026-09-18", 5.8857)])))
    _run(c2.get_reference_rates("BRL", date(2026, 9, 14), date(2026, 9, 18)))
    assert cache_brl.keys == ["ecb:FX:EURBRL:2026-09-14:2026-09-18"]


def test_the_eurusd_door_of_the_risk_block_still_exists():
    """`risk.py` et les fixtures l'appellent : la renommer aurait fait diverger
    la mesure de change de `/portfolio/risk` pour une raison de style."""
    c = _client(lambda r: httpx.Response(200, json=_sdmx_response([("2026-09-18", 1.146)])))
    assert _run(c.get_eurusd_reference_rates(date(2026, 9, 18), date(2026, 9, 18))) == {
        "2026-09-18": 1.146
    }
