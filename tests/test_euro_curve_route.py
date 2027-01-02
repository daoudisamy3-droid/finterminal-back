"""`/macro/eu/curve` — orchestration, route et outil MCP.

Rejoue l'instantané RÉEL des 22 séries et du Bund, figé par
`python -m scripts.extract_euro_curve_fixtures`. Aucun réseau.
"""

from __future__ import annotations

import asyncio
import io
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes.macro import router
from app.services import euro_curve as ec
from app.services.euro_curve_service import fetch_euro_curve
from tests.conftest import FakeCache

FIXTURES = Path(__file__).parent / "fixtures" / "euro_curve"
with io.open(FIXTURES / "curve_snapshot.json", encoding="utf-8") as _fh:
    SNAPSHOT: dict[str, Any] = json.load(_fh)


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _history(rows: list[list[Any]]) -> list[tuple[date, float]]:
    return [(date.fromisoformat(d), float(v)) for d, v in rows]


class FakeEcb:
    """Rejoue l'instantané, et COMPTE ses appels."""

    def __init__(self, missing: set[str] | None = None) -> None:
        self.calls: list[tuple[str, date, date]] = []
        self.missing = missing or set()

    async def get_curve_series_history(
        self, full_key: str, start: date, end: date
    ) -> list[tuple[date, float]] | None:
        self.calls.append((full_key, start, end))
        for (variant, tenor), key in ec.curve_series_keys().items():
            if key == full_key:
                if f"{variant}/{tenor}" in self.missing:
                    return None
                return _history(SNAPSHOT["ecb"][f"{variant}/{tenor}"])
        return None


class FakeBundesbank:
    def __init__(self, serve: bool = True) -> None:
        self.calls: list[tuple[date, date]] = []
        self.serve = serve

    async def get_bund_10y_history(
        self, start: date, end: date
    ) -> list[tuple[date, float]] | None:
        self.calls.append((start, end))
        return _history(SNAPSHOT["bund"]) if self.serve else None


class MemoryCache(FakeCache):
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value


def make_app(
    ecb: Any = None, bundesbank: Any = None, cache: Any = None
) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cache = cache or MemoryCache()
    app.state.ecb = ecb if ecb is not None else FakeEcb()
    app.state.bundesbank = (
        bundesbank if bundesbank is not None else FakeBundesbank()
    )
    app.state.fred = None
    app.state.cftc = None
    return TestClient(app)


# --- L'orchestration ---------------------------------------------------------


def test_the_assembler_loads_the_twenty_two_series_and_one_bund():
    ecb, bund = FakeEcb(), FakeBundesbank()
    curve = run(fetch_euro_curve(ecb, bund))
    assert curve is not None
    assert len(ecb.calls) == 22
    assert len({k for k, _, _ in ecb.calls}) == 22
    assert len(bund.calls) == 1


def test_the_window_covers_the_one_year_comparison():
    """`1y_ago` est servi : une fenêtre plus courte le rendrait
    `no_observation_before_target` par construction.
    """
    ecb, bund = FakeEcb(), FakeBundesbank()
    run(fetch_euro_curve(ecb, bund, requested=date(2026, 10, 22)))
    start, end = ecb.calls[0][1], ecb.calls[0][2]
    assert end == date(2026, 10, 22)
    assert (end - start).days >= 395


def test_the_served_curve_carries_the_measured_values():
    curve = run(fetch_euro_curve(FakeEcb(), FakeBundesbank()))
    assert curve["as_of"] == "2026-10-22"
    aaa = {
        p["tenor"]: p["value"]
        for p in curve["variants"]["aaa"]["curves"]["as_of"]["points"]
    }
    allr = {
        p["tenor"]: p["value"]
        for p in curve["variants"]["all_ratings"]["curves"]["as_of"]["points"]
    }
    assert round(aaa["10Y"], 4) == 3.3844
    assert round(allr["10Y"], 4) == 4.1037
    # L'arbitrage de notation, dans les chiffres servis : ~72 pb au 10 ans.
    assert 60 <= (allr["10Y"] - aaa["10Y"]) * 100 <= 85


def test_the_bund_is_served_at_the_curve_session_not_its_own():
    """La fixture porte l'asymétrie réelle : Bund au 2026-10-23, courbe au 22."""
    curve = run(fetch_euro_curve(FakeEcb(), FakeBundesbank()))
    assert curve["bund_10y"]["date"] == "2026-10-22"
    assert curve["bund_10y"]["value"] == 3.44
    assert curve["bund_10y"]["source_last_date"] == "2026-10-23"


def test_a_silent_bundesbank_leaves_the_curve_intact():
    """Un second hôte en panne ne doit pas emporter la courbe : c'est un objet
    de plus dans le payload, pas une dépendance de la courbe.
    """
    curve = run(fetch_euro_curve(FakeEcb(), FakeBundesbank(serve=False)))
    assert curve["bund_10y"]["unavailable_reason"] == "series_unavailable"
    assert curve["variants"]["aaa"]["curves"]["as_of"]["points"]


def test_a_missing_tenor_is_named_and_the_rest_is_served():
    ecb = FakeEcb(missing={"aaa/30Y"})
    curve = run(fetch_euro_curve(ecb, FakeBundesbank()))
    as_of = curve["variants"]["aaa"]["curves"]["as_of"]
    assert "30Y" in as_of["missing_tenors"]
    assert {p["tenor"]: p["value"] for p in as_of["points"]}["30Y"] is None
    assert {p["tenor"]: p["value"] for p in as_of["points"]}["10Y"] is not None


def test_a_missing_reference_tenor_yields_nothing():
    ecb = FakeEcb(missing={"aaa/10Y"})
    assert run(fetch_euro_curve(ecb, FakeBundesbank())) is None


# --- La route ----------------------------------------------------------------


def test_the_route_serves_the_curve_with_its_envelope():
    tc = make_app()
    body = tc.get("/api/v1/macro/eu/curve").json()
    assert body["source"] == "ecb"
    assert body["cached"] is False
    assert body["data"]["as_of"] == "2026-10-22"
    assert set(body["data"]["variants"]) == {"aaa", "all_ratings"}


def test_the_route_names_the_svensson_model_in_what_it_serves():
    body = make_app().get("/api/v1/macro/eu/curve").json()
    method = body["data"]["method"]
    assert method["provider_model"] == "SV_C_YM"
    assert method["quoted_points"] is False


def test_the_second_call_is_served_from_cache_without_touching_the_sources():
    cache = MemoryCache()
    ecb, bund = FakeEcb(), FakeBundesbank()
    tc = make_app(ecb=ecb, bundesbank=bund, cache=cache)
    assert tc.get("/api/v1/macro/eu/curve").json()["cached"] is False
    calls_after_first = len(ecb.calls)
    assert tc.get("/api/v1/macro/eu/curve").json()["cached"] is True
    assert len(ecb.calls) == calls_after_first
    assert len(bund.calls) == 1


def test_the_route_refuses_a_future_date():
    future = (date.today() + timedelta(days=2)).isoformat()
    assert make_app().get(f"/api/v1/macro/eu/curve?date={future}").status_code == 422


def test_the_route_refuses_a_date_before_the_first_measured_session():
    """Profondeur mesurée : `2004-09-06`, uniforme sur les 11 maturités et les
    deux variantes. Avant, il n'y a rien — 422 plutôt qu'un payload vide.
    """
    r = make_app().get("/api/v1/macro/eu/curve?date=2004-09-05")
    assert r.status_code == 422
    assert "2004-09-06" in r.json()["detail"]


def test_a_date_at_the_boundary_is_accepted():
    assert make_app().get("/api/v1/macro/eu/curve?date=2004-09-06").status_code == 200


def test_an_absent_ecb_client_degrades_without_a_five_hundred():
    tc = make_app(ecb=None)
    tc.app.state.ecb = None
    body = tc.get("/api/v1/macro/eu/curve").json()
    assert body["source"] == "none"
    assert body["data"] is None
    assert body["unavailable_reason"] == "ecb_unavailable"


# --- L'outil MCP -------------------------------------------------------------


def _tools() -> dict[str, Any]:
    from app.mcp_server import build_server

    return {t.name: t for t in asyncio.run(build_server().list_tools())}


def test_the_curve_tool_is_registered():
    assert "macro_eu_curve" in _tools()


def test_the_tool_description_carries_the_guarantees_it_must_carry():
    """Les descriptions sont des GARANTIES, pas de la documentation. Celle-ci
    doit porter ce que le MCP ne peut pas inférer : le modèle Svensson, les
    deux variantes de notation, et l'alignement sur une seule séance.
    """
    description = _tools()["macro_eu_curve"].description.lower()
    assert "svensson" in description
    assert "notation" in description
    assert "missing_tenors" in description
    assert "bund" in description


def test_the_tool_counter_moved_by_exactly_one():
    # **HUITIÈME compteur global épinglé du dépôt, et le grep documenté ne le
    # trouve pas.** `CLAUDE.md` cherche `len(names) ==`, `len(noms) ==`,
    # `len(tools) ==`… : ici le compteur porte sur un APPEL (`len(_tools())`),
    # donc aucun de ces motifs ne matche. Il ne s'est vu qu'en lançant la suite
    # complète, pour la deuxième fois consécutive — après les trois compteurs
    # par module du chantier de la courbe euro.
    #
    # La forme qui les trouve TOUS est le fichier, pas le nom de variable :
    #     grep -rln "list_tools()" tests/
    #
    # 84 depuis le portefeuille fictif noté (3 outils de lecture), 81 depuis
    # cette courbe. Et le nom de ce test ne décrit plus que son origine : il
    # épingle un compteur GLOBAL dans un fichier de chantier, ce que la
    # doctrine du dépôt déconseille précisément parce que chaque branche le
    # périme.
    assert len(_tools()) == 175  # + `markets_commodity_curve` (R171, lecture : relit la table de la courbe des echeances, n'ecrit rien), puis + `commodities_usgs_minerals` (R162, lecture : relit les tables des metaux de l'USGS, n'ecrit rien), puis + `commodities_faostat_production` (R154, lecture : relit le panel FAOSTAT de production, n'ecrit rien), puis + `commodities_fao_food_prices` (R152, lecture : relit les tables de l'indice FAO des prix alimentaires, n'ecrit rien), puis + `macro_climate_oni` (R151, lecture : relit les tables des indices El Nino de la NOAA, n'ecrit rien), puis + `macro_states_petroleum_gas` (R149-5d, lecture : relit un fichier versionne, la photo de 2021 du Factbook de la CIA, n'ecrit rien), puis + `macro_states_coal` (R149-5b, lecture : relit les tables des reserves de charbon de l'EIA, n'ecrit rien), puis + `macro_states_spending` (R149-3, lecture : relit les tables FMI des dépenses par fonction des États, n'écrit rien), puis + `macro_states_reserves` (R149-2, lecture : relit les tables FMI des réserves et de l'or des États, n'écrit rien), puis + `macro_states_fiscal` (R149-1, lecture : relit les tables FMI du budget et de la dette des États, n'écrit rien), puis `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `universe_returns` (R119-2, lecture : relit l'entrepôt de prix, n'écrit rien), puis `macro_eu_curve_detail` (R89-5c, lecture : calcule sur les séries BCE, n'écrit rien), puis `macro_us_series_detail` (R89-4b, lecture : calcule sur les séries FRED, n'écrit rien), puis `markets_offexchange_short_share` (R72-2b, lecture : relit le jeu du soir, n'écrit rien), puis `markets_commodity_detail` (R89-3b, lecture : calcule sur les contrats Yahoo et le classeur de la Banque mondiale, n'écrit rien), puis `markets_forex_detail` (R89-2d, lecture : calcule sur les fixings BCE, n'écrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `markets_industry_recessions` (R82-3, lecture : calcule sur les fichiers de French et USREC, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `markets_sector_detail` (R79), `portfolio_capital_gains` (29-1, lecture : calcule sur le carnet et les fixings BCE, n'écrit rien), puis `portfolio_dividends_by_country` (28-1, lecture : relit le carnet et les profils, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `macro_primary_dealers` (R55-1, lecture : relaie la NY Fed, n'écrit rien), puis `markets_splits_calendar` (R57-1, lecture : relaie le calendrier de Yahoo, n'écrit rien), puis `macro_chokepoints` et `macro_port_traffic` (R60-1, lecture : relaient le FMI PortWatch, n'écrivent rien), puis `macro_us_revisions` (R61-1, lecture : relaie les millésimes FRED, n'écrit rien), puis `macro_fed_holdings` (R59-1, lecture : relaie la NY Fed, n'écrit rien), puis `macro_fomc_meetings` et `macro_fomc_documents` (R63-1, lecture : relaient le site de la Fed, n'écrivent rien), puis `goal_simulator` (R64-1, lecture : calcul pur sur des montants saisis, n'écrit rien), puis `markets_sessions` (F11-1, lecture : calcul local sur un calendrier publié, n'écrit rien), puis `markets_sector_performance` (F12-1, lecture : relaie les séries Yahoo déjà servies, n'écrit rien), puis `portfolio_dca_projection` (R50-2, lecture : calcule sur la série déjà servie par portfolio_risk, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `portfolio_halal_etf_costs` (R52-1, lecture : relaie les N-CSR de la SEC, n'écrit rien), puis `portfolio_missing_dividends` (26-3, lecture : relit le carnet et Yahoo, n'écrit rien), puis `portfolio_tax_sheet` (27-1, lecture : cite des textes et date des échéances, n'écrit rien), puis `macro_us_search` (R27-1, lecture : relaie la recherche FRED, n'écrit rien), puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `commodities_pink_sheet`, `commodities_pink_sheet_definitions` et `commodities_pink_sheet_series` (Parallele P14, lecture : relaient le classeur public de la Banque mondiale, n'ecrivent rien), puis `research_signals` et `research_signal` (Parallele P18, lecture : relaient le catalogue CC BY-4.0 des signaux de la litterature, n'ecrivent rien), puis `short_positions_intl` (Parallele, veille des positions vendeuses hors US, lecture : relaie les registres de la FCA et du Finanstilsynet, n'ecrit rien), puis `macro_geopolitical_risk` (R69-1, lecture : relaie les fichiers publics des auteurs, n'ecrit rien), puis `agenda` (R71, lecture : compose six calendriers déjà servis, n'écrit rien), puis `markets_french_industries` (R92, lecture : relaie une archive mensuelle de la bibliotheque de Kenneth French, n'ecrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien), puis `portfolio_close_check` (20-2, lecture : confronte les clôtures servies à TwelveData, n'écrit rien)
