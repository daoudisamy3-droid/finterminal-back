"""Séances des places (F11-1) : module, route, outil MCP.

Les instants sont figés et les attendus viennent des pages des opérateurs
gelées en F11-0 (`docs/phase0/seances-places-temoins.json`), jamais d'une
relecture du calendrier par lui-même : Thanksgiving 2026-11-26 (NYSE fermé,
Toronto ouvert), clôture à 13:00 le lendemain, pause de midi de Tokyo
11:30–12:30, 22 septembre 2026 férié à Tokyo, Londres 08:00–16:30 ; Francfort
clôture à 14:00 le 30 décembre 2026 (annonce de Deutsche Börse, F11-0b-1) ;
Sydney ouverte à la fin de sa fenêtre tirée au sort, 10:00:00, clôture à 14:10
les 24 et 31 décembre, ANZAC Day 2027 ouvert (pages de l'ASX, F11-0b-2) ;
Hong Kong en pause de 12:00 à 13:00 (règle 501 de HKEX), sans après-midi le
24 décembre, fermée les jours publiés par HKEX (F11-0b-3).
"""

from __future__ import annotations

import asyncio

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes.markets import router
from app.services import exchange_sessions as es


def _at(iso: str) -> dict:
    return es.compute_sessions(pd.Timestamp(iso))


def _place(data: dict, mic: str) -> dict:
    return next(p for p in data["exchanges"] if p["exchange"] == mic)


# --- Les places servies et celles qui ne le sont pas -------------------------------


def test_only_the_nine_places_verified_against_their_operator_are_served():
    data = _at("2026-11-18T10:00:00Z")
    assert [p["exchange"] for p in data["exchanges"]] == ["XNYS", "XNAS", "XTSE", "XLON", "XETR", "XTKS", "XASX", "XHKG", "XPAR"]


def test_paris_is_served_with_the_mention_that_the_year_end_close_is_not_cross_checked():
    # Arbitrage #435, option B : horaire du calendrier + mention, jamais l'un sans l'autre.
    data = _at("2026-12-24T10:00:00Z")
    p = _place(data, "XPAR")
    assert p["status"] == "open" and p["session"]["early_close"] is True
    assert p["next_change"]["at"]["local"] == "2026-12-24T14:05:00+01:00"
    assert "14:05" in p["closing_note"] and "pas recoupée" in p["closing_note"] and "annexe" in p["closing_note"]
    assert all(q["closing_note"] is None for q in data["exchanges"] if q["exchange"] != "XPAR")


def test_the_one_place_left_out_is_named_with_its_reason():
    left = {p["exchange"]: p["reason"] for p in _at("2026-11-18T10:00:00Z")["not_served"]}
    assert left == {"XKRX": "holiday_list_differs"}
    assert all(p["reason_text"] for p in _at("2026-11-18T10:00:00Z")["not_served"])


def test_seoul_is_left_out_on_the_one_day_krx_closes_and_the_calendar_opens():
    # F11-0b-3 : KRX publie 17 jours fermés en 2026, la bibliothèque 15 ; F11-0b-5 :
    # la 4.13.3 ferme le 3 juin (élections locales), il reste le 17 juillet (#611).
    text = next(p for p in _at("2026-11-18T10:00:00Z")["not_served"] if p["exchange"] == "XKRX")["reason_text"]
    assert "17 juillet" in text and "3 juin" not in text


def test_an_unscheduled_closure_is_said_to_be_outside_any_calendar():
    data = _at("2026-11-18T10:00:00Z")
    assert "imprévue" in data["unscheduled_closures"]
    assert data["calendar"]["library"] == "exchange_calendars"
    assert data["calendar"]["version"]


# --- Ouvert, pause, fermé ------------------------------------------------------------


def test_london_is_open_mid_morning_and_closes_at_16_30_local():
    p = _place(_at("2026-11-18T10:00:00Z"), "XLON")
    assert p["status"] == "open" and p["closed_reason"] is None
    assert p["next_change"] == {"to": "closed", "at": {"utc": "2026-11-18T16:30:00+00:00", "local": "2026-11-18T16:30:00+00:00"}}


def test_tokyo_at_noon_is_in_its_midday_break_and_reopens_at_12_30():
    p = _place(_at("2026-11-18T03:00:00Z"), "XTKS")
    assert p["status"] == "break"
    assert p["next_change"]["to"] == "open"
    assert p["next_change"]["at"]["local"] == "2026-11-18T12:30:00+09:00"
    assert p["session"]["break_start"]["local"] == "2026-11-18T11:30:00+09:00"


def test_tokyo_in_the_morning_goes_to_its_break_next():
    p = _place(_at("2026-11-18T01:00:00Z"), "XTKS")
    assert p["status"] == "open"
    assert p["next_change"] == {"to": "break", "at": {"utc": "2026-11-18T02:30:00+00:00", "local": "2026-11-18T11:30:00+09:00"}}


def test_a_place_without_a_break_serves_null_break_times():
    p = _place(_at("2026-11-18T15:00:00Z"), "XNYS")
    assert p["session"]["break_start"] is None and p["session"]["break_end"] is None


def test_new_york_after_its_close_is_closed_and_names_the_next_open():
    # 22:00 à New York le 17 : la séance du 17 est finie.
    p = _place(_at("2026-11-18T03:00:00Z"), "XNYS")
    assert p["status"] == "closed" and p["closed_reason"] == "after_close"
    assert p["local_time"] == "2026-11-17T22:00:00-05:00"
    assert p["next_change"] == {"to": "open", "at": {"utc": "2026-11-18T14:30:00+00:00", "local": "2026-11-18T09:30:00-05:00"}}
    assert p["session"]["date"] == "2026-11-18"


def test_before_the_open_the_session_is_today():
    p = _place(_at("2026-11-18T13:00:00Z"), "XNYS")
    assert p["status"] == "closed" and p["closed_reason"] == "before_open"
    assert p["session"]["date"] == "2026-11-18"


def test_the_open_minute_is_open_and_the_close_minute_is_closed():
    assert _place(_at("2026-11-18T14:30:00Z"), "XNYS")["status"] == "open"
    assert _place(_at("2026-11-18T14:29:59Z"), "XNYS")["status"] == "closed"
    assert _place(_at("2026-11-18T21:00:00Z"), "XNYS")["status"] == "closed"
    assert _place(_at("2026-11-18T20:59:59Z"), "XNYS")["status"] == "open"


# --- Jours fériés, week-end, séances courtes ----------------------------------------


def test_thanksgiving_closes_new_york_but_not_toronto():
    data = _at("2026-11-26T16:00:00Z")
    ny = _place(data, "XNYS")
    assert ny["status"] == "closed" and ny["closed_reason"] == "holiday"
    # Le lendemain : séance courte, clôture à 13:00 publiée par le NYSE.
    assert ny["session"]["date"] == "2026-11-27"
    assert ny["session"]["close"]["local"] == "2026-11-27T13:00:00-05:00"
    assert ny["session"]["early_close"] is True
    assert _place(data, "XTSE")["status"] == "open"


def test_a_saturday_is_a_weekend_not_a_holiday():
    p = _place(_at("2026-11-21T15:00:00Z"), "XLON")
    assert p["status"] == "closed" and p["closed_reason"] == "weekend"
    assert p["session"]["date"] == "2026-11-23"


def test_the_sandwiched_day_of_september_22_2026_is_a_tokyo_holiday():
    p = _place(_at("2026-09-22T01:00:00Z"), "XTKS")
    assert p["status"] == "closed" and p["closed_reason"] == "holiday"


def test_frankfurt_closes_at_14_00_on_december_30_2026():
    # Annonce « Final trading session on 30 December 2026 » (F11-0b-1) :
    # « from 2.00 p.m. Closing auction call », heure de Francfort.
    p = _place(_at("2026-12-30T12:59:00Z"), "XETR")
    assert p["status"] == "open"
    assert p["next_change"] == {"to": "closed", "at": {"utc": "2026-12-30T13:00:00+00:00", "local": "2026-12-30T14:00:00+01:00"}}
    assert p["session"]["early_close"] is True


def test_frankfurt_after_the_last_session_of_2026_reopens_on_january_4():
    # 31/12/2026 et 01/01/2027 sans séance sur la page de Deutsche Börse.
    p = _place(_at("2026-12-30T13:00:00Z"), "XETR")
    assert p["status"] == "closed" and p["closed_reason"] == "after_close"
    assert p["next_change"]["at"]["local"] == "2027-01-04T09:00:00+01:00"
    assert _place(_at("2026-12-31T10:00:00Z"), "XETR")["closed_reason"] == "holiday"


def test_frankfurt_on_an_ordinary_day_trades_9_00_to_17_30():
    p = _place(_at("2026-11-18T10:00:00Z"), "XETR")
    assert p["status"] == "open"
    assert p["session"]["open"]["local"] == "2026-11-18T09:00:00+01:00"
    assert p["session"]["close"]["local"] == "2026-11-18T17:30:00+01:00"
    assert p["session"]["early_close"] is False


def test_sydney_opens_at_the_end_of_its_randomised_window():
    # Page de l'ASX relue le 2026-11-20 (F11-0b-2) : passage en séance
    # continue « 09:59:45* (randomised 15 seconds) », au plus tôt à 09:59:45.
    # Règle R1 : l'instant servi est la fin de la fenêtre, 10:00:00.
    p = _place(_at("2026-11-17T22:59:50Z"), "XASX")
    assert p["status"] == "closed" and p["closed_reason"] == "before_open"
    assert p["next_change"] == {"to": "open", "at": {"utc": "2026-11-17T23:00:00+00:00", "local": "2026-11-18T10:00:00+11:00"}}
    assert _place(_at("2026-11-17T23:00:00Z"), "XASX")["status"] == "open"
    assert p["session"]["close"]["local"] == "2026-11-18T16:00:00+11:00"


def test_sydney_says_its_opening_is_a_window_and_the_others_say_nothing():
    data = _at("2026-11-18T01:00:00Z")
    note = _place(data, "XASX")["opening_note"]
    assert "09:59:45" in note and "15 secondes" in note and "10:00:00" in note
    assert all(p["opening_note"] is None for p in data["exchanges"] if p["exchange"] != "XASX")


def test_sydney_closes_at_14_10_on_december_24_2026():
    # « CLOSE EARLY » : « Normal trading ceases at 14:10 (Sydney time) ».
    p = _place(_at("2026-12-24T03:09:00Z"), "XASX")
    assert p["status"] == "open" and p["session"]["early_close"] is True
    assert p["next_change"]["at"]["local"] == "2026-12-24T14:10:00+11:00"


def test_sydney_trades_on_anzac_day_2027_as_its_calendar_publishes():
    # 2027 : ANZAC Day tombe un dimanche, le lundi 26 avril est « OPEN ».
    p = _place(_at("2027-04-26T01:00:00Z"), "XASX")
    assert p["status"] == "open"
    assert _place(_at("2027-03-29T01:00:00Z"), "XASX")["closed_reason"] == "holiday"


def test_hong_kong_breaks_from_12_00_to_13_00_under_rule_501():
    # Règlement de la bourse, règle 501(1) : matin 9:30–12:00, après-midi
    # 13:00–16:00 ; la séance « Extended Morning » ne vaut que pour quelques
    # titres (règle 501A), elle n'ouvre pas la place.
    p = _place(_at("2026-11-18T04:30:00Z"), "XHKG")
    assert p["status"] == "break"
    assert p["next_change"] == {"to": "open", "at": {"utc": "2026-11-18T05:00:00+00:00", "local": "2026-11-18T13:00:00+08:00"}}
    q = _place(_at("2026-11-18T03:59:00Z"), "XHKG")
    assert q["status"] == "open" and q["next_change"]["to"] == "break"
    assert q["session"]["open"]["local"] == "2026-11-18T09:30:00+08:00"
    assert q["session"]["close"]["local"] == "2026-11-18T16:00:00+08:00"


def test_hong_kong_has_no_afternoon_on_christmas_eve_2026():
    # HKEX : « Half-Day Trading Day - Afternoon Session is Closed on Christmas's Eve ».
    p = _place(_at("2026-12-24T03:59:00Z"), "XHKG")
    assert p["status"] == "open" and p["session"]["early_close"] is True
    assert p["next_change"] == {"to": "closed", "at": {"utc": "2026-12-24T04:00:00+00:00", "local": "2026-12-24T12:00:00+08:00"}}
    assert p["session"]["break_start"] is None


def test_hong_kong_closes_on_the_days_hkex_publishes():
    # « The day following Easter Monday » (2026-04-07) et « The day following
    # Chung Yeung Festival » (2026-10-19) : « Hong Kong Market is closed ».
    assert _place(_at("2026-04-07T03:00:00Z"), "XHKG")["closed_reason"] == "holiday"
    assert _place(_at("2026-10-19T03:00:00Z"), "XHKG")["closed_reason"] == "holiday"


def test_an_ordinary_session_is_neither_early_nor_late():
    s = _place(_at("2026-11-18T15:00:00Z"), "XNYS")["session"]
    assert s["early_close"] is False and s["late_open"] is False


# --- Hors des bornes du calendrier ---------------------------------------------------


def test_beyond_the_calendar_bounds_the_state_is_null_and_named():
    p = _place(_at("2031-01-06T15:00:00Z"), "XNYS")
    assert p["status"] is None and p["session"] is None and p["next_change"] is None
    assert p["unavailable_reason"] == "outside_calendar_bounds"
    assert p["calendar_bounds"]["last_session"] < "2031-01-06"


def test_a_naive_instant_is_refused():
    with pytest.raises(ValueError):
        es.compute_sessions(pd.Timestamp("2026-11-18T10:00:00"))


# --- Route et outil MCP --------------------------------------------------------------


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_the_route_serves_a_computed_envelope_at_a_given_instant():
    body = _client().get("/api/v1/markets/sessions", params={"at": "2026-11-26T16:00:00Z"}).json()
    assert body["source"] == "computed"
    assert body["data"]["as_of"] == "2026-11-26T16:00:00+00:00"
    assert _place(body["data"], "XNYS")["closed_reason"] == "holiday"


def test_the_route_defaults_to_now():
    body = _client().get("/api/v1/markets/sessions").json()
    assert body["source"] == "computed" and len(body["data"]["exchanges"]) == 9


def test_the_route_refuses_an_instant_without_a_timezone():
    assert _client().get("/api/v1/markets/sessions", params={"at": "2026-11-18T10:00:00"}).status_code == 422
    assert _client().get("/api/v1/markets/sessions", params={"at": "demain"}).status_code == 422


def test_the_mcp_tool_relays_the_route(monkeypatch):
    import app.mcp_tools_data as tools_mod
    from app.mcp_server import build_server

    seen: dict = {}

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        seen.update(path=path, params=params)
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(tools_mod, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("markets_sessions", {}))
    assert seen == {"path": "/api/v1/markets/sessions", "params": None}
    asyncio.run(server.call_tool("markets_sessions", {"at": "2026-11-26T16:00:00Z"}))
    assert seen["params"] == {"at": "2026-11-26T16:00:00Z"}
