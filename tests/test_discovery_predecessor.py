"""D29-1 — les quatre étapes de découverte lisent l'entité qui dépose.

D28 (`#568`) calcule les ratios de `XOM` sur l'entité qui dépose les comptes
annuels (CIK 34088), mais la ligne garde le CIK de la table (la holding
2115436), et `refresh_discovery_metrics` joignait ses quatre étapes sur ce
CIK : Piotroski, Altman, SIC et capitalisation restaient `null`. Les quatre
décisions sont celles de `docs/phase0/decouverte-predecesseur.md`.

Fixture RÉELLE (`tests/fixtures/cik_resolution/XOM.json`) : companyfacts du
bulk de la holding et de l'entité qui dépose, et l'agrégat `entity_filter`
de l'index de la SEC, tels quels.
"""

from __future__ import annotations

import asyncio
import json
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.services import discovery_metrics as dm
from scripts import refresh_bulk_facts as rbf
from scripts import refresh_discovery_metrics as rdm

FIXTURES = Path(__file__).parent / "fixtures" / "cik_resolution"
TODAY = date(2026, 11, 25)
T = 2115436  # la holding, CIK de `company_tickers.json` et de la table
D = 34088  # Exxon Mobil Corp, qui dépose les 10-K
SCOPE = [("XOM", T)]


def _case() -> dict[str, Any]:
    return json.loads((FIXTURES / "XOM.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def archive(tmp_path_factory) -> Path:
    data = _case()
    path = tmp_path_factory.mktemp("bulk") / "companyfacts.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(f"CIK{T:010d}.json", json.dumps(data["mapped_facts"]))
        for cik, facts in data["candidate_facts"].items():
            zf.writestr(f"CIK{int(cik):010d}.json", json.dumps(facts))
    return path


# ---------------------------------------------------------------------------
# La résolution, partagée avec `refresh_bulk_facts`
# ---------------------------------------------------------------------------


def test_the_scan_finds_the_holding_as_case_c(archive):
    assert rbf.find_case_c(archive, SCOPE) == SCOPE


def test_the_reporting_entity_is_found_by_the_D28_rule(archive):
    counters = dict.fromkeys(rbf.PREDECESSOR_COUNTERS, 0)
    found = rbf.find_reporting_entities(
        archive, SCOPE, {"XOM": _case()["entity_search_buckets"]}, counters
    )
    assert list(found) == ["XOM"]
    assert int(found["XOM"][0]) == D
    assert counters["predecesseur_substitue"] == 1


def test_load_predecessors_maps_the_symbol_to_the_filing_cik(archive, monkeypatch):
    async def filers(symbols):
        assert symbols == ["XOM"]
        return {"XOM": _case()["entity_search_buckets"]}

    monkeypatch.setattr(rbf, "fetch_annual_filers", filers)
    assert asyncio.run(rdm.load_predecessors(archive, SCOPE)) == {"XOM": D}


def test_no_case_c_means_no_call_to_the_index(archive, monkeypatch):
    async def filers(symbols):
        raise AssertionError("l'index ne doit pas être appelé")

    monkeypatch.setattr(rbf, "fetch_annual_filers", filers)
    assert asyncio.run(rdm.load_predecessors(archive, [("XOM", D)])) == {}


# ---------------------------------------------------------------------------
# `bulk` : les scores lus sous l'entité qui dépose, ligne au CIK de la table
# ---------------------------------------------------------------------------


def test_bulk_under_the_holding_alone_is_empty(archive):
    rows, _ = rdm.build_bulk_rows(archive, SCOPE, TODAY)
    assert rows[0]["piotroski"] is None


def test_bulk_reads_the_filing_entity_and_keeps_the_table_cik(archive):
    rows, counters = rdm.build_bulk_rows(archive, SCOPE, TODAY, {"XOM": D})
    (row,) = rows
    assert row["cik"] == T
    assert row["piotroski"] is not None
    assert row["total_debt"] is not None
    assert counters["lus_sous_le_predecesseur"] == 1


# ---------------------------------------------------------------------------
# `market` : la FORME du dépôt empruntée dans la bande, les actions de la holding
# ---------------------------------------------------------------------------


def _market(archive: Path, cover_ratio: float, predecessors: dict[str, int] | None):
    shares = rdm.read_archive_shares(archive, SCOPE, predecessors)
    filer = rdm.read_archive_shares(archive, [("XOM", D)])[D]
    end = dm.shares_candidates(filer)[0]["value"]  # 4 179 000 000 au 2025-12-31
    assert end == 4_179_000_000
    cover = {T: {"val": float(end) * cover_ratio, "end": "2026-09-30"}}
    prices = {"XOM": {"close": 158.23, "close_date": date(2026, 11, 24)}}
    rows, counters = rdm.build_market_rows(
        SCOPE, cover, prices, shares, {}, TODAY, predecessors
    )
    return rows[0], counters


def test_market_without_predecessor_stays_unverified(archive):
    row, _ = _market(archive, 0.976, None)
    assert row["market_cap_status"] == dm.MARKET_CAP_UNVERIFIED
    assert row["market_cap"] is None


def test_market_borrows_the_form_inside_the_band(archive):
    """XOM : 4 079 222 444 actions en page de garde / 4 179 000 000 = 0,976."""
    row, counters = _market(archive, 0.976, {"XOM": D})
    assert row["market_cap_status"] == dm.MARKET_CAP_COMPUTED
    assert row["cik"] == T
    # Les actions restent celles de la page de garde de la holding.
    assert row["shares_basis"] == dm.SHARES_BASIS_COVER_PAGE
    assert row["market_cap"] == pytest.approx(158.23 * 4_179_000_000 * 0.976, rel=1e-9)
    assert counters["forme_empruntee_au_predecesseur"] == 1


def test_market_refuses_outside_the_band(archive):
    """DMRC : 1,264 — pas la même base d'actions, la capitalisation reste `null`."""
    row, counters = _market(archive, 1.264, {"XOM": D})
    assert row["market_cap_status"] == dm.MARKET_CAP_UNVERIFIED
    assert row["market_cap"] is None
    assert counters["forme_non_empruntee"] == 1


def test_borrow_needs_a_cover_page_and_an_annual_count():
    assert rdm.borrowed_share_form(None, {"concepts": {}}) is None
    assert rdm.borrowed_share_form({"val": 1e9, "end": "2026-09-30"}, None) is None


# ---------------------------------------------------------------------------
# `classification` : le SIC de D seulement quand la holding n'en a aucun
# ---------------------------------------------------------------------------


def _sic(code: int, country: str) -> dict[str, Any]:
    letter, label = dm.sic_division(code)
    return {"sic": code, "sic_division": letter, "sic_description": label,
            "country_incorporation": country}


def test_classification_reads_D_when_the_holding_is_absent():
    rows = rdm.build_classification_rows(SCOPE, {D: _sic(2911, "NJ")}, {"XOM": D}, TODAY)
    (row,) = rows
    assert row["cik"] == T and row["sic"] == 2911


def test_classification_keeps_the_holding_when_it_has_a_code():
    """XPRO : `KY` sous la holding, `NL` sous D — la règle 4 garde T."""
    known = {T: _sic(1389, "KY"), D: _sic(1389, "NL")}
    (row,) = rdm.build_classification_rows(SCOPE, known, {"XOM": D}, TODAY)
    assert row["country_incorporation"] == "KY"


def test_classification_without_predecessor_is_unchanged():
    assert rdm.build_classification_rows(SCOPE, {D: _sic(2911, "NJ")}, {}, TODAY) == []


# ---------------------------------------------------------------------------
# `insiders` : les dépôts des deux CIK unis sous la ligne de la table
# ---------------------------------------------------------------------------


def _bucket(cik: int, buyers: set[str], n: int, value: str, first, last) -> dict[str, Any]:
    return {"cik": cik, "symbol": "XOM", "buyers": set(buyers), "transactions": n,
            "value": Decimal(value), "first_trade": first, "last_trade": last}


def test_insiders_union_counts_each_insider_once():
    aggregates = {
        T: _bucket(T, {"A", "B"}, 2, "100", date(2026, 2, 1), date(2026, 2, 3)),
        D: _bucket(D, {"B", "C"}, 3, "50", date(2026, 1, 5), date(2026, 2, 2)),
    }
    merged = rdm.merge_predecessor_insiders(aggregates, SCOPE, {"XOM": D})
    bucket = merged[T]
    assert bucket["buyers"] == {"A", "B", "C"}
    assert bucket["transactions"] == 5
    assert bucket["value"] == Decimal("150")
    assert (bucket["first_trade"], bucket["last_trade"]) == (date(2026, 1, 5), date(2026, 2, 3))
    # L'agrégat d'origine n'est pas modifié.
    assert aggregates[T]["buyers"] == {"A", "B"}
    rows = dm.insider_rows(merged, {T: "XOM"}, (None, None), "2026q1", TODAY)
    assert [(r["cik"], r["insider_buyers"]) for r in rows] == [(T, 3)]


def test_insiders_only_under_D_land_on_the_table_cik():
    aggregates = {D: _bucket(D, {"C"}, 1, "10", date(2026, 1, 5), date(2026, 1, 5))}
    merged = rdm.merge_predecessor_insiders(aggregates, SCOPE, {"XOM": D})
    assert merged[T]["buyers"] == {"C"} and merged[T]["cik"] == T


# ---------------------------------------------------------------------------
# Le point d'entrée : une seule résolution pour plusieurs étapes
# ---------------------------------------------------------------------------


def test_several_stages_in_one_process():
    assert rdm.parse_stages(["bulk", "classification", "insiders"]) == (
        "bulk", "classification", "insiders")
    assert rdm.parse_stages(None) == rdm.STAGES
    assert rdm.parse_stages(["all"]) == rdm.STAGES
    assert rdm.parse_stages(["insiders", "market"]) == ("market", "insiders")
