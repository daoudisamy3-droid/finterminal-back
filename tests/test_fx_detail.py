"""R89-2d : la vue détaillée d'une devise, sur les fixings BCE.

Mesures : `docs/phase0/detail-devise.md` (R89-2), `detail-devise-bce.md`
(R89-2b) et `aller-retour-deux-sources.md` (R89-2c). Les fixings sont écrits
ici à la main, en petit nombre, parce que chaque test vise UNE règle : le
croisement le même jour, les deux sens de baisse, le saut nommé sans
qualificatif, la suite figée nommée sans coupure. La relecture sur les vraies
séries est dans la PR (dix paires, 0 écart au gel de R89-2b).
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pytest

from app.services import fx_detail as D
from app.services import index_detail, market_detail, sector_performance


def _days(n: int, start: date = date(2015, 1, 1)) -> list[str]:
    """`n` jours ouvrés depuis `start`, au format ISO."""
    out, day = [], start
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


def _fixings(n: int = 300) -> dict[str, dict[str, float]]:
    """Deux jambes contre l'euro qui bougent sans saut : USD monte, CHF descend."""
    days = _days(n)
    return {
        "USD": {d: 1.10 + 0.0005 * i for i, d in enumerate(days)},
        "CHF": {d: 1.20 - 0.0003 * i for i, d in enumerate(days)},
        "GBP": {d: 0.85 + 0.0001 * i for i, d in enumerate(days)},
    }


# --- Le panel -------------------------------------------------------------------


def test_the_panel_is_the_ten_yahoo_pairs_written_without_separator() -> None:
    """Épinglé à `YAHOO_FOREX` : une paire ajoutée là doit casser ici, pas entrer en silence."""
    from app.services.yfinance_service import YFinanceService

    attendu = {p.replace("/", "") for p in YFinanceService.YAHOO_FOREX}
    assert set(D.PANEL) == attendu
    assert all(f"{b}/{q}" in YFinanceService.YAHOO_FOREX for b, q in D.PANEL.values())


def test_a_direct_pair_reads_one_leg_and_a_cross_reads_two() -> None:
    assert D.legs("EURUSD") == ["USD"]
    assert D.legs("USDCHF") == ["USD", "CHF"]
    assert D.legs("GBPUSD") == ["GBP", "USD"]


# --- Le croisement ---------------------------------------------------------------


def test_a_cross_is_quote_leg_over_base_leg_on_the_same_day() -> None:
    """X/Y = (Y pour 1 EUR) / (X pour 1 EUR). USD/CHF = CHF/EUR ÷ USD/EUR."""
    rows, one_leg = D.cross("USDCHF", {"USD": {"2015-01-02": 1.2}, "CHF": {"2015-01-02": 1.2024}})
    assert rows == [(date(2015, 1, 2), pytest.approx(1.002))]
    assert one_leg == 0


def test_a_cross_is_never_filled_and_the_single_leg_days_are_counted() -> None:
    """Une date à une seule jambe n'est pas remplie par la veille : elle manque, et se compte."""
    fx = {
        "USD": {"2015-01-02": 1.2, "2015-01-05": 1.19},
        "CHF": {"2015-01-02": 1.2, "2015-01-06": 1.18},
    }
    rows, one_leg = D.cross("USDCHF", fx)
    assert [d for d, _ in rows] == [date(2015, 1, 2)]
    assert one_leg == 2
    assert D.build("USDCHF", {**_fixings(), "USD": {**_fixings()["USD"], "2030-01-02": 1.0}})["one_leg_dates"] == 1


def test_a_direct_pair_is_the_ecb_value_itself() -> None:
    rows, one_leg = D.cross("EURCHF", {"CHF": {"2015-01-15": 1.0280, "2015-01-14": 1.2010}})
    assert rows == [(date(2015, 1, 14), 1.2010), (date(2015, 1, 15), 1.0280)]
    assert one_leg == 0


# --- La base, ce que la source est et n'est pas -----------------------------------


def test_the_basis_names_the_ecb_fixing_and_the_missing_carry() -> None:
    data = D.build("EURUSD", _fixings())
    assert "BCE" in data["basis"] and "14 h 15" in data["basis"]
    assert "sans portage" in data["basis"]
    assert "pas un cours négociable" in data["basis"]
    assert data["basis"] not in (index_detail.BASIS, sector_performance.BASIS)


def test_every_series_says_ecb_never_yfinance() -> None:
    """Le moteur commun écrivait `"yfinance"` dans chaque série : une devise BCE ne le doit pas."""
    corps = json.dumps(D.build("USDCHF", _fixings()))
    assert '"source": "yfinance"' not in corps
    assert '"source": "ecb"' in corps


def test_the_shared_engine_still_says_yfinance_by_default() -> None:
    """Les secteurs et les indices ne changent pas d'un octet : leur défaut reste `yfinance`."""
    bars = [{"date": d, "close": 100 + i} for i, d in enumerate(_days(300))]
    corps = json.dumps(market_detail.compute("XLK", bars, None, "note"))
    assert '"source": "ecb"' not in corps
    assert '"source": "yfinance"' in corps


def test_the_pair_and_its_unit_are_spelled_out() -> None:
    data = D.build("USDJPY", {"USD": _fixings()["USD"], "JPY": {d: 130.0 for d in _fixings()["USD"]}})
    assert data["pair"] == "USD/JPY"
    assert data["quote_unit"] == "JPY pour 1 USD"
    assert "croisement" in data["construction"]
    assert D.build("EURUSD", _fixings())["construction"] == "lu directement à la BCE"


# --- Deux blocs de baisses ---------------------------------------------------------


def test_both_directions_are_served_and_computed_by_the_same_code() -> None:
    """La baisse de l'inverse est celle que le moteur rend sur la série inversée."""
    fx = _fixings()
    data = D.build("EURUSD", fx)
    attendu = market_detail.compute(
        "x", [{"date": d, "close": 1 / v} for d, v in fx["USD"].items()], None, "n", "ecb"
    )["drawdown"]
    inverse = {k: v for k, v in data["drawdown_inverse"].items() if k != "of"}
    assert inverse == attendu
    assert data["drawdown"]["of"] == "EUR exprimé en USD"
    assert data["drawdown_inverse"]["of"] == "USD exprimé en EUR"
    # USD/EUR monte tout du long : l'euro ne baisse jamais, le dollar si.
    assert data["drawdown"]["max_drawdown_pct"] == 0
    assert data["drawdown_inverse"]["max_drawdown_pct"] < 0


# --- Les sauts : nommés, jamais qualifiés ------------------------------------------


def test_a_jump_beyond_five_percent_is_named_with_its_date() -> None:
    """EUR/CHF -14,41 % le 2015-01-15 : le cas que R89-2d doit relire en production."""
    chf = {"2015-01-13": 1.2010, "2015-01-14": 1.2010, "2015-01-15": 1.0280, "2015-01-16": 0.9895}
    items = D.build("EURCHF", {"CHF": chf})["jumps"]["items"]
    assert items[0] == {"date": "2015-01-15", "previous_date": "2015-01-14", "change_pct": -14.4047}
    assert [j["date"] for j in items] == ["2015-01-15"]


def test_a_round_trip_is_served_as_is_never_removed_nor_judged() -> None:
    """USD/CHF 2008-12-18 : aller-retour réel. R89-2c n'a pas adopté de règle pour trancher."""
    usd = {"2008-12-17": 1.4059, "2008-12-18": 1.4616, "2008-12-19": 1.3940}
    chf = {"2008-12-17": 1.5640, "2008-12-18": 1.5368, "2008-12-19": 1.5448}
    data = D.build("USDCHF", {"USD": usd, "CHF": chf})
    assert data["sessions"] == 3
    assert [j["date"] for j in data["jumps"]["items"]] == ["2008-12-18", "2008-12-19"]
    corps = json.dumps(data["jumps"], ensure_ascii=False).lower()
    for mot in ("aberr", "erreur", "outlier", "round_trip", "confirm"):
        assert mot not in corps, mot
    assert "ni de mouvement de marché ni de défaut" in data["jumps"]["rule"]


def test_the_threshold_is_five_percent_in_either_direction() -> None:
    rows = [(date(2020, 1, 1), 1.0), (date(2020, 1, 2), 1.049), (date(2020, 1, 3), 1.0)]
    assert D.jumps(rows) == []
    rows = [(date(2020, 1, 1), 1.0), (date(2020, 1, 2), 0.949)]
    assert [j["change_pct"] for j in D.jumps(rows)] == [-5.1]


# --- Les suites figées : nommées, sans coupure --------------------------------------


def test_a_stale_run_is_named_and_the_history_is_never_cut() -> None:
    days = _days(40)
    chf = {d: 1.2 + 0.001 * i for i, d in enumerate(days)}
    for d in days[10:16]:
        chf[d] = 1.2010
    data = D.build("EURCHF", {"CHF": chf})
    assert data["stale_runs"]["items"] == [
        {"first": days[10], "last": days[15], "fixings": 6, "value": 1.201}
    ]
    assert data["first_session"] == days[0]
    assert data["sessions"] == 40
    assert "jamais coupé" in data["stale_runs"]["rule"]


def test_four_equal_fixings_are_not_a_run() -> None:
    rows = [(date(2020, 1, k), 1.0) for k in range(1, 5)]
    assert D.stale_runs(rows) == []


# --- Saisonnalité et doctrine ---------------------------------------------------------


def test_seasonality_cites_the_ten_pairs_actually_measured() -> None:
    note = D.build("EURUSD", _fixings())["seasonality"]["note"]
    assert "dix paires" in note and "aucune ne s'écarte du hasard" in note
    assert note not in (index_detail.SEASONALITY_NOTE,)


def test_no_judgement_word_enters_the_payload() -> None:
    corps = json.dumps(D.build("USDCHF", _fixings()), ensure_ascii=False).lower()
    for mot in ("acheter", "vendre", "recommand", "surperform", "sous-évalu",
                "opportunit", "extrême", "signal"):
        assert mot not in corps, mot


def test_no_fixing_gives_none_never_a_hollow_payload() -> None:
    assert D.build("EURUSD", {"USD": {}}) is None


# --- La lecture BCE : la série entière, SANS bornes -----------------------------------------


def test_the_whole_history_is_read_without_any_date_bound() -> None:
    """Mesuré le 2026-12-29 : sans borne 0,95 à 1,66 s, bornée 16 à 41 s (délai du client : 30 s).

    Une borne de fin qui change chaque jour rendrait chaque lecture froide : ce
    test casse si quelqu'un « optimise » la lecture en la bornant.
    """
    import asyncio

    from app.services.ecb import EcbClient

    class _Cache:
        def __init__(self):
            self.store: dict[str, Any] = {}

        async def get(self, key):
            return self.store.get(key)

        async def set(self, key, value, ttl):
            self.store[key] = (value, ttl)

    calls: list[tuple] = []
    cache = _Cache()
    client = EcbClient(cache=cache)

    async def _fetch_raw(full_key, last_n=None, *, params=None):
        calls.append((full_key, last_n, params))
        return {
            "dataSets": [{"series": {"0:0:0:0:0": {"observations": {"0": [1.2], "1": [None], "2": [1.1]}}}}],
            "structure": {"dimensions": {"observation": [{"values": [
                {"id": "1999-01-04"}, {"id": "1999-01-05"}, {"id": "1999-01-06"}]}]}},
        }

    client._fetch_raw = _fetch_raw  # type: ignore[method-assign]
    try:
        rates = asyncio.run(client.get_reference_history("chf", ttl=3600))
    finally:
        asyncio.run(client.close())
    assert calls == [("EXR.D.CHF.EUR.SP00.A", None, None)]
    assert rates == {"1999-01-04": 1.2, "1999-01-06": 1.1}
    assert list(cache.store.values()) == [(rates, 3600)]


# --- La route ---------------------------------------------------------------------------


@pytest.fixture
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes import discovery as routes

    state: dict[str, Any] = {"asked": [], "down": set()}

    class _Ecb:
        async def get_reference_history(self, currency, *, ttl=3600):
            state["asked"].append((currency, ttl))
            if currency in state["down"]:
                return None
            return _fixings()[currency]

    app = FastAPI()
    app.include_router(routes.router)
    app.state.ecb = _Ecb()
    c = TestClient(app)
    c.state = state  # type: ignore[attr-defined]
    return c


def test_a_cross_reads_each_whole_leg_once_with_an_hour_of_cache(client) -> None:
    body = client.get("/api/v1/markets/forex/USDCHF").json()
    assert body["source"] == "ecb"
    assert body["data"]["pair"] == "USD/CHF"
    assert sorted(client.state["asked"]) == [("CHF", 3600), ("USD", 3600)]


@pytest.mark.parametrize("ecrit", ["eurusd", "EUR-USD", "EURUSD=X", "eur_usd"])
def test_the_pair_is_read_in_its_usual_spellings(client, ecrit: str) -> None:
    assert client.get(f"/api/v1/markets/forex/{ecrit}").json()["data"]["symbol"] == "EURUSD"


def test_a_pair_outside_the_ten_is_refused_before_any_read(client) -> None:
    response = client.get("/api/v1/markets/forex/EURSEK")
    assert response.status_code == 422
    assert response.json()["detail"]["error"] == "unknown_pair"
    assert response.json()["detail"]["valid_symbols"] == list(D.PANEL)
    assert client.state["asked"] == []


def test_a_silent_leg_is_named_not_filled(client) -> None:
    client.state["down"] = {"CHF"}
    body = client.get("/api/v1/markets/forex/USDCHF").json()
    assert body["source"] == "none" and body["data"] is None
    assert body["unavailable_reason"] == "ecb_unreachable"
    assert body["missing_leg"] == "CHF"


def test_the_snapshot_route_is_not_swallowed(client) -> None:
    """`/markets/forex` tout court reste l'instantané : le détail ne l'avale pas."""
    paths = {r.path for r in client.app.routes}
    assert "/api/v1/markets/forex/{pair}" in paths


# --- L'outil MCP ---------------------------------------------------------------------------


def test_the_mcp_enum_is_the_panel_itself() -> None:
    import asyncio

    from app.mcp_server import build_server

    outils = {t.name: t for t in asyncio.run(build_server().list_tools())}
    enum = outils["markets_forex_detail"].inputSchema["properties"]["pair"]["enum"]
    assert set(enum) == set(D.PANEL)


def test_the_mcp_description_names_the_source_and_the_two_directions() -> None:
    import asyncio

    from app.mcp_server import build_server

    outils = {t.name: t for t in asyncio.run(build_server().list_tools())}
    d = outils["markets_forex_detail"].description
    assert "BCE" in d and "sans portage" in d
    assert "drawdown_inverse" in d
    assert "sans dire si c'est le marché ou un défaut" in d
