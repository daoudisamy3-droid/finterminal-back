"""P30 étape 1 : secteurs par marché (US, Monde, Europe), sur de VRAIES réponses.

Mesures : `docs/phase0/p30-etf-sectoriels.md`. Les fixtures de
`tests/fixtures/p30_sectors/` ont été capturées le 2026-12-28 en montant la
route en process sur les vrais services Yahoo ; les séries y sont réduites aux
séances dont le calcul a besoin, et `expected` est la réponse servie ce jour-là
sur les séries ENTIÈRES. `us.json` a été capturé AVANT la modification : c'est
la réponse d'origine, et la nouvelle route doit la rendre à l'octet près.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import discovery as routes
from app.services import sector_detail
from app.services import sector_markets as M
from app.services import sector_performance as S

FIX = Path(__file__).resolve().parent / "fixtures" / "p30_sectors"
P = "/api/v1/markets/sector-performance"


def _load(name: str) -> dict[str, Any]:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def _client(fx: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
            history: dict[str, list[dict[str, Any]]] | None = None) -> TestClient:
    now = datetime.fromisoformat(fx["captured_at"])
    monkeypatch.setattr(routes, "_utcnow", lambda: now)
    hist = history if history is not None else fx["history"]
    asked: list[tuple[str, str]] = []

    class _YF:
        async def get_history(self, symbol: str, period: str = "max", interval: str = "1d",
                              *, settled_day: date | None = None):
            asked.append((symbol, period))
            return hist[symbol]

    class _Disc:
        async def get_sector(self, key: str):
            return (fx.get("sectors") or {}).get(key)

    app = FastAPI()
    app.include_router(routes.router)
    app.state.yfinance = _YF()
    app.state.yahoo_discovery = _Disc()
    c = TestClient(app)
    c.asked = asked  # type: ignore[attr-defined]
    return c


def _bytes(body: Any) -> bytes:
    return json.dumps(body, ensure_ascii=False, sort_keys=False).encode()


# --- US : la réponse d'origine, à l'octet ---------------------------------------


@pytest.mark.parametrize("query", ["", "?market=us", "?market=US"])
def test_us_is_byte_identical_to_the_response_served_before_p30(query, monkeypatch) -> None:
    fx = _load("us.json")
    body = _client(fx, monkeypatch).get(P + query).json()
    assert _bytes(body) == _bytes(fx["expected"])


def test_us_detail_still_refuses_a_world_etf(monkeypatch) -> None:
    r = _client(_load("us.json"), monkeypatch).get(f"{P}/XDWT.DE")
    assert r.status_code == 422
    assert r.json()["detail"]["valid_symbols"] == list(S.PANEL)


# --- Monde et Europe : la vraie réponse rejouée -----------------------------------


@pytest.mark.parametrize("market", ["world", "europe"])
def test_the_market_response_is_the_one_served_on_the_capture_day(market, monkeypatch) -> None:
    fx = _load(f"{market}.json")
    c = _client(fx, monkeypatch)
    body = c.get(f"{P}?market={market}").json()
    assert body == fx["expected"]
    assert c.asked == [(s, "2y") for s in M.symbols(market)]  # en séquence, dans l'ordre


@pytest.mark.parametrize("market,label,classification,served", [
    ("world", "Monde", "GICS", 10), ("europe", "Europe", "ICB", 19),
])
def test_root_fields_of_the_contract(market, label, classification, served) -> None:
    body = _load(f"{market}.json")["expected"]
    assert body["source"] == "yfinance"
    assert body["market"] == market and body["market_label"] == label
    assert body["classification"] == classification and body["calendar_mic"] == "XETR"
    assert all(set(a) == {"sector_key", "label", "reason"} and a["reason"] for a in body["absent"])
    data = body["data"]
    assert data["served"] == data["of"] == served
    assert data["as_of"] == "2026-12-23"  # Xetra fermé les 24, 25 et 26/12 ; le 28 en séance
    assert "XETR" in data["d_definition"]


@pytest.mark.parametrize("market", ["world", "europe"])
def test_every_line_has_the_us_line_keys_plus_its_etf_card(market) -> None:
    us_keys = set(_load("us.json")["expected"]["data"]["sectors"][0])
    etf_keys = {"symbol", "name", "currency", "index_tracked", "distribution",
                "inception_date", "inception_source", "history_start_served",
                "history_start_basis", "venue_mic"}
    for row in _load(f"{market}.json")["expected"]["data"]["sectors"]:
        assert us_keys <= set(row)
        assert set(row["etf"]) == etf_keys and row["etf"]["symbol"] == row["symbol"]
        assert row["etf"]["distribution"] in ("accumulating", "distributing")
        assert row["etf"]["venue_mic"] == "XETR" and row["etf"]["currency"] == "EUR"
        assert row["etf"]["inception_date"] < row["etf"]["history_start_served"]
        # Le poids Yahoo est une part du marché US : null, nommé, jamais servi ici.
        assert row["yahoo_market_weight"] is None
        assert row["yahoo_market_weight_unavailable_reason"] == "us_market_weight_only"


def test_world_real_estate_is_absent_with_its_reason() -> None:
    absent = _load("world.json")["expected"]["absent"]
    assert [a["sector_key"] for a in absent] == ["real-estate"]
    assert "IWDP.L" in absent[0]["reason"]
    served = {r["sector_key"] for r in M.WORLD_PANEL}
    assert served | {"real-estate"} == set(M.GICS_SECTORS)


# --- La table ICB ---------------------------------------------------------------


def test_the_icb_table_has_the_twenty_supersectors_once() -> None:
    assert len(M.ICB_SUPERSECTORS) == 20
    assert all(len(k) == 4 and k.isdigit() for k in M.ICB_SUPERSECTORS)
    assert len(set(M.ICB_SUPERSECTORS.values())) == 20
    assert M.ICB_SUPERSECTORS["3010"] == "Banques"
    assert M.ICB_SUPERSECTORS["4520"] == "Soins personnels, pharmacies et épiceries"


def test_every_icb_supersector_is_served_or_absent_never_both() -> None:
    served = {r["icb_code"] for r in M.EUROPE_PANEL if r["icb_code"]}
    absent = {a["sector_key"].removeprefix("icb-") for a in M.EUROPE_ABSENT}
    assert served.isdisjoint(absent)
    assert served | absent == set(M.ICB_SUPERSECTORS)
    for r in M.EUROPE_PANEL:
        if r["icb_code"]:
            assert r["label"] == M.ICB_SUPERSECTORS[r["icb_code"]]


def test_legacy_indices_are_served_under_their_own_name_never_as_icb() -> None:
    legacy = {r["symbol"]: r for r in M.EUROPE_PANEL if r["icb_code"] is None}
    assert set(legacy) == {"EXH1.DE", "EXH3.DE", "EXH7.DE"}
    for r in legacy.values():
        assert "indice historique" in r["label"]
        assert "n'est pas le supersecteur ICB" in r["classification_note"]
    rows = {r["symbol"]: r for r in _load("europe.json")["expected"]["data"]["sectors"]}
    assert rows["EXH1.DE"]["icb_code"] is None
    assert rows["EXV1.DE"]["icb_code"] == "3010" and rows["EXV1.DE"]["gics_sector"] is None


# --- Le calendrier de la place --------------------------------------------------


@pytest.mark.parametrize("now,expected", [
    ("2026-12-23T17:31:00+00:00", date(2026, 12, 23)),  # 18:31 à Francfort : close depuis 1 h
    ("2026-12-23T16:00:00+00:00", None),               # 17:00 : en séance
    ("2026-12-23T21:30:00+00:00", date(2026, 12, 23)),  # XNYS dirait None : c'est XETR qui compte
])
def test_the_settled_session_reads_xetr_not_xnys(now: str, expected: date | None) -> None:
    assert M.settled("world", datetime.fromisoformat(now)) == expected


def test_settled_evening_keeps_xnys_by_default() -> None:
    # 21:30 UTC le 23/12 = 16:30 à New York : la cloche n'a pas une heure.
    assert S.settled_evening(datetime.fromisoformat("2026-12-23T21:30:00+00:00")) is None


# --- Le détail ------------------------------------------------------------------


@pytest.mark.parametrize("market", ["world", "europe"])
def test_the_detail_serves_a_market_etf_with_its_card(market, monkeypatch) -> None:
    fx = _load(f"detail_{market}.json")
    sym = fx["symbol"]
    c = _client(fx, monkeypatch, history={sym: fx["history"]})
    body = c.get(f"{P}/{sym.lower()}?market={market}").json()
    assert c.asked == [(sym, "max")]
    assert body["source"] == "yfinance" and body["market"] == market
    data = body["data"]
    assert list(data) == fx["expected_keys"]
    assert data["as_of"] == fx["expected_as_of"]
    # Série réduite : la première séance est celle de la lecture, et la fiche la suit.
    assert data["etf"]["history_start_served"] == data["first_session"] == fx["history"][0]["Date"][:10]
    assert fx["expected_etf"]["history_start_served"] == fx["expected_first_session_full"]
    assert {k: v for k, v in data["etf"].items() if not k.startswith("history_start")} == {
        k: v for k, v in fx["expected_etf"].items() if not k.startswith("history_start")}
    assert "XLB" not in json.dumps(data["seasonality"], ensure_ascii=False)


def test_the_detail_refuses_an_etf_of_another_market_before_any_read(monkeypatch) -> None:
    c = _client(_load("world.json"), monkeypatch)
    r = c.get(f"{P}/EXV1.DE?market=world")
    assert r.status_code == 422
    assert r.json()["detail"]["valid_symbols"] == M.symbols("world")
    assert c.asked == []


def test_an_unknown_market_is_refused_before_any_read(monkeypatch) -> None:
    c = _client(_load("world.json"), monkeypatch)
    for path in (f"{P}?market=asia", f"{P}/XLK?market=asia"):
        r = c.get(path)
        assert r.status_code == 422 and r.json()["detail"]["error"] == "unknown_market"
    assert c.asked == []


def test_a_silent_source_keeps_the_market_root(monkeypatch) -> None:
    fx = _load("europe.json")
    c = _client(fx, monkeypatch, history={s: [] for s in M.symbols("europe")})
    body = c.get(f"{P}?market=europe").json()
    assert body["source"] == "none" and body["unavailable_reason"] == "no_etf_series_served"
    assert body["market"] == "europe" and body["absent"] == fx["expected"]["absent"]


def test_payloads_stay_under_the_mcp_ceiling() -> None:
    for name in ("us.json", "world.json", "europe.json"):
        size = len(json.dumps(_load(name)["expected"], ensure_ascii=False).encode())
        assert size < 204_800, (name, size)


def test_no_judgement_word_enters_a_market_payload() -> None:
    for m in ("world", "europe"):
        text = json.dumps(_load(f"{m}.json")["expected"], ensure_ascii=False).lower()
        for word in ("meilleur", "pire", "surperform", "sous-perform", "acheter", "vendre"):
            assert word not in text, (m, word)


def test_the_mcp_detail_tool_accepts_every_panel_symbol() -> None:
    from app import mcp_tools_data

    src = Path(mcp_tools_data.__file__).read_text(encoding="utf-8")
    start = src.index("async def markets_sector_detail(")
    block = src[start:src.index("Field(", start)]
    listed = set(re.findall(r'"([A-Z0-9]+(?:\.DE)?)"', block))
    assert listed == set(S.PANEL) | set(M.symbols("world")) | set(M.symbols("europe"))
    assert sector_detail.PANEL is S.PANEL
