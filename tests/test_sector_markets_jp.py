"""P30 étape 2, Japon : le calcul France, Allemagne et Royaume-Uni étendu à Tokyo, sur de VRAIES réponses.

Fixtures de `tests/fixtures/p30_sectors/japan/`, toutes lues le 2026-12-28 :

- `screener_jpx_2026-12-28.json` : les vingt et une pages de l'écran Yahoo de
  la place JPX (onze secteurs, 3 772 lignes, 250 par page), lues par
  `refresh_sector_markets.yahoo_fetch` le 28/12 à 21:10 UTC, réduites aux clés
  que la capture lit (`corporateActions` réduites aux divisions) ;
- `universe_jpx_2026-12-28.json` : FinanceDatabase `JPX.csv` au commit que
  l'ingestion de `universe` du 28/12 a lu, réduit aux symboles de l'écran ;
- `route_jp_2026-12-28.json` : la sortie de la vraie route sur une base SQLite
  locale remplie par la capture de ces pages (liste, Énergie, et la première
  page de 250 sociétés de l'Industrie, la forme que sert l'outil MCP).

La séance de Tokyo du 28/12 est close depuis 06:30 UTC ; la capture de 21:10
UTC la lit (règle du jour UTC, `settle_tz`).
"""

from __future__ import annotations

import asyncio
import json
import math
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import Base
from app.routes import discovery as routes
from app.services import sector_markets as M
from app.services.scheduled_refresh import JOBS, next_run_after
from scripts import refresh_sector_markets as job

ROOT = Path(__file__).resolve().parent / "fixtures" / "p30_sectors"
FIX = ROOT / "japan"
P = "/api/v1/markets/sector-performance"
SESSION = date(2026, 12, 28)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


SCREEN = _load(FIX / "screener_jpx_2026-12-28.json")
UNIVERSE = _load(FIX / "universe_jpx_2026-12-28.json")["rows"]
EXPECTED = _load(FIX / "route_jp_2026-12-28.json")
CAPTURED_AT = datetime.fromisoformat(SCREEN["captured_at"])
UK_EXPECTED = _load(ROOT / "united_kingdom" / "route_uk_2026-12-28.json")


def _pages() -> list[tuple[str, list[dict[str, Any]]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for p in SCREEN["pages"]:
        out.setdefault(p["sector"], []).extend(p["quotes"])
    return list(out.items())


def _rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return M.capture_rows(_pages(), UNIVERSE, session_date=SESSION,
                          captured_at=CAPTURED_AT, market="jp")


def _replay() -> tuple[job.Fetch, list[tuple[str, int]]]:
    asked: list[tuple[str, int]] = []
    by = {(p["sector"], p["offset"]): p for p in SCREEN["pages"]}

    async def fetch(sector: str, offset: int) -> dict[str, Any]:
        asked.append((sector, offset))
        p = by[(sector, offset)]
        return {"kind": p["kind"], "total": p["total"], "quotes": p["quotes"]}

    return fetch, asked


def _factory() -> Any:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _client(monkeypatch: pytest.MonkeyPatch, factory: Any) -> TestClient:
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def _filled(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    factory = _factory()
    asyncio.run(job.write_rows(_rows()[0], factory))
    return _client(monkeypatch, factory)


# --- La pagination de l'écran : mesurée, sans coupe -------------------------------


def test_tokyo_is_read_whole_in_twenty_one_pages_without_a_cap_threshold() -> None:
    totals = {p["sector"]: p["total"] for p in SCREEN["pages"]}
    assert sum(totals.values()) == 3772
    assert SCREEN["calls"] == len(SCREEN["pages"]) == 21
    assert SCREEN["calls"] == sum(math.ceil(t / 250) for t in totals.values())
    assert SCREEN["calls"] < 60
    assert (totals["Industrials"], totals["Technology"], totals["Consumer Cyclical"]) == (
        980, 708, 640)
    # chaque page porte ce que Yahoo annonce : aucune ligne coupée
    for sector, quotes in _pages():
        assert len(quotes) == totals[sector], sector


# --- La règle de rattachement, mesurée sur Tokyo ----------------------------------


def test_the_real_tokyo_capture_counts_each_exclusion_reason() -> None:
    rows, report = _rows()
    assert report["venue"] == "JPX" and report["listed"] == len(rows) == 3772
    assert report["retained"] == 3747
    assert report["excluded"] == {M.EXCLUDED_FOREIGN: 5, M.EXCLUDED_UNKNOWN: 15,
                                  M.EXCLUDED_SHARE_CLASS: 5}
    assert report["attached"] == {M.ATTACHED_BY_ISIN: 0, "named_exception": 0}
    assert report["retained_without_price"] == 0
    assert report["retained_without_market_cap"] == 1
    assert report["listed"] == report["retained"] + sum(report["excluded"].values())
    assert report["repeated_symbols"] == []
    assert report["by_sector"] == {
        "materials": 258, "communication-services": 254, "energy": 18, "financials": 181,
        "industrials": 975, "information-technology": 701, "consumer-staples": 277,
        "real-estate": 188, "utilities": 37, "health-care": 218,
        "consumer-discretionary": 640}
    served = EXPECTED["list"]["attachment"]["excluded"]
    assert served == {k: report["excluded"].get(k, 0) for k in M.JP_EXCLUSION_REASONS}


def test_domicile_is_japan_and_the_isin_is_jp_for_every_retained_line() -> None:
    retained = [r for r in _rows()[0] if r["excluded_reason"] is None]
    assert {r["domicile"] for r in retained} == {"Japan"}
    with_isin = [r for r in retained if r["isin"]]
    assert len(retained) - len(with_isin) == 18  # ISIN absent de FinanceDatabase
    assert {r["isin"][:2] for r in with_isin} == {"JP"}
    foreign = {r["symbol"]: r["domicile"] for r in _rows()[0]
               if r["excluded_reason"] == M.EXCLUDED_FOREIGN}
    assert foreign == {"9257.T": "Singapore", "4875.T": "United States",
                       "7699.T": "Singapore", "9399.T": "Hong Kong", "1773.T": "Malaysia"}
    # domicile absent : l'ISIN JP suffit, un autre ISIN non
    toyota = UNIVERSE["7203.T"]
    assert M.attachment_reason({**toyota, "country": None}, "jp") is None
    assert M.attachment_reason({**toyota, "country": None, "isin": "US0000000000"},
                               "jp") == M.EXCLUDED_DOMICILE_MISSING
    assert M.attachment_reason(toyota, "uk") == M.EXCLUDED_FOREIGN


def test_homonyms_are_distinct_companies_and_share_classes_are_one() -> None:
    by = {r["symbol"]: r for r in _rows()[0]}
    # cinq paires de noms anglais identiques, cinq émetteurs (ISIN) différents
    for a, b in (("8247.T", "6459.T"), ("8142.T", "9602.T"), ("3447.T", "7607.T"),
                 ("6809.T", "1885.T"), ("2479.T", "3446.T")):
        assert M.issuer_key(by[a]["name"]) == M.issuer_key(by[b]["name"]), (a, b)
        assert by[a]["isin"][:9] != by[b]["isin"][:9]
        assert by[a]["excluded_reason"] is None and by[b]["excluded_reason"] is None
    # actions de préférence : même code société dans l'ISIN, une seule société
    for pref, common in (("94345.T", "9434.T"), ("94346.T", "9434.T"),
                         ("25935.T", "2593.T"), ("50765.T", "5076.T"),
                         ("92015.T", "9201.T")):
        assert by[pref]["isin"][:9] == by[common]["isin"][:9]
        assert by[pref]["excluded_reason"] == M.EXCLUDED_SHARE_CLASS, pref
        assert by[common]["excluded_reason"] is None
    # la règle de l'ISIN n'est active qu'à Tokyo
    assert all("issuer_isin_chars" not in M.COUNTRY[m] for m in ("fr", "de", "uk"))


def test_prices_and_capitalisations_are_in_yen_without_sub_unit() -> None:
    rows = _rows()[0]
    assert {r["currency"] for r in rows} == {"JPY"}
    assert {r["market_cap_unit"] for r in rows} == {"JPY"}
    assert {r["price_unit"] for r in rows} == {"JPY"}
    for row in EXPECTED["list"]["data"]["sectors"]:
        assert row["market_cap_unit"] == row["currency"] == "JPY"
    # une société japonaise cotée dans une autre devise : écartée et comptée
    q = next(q for _, qs in _pages() for q in qs if q["symbol"] == "7203.T")
    out, _ = M.capture_rows([("Consumer Cyclical", [{**q, "currency": "USD"}])], UNIVERSE,
                            session_date=SESSION, captured_at=CAPTURED_AT, market="jp")
    assert out[0]["excluded_reason"] == M.EXCLUDED_CURRENCY_NOT_LOCAL
    # le motif IOB est celui de Londres : à Tokyo, une ligne marquée IOB reste comptée
    out, _ = M.capture_rows([("Consumer Cyclical", [{**q, "exchange": "IOB"}])], UNIVERSE,
                            session_date=SESSION, captured_at=CAPTURED_AT, market="jp")
    assert out[0]["excluded_reason"] is None


# --- La route ----------------------------------------------------------------------


def test_the_jp_response_is_the_one_served_on_the_capture_day(monkeypatch) -> None:
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=jp").json() == EXPECTED["list"]
    assert c.get(f"{P}/energy?market=jp").json() == EXPECTED["detail_energy"]
    page = c.get(f"{P}/industrials?market=jp&companies_limit=250").json()
    assert page == EXPECTED["detail_industrials_page"]


def test_the_root_names_tokyo_its_calendar_and_the_fx_convention(monkeypatch) -> None:
    body = _filled(monkeypatch).get(f"{P}?market=JP").json()
    assert (body["market"], body["market_label"], body["calendar_mic"], body["venue"]) == (
        "jp", "Japon", "XTKS", "JPX")
    assert body["classification"] == "GICS" and body["method"] == "calcul"
    data = body["data"]
    assert data["currency"] == "JPY" and "yen" in data["currency_note"]
    assert data["fx_convention"]["source"] == "ecb_reference_rate"
    assert data["fx_convention"]["series"] == "EXR.D.JPY.EUR.SP00.A"
    assert data["fx_convention"]["convention"] == M.JP_FX["convention"]
    assert body["absent"] == [] and len(data["sectors"]) == 11
    for row in data["sectors"]:
        for h in row["horizons"].values():
            assert h["value"] is None and h["value_eur"] is None
            assert h["unavailable_reason"] == "capture_too_recent"


def test_each_sector_names_its_first_company(monkeypatch) -> None:
    rows = {r["sector_key"]: r
            for r in _filled(monkeypatch).get(f"{P}?market=jp").json()["data"]["sectors"]}
    tops = {k: (r["companies_count"], r["top_company"]["symbol"],
                round(r["top_company"]["weight"], 3)) for k, r in rows.items()}
    assert tops == {
        "materials": (258, "4063.T", 0.176),
        "communication-services": (254, "9984.T", 0.203),
        "energy": (18, "1605.T", 0.363),
        "financials": (181, "8306.T", 0.175),
        "industrials": (975, "6501.T", 0.085),
        "information-technology": (701, "6758.T", 0.117),
        "consumer-staples": (277, "2914.T", 0.171),
        "real-estate": (188, "8802.T", 0.125),
        "utilities": (37, "9503.T", 0.196),
        "health-care": (218, "4519.T", 0.148),
        "consumer-discretionary": (640, "7203.T", 0.219),
    }
    assert not any(r["top_over_half"] or r["sample_too_small"] for r in rows.values())


def test_the_company_page_keeps_sector_weights_and_says_which_page(monkeypatch) -> None:
    c = _filled(monkeypatch)
    whole = c.get(f"{P}/industrials?market=jp").json()["data"]
    assert "companies_page" not in whole and len(whole["companies"]) == 975
    second = c.get(f"{P}/industrials?market=jp&companies_offset=250&companies_limit=250"
                   ).json()["data"]
    assert second["companies_page"] | {"order": None} == {
        "offset": 250, "limit": 250, "total": 975, "returned": 250, "order": None}
    assert second["companies"] == whole["companies"][250:500]
    last = c.get(f"{P}/industrials?market=jp&companies_offset=750&companies_limit=250"
                 ).json()["data"]
    assert last["companies_page"]["returned"] == 225
    assert c.get(f"{P}/industrials?market=jp&companies_limit=0").status_code == 422


def test_others_are_unchanged_when_tokyo_shares_the_table(monkeypatch) -> None:
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=uk").json()["unavailable_reason"] == "no_capture_yet"
    assert c.get(f"{P}?market=jp").json() == EXPECTED["list"]
    assert "companies_page" not in json.dumps(UK_EXPECTED)
    assert M.COUNTRY["uk"]["fx"]["series"] == "EXR.D.GBP.EUR.SP00.A"


def test_no_capture_yet_for_japan_is_named(monkeypatch) -> None:
    body = _client(monkeypatch, _factory()).get(f"{P}?market=jp").json()
    assert body["unavailable_reason"] == "no_capture_yet" and body["data"] is None
    assert body["market"] == "jp" and body["venue"] == "JPX"


# --- La performance en yens et en euros -----------------------------------------


def _two_captures(move: float) -> tuple[list[date], dict[date, list[dict[str, Any]]]]:
    rows = [r for r in _rows()[0] if r["excluded_reason"] is None]
    d0 = date(2026, 12, 21)
    start = [{**r, "session_date": d0} for r in rows]
    end = [{**r, "price": None if r["price"] is None else r["price"] * (1 + move)}
           for r in rows]
    return [d0, SESSION], {d0: start, SESSION: end}


def test_the_eur_value_uses_the_ecb_fixing_at_start_and_at_end() -> None:
    dates, by_date = _two_captures(0.02)
    # EXR.D.JPY.EUR.SP00.A : yens pour un euro ; le yen s'apprécie de 1 %.
    fx = {"2026-12-18": 182.0, "2026-12-21": 181.8, "2026-12-23": 180.5}
    body = M.build_country("jp", dates, by_date, fx=fx)
    week = next(s for s in body["data"]["sectors"]
                if s["sector_key"] == "energy")["horizons"]["week"]
    assert week["ref_date"] == "2026-12-21" and week["value"] == pytest.approx(0.02)
    assert week["fx"] == {"source": "ecb_reference_rate", "unit": "JPY pour 1 EUR",
                          "start_date": "2026-12-21", "start_rate": 181.8,
                          "end_date": "2026-12-23", "end_rate": 180.5}
    assert week["value_eur"] == pytest.approx(1.02 * 181.8 / 180.5 - 1, abs=1e-6)
    # aucun fixing : la valeur en euros est absente, avec sa raison
    week = next(s for s in M.build_country("jp", dates, by_date)["data"]["sectors"]
                if s["sector_key"] == "energy")["horizons"]["week"]
    assert week["value_eur"] is None and week["value_eur_unavailable_reason"] == "fx_unavailable"


def test_jp_payloads_stay_under_the_mcp_ceiling_and_carry_no_judgement() -> None:
    for body in EXPECTED.values():
        text = json.dumps(body, ensure_ascii=False)
        assert len(text.encode()) < 204_800
        for word in ("meilleur", "pire", "surperform", "sous-perform", "acheter", "vendre"):
            assert not re.search(rf"\b{word}", text.lower()), word


def test_the_mcp_page_of_the_largest_sector_stays_under_the_ceiling_with_values() -> None:
    # pire cas : deux captures, chaque horizon chiffré et ses deux fixings servis
    dates, by_date = _two_captures(0.01)
    fx = {"2026-12-21": 181.8, "2026-12-23": 180.5}
    for key in ("industrials", "information-technology", "consumer-discretionary"):
        whole = M.build_country_detail("jp", key, dates, by_date, fx=fx)
        assert len(json.dumps(whole, ensure_ascii=False).encode()) > 204_800, key
        page = M.build_country_detail("jp", key, dates, by_date, fx=fx,
                                      companies_limit=250)
        assert len(json.dumps(page, ensure_ascii=False).encode()) < 204_800, key


def test_the_mcp_tools_take_jp_and_page_the_companies() -> None:
    import inspect

    from app import mcp_tools_data

    src = inspect.getsource(mcp_tools_data)
    for tool in ("async def markets_sector_performance(", "async def markets_sector_detail("):
        start = src.index(tool)
        assert '"us", "world", "europe", "fr", "de", "uk", "jp"' in src[
            start:src.index('"""', start)]
    start = src.index("async def markets_sector_detail(")
    body = src[start:src.index("async def markets_index_detail(")]
    assert '"companies_limit": 250' in body


# --- Le script : la quatrième place du même job --------------------------------


def test_tokyo_is_read_in_twenty_one_sequential_calls_and_written(monkeypatch) -> None:
    fetch, asked = _replay()
    factory = _factory()
    code, report = asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=fetch,
                                       session_factory=factory, pause=0, market="jp"))
    assert code == job.EXIT_OK and report["market"] == "jp" and report["written"]
    assert report["calls"] == 21 and report["session_date"] == "2026-12-28"
    assert asked[12:16] == [("Industrials", 0), ("Industrials", 250),
                           ("Industrials", 500), ("Industrials", 750)]
    assert report["yahoo_totals"]["Industrials"] == 980
    assert job.MARKETS[:4] == ("fr", "de", "uk", "jp")


def test_the_tokyo_session_is_read_on_the_utc_day_after_the_bell() -> None:
    # cloche 06:30 UTC ; une heure après, jusqu'à minuit UTC (ouverture suivante)
    at = datetime.fromisoformat
    assert M.settled("jp", at("2026-12-28T07:20:00+00:00")) is None
    assert M.settled("jp", at("2026-12-28T07:31:00+00:00")) == SESSION
    assert M.settled("jp", at("2026-12-28T18:15:00+00:00")) == SESSION
    assert M.settled("jp", at("2026-12-29T03:00:00+00:00")) is None  # en séance
    assert M.settled("jp", at("2026-12-31T18:15:00+00:00")) is None  # Tokyo fermée
    # la règle de l'heure locale ne verrait jamais la séance à 18:15 UTC
    from app.services.sector_performance import settled_evening
    assert settled_evening(at("2026-12-28T18:15:00+00:00"), mic="XTKS",
                           tz="Asia/Tokyo") is None


def test_the_current_cron_reads_tokyo_every_weekday_of_both_time_regimes() -> None:
    cron = JOBS["sector_markets"].cron
    assert cron == "15 18 * * 0-5"  # dimanche : Tadawul
    for start in ("2026-12-28T00:00:00+00:00", "2027-07-05T00:00:00+00:00"):
        run_at = next_run_after(cron, datetime.fromisoformat(start))
        assert M.settled("jp", run_at) == run_at.date()
