"""P30 étape 2, Arabie saoudite : le calcul des autres places étendu à Tadawul, sur de VRAIES réponses.

Fixtures de `tests/fixtures/p30_sectors/saudi_arabia/`, toutes lues le 2026-12-30 :

- `screener_sau_2026-12-30.json` : les onze pages de l'écran Yahoo de la place
  SAU (onze secteurs, 373 lignes, aucune au-delà de 250), lues par
  `refresh_sector_markets.run(dry_run=True, market="sa")` le 30/12 à 15:05 UTC,
  réduites aux clés que la capture lit (`corporateActions` réduites aux
  divisions) ;
- `universe_sau_2026-12-30.json` : la table `universe` de production lue en
  lecture seule juste après, réduite aux symboles de l'écran (369 connus) ;
- `route_sa_2026-12-30.json` : la sortie de la vraie route sur une base SQLite
  locale remplie par la capture de ces pages (liste, Énergie, et la page de
  l'Industrie que sert l'outil MCP).

La séance de Tadawul du mercredi 30/12 est close depuis 12:00 UTC (15:00 heure
de Riyad) ; la capture de 15:05 UTC la lit sur l'heure de la place.
"""

from __future__ import annotations

import asyncio
import json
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
FIX = ROOT / "saudi_arabia"
P = "/api/v1/markets/sector-performance"
SESSION = date(2026, 12, 30)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


SCREEN = _load(FIX / "screener_sau_2026-12-30.json")
UNIVERSE = _load(FIX / "universe_sau_2026-12-30.json")["rows"]
EXPECTED = _load(FIX / "route_sa_2026-12-30.json")
CAPTURED_AT = datetime.fromisoformat(SCREEN["captured_at"])


def _pages() -> list[tuple[str, list[dict[str, Any]]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for p in SCREEN["pages"]:
        out.setdefault(p["sector"], []).extend(p["quotes"])
    return list(out.items())


def _rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return M.capture_rows(_pages(), UNIVERSE, session_date=SESSION,
                          captured_at=CAPTURED_AT, market="sa")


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


def _code(symbol: str) -> int:
    return int(symbol.split(".")[0])


# --- L'écran : une page par secteur, sans coupe ------------------------------------


def test_tadawul_is_read_whole_in_eleven_pages_without_a_cap_threshold() -> None:
    totals = {p["sector"]: p["total"] for p in SCREEN["pages"]}
    assert sum(totals.values()) == 373
    assert SCREEN["calls"] == len(SCREEN["pages"]) == 11
    assert max(totals.values()) < 250
    for sector, quotes in _pages():
        assert len(quotes) == totals[sector], sector
        assert {q["exchange"] for q in quotes} == {"SAU"}


# --- La règle de rattachement, mesurée sur Tadawul --------------------------------


def test_the_real_tadawul_capture_counts_each_exclusion_reason() -> None:
    rows, report = _rows()
    assert report["venue"] == "SAU" and report["listed"] == len(rows) == 373
    assert report["retained"] == 366
    assert report["excluded"] == {M.EXCLUDED_UNKNOWN: 4, M.EXCLUDED_FOREIGN: 1,
                                  M.EXCLUDED_CURRENCY_NOT_LOCAL: 2}
    assert report["attached"] == {M.ATTACHED_BY_ISIN: 0, "named_exception": 1}
    assert report["retained_without_price"] == 0
    assert report["retained_without_market_cap"] == 0
    assert report["listed"] == report["retained"] + sum(report["excluded"].values())
    assert report["market_cap_above_line_shares"] == {"2380.SR": 1.315}
    assert report["by_sector"] == {
        "materials": 53, "communication-services": 10, "energy": 8, "financials": 47,
        "industrials": 60, "information-technology": 16, "consumer-staples": 47,
        "real-estate": 40, "utilities": 5, "health-care": 32,
        "consumer-discretionary": 48}
    served = EXPECTED["list"]["attachment"]["excluded"]
    assert served == {k: report["excluded"].get(k, 0) for k in M.SA_EXCLUSION_REASONS}


def test_takween_is_a_named_exception_and_americana_stays_foreign() -> None:
    by = _by_symbol()
    takween = by["1201.SR"]
    # FinanceDatabase lui donne Taiwan ; ISIN saoudien, cotée à Tadawul seulement
    assert UNIVERSE["1201.SR"]["country"] == "Taiwan"
    assert takween["isin"] == "SA130G50IOH8" and takween["excluded_reason"] is None
    assert "SA130G50IOH8" in M.SA_ATTACHMENT_EXCEPTIONS
    americana = by["6015.SR"]  # Abou Dhabi, double cotation ADX / Tadawul
    assert americana["domicile"] == "United Arab Emirates"
    assert americana["excluded_reason"] == M.EXCLUDED_FOREIGN


def test_lines_without_a_served_currency_are_excluded_and_counted() -> None:
    by = _by_symbol()
    for symbol in ("6022.SR", "4328.SR"):  # Armah Sports, Ladun : devise absente
        assert by[symbol]["excluded_reason"] == M.EXCLUDED_CURRENCY_NOT_LOCAL, symbol
    rows = [r for r in _rows()[0] if r["excluded_reason"] is None]
    assert {r["currency"] for r in rows} == {"SAR"}
    assert {r["market_cap_unit"] for r in rows} == {"SAR"}


def test_nomu_is_counted_with_the_main_market_because_nothing_tells_them_apart() -> None:
    quotes = [q for _, qs in _pages() for q in qs]
    # Yahoo sert les deux marchés sous la même place ; `universe` n'a pas de segment
    assert {q["exchange"] for q in quotes} == {"SAU"}
    assert "Nomu" in M.COUNTRY["sa"]["attachment_rule"]
    retained = [r for r in _rows()[0] if r["excluded_reason"] is None]
    nomu = [r for r in retained if 9500 <= _code(r["symbol"]) <= 9699]
    assert len(nomu) == 100
    share = sum(r["market_cap"] for r in nomu) / sum(r["market_cap"] for r in retained)
    assert share < 0.005  # 0,3 % de la capitalisation retenue


# --- La route ----------------------------------------------------------------------


def test_the_sa_response_is_the_one_served_on_the_capture_day(monkeypatch) -> None:
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=sa").json() == EXPECTED["list"]
    assert c.get(f"{P}/energy?market=sa").json() == EXPECTED["detail_energy"]
    page = c.get(f"{P}/industrials?market=sa&companies_limit=250").json()
    assert page == EXPECTED["detail_industrials_page"]


def test_the_root_names_tadawul_its_calendar_and_the_missing_fx(monkeypatch) -> None:
    body = _filled(monkeypatch).get(f"{P}?market=SA").json()
    assert (body["market"], body["market_label"], body["calendar_mic"], body["venue"]) == (
        "sa", "Arabie saoudite", "XSAU", "SAU")
    assert body["classification"] == "GICS" and body["method"] == "calcul"
    data = body["data"]
    assert data["currency"] == "SAR" and "riyals" in data["currency_note"]
    assert data["fx_convention"]["source"] is None
    assert data["fx_convention"]["unavailable_reason"] == M.FX_NOT_PUBLISHED
    assert body["absent"] == [] and len(data["sectors"]) == 11


def test_each_sector_names_its_first_company_and_aramco_is_flagged(monkeypatch) -> None:
    rows = {r["sector_key"]: r
            for r in _filled(monkeypatch).get(f"{P}?market=sa").json()["data"]["sectors"]}
    tops = {k: (r["companies_count"], r["top_company"]["symbol"],
                round(r["top_company"]["weight"], 3)) for k, r in rows.items()}
    assert tops == {
        "materials": (53, "1211.SR", 0.411),
        "communication-services": (10, "7010.SR", 0.696),
        "energy": (8, "2222.SR", 0.988),
        "financials": (47, "1120.SR", 0.345),
        "industrials": (60, "4280.SR", 0.26),
        "information-technology": (16, "7203.SR", 0.747),
        "consumer-staples": (47, "2280.SR", 0.405),
        "real-estate": (40, "4325.SR", 0.229),
        "utilities": (5, "2082.SR", 0.612),
        "health-care": (32, "4013.SR", 0.479),
        "consumer-discretionary": (48, "4250.SR", 0.19),
    }
    assert sorted(k for k, r in rows.items() if r["top_over_half"]) == [
        "communication-services", "energy", "information-technology", "utilities"]
    # cinq sociétés aux Services aux collectivités : le seuil est atteint, pas franchi
    assert not any(r["sample_too_small"] for r in rows.values())


def test_no_capture_yet_for_saudi_arabia_is_named(monkeypatch) -> None:
    body = _client(monkeypatch, _factory()).get(f"{P}?market=sa").json()
    assert body["unavailable_reason"] == "no_capture_yet" and body["data"] is None
    assert body["market"] == "sa" and body["venue"] == "SAU"


def test_others_are_unchanged_when_tadawul_shares_the_table(monkeypatch) -> None:
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=au").json()["unavailable_reason"] == "no_capture_yet"
    assert c.get(f"{P}?market=sa").json() == EXPECTED["list"]
    assert M.COUNTRY["au"]["fx"]["series"] == "EXR.D.AUD.EUR.SP00.A"


# --- La performance en riyals, et l'euro absent avec sa raison --------------------


def _two_captures(move: float) -> tuple[list[date], dict[date, list[dict[str, Any]]]]:
    rows = [r for r in _rows()[0] if r["excluded_reason"] is None]
    d0 = date(2026, 12, 22)
    start = [{**r, "session_date": d0} for r in rows]
    end = [{**r, "price": None if r["price"] is None else r["price"] * (1 + move)}
           for r in rows]
    return [d0, SESSION], {d0: start, SESSION: end}


def test_the_riyal_value_is_served_and_the_eur_value_is_absent_with_its_reason() -> None:
    dates, by_date = _two_captures(0.02)
    # même si on lui tendait des taux, aucun n'est appliqué au riyal
    for fx in (None, {"2026-12-22": 4.0, "2026-12-30": 4.1}):
        body = M.build_country("sa", dates, by_date, fx=fx)
        week = next(s for s in body["data"]["sectors"]
                    if s["sector_key"] == "energy")["horizons"]["week"]
        assert week["ref_date"] == "2026-12-22" and week["value"] == pytest.approx(0.02)
        assert week["value_eur"] is None and week["fx"] is None
        assert week["value_eur_unavailable_reason"] == "fx_not_published"


def test_the_route_never_asks_the_ecb_for_the_riyal(monkeypatch) -> None:
    asked: list[str] = []

    class Ecb:
        async def get_reference_rates(self, currency: str, *_: Any) -> dict[str, float]:
            asked.append(currency)
            return {}

    request = type("R", (), {"app": type("A", (), {"state": type("S", (), {"ecb": Ecb()})()})()})()
    dates, by_date = _two_captures(0.0)
    got = asyncio.run(routes._country_fx(request, "sa", (dates, by_date, {})))
    assert got is None and asked == []


def test_sa_payloads_stay_under_the_mcp_ceiling_and_carry_no_judgement() -> None:
    for body in EXPECTED.values():
        text = json.dumps(body, ensure_ascii=False)
        assert len(text.encode()) < 204_800
        for word in ("meilleur", "pire", "surperform", "sous-perform", "acheter", "vendre"):
            assert not re.search(rf"\b{word}", text.lower()), word


def test_the_mcp_tools_take_sa_and_page_the_companies() -> None:
    import inspect

    from app import mcp_tools_data

    src = inspect.getsource(mcp_tools_data)
    for tool in ("async def markets_sector_performance(", "async def markets_sector_detail("):
        start = src.index(tool)
        assert '"us", "world", "europe", "fr", "de", "uk", "jp", "au", "sa"' in src[
            start:src.index('"""', start)]
    start = src.index("async def markets_sector_detail(")
    body = src[start:src.index("async def markets_index_detail(")]
    assert 'market in ("fr", "de", "uk", "jp", "au", "sa")' in body


# --- Le script : la sixième place du même job --------------------------------------


def test_tadawul_is_read_in_eleven_sequential_calls_and_written() -> None:
    fetch, asked = _replay()
    factory = _factory()
    code, report = asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=fetch,
                                       session_factory=factory, pause=0, market="sa"))
    assert code == job.EXIT_OK and report["market"] == "sa" and report["written"]
    assert report["calls"] == 11 and report["session_date"] == "2026-12-30"
    assert len(asked) == 11 and {o for _, o in asked} == {0}
    assert job.MARKETS == ("fr", "de", "uk", "jp", "au", "sa")


def test_the_tadawul_session_is_read_on_riyadh_time_sunday_to_thursday() -> None:
    at = datetime.fromisoformat
    # cloche 12:00 UTC (15:00 Riyad), règle d'une heure
    assert M.settled("sa", at("2026-12-30T12:59:00+00:00")) is None
    assert M.settled("sa", at("2026-12-30T13:01:00+00:00")) == SESSION
    assert M.settled("sa", at("2026-12-30T18:15:00+00:00")) == SESSION
    assert M.settled("sa", at("2027-01-03T18:15:00+00:00")) == date(2027, 1, 3)  # dimanche
    assert M.settled("sa", at("2027-01-01T18:15:00+00:00")) is None  # vendredi
    assert M.settled("sa", at("2027-01-02T18:15:00+00:00")) is None  # samedi


def test_the_cron_reads_every_tadawul_session_and_sunday_reads_no_other_place() -> None:
    cron = JOBS["sector_markets"].cron
    assert cron == "15 18 * * 0-5"
    import exchange_calendars as xcals

    cal = xcals.get_calendar("XSAU")
    sessions = [s.date() for s in cal.sessions_in_range("2027-01-03", "2027-02-28")]
    run_at = next_run_after(cron, datetime.fromisoformat("2027-01-02T19:00:00+00:00"))
    seen: list[date] = []
    while run_at.date() <= date(2027, 2, 28):
        if (d := M.settled("sa", run_at)) is not None:
            seen.append(d)
        run_at = next_run_after(cron, run_at)
    assert seen == sessions  # chaque séance, dimanche compris, une fois
    sunday = datetime.fromisoformat("2027-01-03T18:15:00+00:00")
    for market in ("fr", "de", "uk", "jp", "au"):
        assert M.settled(market, sunday) is None, market


def test_the_sunday_run_reads_tadawul_only() -> None:
    sunday = datetime.fromisoformat("2027-01-03T18:15:00+00:00")
    fetch, asked = _replay()
    factory = _factory()
    code, reports = asyncio.run(job.run_all(now=sunday, dry_run=True, pause=0,
                                            fetch={"sa": fetch}, session_factory=factory))
    assert code == job.EXIT_OK
    assert {m: r.get("reason") for m, r in reports.items() if m != "sa"} == {
        m: "no_settled_session" for m in ("fr", "de", "uk", "jp", "au")}
    assert reports["sa"]["session_date"] == "2027-01-03" and len(asked) == 11
