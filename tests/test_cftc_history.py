"""Historique COT d'un contrat (onglet « Positionnement » des badges agrandis).

Hors réseau : lignes RÉELLES de la CFTC figées le 2026-09-17
(`tests/fixtures/macro_extended/cftc_rows.json.gz`, voir
`test_cftc_positioning.py`).
"""

from __future__ import annotations

from app.services import cot_positioning as cot
from tests.conftest import FakeCache
from tests.test_cftc_positioning import (
    TODAY, MemoryCache, SocrataReplay, contract, make_app, make_client, rows_for, run,
)


def test_the_last_row_of_the_history_is_the_positioning() -> None:
    for key in ("GC", "CL", "ES"):
        pos = cot.build_contract_positioning(contract(key), rows_for(key), TODAY)
        hist = cot.build_contract_history(contract(key), rows_for(key), TODAY)
        top = hist["reports"][0]
        assert hist["status"] == "ok" and hist["category"] == pos["category"]
        assert top["report_date"] == pos["report_date"] == hist["last_report_date"]
        for f in ("long", "short", "net", "net_change_1w", "open_interest", "net_pct_open_interest"):
            assert top[f] == pos[f], (key, f)


def test_the_history_is_newest_first_and_chained() -> None:
    hist = cot.build_contract_history(contract("GC"), rows_for("GC"), TODAY)
    dates = [r["report_date"] for r in hist["reports"]]
    assert dates == sorted(dates, reverse=True) and hist["count"] == len(dates) >= 150
    for newer, older in zip(hist["reports"], hist["reports"][1:]):
        if newer["net_change_1w"] is not None:
            assert newer["net_change_1w"] == newer["net"] - older["net"]
    oldest = hist["reports"][-1]
    assert oldest["net_change_1w"] is None
    assert oldest["net_change_unavailable_reason"] == "previous_report_missing"


def test_no_rows_is_an_explicit_unavailable() -> None:
    hist = cot.build_contract_history(contract("GC"), [], TODAY)
    assert hist["status"] == "unavailable" and hist["unavailable_reason"] == "no_report_rows"


def test_the_history_shares_the_positioning_request_and_cache() -> None:
    cache = MemoryCache()
    replay = SocrataReplay()
    client = make_client(replay, cache=cache)
    # tous les contrats du rapport Disaggregated (17 depuis R161), pas une liste tapée
    run(client.get_positioning(
        [c.key for c in cot.CONTRACTS if c.report == cot.REPORT_DISAGGREGATED], today=TODAY
    ))
    assert len(replay.requests) == 1
    hist = run(client.get_history("GC", today=TODAY))
    assert len(replay.requests) == 1  # aucun appel de plus
    assert hist["key"] == "GC" and hist["dataset"] == cot.DATASETS[cot.REPORT_DISAGGREGATED]


def test_the_route_serves_the_history_and_stays_small() -> None:
    tc = make_app(make_client(SocrataReplay(), cache=FakeCache()))
    resp = tc.get("/api/v1/macro/cftc/positioning/gc/history")
    body = resp.json()
    assert body["source"] == "cftc" and body["data"]["key"] == "GC"
    assert len(resp.content) < 204_800


def test_the_route_validates_the_contract_before_any_call() -> None:
    replay = SocrataReplay()
    tc = make_app(make_client(replay))
    assert tc.get("/api/v1/macro/cftc/positioning/BTC/history").status_code == 422
    assert replay.requests == []


def test_a_report_down_is_a_none() -> None:
    replay = SocrataReplay(down={cot.DATASETS[cot.REPORT_DISAGGREGATED]})
    tc = make_app(make_client(replay))
    body = tc.get("/api/v1/macro/cftc/positioning/GC/history").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "cftc_unreachable"}
