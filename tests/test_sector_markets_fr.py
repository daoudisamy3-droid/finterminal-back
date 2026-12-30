"""P30 étape 2 : secteurs France, calcul sur captures, sur de VRAIES réponses.

Fixtures de `tests/fixtures/p30_sectors/france/`, toutes lues le 2026-12-28 :

- `screener_par_2026-12-28.json` : les onze pages de l'écran Yahoo de la place
  PAR, capturées par `scripts.refresh_sector_markets` après la clôture de Paris,
  réduites aux clés que la capture lit ;
- `screener_par_energy_2026-12-28_1635.json` : la page Énergie lue une heure
  plus tôt le même jour (16:35 UTC, juste après la cloche, cours en retard de
  15 min) — DEUX lectures réelles, seule leur date est posée par le test du
  calcul ;
- `universe_par_2026-12-28.json` : les lignes FinanceDatabase (`PAR.csv`) des
  symboles de l'écran, c'est-à-dire ce que `universe` porte pour eux ;
- `route_fr_2026-12-28.json` : la sortie de la vraie route, montée en process
  sur une base SQLite locale remplie par le script sur ces pages.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import config
from app.db import database as db_module
from app.db.database import Base
from app.db.models import SectorConstituentSnapshot, Universe
from app.routes import discovery as routes
from app.services import sector_markets as M
from app.services.scheduled_refresh import (
    JOBS,
    max_interval_between_runs,
    next_run_after,
)
from scripts import refresh_sector_markets as job

FIX = Path(__file__).resolve().parent / "fixtures" / "p30_sectors" / "france"
P = "/api/v1/markets/sector-performance"
DAY = date(2026, 12, 28)


def _load(name: str) -> dict[str, Any]:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


SCREEN = _load("screener_par_2026-12-28.json")
UNIVERSE = _load("universe_par_2026-12-28.json")["rows"]
CAPTURED_AT = datetime.fromisoformat(SCREEN["captured_at"])


def _pages() -> list[tuple[str, list[dict[str, Any]]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for p in SCREEN["pages"]:
        out.setdefault(p["sector"], []).extend(p["quotes"])
    return list(out.items())


def _rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return M.capture_rows(_pages(), UNIVERSE, session_date=DAY, captured_at=CAPTURED_AT)


# --- La table des secteurs Yahoo ↔ GICS --------------------------------------------


def test_the_screener_sector_table_covers_the_eleven_names_yahoo_declares() -> None:
    from app.services.yahoo_global_screener import live_sectors

    assert set(M.YAHOO_SCREENER_SECTORS) == set(live_sectors())
    assert sorted(M.YAHOO_SCREENER_SECTORS.values()) == sorted(M.GICS_SECTORS)


def test_six_yahoo_names_differ_from_the_gics_name_and_the_table_agrees_with_the_repo() -> None:
    from app.services.benchmark_composition import YAHOO_TO_GICS

    snake = {"Real Estate": "realestate"}
    english = {k: YAHOO_TO_GICS[snake.get(k, k.lower().replace(" ", "_"))]
               for k in M.YAHOO_SCREENER_SECTORS}
    differ = {k for k, v in english.items() if k != v}
    assert differ == {"Basic Materials", "Consumer Cyclical", "Consumer Defensive",
                      "Financial Services", "Healthcare", "Technology"}
    # Le nom GICS anglais du dépôt et notre clé désignent le même secteur.
    key_of = {v.lower().replace(" ", "-"): v for v in english.values()}
    for name, key in M.YAHOO_SCREENER_SECTORS.items():
        assert key_of[key] == english[name]


# --- La règle de rattachement ------------------------------------------------------


def test_stmicroelectronics_counts_for_france_by_its_named_exception() -> None:
    st = UNIVERSE["STMPA.PA"]
    assert st["country"] == "Netherlands" and st["isin"] == "NL0000226223"
    assert M.attachment_reason(st) is None
    rows = {r["symbol"]: r for r in _rows()[0]}
    assert rows["STMPA.PA"]["excluded_reason"] is None
    assert rows["STMPA.PA"]["sector_key"] == "information-technology"


def test_domicile_rule_names_each_exclusion() -> None:
    assert M.attachment_reason(UNIVERSE["TTE.PA"]) is None
    foreign = next(r for r in UNIVERSE.values()
                   if r["country"] not in (None, "France") and r["isin"] not in M.FR_ATTACHMENT_EXCEPTIONS)
    assert M.attachment_reason(foreign) == M.EXCLUDED_FOREIGN
    assert M.attachment_reason({"country": None, "isin": None}) == M.EXCLUDED_DOMICILE_MISSING
    assert M.attachment_reason(None) == M.EXCLUDED_UNKNOWN


def test_the_real_capture_counts_retained_and_excluded_by_reason() -> None:
    rows, report = _rows()
    expected = _load("route_fr_2026-12-28.json")["list"]["attachment"]
    assert report["listed"] == expected["listed"] == len(rows)
    assert report["retained"] == expected["retained"]
    assert {k: report["excluded"].get(k, 0) for k in M.EXCLUSION_REASONS} == expected["excluded"]
    assert sum(report["by_sector"].values()) == report["retained"]
    assert report["listed"] == report["retained"] + sum(report["excluded"].values())
    # Une ligne par société : aucun ISIN deux fois parmi les retenues.
    isins = [r["isin"] for r in rows if r["excluded_reason"] is None and r["isin"]]
    assert len(isins) == len(set(isins))
    assert len({r["symbol"] for r in rows}) == len(rows)


def test_a_duplicate_isin_keeps_the_largest_listing_and_counts_the_other() -> None:
    (sector, quotes), *_ = [p for p in _pages() if p[0] == "Energy"]
    first, second = quotes[0], quotes[1]
    universe = {first["symbol"]: dict(UNIVERSE[first["symbol"]]),
                second["symbol"]: {**UNIVERSE[second["symbol"]],
                                   "isin": UNIVERSE[first["symbol"]]["isin"]}}
    rows, report = M.capture_rows([(sector, [second, first])], universe,
                                  session_date=DAY, captured_at=CAPTURED_AT)
    by = {r["symbol"]: r["excluded_reason"] for r in rows}
    assert by == {first["symbol"]: None, second["symbol"]: M.EXCLUDED_DUPLICATE_ISIN}
    assert report["excluded"] == {M.EXCLUDED_DUPLICATE_ISIN: 1}


def test_a_null_cap_or_price_stays_null_never_zero() -> None:
    rows, report = _rows()
    nocap = [r for r in rows if r["excluded_reason"] is None and r["market_cap"] is None]
    assert len(nocap) == report["retained_without_market_cap"]
    assert all(r["market_cap"] != 0 for r in rows)


# --- Le calcul ---------------------------------------------------------------------


def _energy(name: str) -> dict[str, dict[str, Any]]:
    data = _load(name) if name != "main" else SCREEN
    quotes = [q for p in data["pages"] if p["sector"] == "Energy" for q in p["quotes"]]
    rows, _ = M.capture_rows([("Energy", quotes)], UNIVERSE, session_date=DAY,
                             captured_at=CAPTURED_AT)
    return {r["symbol"]: r for r in rows if r["excluded_reason"] is None}


def test_the_return_is_weighted_by_the_START_capitalisation() -> None:
    start = _energy("screener_par_energy_2026-12-28_1635.json")
    end = _energy("main")
    d0, d1 = DAY - timedelta(days=1), DAY  # dates posées : deux lectures réelles du 28/12
    res = M.weighted_return(list(start.values()), end, start_date=d0, end_date=d1)
    used = [s for s in start.values()
            if s["symbol"] in end and s["market_cap"] is not None and s["price"]]
    manual = (sum(s["market_cap"] * (end[s["symbol"]]["price"] / s["price"] - 1) for s in used)
              / sum(s["market_cap"] for s in used))
    assert res["companies_used"] == len(used) >= 5
    assert res["value"] == pytest.approx(manual, abs=1e-6)
    assert res["value_eur"] == res["value"]  # Paris cote en euros : aucune conversion
    assert res["unavailable_reason"] is None


def test_fewer_than_five_companies_give_no_value() -> None:
    start = list(_energy("main").values())[:4]
    res = M.weighted_return(start, {r["symbol"]: r for r in start},
                            start_date=DAY - timedelta(days=1), end_date=DAY)
    assert res["value"] is None and res["unavailable_reason"] == "sample_too_small"


def test_a_split_announced_in_the_window_excludes_the_company() -> None:
    # ALHPI.PA : regroupement 1 pour 100 annoncé par Yahoo, effectif le 28/12.
    rows = {r["symbol"]: r for r in _rows()[0]}
    events = json.loads(rows["ALHPI.PA"]["split_events"])
    assert events == [{"date": "2026-12-28", "ratio": "1:100"}]
    start = [r for r in rows.values() if r["excluded_reason"] is None][:9] + [rows["ALHPI.PA"]]
    end = {r["symbol"]: r for r in start}
    splits = {"ALHPI.PA": [date.fromisoformat(e["date"]) for e in events]}
    res = M.weighted_return(start, end, start_date=DAY - timedelta(days=1), end_date=DAY,
                            splits=splits)
    assert res["excluded"] == {"split_in_window": 1} and res["companies_used"] == 9


@pytest.mark.parametrize("horizon,expected", [
    ("day", date(2026, 12, 23)), ("week", date(2026, 12, 21)),
    ("month", date(2026, 11, 27)), ("year", None),
])
def test_reference_capture_is_the_last_one_at_or_before_the_bound(horizon, expected) -> None:
    dates = [date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 21),
             date(2026, 12, 22), date(2026, 12, 23), DAY]
    assert M.ref_capture(dates, DAY, horizon) == expected


# --- Le script --------------------------------------------------------------------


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
        maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        async with maker() as s, s.begin():
            for sym, u in UNIVERSE.items():
                s.add(Universe(symbol=sym, name=u["name"], country=u["country"],
                               isin=u["isin"], industry=u["industry"], delisted=False,
                               snapshot_date=DAY, snapshot_date_source="github_commit"))

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _count(factory: Any) -> int:
    async def go() -> int:
        async with factory() as s:
            return (await s.execute(
                select(func.count()).select_from(SectorConstituentSnapshot))).scalar_one()
    return asyncio.run(go())


def test_the_script_reads_the_eleven_sectors_in_sequence_and_writes_idempotently() -> None:
    fetch, asked = _replay()
    factory = _factory()
    slept: list[float] = []

    async def sleep(x: float) -> None:
        slept.append(x)

    _, meta = asyncio.run(job.read_pages(fetch, sleep=sleep))
    assert asked == [(s, 0) for s in M.YAHOO_SCREENER_SECTORS] and meta["calls"] == 11
    assert slept == [job.PAUSE_S] * 10

    code, report = asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=_replay()[0],
                                       session_factory=factory, pause=0))
    assert code == job.EXIT_OK and report["written"] and report["session_date"] == "2026-12-28"
    first = _count(factory)
    assert first == report["listed"]
    asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=_replay()[0],
                        session_factory=factory, pause=0))
    assert _count(factory) == first


def test_no_settled_paris_session_means_nothing_read_nothing_written() -> None:
    fetch, asked = _replay()
    factory = _factory()
    for now in ("2026-12-26T19:00:00+00:00",   # samedi
                "2026-12-28T16:40:00+00:00"):  # moins d'une heure après la cloche
        code, report = asyncio.run(job.run(now=datetime.fromisoformat(now), dry_run=False,
                                           fetch=fetch, session_factory=factory, pause=0))
        assert code == job.EXIT_OK and report["reason"] == "no_settled_session"
    assert asked == [] and _count(factory) == 0


def test_one_unreadable_sector_writes_nothing_and_exits_1() -> None:
    inner, _ = _replay()

    async def fetch(sector: str, offset: int) -> dict[str, Any]:
        if sector == "Utilities":
            return {"kind": "unavailable", "http_status": 429}
        return await inner(sector, offset)

    factory = _factory()
    code, report = asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=fetch,
                                       session_factory=factory, pause=0))
    assert code == job.EXIT_PARTIAL and report["failed_sectors"] == ["Utilities"]
    assert _count(factory) == 0


# --- La route ---------------------------------------------------------------------


def _client(monkeypatch: pytest.MonkeyPatch, factory: Any) -> TestClient:
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def _filled(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    factory = _factory()
    asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=_replay()[0],
                        session_factory=factory, pause=0))
    return _client(monkeypatch, factory)


def test_the_fr_response_is_the_one_served_on_the_capture_day(monkeypatch) -> None:
    expected = _load("route_fr_2026-12-28.json")
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=fr").json() == expected["list"]
    detail = c.get(f"{P}/INFORMATION-TECHNOLOGY?market=fr").json()
    assert detail == expected["detail_information-technology"]


def test_with_one_capture_every_performance_is_absent_with_its_reason(monkeypatch) -> None:
    body = _filled(monkeypatch).get(f"{P}?market=fr").json()
    assert body["source"] == "database" and body["method"] == "calcul"
    assert body["capture_started_on"] == "2026-12-28" and body["captures_count"] == 1
    assert len(body["data"]["sectors"]) == 11 and body["absent"] == []
    for row in body["data"]["sectors"]:
        assert row["method"] == "calcul" and row["currency"] == "EUR"
        for h in row["horizons"].values():
            assert h["value"] is None and h["value_eur"] is None
            assert h["unavailable_reason"] == "capture_too_recent"
            assert h["unavailable_detail"] == "capture commencée le 2026-12-28"


def test_contract_fields_top_company_and_flags(monkeypatch) -> None:
    rows = {r["sector_key"]: r
            for r in _filled(monkeypatch).get(f"{P}?market=fr").json()["data"]["sectors"]}
    energy = rows["energy"]
    assert energy["top_company"]["symbol"] == "TTE.PA" and energy["top_over_half"] is True
    assert rows["industrials"]["top_over_half"] is False
    for r in rows.values():
        assert r["sample_too_small"] is (r["companies_count"] < 5)
        assert r["top_over_half"] is (r["top_company"]["weight"] > 0.5)
        assert 0 < r["top_company"]["weight"] <= 1


def test_the_detail_serves_industries_then_one_line_per_company(monkeypatch) -> None:
    body = _filled(monkeypatch).get(f"{P}/information-technology?market=fr").json()
    data = body["data"]
    assert list(data)[-3:] == ["industry_source", "industries", "companies"]
    assert data["sector"]["sector_key"] == "information-technology"
    syms = [c["symbol"] for c in data["companies"]]
    assert len(syms) == len(set(syms)) == data["sector"]["companies_count"]
    assert "STMPA.PA" in syms
    assert sum(i["companies_count"] for i in data["industries"]) == len(syms)
    weights = [c["weight"] for c in data["companies"] if c["weight"] is not None]
    assert sum(weights) == pytest.approx(1.0, abs=1e-4)
    assert all(c["ticker_route"] == f"/api/v1/ticker/{c['symbol']}/profile"
               for c in data["companies"])


def test_an_unknown_fr_sector_is_refused_before_any_read(monkeypatch) -> None:
    c = _client(monkeypatch, None)
    r = c.get(f"{P}/XLK?market=fr")
    assert r.status_code == 422 and r.json()["detail"]["error"] == "unknown_sector"
    assert r.json()["detail"]["valid_symbols"] == list(M.GICS_SECTORS)


def test_no_database_and_no_capture_are_named_never_zero(monkeypatch) -> None:
    body = _client(monkeypatch, None).get(f"{P}?market=fr").json()
    assert body["source"] == "none" and body["unavailable_reason"] == "store_unreachable"
    assert body["data"] is None and body["market"] == "fr"
    empty = _client(monkeypatch, _factory()).get(f"{P}?market=fr").json()
    assert empty["unavailable_reason"] == "no_capture_yet" and empty["data"] is None


def test_fr_payloads_stay_under_the_mcp_ceiling_and_carry_no_judgement() -> None:
    expected = _load("route_fr_2026-12-28.json")
    for body in expected.values():
        text = json.dumps(body, ensure_ascii=False)
        assert len(text.encode()) < 204_800
        for word in ("meilleur", "pire", "surperform", "sous-perform", "acheter", "vendre"):
            assert word not in text.lower()


def test_the_mcp_tools_take_fr() -> None:
    import inspect

    from app import mcp_tools_data

    src = inspect.getsource(mcp_tools_data)
    for tool in ("async def markets_sector_performance(", "async def markets_sector_detail("):
        start = src.index(tool)
        assert '"us", "world", "europe", "fr"' in src[start:src.index('"""', start)]
    start = src.index("async def markets_sector_detail(")
    block = src[start:src.index('"""', start)]
    assert all(f'"{k}"' in block for k in M.GICS_SECTORS)


# --- Planification et âge ----------------------------------------------------------


def test_the_job_is_planned_aged_and_watched() -> None:
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["sector_markets"]
    assert j.scheduled and j.steps == (("scripts.refresh_sector_markets",),)
    assert _FRESHNESS_SOURCES[j.dataset] is SectorConstituentSnapshot.session_date
    assert _SNAPSHOT_COLUMNS[j.dataset] is SectorConstituentSnapshot.session_date
    cadence = max_interval_between_runs(j.cron)
    assert cadence == timedelta(days=2)  # vendredi -> dimanche (Tadawul), depuis le 30/12
    assert j.min_interval_days < cadence.days < config.FRESHNESS_MAX_AGE_DAYS[j.dataset]
    assert len({x.lock_key for x in JOBS.values()}) == len(JOBS)


def test_the_cron_runs_an_hour_after_the_paris_bell_in_both_time_regimes() -> None:
    cron = JOBS["sector_markets"].cron
    for start in ("2026-12-28T00:00:00+00:00", "2027-07-05T00:00:00+00:00"):
        run_at = next_run_after(cron, datetime.fromisoformat(start))
        assert M.settled("fr", run_at) == run_at.date()


def test_no_other_scheduled_job_fires_at_the_same_minute() -> None:
    def fires(cron: str) -> set[datetime]:
        out, moment = set(), datetime(2026, 12, 28, tzinfo=UTC)
        end = moment + timedelta(days=366)
        while (moment := next_run_after(cron, moment)) is not None and moment <= end:
            out.add(moment)
        return out

    ours = fires(JOBS["sector_markets"].cron)
    for other in JOBS.values():
        if other.scheduled and other.name != "sector_markets":
            assert not ours & fires(other.cron), other.name


def test_the_table_is_born_by_create_all() -> None:
    assert "sector_constituent_snapshot" in Base.metadata.tables
