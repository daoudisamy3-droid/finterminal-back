"""P30 étape 2, Australie : le calcul de Londres et de Tokyo étendu à l'ASX, sur de VRAIES réponses.

Fixtures de `tests/fixtures/p30_sectors/australia/`, toutes lues le 2026-12-30 :

- `screener_asx_2026-12-30.json` : les treize pages de l'écran Yahoo de la
  place ASX (onze secteurs, 1 709 lignes, 250 par page), lues par
  `refresh_sector_markets.yahoo_fetch` le 30/12 à 12:50 UTC, réduites aux clés
  que la capture lit (`corporateActions` réduites aux divisions) ;
- `universe_asx_2026-12-30.json` : la table `universe` de production lue en
  lecture seule juste après, réduite aux symboles de l'écran (1 675 connus) ;
- `route_au_2026-12-30.json` : la sortie de la vraie route sur une base SQLite
  locale remplie par la capture de ces pages (liste, Communication, et la
  première page de 250 sociétés des Matériaux, la forme que sert l'outil MCP).

La séance de l'ASX du 30/12 est close depuis 05:00 UTC (16:00 heure de Sydney,
heure d'été australe) ; la capture de 12:50 UTC la lit (jour UTC, `settle_tz`).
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
FIX = ROOT / "australia"
P = "/api/v1/markets/sector-performance"
SESSION = date(2026, 12, 30)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


SCREEN = _load(FIX / "screener_asx_2026-12-30.json")
UNIVERSE = _load(FIX / "universe_asx_2026-12-30.json")["rows"]
EXPECTED = _load(FIX / "route_au_2026-12-30.json")
CAPTURED_AT = datetime.fromisoformat(SCREEN["captured_at"])


def _pages() -> list[tuple[str, list[dict[str, Any]]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for p in SCREEN["pages"]:
        out.setdefault(p["sector"], []).extend(p["quotes"])
    return list(out.items())


def _rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return M.capture_rows(_pages(), UNIVERSE, session_date=SESSION,
                          captured_at=CAPTURED_AT, market="au")


def _by_symbol() -> dict[str, dict[str, Any]]:
    return {r["symbol"]: r for r in _rows()[0]}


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


def test_the_asx_is_read_whole_in_thirteen_pages_without_a_cap_threshold() -> None:
    totals = {p["sector"]: p["total"] for p in SCREEN["pages"]}
    assert sum(totals.values()) == 1709
    assert SCREEN["calls"] == len(SCREEN["pages"]) == 13
    assert SCREEN["calls"] == sum(math.ceil(t / 250) for t in totals.values())
    assert totals["Basic Materials"] == 714  # trois pages, les autres une
    for sector, quotes in _pages():
        assert len(quotes) == totals[sector], sector


# --- La règle de rattachement, mesurée sur l'ASX ----------------------------------


def test_the_real_asx_capture_counts_each_exclusion_reason() -> None:
    rows, report = _rows()
    assert report["venue"] == "ASX" and report["listed"] == len(rows) == 1709
    # Fixture lue avant le contrôle de double cotation, sans `sharesOutstanding` :
    # Rio Tinto Limited est écartée (`group_market_cap`), pas pesée au groupe.
    assert report["retained"] == 1532
    assert report["excluded"] == {M.EXCLUDED_FOREIGN: 127, M.EXCLUDED_UNKNOWN: 34,
                                  M.EXCLUDED_DOMICILE_MISSING: 8,
                                  M.EXCLUDED_SHARE_CLASS: 7,
                                  M.EXCLUDED_GROUP_MARKET_CAP: 1}
    assert report["attached"] == {M.ATTACHED_BY_ISIN: 15, "named_exception": 0}
    assert report["retained_without_price"] == 0
    assert report["retained_without_market_cap"] == 6
    assert report["listed"] == report["retained"] + sum(report["excluded"].values())
    assert report["repeated_symbols"] == []
    assert report["by_sector"] == {
        "materials": 675, "communication-services": 36, "energy": 94, "financials": 151,
        "industrials": 121, "information-technology": 125, "consumer-staples": 46,
        "real-estate": 50, "utilities": 20, "health-care": 132,
        "consumer-discretionary": 82}
    served = EXPECTED["list"]["attachment"]["excluded"]
    assert served == {k: report["excluded"].get(k, 0) for k in M.AU_EXCLUSION_REASONS}


def test_foreign_cdis_and_new_zealand_companies_are_excluded_and_counted() -> None:
    by = _by_symbol()
    # CDI d'émetteurs étrangers : ISIN AU, domicile étranger -> la règle du domicile
    for symbol, domicile in (("NEM.AX", "United States"), ("XYZ.AX", "United States"),
                             ("RMD.AX", "United States"), ("NWS.AX", "United States"),
                             ("JHX.AX", "Ireland")):
        assert by[symbol]["isin"][:2] == "AU", symbol
        assert by[symbol]["domicile"] == domicile, symbol
        assert by[symbol]["excluded_reason"] == M.EXCLUDED_FOREIGN, symbol
    # sociétés néo-zélandaises cotées à l'ASX
    nz = [r for r in by.values() if r["domicile"] == "New Zealand"]
    assert len(nz) == 45
    assert {r["excluded_reason"] for r in nz} == {M.EXCLUDED_FOREIGN}
    for symbol in ("FPH.AX", "XRO.AX", "AIA.AX", "MEZ.AX"):
        assert by[symbol]["domicile"] == "New Zealand", symbol
    retained = [r for r in by.values() if r["excluded_reason"] is None]
    assert {r["domicile"] for r in retained} == {"Australia", None}
    assert {r["isin"][:2] for r in retained if r["domicile"] is None} == {"AU"}


def test_rio_tinto_limited_without_its_own_shares_is_not_weighted_by_the_group() -> None:
    by = _by_symbol()
    rio, bhp = by["RIO.AX"], by["BHP.AX"]
    assert rio["domicile"] == "Australia" and rio["isin"] == "AU000000RIO1"
    assert bhp["excluded_reason"] is None and bhp["isin"] == "AU000000BHP4"
    # Yahoo sert la capitalisation du GROUPE (plc + Limited) : 1,63 Md d'actions
    # implicites au cours de RIO.AX ; Limited n'en a que 371,75 M (mesuré le 30/12).
    assert rio["market_cap"] / rio["price"] == pytest.approx(1.6265e9, rel=1e-3)
    # Cette fixture ne porte pas `sharesOutstanding` : la ligne est écartée et
    # comptée. Avec le nombre d'actions : test_sector_markets_dual_listing.py.
    assert rio["excluded_reason"] == M.EXCLUDED_GROUP_MARKET_CAP
    assert "RIO.AX" in M.COUNTRY["au"]["price_unit_note"]


def test_bank_hybrids_are_one_company_with_their_issuer_or_unknown() -> None:
    by = _by_symbol()
    for hybrid, common in (("CBAPI.AX", "CBA.AX"), ("NABPH.AX", "NAB.AX"),
                           ("WBCPJ.AX", "WBC.AX"), ("MQGPD.AX", "MQG.AX")):
        assert by[hybrid]["excluded_reason"] == M.EXCLUDED_SHARE_CLASS, hybrid
        assert by[common]["excluded_reason"] is None, common
    for hybrid in ("CBAPM.AX", "NABPK.AX", "WBCPM.AX", "MQGPG.AX"):
        assert by[hybrid]["excluded_reason"] == M.EXCLUDED_UNKNOWN, hybrid


def test_prices_and_capitalisations_are_in_dollars_not_cents() -> None:
    rows = _rows()[0]
    assert {r["currency"] for r in rows} == {"AUD"}
    assert {r["market_cap_unit"] for r in rows} == {"AUD"}
    assert {r["price_unit"] for r in rows} == {"AUD"}
    for row in EXPECTED["list"]["data"]["sectors"]:
        assert row["market_cap_unit"] == row["currency"] == "AUD"
    # BHP : 58,33 AUD le titre, 5,08 Md d'actions — des dollars, pas des cents
    bhp = _by_symbol()["BHP.AX"]
    assert bhp["price"] == 58.33
    assert bhp["market_cap"] / bhp["price"] == pytest.approx(5.083e9, rel=1e-3)
    # une société australienne cotée dans une autre devise : écartée et comptée
    q = next(q for _, qs in _pages() for q in qs if q["symbol"] == "CSL.AX")
    out, _ = M.capture_rows([("Healthcare", [{**q, "currency": "USD"}])], UNIVERSE,
                            session_date=SESSION, captured_at=CAPTURED_AT, market="au")
    assert out[0]["excluded_reason"] == M.EXCLUDED_CURRENCY_NOT_LOCAL
    # domicile absent : l'ISIN AU suffit, un autre ISIN non
    csl = UNIVERSE["CSL.AX"]
    assert M.attachment_reason({**csl, "country": None}, "au") is None
    assert M.attachment_reason({**csl, "country": None, "isin": "NZ0000000000"},
                               "au") == M.EXCLUDED_DOMICILE_MISSING


# --- La route ----------------------------------------------------------------------


def test_the_au_response_is_the_one_served_on_the_capture_day(monkeypatch) -> None:
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=au").json() == EXPECTED["list"]
    assert (c.get(f"{P}/communication-services?market=au").json()
            == EXPECTED["detail_communication_services"])
    page = c.get(f"{P}/materials?market=au&companies_limit=250").json()
    assert page == EXPECTED["detail_materials_page"]


def test_the_root_names_the_asx_its_calendar_and_the_fx_convention(monkeypatch) -> None:
    body = _filled(monkeypatch).get(f"{P}?market=AU").json()
    assert (body["market"], body["market_label"], body["calendar_mic"], body["venue"]) == (
        "au", "Australie", "XASX", "ASX")
    assert body["classification"] == "GICS" and body["method"] == "calcul"
    data = body["data"]
    assert data["currency"] == "AUD" and "dollars australiens" in data["currency_note"]
    assert data["fx_convention"]["source"] == "ecb_reference_rate"
    assert data["fx_convention"]["series"] == "EXR.D.AUD.EUR.SP00.A"
    assert data["fx_convention"]["convention"] == M.AU_FX["convention"]
    assert body["absent"] == [] and len(data["sectors"]) == 11
    for row in data["sectors"]:
        for h in row["horizons"].values():
            assert h["value"] is None and h["value_eur"] is None
            assert h["unavailable_reason"] == "capture_too_recent"


def test_each_sector_names_its_first_company_and_telstra_passes_half(monkeypatch) -> None:
    rows = {r["sector_key"]: r
            for r in _filled(monkeypatch).get(f"{P}?market=au").json()["data"]["sectors"]}
    tops = {k: (r["companies_count"], r["top_company"]["symbol"],
                round(r["top_company"]["weight"], 3)) for k, r in rows.items()}
    assert tops == {
        "materials": (675, "BHP.AX", 0.443),
        "communication-services": (36, "TLS.AX", 0.519),
        "energy": (94, "WDS.AX", 0.424),
        "financials": (151, "CBA.AX", 0.272),
        "industrials": (121, "TCL.AX", 0.191),
        "information-technology": (125, "WTC.AX", 0.246),
        "consumer-staples": (46, "WOW.AX", 0.429),
        "real-estate": (50, "GMG.AX", 0.346),
        "utilities": (20, "ORG.AX", 0.493),
        "health-care": (132, "CSL.AX", 0.424),
        "consumer-discretionary": (82, "WES.AX", 0.429),
    }
    assert [k for k, r in rows.items() if r["top_over_half"]] == ["communication-services"]
    assert not any(r["sample_too_small"] for r in rows.values())


def test_no_capture_yet_for_australia_is_named(monkeypatch) -> None:
    body = _client(monkeypatch, _factory()).get(f"{P}?market=au").json()
    assert body["unavailable_reason"] == "no_capture_yet" and body["data"] is None
    assert body["market"] == "au" and body["venue"] == "ASX"


def test_others_are_unchanged_when_the_asx_shares_the_table(monkeypatch) -> None:
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=jp").json()["unavailable_reason"] == "no_capture_yet"
    assert c.get(f"{P}?market=au").json() == EXPECTED["list"]
    assert M.COUNTRY["jp"]["fx"]["series"] == "EXR.D.JPY.EUR.SP00.A"
    assert "settle_before_next_open" not in M.COUNTRY["jp"]


# --- La performance en dollars australiens et en euros ---------------------------


def _two_captures(move: float) -> tuple[list[date], dict[date, list[dict[str, Any]]]]:
    rows = [r for r in _rows()[0] if r["excluded_reason"] is None]
    d0 = date(2026, 12, 22)
    start = [{**r, "session_date": d0} for r in rows]
    end = [{**r, "price": None if r["price"] is None else r["price"] * (1 + move)}
           for r in rows]
    return [d0, SESSION], {d0: start, SESSION: end}


def test_the_eur_value_uses_the_ecb_fixing_at_start_and_at_end() -> None:
    dates, by_date = _two_captures(0.02)
    # EXR.D.AUD.EUR.SP00.A : dollars australiens pour un euro (valeurs de test).
    fx = {"2026-12-19": 1.80, "2026-12-22": 1.79, "2026-12-30": 1.77}
    body = M.build_country("au", dates, by_date, fx=fx)
    week = next(s for s in body["data"]["sectors"]
                if s["sector_key"] == "energy")["horizons"]["week"]
    assert week["ref_date"] == "2026-12-22" and week["value"] == pytest.approx(0.02)
    assert week["fx"] == {"source": "ecb_reference_rate", "unit": "AUD pour 1 EUR",
                          "start_date": "2026-12-22", "start_rate": 1.79,
                          "end_date": "2026-12-30", "end_rate": 1.77}
    assert week["value_eur"] == pytest.approx(1.02 * 1.79 / 1.77 - 1, abs=1e-6)
    week = next(s for s in M.build_country("au", dates, by_date)["data"]["sectors"]
                if s["sector_key"] == "energy")["horizons"]["week"]
    assert week["value_eur"] is None and week["value_eur_unavailable_reason"] == "fx_unavailable"


def test_au_payloads_stay_under_the_mcp_ceiling_and_carry_no_judgement() -> None:
    for body in EXPECTED.values():
        text = json.dumps(body, ensure_ascii=False)
        assert len(text.encode()) < 204_800
        for word in ("meilleur", "pire", "surperform", "sous-perform", "acheter", "vendre"):
            assert not re.search(rf"\b{word}", text.lower()), word


def test_the_mcp_page_of_materials_stays_under_the_ceiling_with_values() -> None:
    dates, by_date = _two_captures(0.01)
    fx = {"2026-12-22": 1.79, "2026-12-30": 1.77}
    whole = M.build_country_detail("au", "materials", dates, by_date, fx=fx)
    assert len(json.dumps(whole, ensure_ascii=False).encode()) > 204_800
    page = M.build_country_detail("au", "materials", dates, by_date, fx=fx,
                                  companies_limit=250)
    assert len(json.dumps(page, ensure_ascii=False).encode()) < 204_800


def test_the_mcp_tools_take_au_and_page_the_companies() -> None:
    import inspect

    from app import mcp_tools_data

    src = inspect.getsource(mcp_tools_data)
    for tool in ("async def markets_sector_performance(", "async def markets_sector_detail("):
        start = src.index(tool)
        assert '"us", "world", "europe", "fr", "de", "uk", "jp", "au"' in src[
            start:src.index('"""', start)]
    start = src.index("async def markets_sector_detail(")
    body = src[start:src.index("async def markets_index_detail(")]
    assert 'market in ("fr", "de", "uk", "jp", "au"' in body


# --- Le script : la cinquième place du même job ----------------------------------


def test_the_asx_is_read_in_thirteen_sequential_calls_and_written() -> None:
    fetch, asked = _replay()
    factory = _factory()
    code, report = asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=fetch,
                                       session_factory=factory, pause=0, market="au"))
    assert code == job.EXIT_OK and report["market"] == "au" and report["written"]
    assert report["calls"] == 13 and report["session_date"] == "2026-12-30"
    assert asked[:3] == [("Basic Materials", 0), ("Basic Materials", 250),
                         ("Basic Materials", 500)]
    assert job.MARKETS == ("fr", "de", "uk", "jp", "au", "sa")


def test_the_asx_session_is_read_on_the_utc_day_until_the_next_open() -> None:
    at = datetime.fromisoformat
    # été austral : cloche 05:00 UTC, ouverture suivante 23:00 UTC
    assert M.settled("au", at("2026-12-30T05:59:00+00:00")) is None
    assert M.settled("au", at("2026-12-30T06:01:00+00:00")) == SESSION
    assert M.settled("au", at("2026-12-30T18:15:00+00:00")) == SESSION
    assert M.settled("au", at("2026-12-30T22:59:00+00:00")) == SESSION
    assert M.settled("au", at("2026-12-30T23:01:00+00:00")) is None  # séance suivante
    assert M.settled("au", at("2027-01-01T18:15:00+00:00")) is None  # ASX fermée
    # hiver austral : cloche 06:00 UTC, ouverture suivante 00:00 UTC
    assert M.settled("au", at("2027-07-05T06:59:00+00:00")) is None
    assert M.settled("au", at("2027-07-05T23:30:00+00:00")) == date(2027, 7, 5)
    # la règle de l'heure locale ne verrait jamais la séance à 18:15 UTC
    from app.services.sector_performance import settled_evening
    assert settled_evening(at("2026-12-30T18:15:00+00:00"), mic="XASX",
                           tz="Australia/Sydney") is None


def test_the_current_cron_reads_the_asx_every_weekday_of_both_time_regimes() -> None:
    cron = JOBS["sector_markets"].cron
    assert cron == "15 18 * * 0-5"  # dimanche : Tadawul
    for start in ("2027-01-04T00:00:00+00:00", "2027-07-05T00:00:00+00:00"):
        run_at = next_run_after(cron, datetime.fromisoformat(start))
        assert M.settled("au", run_at) == run_at.date()
    # le 28/12/2026, lendemain de Noël reporté, l'ASX est fermée : rien à lire
    run_at = next_run_after(cron, datetime.fromisoformat("2026-12-28T00:00:00+00:00"))
    assert M.settled("au", run_at) is None
