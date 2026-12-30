"""Lot 4 — `tickers_batch` : un outil ticker sur plusieurs symboles.

Ce que ces tests gardent, dans l'ordre de ce qui coûterait le plus cher :

1. le plafond de titres de chaque outil vient de la MESURE de la Phase 0, et
   le chiffre recopié dans le code ne dérive pas du JSON qui le porte ;
2. un dépassement est REFUSÉ avant tout appel, jamais tronqué ;
3. chaque réponse est celle de l'outil, inchangée, et un titre qui échoue
   n'efface pas les autres.
"""

import asyncio
import inspect
import json
from pathlib import Path

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from app.mcp_server import PAYLOAD_LIMIT_BYTES
from app.mcp_tools_batch import (
    BATCHABLE,
    MEASURED_PANEL_SIZE,
    WORST_BYTES_ONE_SYMBOL,
    WORST_KB_DOCUMENTED,
    max_symbols,
    run_batch,
    worst_bytes,
)
from app.mcp_tools_ticker import register as register_ticker

MEASURES = Path(__file__).resolve().parents[1] / "docs/phase0/equipe-fonds-mesures.json"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def ticker_tools() -> dict:
    return register_ticker(FastMCP("t"))


# --- Le plafond vient de la mesure -----------------------------------------


def test_worst_bytes_are_the_measured_ones():
    """Chaque poids recopié est celui du JSON de la Phase 0, octet pour octet,
    et aucun outil mesuré ne manque."""
    detail = {
        row["outil"]: row
        for row in json.loads(MEASURES.read_text())["batch"]["detail"]
    }
    assert set(WORST_BYTES_ONE_SYMBOL) == set(detail)
    for tool, worst in WORST_BYTES_ONE_SYMBOL.items():
        assert detail[tool]["octets_max_un_titre"] == worst, tool
    # Sans pire cas documenté, le plafond est celui que la Phase 0 a calculé.
    for tool in detail:
        if tool not in WORST_KB_DOCUMENTED:
            assert max_symbols(tool) == min(
                detail[tool]["titres_max_au_pire_cas"], MEASURED_PANEL_SIZE
            ), tool


def test_documented_worst_cases_are_still_written_in_the_tool_descriptions(
    ticker_tools: dict,
):
    """Un chiffre recopié d'une description doit y être encore : si la
    description change, le plafond doit être relu, pas laissé en l'état."""
    for tool, kb in WORST_KB_DOCUMENTED.items():
        assert f"{kb} Ko" in ticker_tools[tool].__doc__, tool
        assert kb * 1024 > WORST_BYTES_ONE_SYMBOL[tool], (
            f"{tool} : le panel est déjà plus lourd, le chiffre documenté est inutile"
        )


def test_the_caps_are_the_heaviest_known_case():
    """§2 de `docs/phase0/equipe-fonds.md`, corrigé des trois pires cas que
    le dépôt documente au-delà du panel."""
    assert len(BATCHABLE) == 33
    # 23 → 22 : `block_changes` (R16-1b) porte le pire cas de
    # `ticker_ownership_filings` à 26 Ko, donc 7 titres et non plus 10.
    # 22 → 21 : la circulaire (R42-1a) porte le pire cas de
    # `ticker_governance` à 26 Ko par borne calculée, donc 7 titres et non 10.
    # 21 → 20 : D89 sert 22 rubriques 8-K au lieu de 6, `ticker_filing_alerts`
    # pèse jusqu'à 33 Ko au défaut, donc 6 titres et non 10.
    assert sum(1 for cap in BATCHABLE.values() if cap == 10) == 20
    assert BATCHABLE["ticker_filing_alerts"] == 6
    assert BATCHABLE["ticker_ownership_filings"] == 7
    # 7 → 3 : les votes en assemblée (R43-1, borne calculée 24 Ko) et les
    # courses aux procurations (R42-1c, ≈ 5 Ko) portent le pire cas à 55 Ko.
    assert BATCHABLE["ticker_governance"] == 3
    assert BATCHABLE["ticker_fundamentals_long"] == 2
    assert BATCHABLE["ticker_implied_volatility"] == 3
    assert BATCHABLE["ticker_shareholder_returns"] == 3  # 6 au seul panel
    # 5 → 4 : le multiple sur douze mois (D228) porte le pire cas à 41 Ko.
    assert BATCHABLE["ticker_valuation_bands"] == 4  # 7 au seul panel
    assert "ticker_quality" not in BATCHABLE  # 169 Ko : un seul titre
    assert {t for t in WORST_BYTES_ONE_SYMBOL if t not in BATCHABLE} == {
        "ticker_ohlcv", "ticker_filings", "ticker_insiders", "ticker_quality",
    }
    for tool, cap in BATCHABLE.items():
        assert cap * worst_bytes(tool) <= PAYLOAD_LIMIT_BYTES, tool


def test_every_batchable_tool_exists_and_takes_a_symbol_alone(ticker_tools: dict):
    """Un outil renommé ou un paramètre devenu obligatoire casserait le lot
    à l'exécution, sans qu'aucun schéma ne le dise."""
    for tool in BATCHABLE:
        fn = ticker_tools[tool]
        params = inspect.signature(fn).parameters
        assert "symbol" in params, tool
        required = [
            n for n, p in params.items()
            if p.default is inspect.Parameter.empty and n != "symbol"
        ]
        assert required == [], (tool, required)


def test_register_returns_exactly_the_registered_ticker_tools():
    server = FastMCP("t")
    returned = register_ticker(server)
    registered = {t.name for t in run(server.list_tools())}
    assert set(returned) == registered
    assert len(returned) == 57  # + `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), hors lot : aucun pire cas mesuré sur dix titres, puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien) , puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien)


# --- Les refus, avant tout appel -------------------------------------------


class Recorder:
    def __init__(self, response=None, fail_on=()):
        self.calls: list[str] = []
        self.response = response
        self.fail_on = set(fail_on)

    async def __call__(self, symbol: str):
        self.calls.append(symbol)
        if symbol in self.fail_on:
            raise httpx.ReadTimeout("trop long")
        if self.response is not None:
            return self.response(symbol)
        return {"http_status": 200, "body": {"symbol": symbol}}


def test_a_heavy_tool_is_refused_with_its_measured_cap():
    rec = Recorder()
    out = run(run_batch("ticker_ohlcv", "AAPL,MSFT", {"ticker_ohlcv": rec}))
    assert out["error"] == "tool_not_batchable"
    assert out["http_status"] == 422
    assert "0 titre" in out["detail"]
    assert out["batchable"] == BATCHABLE
    assert rec.calls == []


def test_quality_is_refused_on_its_documented_worst_case():
    out = run(run_batch("ticker_quality", "A,B", {}))
    assert out["error"] == "tool_not_batchable"
    assert "1 titre" in out["detail"]


def test_an_unknown_tool_is_refused():
    out = run(run_batch("macro_us_series", "AAPL", {}))
    assert out["error"] == "tool_not_batchable"
    assert "pas un outil ticker" in out["detail"]


def test_too_many_symbols_is_refused_and_nothing_is_called():
    """Jamais tronqué : l'agent croirait tenir les trois titres demandés."""
    rec = Recorder()
    out = run(run_batch("ticker_fundamentals_long", "A,B,C", {"ticker_fundamentals_long": rec}))
    assert out["error"] == "too_many_symbols"
    assert (out["requested"], out["max_symbols"]) == (3, 2)
    assert rec.calls == []


def test_no_symbol_is_refused():
    out = run(run_batch("ticker_quote", " , ,", {"ticker_quote": Recorder()}))
    assert out["error"] == "no_symbols"


# --- Le relais ---------------------------------------------------------------


def test_each_response_is_relayed_unchanged_in_order_without_duplicates():
    def response(symbol):
        if symbol == "RIO":
            return {"http_status": 404, "error": "out_of_coverage", "symbol": "RIO"}
        return {"http_status": 200, "body": {"source": "fmp", "data": {"s": symbol}}}

    rec = Recorder(response)
    out = run(run_batch("ticker_dcf", " MPWR,RIO , MPWR,AIXA.DE", {"ticker_dcf": rec}))

    assert rec.calls == ["MPWR", "RIO", "AIXA.DE"]
    assert out["count"] == 3
    assert out["max_symbols"] == 5
    assert out["http_statuses"] == {"200": 2, "404": 1}
    assert out["results"][1] == {
        "symbol": "RIO",
        "response": {"http_status": 404, "error": "out_of_coverage", "symbol": "RIO"},
    }


def test_a_relay_failure_is_named_and_does_not_erase_the_others():
    rec = Recorder(fail_on={"KEX"})
    out = run(run_batch("ticker_quote", "MPWR,KEX,RS", {"ticker_quote": rec}))
    assert [r["symbol"] for r in out["results"]] == ["MPWR", "KEX", "RS"]
    assert out["results"][1]["response"]["error"] == "relay_failed"
    assert "ReadTimeout" in out["results"][1]["response"]["detail"]
    assert out["http_statuses"] == {"200": 2, "relay_failed": 1}


def test_an_oversized_whole_is_refused_entirely_not_truncated():
    """Un titre plus lourd que le pire cas du panel peut faire déborder."""
    fat = "x" * (PAYLOAD_LIMIT_BYTES // 2)
    rec = Recorder(lambda s: {"http_status": 200, "body": {"blob": fat}})
    out = run(run_batch("ticker_quote", "A,B,C", {"ticker_quote": rec}))
    assert out["error"] == "payload_too_large"
    assert out["bytes"] > out["limit"] == PAYLOAD_LIMIT_BYTES
    assert "results" not in out
    assert out["http_statuses"] == {"200": 3}


# --- L'outil servi ----------------------------------------------------------


def test_the_tool_is_served_with_its_description():
    from app.mcp_server import build_server

    tools = {t.name: t for t in run(build_server().list_tools())}
    batch = tools["tickers_batch"]
    assert set(batch.inputSchema["required"]) == {"tool", "symbols"}
    for phrase in ("INCHANGÉE", "PARAMÈTRES PAR DÉFAUT", "10 pour 20 outils",
                   "too_many_symbols", "tool_not_batchable", "L'UN APRÈS L'AUTRE"):
        assert phrase in batch.description, phrase
    # Chaque plafond annoncé dans la description est le plafond du code.
    for tool, cap in BATCHABLE.items():
        if cap < 10:
            assert f"`{tool}`" in batch.description, tool
