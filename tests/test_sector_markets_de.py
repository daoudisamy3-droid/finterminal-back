"""P30 étape 2, Allemagne : le calcul France étendu à Xetra, sur de VRAIES réponses.

Fixtures de `tests/fixtures/p30_sectors/germany/`, toutes lues le 2026-12-28 :

- `screener_ger_2026-12-28.json` : les douze pages de l'écran Yahoo de la place
  GER (onze secteurs, l'industrie en deux pages), lues par
  `refresh_sector_markets.yahoo_fetch` après la clôture de Xetra, réduites aux
  clés que la capture lit (`shortName` gardé seulement sans `longName`) ;
- `universe_ger_2026-12-28.json` : ce que `universe` porte en production pour
  ces symboles — FinanceDatabase `GER.csv` aux deux commits ingérés (02/08 et
  17/11), recoupé avec le screener de production (1 291 lignes GER) ;
- `listings_ger_2026-12-28.json` : les lignes `universe` (FinanceDatabase du
  28/12) des émetteurs des cotations étrangères, que la règle de cotation
  d'origine lit (décision du 28/12 : cotées d'abord à Xetra = Allemagne) ;
- `route_de_2026-12-28.json` : la sortie de la vraie route sur une base SQLite
  locale remplie par le script sur ces pages (liste, Technologie, Énergie).
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import Base
from app.db.models import SectorConstituentSnapshot, Universe
from app.routes import discovery as routes
from app.services import sector_markets as M
from app.services.scheduled_refresh import JOBS, next_run_after
from scripts import refresh_sector_markets as job

ROOT = Path(__file__).resolve().parent / "fixtures" / "p30_sectors"
FIX = ROOT / "germany"
P = "/api/v1/markets/sector-performance"
DAY = date(2026, 12, 28)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


SCREEN = _load(FIX / "screener_ger_2026-12-28.json")
UNIVERSE = _load(FIX / "universe_ger_2026-12-28.json")["rows"]
LISTING_ROWS = _load(FIX / "listings_ger_2026-12-28.json")["rows"]
LISTINGS = M.listings_for(
    {s: u for s, u in UNIVERSE.items() if M.attachment_reason(u, "de") == M.EXCLUDED_FOREIGN},
    LISTING_ROWS)
EXPECTED = _load(FIX / "route_de_2026-12-28.json")
CAPTURED_AT = datetime.fromisoformat(SCREEN["captured_at"])
FR_SCREEN = _load(ROOT / "france" / "screener_par_2026-12-28.json")
FR_UNIVERSE = _load(ROOT / "france" / "universe_par_2026-12-28.json")["rows"]
FR_EXPECTED = _load(ROOT / "france" / "route_fr_2026-12-28.json")
FR_CAPTURED_AT = datetime.fromisoformat(FR_SCREEN["captured_at"])


def _pages(screen: dict[str, Any]) -> list[tuple[str, list[dict[str, Any]]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for p in screen["pages"]:
        out.setdefault(p["sector"], []).extend(p["quotes"])
    return list(out.items())


def _rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return M.capture_rows(_pages(SCREEN), UNIVERSE, session_date=DAY,
                          captured_at=CAPTURED_AT, market="de", listings=LISTINGS)


def _replay(screen: dict[str, Any]) -> tuple[job.Fetch, list[tuple[str, int]]]:
    asked: list[tuple[str, int]] = []
    by = {(p["sector"], p["offset"]): p for p in screen["pages"]}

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
            places = [(FR_UNIVERSE, "PAR", "XPAR"), (UNIVERSE, "GER", "XETR")]
            for rows, exchange, mic in places:
                for sym, u in rows.items():
                    s.add(Universe(symbol=sym, name=u["name"], country=u["country"],
                                   isin=u["isin"], industry=u["industry"], exchange=exchange,
                                   mic=mic, delisted=False, snapshot_date=DAY,
                                   snapshot_date_source="github_commit"))
            # une ligne de l'écran inconnue de `universe` le reste : les cotations
            # ajoutées ici sont celles des AUTRES places de l'émetteur
            on_screen = {q["symbol"] for scr in (SCREEN, FR_SCREEN)
                         for p in scr["pages"] for q in p["quotes"]}
            known = set(FR_UNIVERSE) | set(UNIVERSE) | on_screen
            for r in LISTING_ROWS:
                if r["symbol"] not in known:
                    s.add(Universe(**r, delisted=False, snapshot_date=DAY,
                                   snapshot_date_source="github_commit"))

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _venues(factory: Any) -> dict[str, int]:
    async def go() -> dict[str, int]:
        async with factory() as s:
            rows = (await s.execute(select(SectorConstituentSnapshot.venue))).scalars().all()
        out: dict[str, int] = {}
        for v in rows:
            out[v] = out.get(v, 0) + 1
        return out
    return asyncio.run(go())


def _client(monkeypatch: pytest.MonkeyPatch, factory: Any) -> TestClient:
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def _filled(monkeypatch: pytest.MonkeyPatch, *, with_fr: bool = False) -> TestClient:
    factory = _factory()
    asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=_replay(SCREEN)[0],
                        session_factory=factory, pause=0, market="de"))
    if with_fr:
        asyncio.run(job.run(now=FR_CAPTURED_AT, dry_run=False, fetch=_replay(FR_SCREEN)[0],
                            session_factory=factory, pause=0, market="fr"))
    return _client(monkeypatch, factory)


# --- La règle de rattachement, mesurée sur Xetra -----------------------------------


def test_the_real_xetra_capture_counts_each_exclusion_reason() -> None:
    rows, report = _rows()
    assert report["venue"] == "GER" and report["listed"] == len(rows) == 1341
    # 341 sociétés allemandes + 18 rattachées par la cotation d'origine + Qiagen
    assert report["retained"] == 360
    assert report["excluded"] == {M.EXCLUDED_FOREIGN: 385, M.EXCLUDED_UNKNOWN: 588,
                                  M.EXCLUDED_SHARE_CLASS: 8}
    assert report["attached"] == {M.ATTACHED_BY_ISIN: 0, "named_exception": 1,
                                  M.EXCLUDED_ATTACHED_PRIMARY: 18}
    assert report["retained_without_price"] == 0
    assert report["retained_without_market_cap"] == 0
    assert report["listed"] == report["retained"] + sum(report["excluded"].values())
    assert report["repeated_symbols"] == []
    expected = EXPECTED["list"]["attachment"]
    assert {k: report["excluded"].get(k, 0) for k in M.EXCLUSION_REASONS} == expected["excluded"]
    assert all(r["venue"] == "GER" for r in rows)


def test_german_domicile_is_kept_and_foreign_secondary_listings_are_excluded() -> None:
    by = {r["symbol"]: r["excluded_reason"] for r in _rows()[0]}
    for german in ("SAP.DE", "SIE.DE", "DTE.DE", "ALV.DE", "VOW3.DE"):
        assert by[german] is None, german
    for foreign in ("APC.DE", "MSF.DE", "NVD.DE", "ASME.DE", "AIR.DE"):
        assert by[foreign] == M.EXCLUDED_FOREIGN, foreign
    assert M.attachment_reason(UNIVERSE["SAP.DE"], "de") is None
    assert M.attachment_reason(None, "de") == M.EXCLUDED_UNKNOWN
    assert M.attachment_reason({"country": None, "isin": None}, "de") == M.EXCLUDED_DOMICILE_MISSING


def test_the_france_exception_does_not_travel_to_germany() -> None:
    st = FR_UNIVERSE["STMPA.PA"]
    assert M.attachment_reason(st, "fr") is None
    assert M.attachment_reason(st, "de") == M.EXCLUDED_FOREIGN
    assert list(M.DE_ATTACHMENT_EXCEPTIONS) == ["NL0015002SN0"]  # Qiagen seule
    assert M.attachment_reason(UNIVERSE["SAP.DE"], "fr") == M.EXCLUDED_FOREIGN


# --- La route ----------------------------------------------------------------------


def test_the_de_response_is_the_one_served_on_the_capture_day(monkeypatch) -> None:
    c = _filled(monkeypatch)
    assert c.get(f"{P}?market=de").json() == EXPECTED["list"]
    for key in ("information-technology", "energy"):
        assert c.get(f"{P}/{key}?market=de").json() == EXPECTED[f"detail_{key}"]


def test_the_root_names_germany_xetra_and_its_calendar(monkeypatch) -> None:
    body = _filled(monkeypatch).get(f"{P}?market=DE").json()
    assert (body["market"], body["market_label"], body["calendar_mic"], body["venue"]) == (
        "de", "Allemagne", "XETR", "GER")
    assert body["classification"] == "GICS" and body["method"] == "calcul"
    assert body["data"]["currency"] == "EUR" and "Xetra" in body["data"]["currency_note"]
    assert [e["isin"] for e in body["attachment"]["exceptions"]] == ["NL0015002SN0"]
    assert body["attachment"]["attached"] == {M.ATTACHED_BY_ISIN: 0, "named_exception": 1,
                                              M.EXCLUDED_ATTACHED_PRIMARY: 18}
    assert [e["isin"] for e in body["attachment"]["primary_listing_refusals"]] == [
        "AT0000A3FW25", "BG1100003166"]
    assert body["absent"] == []
    assert len(body["data"]["sectors"]) == 11
    for row in body["data"]["sectors"]:
        for h in row["horizons"].values():
            assert h["value"] is None and h["unavailable_reason"] == "capture_too_recent"


def test_energy_is_too_small_and_sap_and_telekom_weigh_over_half(monkeypatch) -> None:
    rows = {r["sector_key"]: r
            for r in _filled(monkeypatch).get(f"{P}?market=de").json()["data"]["sectors"]}
    assert rows["energy"]["companies_count"] == 3 and rows["energy"]["sample_too_small"] is True
    tech, comm = rows["information-technology"], rows["communication-services"]
    assert tech["top_company"]["symbol"] == "SAP.DE" and tech["top_over_half"] is True
    assert comm["top_company"]["symbol"] == "DTE.DE" and comm["top_over_half"] is True
    assert rows["industrials"]["top_company"]["symbol"] == "SIE.DE"
    assert rows["industrials"]["top_over_half"] is False


def test_a_sample_too_small_never_gets_a_performance_even_with_a_reference() -> None:
    rows = [r for r in _rows()[0] if r["excluded_reason"] is None and r["sector_key"] == "energy"]
    d0 = date(2026, 12, 23)
    by_date = {d0: [{**r, "session_date": d0} for r in rows], DAY: rows}
    body = M.build_country("de", [d0, DAY], by_date)
    energy = next(s for s in body["data"]["sectors"] if s["sector_key"] == "energy")
    day = energy["horizons"]["day"]
    assert day["ref_date"] == "2026-12-23" and day["value"] is None
    assert day["unavailable_reason"] == "sample_too_small"


def test_france_is_unchanged_when_both_places_share_the_table(monkeypatch) -> None:
    c = _filled(monkeypatch, with_fr=True)
    assert c.get(f"{P}?market=fr").json() == FR_EXPECTED["list"]
    assert c.get(f"{P}?market=de").json() == EXPECTED["list"]


# --- La cotation d'origine : cotées d'abord à Xetra = Allemagne (décision du 28/12) --


def test_first_listed_on_xetra_counts_for_germany() -> None:
    by = {r["symbol"]: r for r in _rows()[0]}
    # les sociétés nommées par la décision
    for sym in ("AT1.DE", "RDC.DE", "BFSA.DE", "GYC.DE", "TNIE.DE", "STM.DE", "QIA.DE"):
        assert by[sym]["domicile"] != M.DE_DOMICILE and by[sym]["excluded_reason"] is None, sym
    # cotées chez elles ou ailleurs : restent étrangères
    for sym in ("APC.DE", "MSF.DE", "NVD.DE", "ASME.DE", "AIR.DE", "LIN.DE", "AHLA.DE",
                "639.DE", "2M6.DE", "VNX.DE", "ARRD.DE", "SGM.DE", "8TI.DE", "VAS.DE",
                "690D.DE", "4X0.DE", "SLYG.DE"):
        assert by[sym]["excluded_reason"] == M.EXCLUDED_FOREIGN, sym
    attached = sorted(r["symbol"] for r in by.values()
                      if r["excluded_reason"] is None and r["domicile"] != M.DE_DOMICILE)
    assert attached == sorted([
        "QIA.DE", "O5G.DE", "AT1.DE", "BFSA.DE", "GYC.DE", "TNIE.DE", "RDC.DE", "TGHN.DE",
        "STM.DE", "HTG.DE", "MULT.DE", "NVM.DE", "ED4.DE", "GFG.DE", "H2A.DE", "HLG.DE",
        "LMIA.DE", "LRND.DE", "MS1.DE"])


def test_haier_is_matched_to_its_shanghai_listing_by_name() -> None:
    # Actions D à Francfort (CNE1000031C1), actions A à Shanghai (autre ISIN,
    # autre nom : sans « Class D ») : le nom de cotation les rapproche.
    assert M.listing_key("Haier Smart Home Co., Ltd. Class D") == M.listing_key(
        "Haier Smart Home Co., Ltd.") == "haier smart home"
    mics = {x["mic"] for x in LISTINGS["690D.DE"]}
    assert "XSHG" in mics
    assert not M.primary_listing_attached(UNIVERSE["690D.DE"], LISTINGS["690D.DE"], "Germany")


def test_steyr_and_shelly_are_named_refusals_the_rule_cannot_see() -> None:
    # Vienne et Sofia : la cotation chez soi existe, `universe` ne la porte pas.
    for sym, isin in (("4X0.DE", "AT0000A3FW25"), ("SLYG.DE", "BG1100003166")):
        assert M.primary_listing_attached(UNIVERSE[sym], LISTINGS.get(sym, []), "Germany")
        assert isin in M.DE_PRIMARY_LISTING_REFUSALS
        assert {r["symbol"]: r["excluded_reason"] for r in _rows()[0]}[sym] == M.EXCLUDED_FOREIGN


def test_without_the_third_country_guard_forty_lines_would_attach() -> None:
    # La condition « aucune cotation chez soi » seule rattachait Linde, Alibaba,
    # Airbus, Spotify… : un domicile sans place ne dit pas où la société cote.
    def home_only(u: dict[str, Any], ls: list[dict[str, Any]]) -> bool:
        return not any(M.MIC_COUNTRY.get(x["mic"] or "") == u["country"] for x in ls)

    rows = M.capture_rows(_pages(SCREEN), UNIVERSE, session_date=DAY,
                          captured_at=CAPTURED_AT, market="de")[0]
    loose = [r for r in rows if r["excluded_reason"] == M.EXCLUDED_FOREIGN
             and home_only(UNIVERSE[r["symbol"]], LISTINGS.get(r["symbol"], []))]
    assert len(loose) == 38 and {"LIN.DE", "AHLA.DE", "AIR.DE"} <= {r["symbol"] for r in loose}
    assert len(M.primary_listing_candidates(rows, UNIVERSE, LISTINGS, "de")) == 18


def test_a_home_listing_on_any_segment_and_a_third_country_listing_both_exclude() -> None:
    u = {"country": "Luxembourg", "isin": "LU0000000000"}
    xetra = {"symbol": "X.DE", "mic": "XETR", "exchange": "GER"}
    assert M.primary_listing_attached(u, [xetra], "Germany")
    assert M.primary_listing_attached(u, [xetra, {"symbol": "XX", "mic": "OTCM"},
                                          {"symbol": "X.VI", "mic": "XWBO"},
                                          {"symbol": "0ABC.L", "mic": "XLON"},
                                          {"symbol": "0ABC.IL", "mic": "XLON", "exchange": "IOB"},
                                          {"symbol": "1X.MI", "mic": "XMIL"}], "Germany")
    assert not M.primary_listing_attached(u, [xetra, {"symbol": "X", "mic": "XNYS"}], "Germany")
    assert not M.primary_listing_attached(u, [xetra, {"symbol": "X.PA", "mic": "XPAR"}], "Germany")
    austria = {"country": "Austria"}
    assert not M.primary_listing_attached(austria, [{"symbol": "X.VI", "mic": "XWBO"}], "Germany")
    assert not M.primary_listing_attached({"country": None}, [], "Germany")


def test_the_rule_is_measured_not_applied_in_france() -> None:
    fr_rows = _load(ROOT / "france" / "listings_par_2026-12-28.json")["rows"]
    pages: dict[str, list[dict[str, Any]]] = {}
    for p in FR_SCREEN["pages"]:
        pages.setdefault(p["sector"], []).extend(p["quotes"])
    cand = {s: u for s, u in FR_UNIVERSE.items()
            if M.attachment_reason(u, "fr") == M.EXCLUDED_FOREIGN}
    listings = M.listings_for(cand, fr_rows)
    rows, report = M.capture_rows(list(pages.items()), FR_UNIVERSE, session_date=DAY,
                                  captured_at=FR_CAPTURED_AT, market="fr", listings=listings)
    # 535 + 12 rattachées par l'ISIN FR ; la cotation d'origine n'est pas appliquée
    assert report["retained"] == 547
    assert M.EXCLUDED_ATTACHED_PRIMARY not in report["attached"]
    would = M.primary_listing_candidates(rows, FR_UNIVERSE, listings, "fr")
    assert len(would) == 15
    assert {r["symbol"]: r["excluded_reason"] for r in rows}["STMPA.PA"] is None  # l'exception


# --- Une société par émetteur : les catégories d'actions -----------------------------

#: Les huit émetteurs mesurés le 28/12 à Xetra : (ligne gardée, ligne écartée).
SHARE_CLASSES = [
    ("VOW3.DE", "VOW.DE"), ("HEN3.DE", "HEN.DE"), ("SRT3.DE", "SRT.DE"),
    ("FPE3.DE", "FPE.DE"), ("SIX2.DE", "SIX3.DE"), ("KSB.DE", "KSB3.DE"),
    ("DRW3.DE", "DRW8.DE"), ("BYW.DE", "BYW6.DE"),
]


@pytest.mark.parametrize("kept,dropped", SHARE_CLASSES)
def test_two_share_classes_of_one_issuer_count_once(kept, dropped) -> None:
    rows = {r["symbol"]: r for r in _rows()[0]}
    k, d = rows[kept], rows[dropped]
    assert k["isin"] != d["isin"]  # deux ISIN : le dédoublonnage par ISIN ne les voyait pas
    assert M.issuer_key(k["name"]) == M.issuer_key(d["name"])
    assert k["excluded_reason"] is None and d["excluded_reason"] == M.EXCLUDED_SHARE_CLASS
    assert k["market_cap"] >= d["market_cap"]  # la plus forte capitalisation est gardée


def test_exactly_the_eight_measured_issuers_are_deduplicated() -> None:
    dropped = {r["symbol"] for r in _rows()[0]
               if r["excluded_reason"] == M.EXCLUDED_SHARE_CLASS}
    assert dropped == {d for _, d in SHARE_CLASSES}


def test_issuer_key_drops_legal_forms_and_class_suffixes_only() -> None:
    assert M.issuer_key("Henkel AG & Co. KGaA") == M.issuer_key("HENKEL AG+CO.KGAA VZO") == "henkel"
    assert M.issuer_key("Drägerwerk AG & Co. KGaA") == "dragerwerk"
    assert M.issuer_key("Sartorius Aktiengesellschaft") == M.issuer_key("Sartorius AG Vz") == "sartorius"
    assert M.issuer_key("Deutsche Bank AG") != M.issuer_key("Deutsche Börse AG")
    assert M.issuer_key("AG") is None and M.issuer_key(None) is None


def test_same_name_but_another_domicile_is_not_the_same_issuer() -> None:
    # Le cas réel où deux domiciles cohabitent parmi les retenues : l'exception
    # nommée de Paris (STMicroelectronics, domicile Pays-Bas). Une ligne
    # française qui porterait le même nom reste une autre société.
    pages = {p["sector"]: p["quotes"] for p in FR_SCREEN["pages"] if p["offset"] == 0}
    st = next(q for q in pages["Technology"] if q["symbol"] == "STMPA.PA")
    other = next(q for q in pages["Technology"]
                 if FR_UNIVERSE.get(q["symbol"], {}).get("country") == "France")
    twin = {**other, "longName": st["longName"]}
    universe = {st["symbol"]: FR_UNIVERSE[st["symbol"]], other["symbol"]: FR_UNIVERSE[other["symbol"]]}
    rows, _ = M.capture_rows([("Technology", [st, twin])], universe, session_date=DAY,
                             captured_at=FR_CAPTURED_AT, market="fr")
    assert all(r["excluded_reason"] is None for r in rows)
    same = {**universe, other["symbol"]: {**universe[other["symbol"]], "country": "Netherlands"}}
    rows, _ = M.capture_rows([("Technology", [st, twin])], same, session_date=DAY,
                             captured_at=FR_CAPTURED_AT, market="fr")
    # domicile Pays-Bas hors exception : étrangère, écartée avant le dédoublonnage
    assert {r["symbol"]: r["excluded_reason"] for r in rows}[other["symbol"]] == M.EXCLUDED_FOREIGN


def test_without_capitalisation_the_larger_volume_is_kept() -> None:
    (sector, quotes), = [p for p in _pages(SCREEN) if p[0] == "Consumer Defensive"][:1]
    pair = {q["symbol"]: q for q in quotes if q["symbol"] in ("HEN.DE", "HEN3.DE")}
    small = {**pair["HEN3.DE"], "marketCap": None, "regularMarketVolume": 10}
    large = {**pair["HEN.DE"], "marketCap": None, "regularMarketVolume": 1000}
    rows, _ = M.capture_rows([(sector, [small, large])], UNIVERSE, session_date=DAY,
                             captured_at=CAPTURED_AT, market="de")
    by = {r["symbol"]: r["excluded_reason"] for r in rows}
    assert by == {"HEN.DE": None, "HEN3.DE": M.EXCLUDED_SHARE_CLASS}


def test_henkel_counted_once_now_weighs_over_half_of_staples(monkeypatch) -> None:
    rows = {r["sector_key"]: r
            for r in _filled(monkeypatch).get(f"{P}?market=de").json()["data"]["sectors"]}
    staples = rows["consumer-staples"]
    assert staples["top_company"]["symbol"] == "HEN3.DE" and staples["top_over_half"] is True


def test_in_france_only_robertet_has_extra_share_classes() -> None:
    pages: dict[str, list[dict[str, Any]]] = {}
    for p in FR_SCREEN["pages"]:
        pages.setdefault(p["sector"], []).extend(p["quotes"])
    rows, report = M.capture_rows(list(pages.items()), FR_UNIVERSE, session_date=DAY,
                                  captured_at=FR_CAPTURED_AT, market="fr")
    dropped = {r["symbol"] for r in rows if r["excluded_reason"] == M.EXCLUDED_SHARE_CLASS}
    assert dropped == {"CBE.PA", "CBR.PA"}  # certificats de Robertet, RBT.PA gardée
    assert {r["symbol"]: r["excluded_reason"] for r in rows}["RBT.PA"] is None
    assert report["excluded"][M.EXCLUDED_SHARE_CLASS] == 2


# --- La fraîcheur, place par place --------------------------------------------------


def _health_sector(captures: dict[str, date]) -> dict[str, Any]:
    from sqlalchemy import insert

    import app.routes.health as health_module

    async def scenario() -> dict[str, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for venue, day in captures.items():
                await conn.execute(insert(SectorConstituentSnapshot).values(
                    session_date=day, venue=venue, symbol=f"X.{venue}",
                    yahoo_sector="Energy", sector_key="energy", source="yahoo_screener",
                    captured_at=CAPTURED_AT))
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness(now=CAPTURED_AT)
        finally:
            health_module.engine = original
            await engine.dispose()

    return asyncio.run(scenario())["sector_constituent_snapshot"]


def test_health_serves_each_place_and_a_late_one_is_stale() -> None:
    entry = _health_sector({"PAR": date(2026, 12, 18), "GER": DAY})
    assert entry["venues"]["XPAR"]["snapshot_date"] == "2026-12-18"
    assert entry["venues"]["XPAR"]["stale"] is True and entry["venues"]["XPAR"]["age_days"] == 10
    assert entry["venues"]["XETR"]["stale"] is False and entry["venues"]["XETR"]["age_days"] == 0
    assert (entry["snapshot_date"], entry["stale"], entry["max_age_days"]) == ("2026-12-18", True, 5)


def test_health_both_places_fresh_is_fresh() -> None:
    entry = _health_sector({"PAR": DAY, "GER": date(2026, 12, 23), "LSE": date(2026, 12, 24),
                            "JPX": DAY, "ASX": DAY, "SAU": DAY})
    assert (entry["age_days"], entry["stale"]) == (5, False)
    assert entry["venues_never_captured"] == []


def test_health_a_place_never_captured_forbids_saying_fresh() -> None:
    entry = _health_sector({"PAR": DAY})
    assert entry["stale"] is None and entry["unavailable_reason"] == "venue_never_captured"
    assert entry["venues_never_captured"] == ["XETR", "XLON", "XTKS", "XASX", "XSAU"]
    assert entry["venues"]["XETR"]["unavailable_reason"] == "no_rows"


def test_no_capture_yet_for_germany_is_named(monkeypatch) -> None:
    body = _client(monkeypatch, _factory()).get(f"{P}?market=de").json()
    assert body["unavailable_reason"] == "no_capture_yet" and body["data"] is None
    assert body["market"] == "de" and body["venue"] == "GER"
    r = _client(monkeypatch, None).get(f"{P}/XLK?market=de")
    assert r.status_code == 422 and r.json()["detail"]["error"] == "unknown_sector"


def test_de_payloads_stay_under_the_mcp_ceiling_and_carry_no_judgement() -> None:
    for body in EXPECTED.values():
        text = json.dumps(body, ensure_ascii=False)
        assert len(text.encode()) < 204_800
        for word in ("meilleur", "pire", "surperform", "sous-perform", "acheter", "vendre"):
            assert word not in text.lower()


def test_the_mcp_tools_take_de() -> None:
    import inspect

    from app import mcp_tools_data

    src = inspect.getsource(mcp_tools_data)
    for tool in ("async def markets_sector_performance(", "async def markets_sector_detail("):
        start = src.index(tool)
        assert '"us", "world", "europe", "fr", "de"' in src[start:src.index('"""', start)]


# --- Le script : un job, deux places -------------------------------------------------


def test_xetra_is_read_in_twelve_sequential_calls_and_written_idempotently() -> None:
    fetch, asked = _replay(SCREEN)
    factory = _factory()
    code, report = asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=fetch,
                                       session_factory=factory, pause=0, market="de"))
    assert code == job.EXIT_OK and report["written"] and report["market"] == "de"
    assert report["calls"] == 12 and asked[7:9] == [("Industrials", 0), ("Industrials", 250)]
    assert _venues(factory) == {"GER": 1341}
    asyncio.run(job.run(now=CAPTURED_AT, dry_run=False, fetch=_replay(SCREEN)[0],
                        session_factory=factory, pause=0, market="de"))
    assert _venues(factory) == {"GER": 1341}


def test_one_job_captures_both_places_and_one_failure_spares_the_other() -> None:
    fr_inner, _ = _replay(FR_SCREEN)

    async def fr_broken(sector: str, offset: int) -> dict[str, Any]:
        if sector == "Utilities":
            return {"kind": "unavailable", "http_status": 429}
        return await fr_inner(sector, offset)

    slept: list[float] = []

    async def sleep(x: float) -> None:
        slept.append(x)

    async def jp_muted(sector: str, offset: int) -> dict[str, Any]:
        return {"kind": "unavailable", "http_status": 429}

    factory = _factory()
    now = max(CAPTURED_AT, FR_CAPTURED_AT)
    code, reports = asyncio.run(job.run_all(
        now=now, dry_run=False, pause=0.5, sleep=sleep, session_factory=factory,
        # Tadawul cote le lundi 28/12 : muette ici, jamais l'écran réel en test
        fetch={"fr": fr_broken, "de": _replay(SCREEN)[0], "jp": jp_muted, "sa": jp_muted}))
    assert job.MARKETS == ("fr", "de", "uk", "jp", "au", "sa")
    assert list(reports) == ["fr", "de", "uk", "jp", "au", "sa"]
    assert code == job.EXIT_PARTIAL and reports["fr"]["failed_sectors"] == ["Utilities"]
    assert reports["de"]["written"] and slept[:3] == [0.5, 0.5, 0.5]
    # Tokyo (séance du 28/12 close à 06:30 UTC) est lue ; muette, rien n'est écrit.
    assert reports["jp"]["reason"] == "sector_unreadable" and not reports["jp"]["written"]
    # Londres est fermée le 28/12 (jour férié) : rien n'y est lu ni écrit.
    assert reports["uk"]["reason"] == "no_settled_session"
    # l'ASX aussi (lendemain de Noël reporté au lundi 28/12).
    assert reports["au"]["reason"] == "no_settled_session"
    assert _venues(factory) == {"GER": 1341}


def test_a_saturday_reads_nothing_on_either_place() -> None:
    fetches = {"fr": _replay(FR_SCREEN), "de": _replay(SCREEN)}
    code, reports = asyncio.run(job.run_all(
        now=datetime.fromisoformat("2026-12-26T19:00:00+00:00"), dry_run=False, pause=0,
        session_factory=_factory(), fetch={k: v[0] for k, v in fetches.items()}))
    assert code == job.EXIT_OK
    assert {r["reason"] for r in reports.values()} == {"no_settled_session"}
    assert all(asked == [] for _, asked in fetches.values())


def test_the_cron_runs_an_hour_after_the_xetra_bell_in_both_time_regimes() -> None:
    cron = JOBS["sector_markets"].cron
    for start in ("2026-12-28T00:00:00+00:00", "2027-07-05T00:00:00+00:00"):
        run_at = next_run_after(cron, datetime.fromisoformat(start))
        assert M.settled("de", run_at) == run_at.date()
