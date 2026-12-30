"""P30 étape 2, Royaume-Uni : le calcul France et Allemagne étendu à Londres, sur de VRAIES réponses.

Fixtures de `tests/fixtures/p30_sectors/united_kingdom/`, toutes lues le 2026-12-28 :

- `screener_lse_2026-12-28.json` : les douze pages de l'écran Yahoo de la place
  LSE (onze secteurs, la finance en deux pages), lues par
  `refresh_sector_markets.yahoo_fetch` le 28/12 à 19:24 UTC, réduites aux clés
  que la capture lit (`shortName` gardé seulement sans `longName`) ;
- `universe_lse_2026-12-28.json` : ce que `universe` porte en production pour
  ces symboles — FinanceDatabase `LSE.csv` aux deux commits ingérés (02/08 et
  17/11), recoupé avec le screener de production (2 876 lignes LSE vivantes) ;
- `route_uk_2026-12-28.json` : la sortie de la vraie route sur une base SQLite
  locale remplie par la capture de ces pages (liste, Matériaux, Santé).

**Londres était fermée le 28/12/2026** (lundi, jour férié qui remplace le
lendemain de Noël) : la dernière séance est le 24/12 (demi-séance), et c'est
la séance des lignes écrites ici. Le job, lui, n'écrit rien un jour fermé.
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
FIX = ROOT / "united_kingdom"
P = "/api/v1/markets/sector-performance"
SESSION = date(2026, 12, 24)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


SCREEN = _load(FIX / "screener_lse_2026-12-28.json")
UNIVERSE = _load(FIX / "universe_lse_2026-12-28.json")["rows"]
EXPECTED = _load(FIX / "route_uk_2026-12-28.json")
CAPTURED_AT = datetime.fromisoformat(SCREEN["captured_at"])
FR_EXPECTED = _load(ROOT / "france" / "route_fr_2026-12-28.json")
DE_EXPECTED = _load(ROOT / "germany" / "route_de_2026-12-28.json")


def _pages() -> list[tuple[str, list[dict[str, Any]]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for p in SCREEN["pages"]:
        out.setdefault(p["sector"], []).extend(p["quotes"])
    return list(out.items())


def _rows(universe: dict[str, dict[str, Any]] | None = None
          ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return M.capture_rows(_pages(), UNIVERSE if universe is None else universe,
                          session_date=SESSION, captured_at=CAPTURED_AT, market="uk")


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


# --- La règle de rattachement, mesurée sur Londres ---------------------------------


def test_the_real_london_capture_counts_each_exclusion_reason() -> None:
    rows, report = _rows()
    assert report["venue"] == "LSE" and report["listed"] == len(rows) == 1415
    # 919 britanniques + 54 de Jersey, Guernesey et l'île de Man (décision du 28/12)
    # Fixture lue AVANT le contrôle de double cotation, sans `sharesOutstanding` :
    # Rio Tinto plc (RIO.L) n'a pas son propre nombre d'actions, elle est écartée
    # (`group_market_cap`) au lieu de peser la capitalisation du groupe.
    assert report["retained"] == 973
    assert report["attached"] == {M.ATTACHED_BY_ISIN: 0, "named_exception": 0,
                                  M.ATTACHED_CROWN: 54}
    assert report["excluded"] == {M.EXCLUDED_FOREIGN: 236, M.EXCLUDED_UNKNOWN: 183,
                                  M.EXCLUDED_CURRENCY_NOT_LOCAL: 18,
                                  M.EXCLUDED_DUPLICATE_ISIN: 1,
                                  M.EXCLUDED_SHARE_CLASS: 3,
                                  M.EXCLUDED_GROUP_MARKET_CAP: 1}
    assert report["retained_without_price"] == 0
    assert report["retained_without_market_cap"] == 4
    assert report["listed"] == report["retained"] + sum(report["excluded"].values())
    assert report["repeated_symbols"] == []
    served = EXPECTED["list"]["attachment"]["excluded"]
    assert served == {k: report["excluded"].get(k, 0) for k in M.UK_EXCLUSION_REASONS}


def test_prices_are_in_pence_and_capitalisations_in_pounds() -> None:
    retained = [r for r in _rows()[0] if r["excluded_reason"] is None]
    assert {r["currency"] for r in retained} == {"GBp", "GBP"}
    assert sum(r["currency"] == "GBP" for r in retained) == 2
    assert {r["market_cap_unit"] for r in retained} == {"GBP"}
    shel = next(r for r in retained if r["symbol"] == "SHEL.L")
    assert (shel["price_unit"], shel["market_cap_unit"]) == ("GBp", "GBP")
    for row in EXPECTED["list"]["data"]["sectors"]:
        assert row["market_cap_unit"] == row["currency"] == "GBP"


def test_a_uk_company_quoted_in_dollars_or_euros_is_excluded_and_counted() -> None:
    by = {r["symbol"]: r for r in _rows()[0]}
    # Compass et IHG : Yahoo ne sert à Londres QUE leur ligne en dollars (36,50 et
    # 171,95 USD, capitalisation en USD), aucune ligne en pence sur l'écran.
    for sym in ("CPG.L", "IHG.L", "BCG.L", "MTLN.L"):
        assert by[sym]["domicile"] == "United Kingdom", sym
        assert by[sym]["excluded_reason"] == M.EXCLUDED_CURRENCY_NOT_LOCAL, sym
    quotes = [q for _, qs in _pages() for q in qs]
    for name in ("Compass Group PLC", "InterContinental Hotels Group PLC"):
        assert {q["currency"] for q in quotes if q.get("longName") == name} == {"USD"}
    # Diageo : la ligne en pence est gardée, la ligne en dollars (même ISIN) est
    # un doublon, pas une société écartée pour sa devise
    assert by["DGE.L"]["excluded_reason"] is None and by["DGE.L"]["currency"] == "GBp"
    assert by["DGED.L"]["isin"] == by["DGE.L"]["isin"]
    assert by["DGED.L"]["excluded_reason"] == M.EXCLUDED_DUPLICATE_ISIN
    # une cotation étrangère en dollars reste comptée comme étrangère
    assert by["0RIH.L"]["excluded_reason"] in (M.EXCLUDED_FOREIGN, M.EXCLUDED_UNKNOWN)


def test_no_iob_line_on_the_lse_screen_and_the_marks_are_tested() -> None:
    quotes = [q for _, qs in _pages() for q in qs]
    assert {q["exchange"] for q in quotes} == {"LSE"}
    assert not any(q["symbol"].endswith(".IL") for q in quotes)
    assert _rows()[1]["excluded"].get(M.EXCLUDED_IOB, 0) == 0
    assert M.is_iob({"symbol": "SMSN.IL"}, None)
    assert M.is_iob({"symbol": "X.L", "exchange": "IOB"}, None)
    assert M.is_iob({"symbol": "X.L"}, {"exchange": "IOB"})
    assert not M.is_iob({"symbol": "SHEL.L", "exchange": "LSE"}, {"exchange": "LSE"})
    # une ligne IOB est écartée sous SON motif, même d'un domicile britannique
    shel = next(q for q in quotes if q["symbol"] == "SHEL.L")
    rows, _ = M.capture_rows([("Energy", [{**shel, "exchange": "IOB"}])], UNIVERSE,
                             session_date=SESSION, captured_at=CAPTURED_AT, market="uk")
    assert rows[0]["excluded_reason"] == M.EXCLUDED_IOB


def test_crown_dependencies_count_for_the_uk_but_keep_the_currency_rule() -> None:
    rows = _rows()[0]
    crown = [r for r in rows if r["domicile"] in M.CROWN_DEPENDENCIES]
    assert {d: sum(r["domicile"] == d for r in crown) for d in M.CROWN_DEPENDENCIES} == {
        "Jersey": 25, "Guernsey": 27, "Isle of Man": 11}
    kept = [r for r in crown if r["excluded_reason"] is None]
    assert len(kept) == 54  # Jersey 22, Guernesey 21, île de Man 11
    assert all(r["currency"] in ("GBp", "GBP") for r in kept)
    # Une ligne en dollars ou en euros reste écartée pour sa devise : 3 + 6.
    left = [r for r in crown if r["excluded_reason"] is not None]
    assert len(left) == 9
    assert all(r["excluded_reason"] == M.EXCLUDED_CURRENCY_NOT_LOCAL for r in left)
    assert all(r["currency"] not in ("GBp", "GBP") for r in left)
    # La lecture d'avant (domicile remplacé par le Royaume-Uni) donne le même compte.
    alt = {s: ({**u, "country": M.UK_DOMICILE} if u.get("country") in M.CROWN_DEPENDENCIES
               else u) for s, u in UNIVERSE.items()}
    assert _rows(alt)[1]["retained"] == _rows()[1]["retained"] == 973


def test_a_crown_isin_counts_only_when_the_domicile_is_absent() -> None:
    jersey = next(u for u in UNIVERSE.values() if u.get("country") == "Jersey")
    assert jersey["isin"][:2] == "JE"
    assert M.attachment_reason(jersey, "uk") is None
    assert M.attachment_reason({**jersey, "country": None}, "uk") is None
    for prefix in ("GG", "IM"):
        assert M.attachment_reason({**jersey, "country": None,
                                    "isin": prefix + jersey["isin"][2:]}, "uk") is None
    assert M.attachment_reason({**jersey, "country": "Ireland"}, "uk") == M.EXCLUDED_FOREIGN
    assert M.attachment_reason({**jersey, "country": None, "isin": "IE" + jersey["isin"][2:]},
                               "uk") == M.EXCLUDED_DOMICILE_MISSING
    # Hors de Londres, Jersey reste un domicile étranger.
    assert M.attachment_reason(jersey, "de") == M.EXCLUDED_FOREIGN
    assert M.attachment_reason(jersey, "fr") == M.EXCLUDED_FOREIGN


# --- La route ----------------------------------------------------------------------


def test_the_uk_response_is_the_one_served_on_the_capture_day(monkeypatch) -> None:
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=uk").json() == EXPECTED["list"]
    for key in ("materials", "health-care"):
        assert c.get(f"{P}/{key}?market=uk").json() == EXPECTED[f"detail_{key}"]


def test_the_root_names_london_its_calendar_and_the_fx_convention(monkeypatch) -> None:
    body = _filled(monkeypatch).get(f"{P}?market=UK").json()
    assert (body["market"], body["market_label"], body["calendar_mic"], body["venue"]) == (
        "uk", "Royaume-Uni", "XLON", "LSE")
    assert body["classification"] == "GICS" and body["method"] == "calcul"
    data = body["data"]
    assert data["currency"] == "GBP" and "pence" in data["currency_note"]
    assert data["fx_convention"]["source"] == "ecb_reference_rate"
    assert data["fx_convention"]["series"] == "EXR.D.GBP.EUR.SP00.A"
    assert body["absent"] == [] and len(data["sectors"]) == 11
    for row in data["sectors"]:
        for h in row["horizons"].values():
            assert h["value"] is None and h["value_eur"] is None
            assert h["unavailable_reason"] == "capture_too_recent"


def test_shell_and_astrazeneca_weigh_over_half_of_their_sector(monkeypatch) -> None:
    rows = {r["sector_key"]: r
            for r in _filled(monkeypatch).get(f"{P}?market=uk").json()["data"]["sectors"]}
    for key, sym in (("materials", "AAL.L"), ("energy", "SHEL.L"), ("health-care", "AZN.L")):
        assert rows[key]["top_company"]["symbol"] == sym
        assert rows[key]["top_over_half"] is (rows[key]["top_company"]["weight"] > 0.5)
    assert rows["energy"]["top_over_half"] and rows["health-care"]["top_over_half"]
    # RIO.L, ~50 % avec la capitalisation du groupe, est écartée sur cette
    # fixture sans nombre d'actions (`group_market_cap`) : Anglo American en tête.
    assert round(rows["materials"]["top_company"]["weight"], 2) == 0.34
    assert all(not r["sample_too_small"] for r in rows.values())


def test_others_are_unchanged_when_london_shares_the_table(monkeypatch) -> None:
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=fr").json()["unavailable_reason"] == "no_capture_yet"
    assert c.get(f"{P}?market=uk").json() == EXPECTED["list"]
    assert M.COUNTRY["fr"].get("fx") is None and M.COUNTRY["de"].get("fx") is None
    assert "value_eur_unavailable_reason" not in json.dumps(FR_EXPECTED)
    assert "value_eur_unavailable_reason" not in json.dumps(DE_EXPECTED)


def test_no_capture_yet_for_the_uk_is_named(monkeypatch) -> None:
    body = _client(monkeypatch, _factory()).get(f"{P}?market=uk").json()
    assert body["unavailable_reason"] == "no_capture_yet" and body["data"] is None
    assert body["market"] == "uk" and body["venue"] == "LSE"
    r = _client(monkeypatch, None).get(f"{P}/RIO.L?market=uk")
    assert r.status_code == 422 and r.json()["detail"]["error"] == "unknown_sector"


# --- La performance en livres et en euros ------------------------------------------


def _two_captures(move: float) -> tuple[list[date], dict[date, list[dict[str, Any]]]]:
    rows = [r for r in _rows()[0] if r["excluded_reason"] is None]
    d0 = date(2026, 12, 17)
    start = [{**r, "session_date": d0} for r in rows]
    end = [{**r, "price": None if r["price"] is None else r["price"] * (1 + move)}
           for r in rows]
    return [d0, SESSION], {d0: start, SESSION: end}


def test_pence_and_pounds_cancel_out_in_a_return() -> None:
    dates, by_date = _two_captures(0.02)
    body = M.build_country("uk", dates, by_date)
    energy = next(s for s in body["data"]["sectors"] if s["sector_key"] == "energy")
    week = energy["horizons"]["week"]
    assert week["ref_date"] == "2026-12-17" and week["value"] == pytest.approx(0.02)
    # aucun fixing fourni : la valeur en euros est absente, avec sa raison
    assert week["value_eur"] is None and week["value_eur_unavailable_reason"] == "fx_unavailable"


def test_the_eur_value_uses_the_ecb_fixing_at_start_and_at_end() -> None:
    dates, by_date = _two_captures(0.02)
    # EXR.D.GBP.EUR.SP00.A : livres pour un euro ; la livre s'apprécie de 1 %.
    fx = {"2026-12-16": 0.84, "2026-12-17": 0.8484, "2026-12-23": 0.83, "2026-12-24": 0.84}
    body = M.build_country("uk", dates, by_date, fx=fx)
    week = next(s for s in body["data"]["sectors"]
                if s["sector_key"] == "energy")["horizons"]["week"]
    assert week["fx"]["start_date"] == "2026-12-17" and week["fx"]["end_date"] == "2026-12-24"
    assert week["value_eur"] == pytest.approx(1.02 * 0.8484 / 0.84 - 1, abs=1e-6)
    assert week["value_eur_unavailable_reason"] is None


def test_a_stale_or_missing_fixing_gives_no_eur_value() -> None:
    assert M.fx_rate_on({"2026-12-10": 0.84}, date(2026, 12, 24)) is None
    assert M.fx_rate_on({"2026-12-25": 0.84}, date(2026, 12, 24)) is None  # jamais après
    assert M.fx_rate_on({"2026-12-21": 0.84, "2026-12-23": 0.85}, date(2026, 12, 24)) == (
        date(2026, 12, 23), 0.85)


def test_a_line_that_changes_unit_is_excluded_not_rescaled() -> None:
    dates, by_date = _two_captures(0.0)
    d0 = dates[0]
    by_date[d0] = [{**r, "price_unit": "GBP", "price": (r["price"] or 0) / 100}
                   if r["symbol"] == "SHEL.L" else r for r in by_date[d0]]
    energy = next(s for s in M.build_country("uk", dates, by_date)["data"]["sectors"]
                  if s["sector_key"] == "energy")
    assert energy["horizons"]["week"]["excluded"] == {"price_unit_changed": 1}


def test_uk_payloads_stay_under_the_mcp_ceiling_and_carry_no_judgement() -> None:
    for body in EXPECTED.values():
        text = json.dumps(body, ensure_ascii=False)
        assert len(text.encode()) < 204_800
        # mot entier : « Empire Metals » est une société de la liste, pas un jugement
        for word in ("meilleur", "pire", "surperform", "sous-perform", "acheter", "vendre"):
            assert not re.search(rf"\b{word}", text.lower()), word


def test_the_mcp_tools_take_uk() -> None:
    import inspect

    from app import mcp_tools_data

    src = inspect.getsource(mcp_tools_data)
    for tool in ("async def markets_sector_performance(", "async def markets_sector_detail("):
        start = src.index(tool)
        assert '"us", "world", "europe", "fr", "de", "uk"' in src[start:src.index('"""', start)]


# --- Le script : la troisième place du même job ------------------------------------


def test_london_is_read_in_twelve_sequential_calls_on_an_open_day() -> None:
    fetch, asked = _replay()
    factory = _factory()
    now = datetime.fromisoformat("2026-12-29T18:15:00+00:00")
    code, report = asyncio.run(job.run(now=now, dry_run=True, fetch=fetch,
                                       session_factory=factory, pause=0, market="uk"))
    assert code == job.EXIT_OK and report["market"] == "uk" and not report["written"]
    assert report["calls"] == 12 and asked[5:7] == [("Financial Services", 0),
                                                    ("Financial Services", 250)]
    assert report["session_date"] == "2026-12-29"


def test_the_capture_day_was_a_london_holiday_and_nothing_is_read() -> None:
    fetch, asked = _replay()
    code, report = asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=fetch,
                                       session_factory=_factory(), pause=0, market="uk"))
    assert code == job.EXIT_OK and report["reason"] == "no_settled_session" and asked == []


def test_the_cron_runs_an_hour_after_the_london_bell_in_both_time_regimes() -> None:
    cron = JOBS["sector_markets"].cron
    for start in ("2026-12-29T00:00:00+00:00", "2027-07-05T00:00:00+00:00"):
        run_at = next_run_after(cron, datetime.fromisoformat(start))
        assert M.settled("uk", run_at) == run_at.date()


# --- La règle de cotation d'origine : mesurée, pas appliquée à Londres -------------


def test_the_primary_listing_rule_is_measured_not_applied_in_london() -> None:
    listing_rows = _load(FIX / "listings_lse_2026-12-28.json")["rows"]
    cand = {s: u for s, u in UNIVERSE.items()
            if M.attachment_reason(u, "uk") == M.EXCLUDED_FOREIGN}
    listings = M.listings_for(cand, listing_rows)
    rows, report = M.capture_rows(_pages(), UNIVERSE, session_date=SESSION,
                                  captured_at=CAPTURED_AT, market="uk", listings=listings)
    assert report["retained"] == 973
    assert M.EXCLUDED_ATTACHED_PRIMARY not in report["attached"]
    would = M.primary_listing_candidates(rows, UNIVERSE, listings, "uk")
    # 111 avant le 28/12, dont 28 de Jersey, Guernesey et l'île de Man : comptées
    # désormais au Royaume-Uni, elles ne sont plus candidates.
    assert len(would) == 83
    assert not [r for r in would if r["domicile"] in M.CROWN_DEPENDENCIES]
    assert "CAN.L" in {r["symbol"] for r in would}  # Canal+, cotée d'abord à Londres
