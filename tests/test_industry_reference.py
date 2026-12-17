"""R87 — références de secteur et de pays recopiées de Damodaran."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp_server import build_server
from app.services import industry_reference as ref

TODAY = date(2026, 12, 17)


def build(symbol: str, today: date = TODAY) -> dict:
    return ref.build(symbol, today)


def test_a_us_company_reads_the_US_table():
    out = build("EOG")
    assert out["industry"]["name"] == "Oil/Gas (Production and Exploration)"
    assert out["industry"]["region"] == "us"
    assert out["industry"]["firms"] == 142
    assert out["industry"]["cost_of_capital"] == pytest.approx(0.062476)
    assert out["industry"]["margins"]["operating"]["value"] == pytest.approx(0.254158)
    assert out["country"]["name"] == "United States"
    assert out["country"]["total_equity_risk_premium"] == pytest.approx(0.0442)


def test_a_foreign_company_listed_in_the_US_reads_its_HOME_region_and_says_how():
    """`RIO` et `NVO` n'ont aucune ligne new-yorkaise chez l'auteur."""
    rio = build("RIO")
    assert (rio["industry"]["name"], rio["industry"]["region"]) == ("Metals & Mining", "europe")
    assert rio["country"]["name"] == "United Kingdom"
    assert rio["matched_by"] == "company_name"
    assert build("NVO")["country"]["name"] == "Denmark"
    assert build("AIXA.DE")["matched_by"] == "symbol"


def test_the_bare_portfolio_symbol_resolves_like_its_quote():
    with TestClient(app) as client:
        body = client.get("/api/v1/ticker/AIXA/industry-reference").json()
    assert body["symbol"] == "AIXA.DE"
    assert body["data"]["industry"] == build("AIXA.DE")["industry"] | {
        "sources": body["data"]["industry"]["sources"]
    }


def test_an_unknown_symbol_is_null_with_its_reason_never_a_guess():
    out = build("BABA")
    assert out["industry"] is None and out["country"] is None
    assert out["unavailable_reason"] == "symbol_not_in_author_list"


def test_a_reassigned_symbol_is_refused():
    """`SATS` : EchoStar (« Cable TV ») chez l'auteur, Strive aujourd'hui."""
    out = build("SATS")
    assert out["industry"] is None
    assert out["unavailable_reason"] == "symbol_holder_changed_since_author_list"


def test_a_bank_has_no_operating_margin_and_it_is_not_zero():
    """L'auteur imprime 0,0 % d'opérationnel et 100 % de brut : des artefacts."""
    margins = build("JPM")["industry"]["margins"]
    for leg in ("operating", "gross"):
        assert margins[leg]["value"] is None
        assert margins[leg]["reason"] == "not_meaningful_for_this_industry"
    assert margins["net"]["value"] == pytest.approx(0.288885)


def test_every_block_names_author_vintage_file_and_link():
    out = build("EOG")
    for source in (*out["industry"]["sources"], out["country"]["source"]):
        assert source["author"] == "Aswath Damodaran (NYU Stern)"
        assert source["as_of"] and source["file"] and source["url"].endswith(source["file"])
        assert source["url"].startswith("https://pages.stern.nyu.edu/~adamodar/")
    assert out["industry"]["sources"][0]["as_of"] == "2026-01-05"
    assert out["country"]["source"]["as_of"] == "2026-07-01"


def test_age_is_served_and_goes_stale():
    assert build("EOG")["industry"]["sources"][0]["stale"] is False
    later = build("EOG", date(2027, 4, 1))
    assert later["industry"]["sources"][0]["stale"] is True
    assert later["country"]["source"]["stale"] is True


def test_personal_only_says_what_it_does_NOT_guarantee():
    """La clé de l'API est publique : le marqueur ne doit pas passer pour un verrou."""
    out = build("BABA")
    assert out["personal_only"] is True
    assert out["personal_only_enforced"] is False
    assert "clé" in out["personal_only_note"]


def test_a_country_without_figure_is_null_with_its_reason(monkeypatch):
    data = ref._data()
    monkeypatch.setitem(data["by_symbol"], "ZZTEST", ("Steel", "global", "Monaco"))
    out = build("ZZTEST")
    assert out["industry"]["name"] == "Steel"
    assert out["country"]["total_equity_risk_premium"] is None
    assert out["country"]["unavailable_reason"] == "country_not_published"


def test_every_frozen_symbol_points_to_a_published_industry():
    data = ref._data()
    for symbol, (industry, region, _) in data["by_symbol"].items():
        assert industry in data["regions"][region]["industries"], symbol


def test_the_route_serves_it_outside_the_US_too():
    with TestClient(app) as client:
        reply = client.get("/api/v1/ticker/aixa.de/industry-reference")
    assert reply.status_code == 200
    body = reply.json()
    assert body["symbol"] == "AIXA.DE"
    assert body["source"] == "damodaran"
    assert body["data"]["industry"]["name"] == "Semiconductor Equip"


def test_the_tool_is_registered():
    names = {t.name for t in asyncio.run(build_server().list_tools())}
    assert "ticker_industry_reference" in names
