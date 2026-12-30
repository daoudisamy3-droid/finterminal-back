"""R121-1 — les fondamentaux tels que connus à une date : module, service, route, outil.

La fixture `tests/fixtures/pit/r121_panel.json` est le sous-ensemble du bulk
SEC (2026-11-23) qu'a lu R121-0 : les dix titres du panel, les balises des
chaînes `revenues`, `net_income` et `assets` plus celles du gel, les seules
lignes de rapports annuels (`python -m scripts.build_fixture_r121_pit`).
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.routes.ticker import router
from app.routing import _INTL_ROUTING, _US_ROUTING
from app.services import xbrl_facts, xbrl_pit
from tests.test_cik_resolution import _service

PANEL = json.loads(Path("tests/fixtures/pit/r121_panel.json").read_text(encoding="utf-8"))
GEL = json.loads(Path("docs/phase0/r121-pit-companyfacts.json").read_text(encoding="utf-8"))

# Les dix cas où le gel lisait une balise abandonnée (« première présente »,
# le piège de C2) : la chaîne par exercice sert un exercice plus récent.
TRAP = {
    ("BSX", "chiffre_affaires", "2022-03-15"), ("BSX", "chiffre_affaires", "2024-03-15"),
    ("BSX", "chiffre_affaires", "2026-03-15"), ("MPWR", "chiffre_affaires", "2022-03-15"),
    ("MPWR", "chiffre_affaires", "2024-03-15"), ("MPWR", "chiffre_affaires", "2026-03-15"),
    ("PODD", "chiffre_affaires", "2022-03-15"), ("RS", "resultat_net", "2022-03-15"),
    ("RS", "resultat_net", "2024-03-15"), ("RS", "chiffre_affaires", "2026-03-15"),
}
NOTION = {"chiffre_affaires": "revenues", "resultat_net": "net_income", "actif_total": "assets"}


def _run(coro):
    return asyncio.run(coro)


def _tag_known_at(symbol: str, concept: str, as_of: str) -> dict[str, Any] | None:
    """Dernier exercice connu à `as_of` pour UNE balise, par le chemin de l'app."""
    taxonomy, tag = concept.split(":")
    known = xbrl_pit.facts_as_of(PANEL[symbol], as_of)
    period = xbrl_facts.INSTANT if tag == "Assets" else xbrl_facts.DURATION
    series, _ = xbrl_facts.series_for_tag(
        (known["facts"].get(taxonomy) or {}), tag, period, "USD", taxonomy,
        xbrl_facts.MONETARY, xbrl_facts.fiscal_year_ends(known),
    )
    if not series:
        return None
    row = series[max(series)]
    row["accn"] = xbrl_pit._accn_of(xbrl_pit._accession_index(PANEL[symbol]), row)
    return row


# ---------------------------------------------------------------------------
# 1. Les 90 cas gelés de R121-0, rejoués balise par balise


@pytest.mark.parametrize(
    "case", GEL["c2"], ids=lambda c: f"{c['symbol']}-{c['notion']}-{c['date']}")
def test_les_90_cas_du_gel_rejoues(case: dict[str, Any]):
    if case["concept"] is None:  # « aucune série » : rien à rejouer balise par balise
        assert case["differs"] == "aucune_serie"
        return
    row = _tag_known_at(case["symbol"], case["concept"], case["date"])
    if case.get("known", True) is None:
        assert row is None
        return
    assert row is not None
    assert (row["end"], row["value"], row["filed"], row["accn"]) == (
        case["end"], float(case["val"]), case["filed"], case["accn"])


def test_rio_2021_deux_chiffres_selon_la_date():
    """C4 de R121-0, lu dans le texte des deux 20-F."""
    def profit_2021(as_of: str) -> float:
        known = xbrl_pit.facts_as_of(PANEL["RIO"], as_of)
        series, _ = xbrl_facts.series_for_tag(
            known["facts"]["ifrs-full"], "ProfitLoss", xbrl_facts.DURATION, "USD",
            xbrl_facts.IFRS, xbrl_facts.MONETARY)
        return series[2021]["value"]

    assert profit_2021("2022-03-15") == 22_575_000_000
    assert profit_2021("2024-03-15") == 22_597_000_000


# ---------------------------------------------------------------------------
# 2. La réponse : chaîne de balises par exercice, comparaison à aujourd'hui


@pytest.mark.parametrize("symbol,notion,as_of", sorted(TRAP))
def test_le_piege_de_la_balise_unique_ne_se_reproduit_pas(symbol: str, notion: str, as_of: str):
    gel = next(c for c in GEL["c2"]
               if (c["symbol"], c["notion"], c["date"]) == (symbol, notion, as_of))
    point = xbrl_pit.build(PANEL[symbol], as_of, 1)["concepts"][NOTION[notion]]["points"][0]
    assert point["end"] > gel["end"]
    assert point["filed"] <= as_of
    assert point["accn"] is not None


def test_bsx_chiffre_d_affaires_2021_et_non_2016():
    point = xbrl_pit.build(PANEL["BSX"], "2022-03-15", 1)["concepts"]["revenues"]["points"][0]
    assert (point["fiscal_year"], point["value"]) == (2021, 11_888_000_000)
    assert point["tag_used"] == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert point["accn"] == "0000885725-22-000006"


def test_rio_resultat_part_du_groupe_revise_depuis():
    body = xbrl_pit.build(PANEL["RIO"], "2022-03-15", 3)
    point = body["concepts"]["net_income"]["points"][0]
    assert (point["fiscal_year"], point["value"], point["filed"]) == (
        2021, 21_094_000_000, "2022-02-25")
    assert point["today_status"] == xbrl_pit.REVISED
    assert point["today"]["value"] == 21_115_000_000
    assert point["today"]["accn"] == "0001628280-24-006512"
    assert body["concepts"]["net_income"]["points"][1]["today_status"] == xbrl_pit.SAME
    assert body["concepts"]["net_income"]["points"][1]["today"] is None


def test_rien_n_est_servi_d_un_depot_posterieur_a_la_date():
    for symbol in PANEL:
        for as_of in GEL["dates"]:
            body = xbrl_pit.build(PANEL[symbol], as_of, xbrl_pit.MAX_YEARS)
            for block in body["concepts"].values():
                assert all(p["filed"] <= as_of for p in block["points"])
            nxt = body["next_annual_report"]
            assert nxt is None or nxt["filed"] > as_of


def test_les_derniers_exercices_d_abord_et_borne_years():
    points = xbrl_pit.build(PANEL["EOG"], "2024-03-15", 2)["concepts"]["revenues"]["points"]
    assert [p["fiscal_year"] for p in points] == [2023, 2022]


def test_avant_tout_rapport_annuel_rien_et_le_prochain_depot_nomme():
    body = xbrl_pit.build(PANEL["TTAN"], "2024-03-15")
    assert body["annual_reports_known"] == 0
    assert body["last_annual_report_known"] is None
    assert body["next_annual_report"]["filed"] == "2025-04-02"
    assert body["taxonomy"] is None and body["currency"] is None
    assert all(c["points"] == [] and c["reason"] is None for c in body["concepts"].values())


def test_concept_vide_avec_rapports_connus_nomme_sa_raison():
    body = xbrl_pit.build(PANEL["EOG"], "2024-03-15")
    assert body["annual_reports_known"] > 0
    # La fixture ne garde que trois notions : les 34 autres sont vides ici.
    assert body["concepts"]["operating_income"]["reason"] == xbrl_pit.NOT_REPORTED_BY_DATE


def test_le_filtre_ne_touche_pas_au_payload_d_origine():
    before = json.dumps(PANEL["RIO"], sort_keys=True)
    xbrl_pit.facts_as_of(PANEL["RIO"], "2020-01-01")
    assert json.dumps(PANEL["RIO"], sort_keys=True) == before


def test_une_ligne_sans_date_de_depot_n_est_pas_connue():
    facts = {"facts": {"us-gaap": {"Assets": {"units": {"USD": [
        {"end": "2020-12-31", "val": 1, "form": "10-K"},
        {"end": "2020-12-31", "val": 2, "form": "10-K", "filed": "2021-02-01"},
    ]}}}}}
    rows = xbrl_pit.facts_as_of(facts, "2026-01-01")["facts"]["us-gaap"]["Assets"]["units"]["USD"]
    assert [r["val"] for r in rows] == [2]


# ---------------------------------------------------------------------------
# 3. Rien de connu : la raison se lit dans l'index des dépôts


def _index(forms: list[str], dates: list[str], files: bool = False) -> dict[str, Any]:
    filings: dict[str, Any] = {"recent": {"form": forms, "filingDate": dates}}
    if files:
        filings["files"] = [{"name": "CIK0000000001-submissions-001.json"}]
    return {"filings": filings}


def test_raison_before_xbrl():
    idx = _index(["6-K", "20-F"], ["2018-05-01", "2018-03-01"], files=True)
    assert xbrl_pit.reason_without_report(idx, "2018-06-01") == xbrl_pit.BEFORE_XBRL


def test_raison_not_yet_public_index_complet():
    idx = _index(["10-K", "S-1"], ["2025-04-02", "2024-11-01"])
    assert xbrl_pit.reason_without_report(idx, "2024-03-15") == xbrl_pit.NOT_YET_PUBLIC


def test_raison_not_yet_public_page_recente_remonte_avant_la_date():
    idx = _index(["10-K", "8-K"], ["2025-04-02", "2020-01-01"], files=True)
    assert xbrl_pit.reason_without_report(idx, "2024-03-15") == xbrl_pit.NOT_YET_PUBLIC


def test_raison_index_ne_remonte_pas():
    idx = _index(["10-K", "8-K"], ["2025-04-02", "2023-01-01"], files=True)
    assert xbrl_pit.reason_without_report(idx, "2010-03-15") == xbrl_pit.INDEX_DOES_NOT_REACH_DATE


@pytest.mark.parametrize("idx", [None, {}, {"filings": {"recent": {"form": ["10-K"]}}}])
def test_raison_index_illisible(idx: Any):
    assert xbrl_pit.reason_without_report(idx, "2024-03-15") == xbrl_pit.INDEX_UNAVAILABLE


# ---------------------------------------------------------------------------
# 4. Le service


def _svc(symbol: str, index: Any = None, index_error: Exception | None = None):
    svc = _service("XOM")
    calls: dict[str, int] = {"submissions": 0}

    async def _facts(_: str) -> Any:
        return PANEL[symbol]

    async def _subs(_: str) -> Any:
        calls["submissions"] += 1
        if index_error is not None:
            raise index_error
        return index

    svc.get_company_facts = _facts  # type: ignore[method-assign]
    svc.get_submissions = _subs  # type: ignore[method-assign]
    return svc, calls


def test_service_sert_et_ne_lit_pas_l_index_quand_des_rapports_sont_connus():
    svc, calls = _svc("RIO")
    out = _run(svc.get_fundamentals_as_of("RIO", "2022-03-15"))
    assert out["reason"] is None
    assert out["cik_source"]["cik"] == "0000863064"
    assert out["concepts"]["net_income"]["points"][0]["today"]["value"] == 21_115_000_000
    assert calls["submissions"] == 0


def test_service_ttan_avant_son_introduction():
    idx = _index(["10-K", "S-1"], ["2025-04-02", "2024-11-22"])
    svc, calls = _svc("TTAN", idx)
    out = _run(svc.get_fundamentals_as_of("TTAN", "2024-03-15"))
    assert (out["annual_reports_known"], out["reason"]) == (0, xbrl_pit.NOT_YET_PUBLIC)
    assert calls["submissions"] == 1


def test_service_index_en_panne_raison_nommee():
    from app.exceptions import SourceUnavailableError

    svc, _ = _svc("TTAN", index_error=SourceUnavailableError("edgar", "HTTP 503"))
    out = _run(svc.get_fundamentals_as_of("TTAN", "2024-03-15"))
    assert out["reason"] == xbrl_pit.INDEX_UNAVAILABLE


# ---------------------------------------------------------------------------
# 5. La route et l'outil MCP


class _FakeEdgar:
    def __init__(self) -> None:
        self.seen: list[tuple[str, str, int]] = []

    async def get_fundamentals_as_of(self, symbol: str, as_of: str, years: int) -> dict[str, Any]:
        self.seen.append((symbol, as_of, years))
        return xbrl_pit.build(PANEL["RIO"], as_of, years)


@pytest.fixture
def client() -> Any:
    from app.routes.ticker import get_services

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    fake = _FakeEdgar()
    app.dependency_overrides[get_services] = lambda: (None, fake, None)
    test_client = TestClient(app)
    test_client.fake = fake  # type: ignore[attr-defined]
    return test_client


def test_route_enveloppe_et_parametres(client: Any):
    r = client.get("/api/v1/ticker/RIO/fundamentals/as-of?date=2022-03-15&years=2")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["source"], body["family"]) == ("edgar", "fundamentals_as_of")
    assert body["data"]["as_of"] == "2022-03-15"
    assert len(body["data"]["concepts"]["revenues"]["points"]) == 2
    assert client.fake.seen == [("RIO", "2022-03-15", 2)]


def test_route_years_par_defaut(client: Any):
    client.get("/api/v1/ticker/RIO/fundamentals/as-of?date=2022-03-15")
    assert client.fake.seen[-1][2] == xbrl_pit.DEFAULT_YEARS


@pytest.mark.parametrize("query", [
    "", "?date=15/03/2022", "?date=2022-03-15&years=0",
    f"?date=2022-03-15&years={xbrl_pit.MAX_YEARS + 1}",
    "?date=DEMAIN",
])
def test_route_refuse_en_422(client: Any, query: str):
    # La date de demain se calcule à l'EXÉCUTION, jamais à la collecte.
    query = query.replace("DEMAIN", (date.today() + timedelta(days=1)).isoformat())
    assert client.get(f"/api/v1/ticker/RIO/fundamentals/as-of{query}").status_code == 422
    assert client.fake.seen == []


def test_route_hors_us_404_out_of_coverage(client: Any):
    from app.main import app as real_app

    with TestClient(real_app) as real:
        real_app.dependency_overrides.update(client.app.dependency_overrides)
        try:
            r = real.get("/api/v1/ticker/RIO.L/fundamentals/as-of?date=2022-03-15")
        finally:
            real_app.dependency_overrides.clear()
    assert r.status_code == 404
    assert r.json()["error"] == "out_of_coverage"
    assert client.fake.seen == []


def test_famille_sec_seule():
    assert _US_ROUTING["fundamentals_as_of"] == ["edgar"]
    assert _INTL_ROUTING["fundamentals_as_of"] == []


def test_outil_mcp_relaie_vers_la_route(monkeypatch: pytest.MonkeyPatch):
    from app import mcp_tools_ticker
    from app.mcp_server import build_server

    seen: list[tuple[str, Any]] = []

    async def fake_relay(path: str, params: Any = None, **_: Any) -> dict[str, Any]:
        seen.append((path, params))
        return {"ok": True}

    monkeypatch.setattr(mcp_tools_ticker, "relay_get", fake_relay)
    server = build_server()
    _run(server.call_tool("ticker_fundamentals_as_of", {"symbol": "RIO", "date": "2022-03-15"}))
    _run(server.call_tool("ticker_fundamentals_as_of",
                          {"symbol": "RIO", "date": "2022-03-15", "years": 5}))
    assert seen == [
        ("/api/v1/ticker/RIO/fundamentals/as-of", {"date": "2022-03-15"}),
        ("/api/v1/ticker/RIO/fundamentals/as-of", {"date": "2022-03-15", "years": 5}),
    ]


def test_outil_mcp_en_lecture_seule():
    from app.mcp_server import build_server

    tool = {t.name: t for t in _run(build_server().list_tools())}["ticker_fundamentals_as_of"]
    assert tool.inputSchema["required"] == ["symbol", "date"]
    assert "filed <= as_of" in tool.description
