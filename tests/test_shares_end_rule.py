"""D20-2 — la règle « un rapport moyenne diluée / fin d'exercice hors [0,9 ; 1,1]
retire la série de fin d'exercice du symbole ».

Entrées : les gels RÉELS de la Phase 0 (`docs/phase0/actions-fin-exercice-brut.json`,
42 cotations ; `actions-fin-exercice-regle-brut.json`, 32 cotations neuves),
jamais des valeurs écrites à la main. Les attendus sont ceux que les deux
mesures ont rendus AVANT le code (D20-0 §5, D20-1 §5).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import yf_fundamentals as yf

PHASE0 = Path(__file__).parent.parent / "docs" / "phase0"

# D20-1 §4 K2 : exactement ces huit symboles sur les 42 de D20-0.
EXPECTED_D20_0 = {"BRK-B", "BH-A", "AKO-A", "AKO-B", "PBR-A", "BF-A", "BF-B", "GEF-B"}
# D20-1 §5 : trois symboles sur les 32 neufs.
EXPECTED_D20_1 = {"005935.KS", "PRX.AS", "BBD-B.TO"}


def _symbols(name: str) -> list[dict]:
    return json.loads((PHASE0 / name).read_text(encoding="utf-8"))["symbols"]


def _concepts(entry: dict) -> dict:
    """Les deux séries que la règle lit, rebâties telles que `_series_for` les sert."""
    def block(key: str) -> dict:
        return {
            "series": [
                {"year": r["year"], "end": r["end"], "value": r[key]}
                for r in entry["years"]
                if r.get(key) is not None
            ]
        }

    return {yf.SHARES_END: block("shares_outstanding_end"),
            yf.SHARES_AVG: block("shares_outstanding_diluted")}


def _withheld(file: str) -> set[str]:
    out = set()
    for entry in _symbols(file):
        if entry.get("http_status") != 200:
            continue
        concepts = _concepts(entry)
        check = yf.withhold_shares_end(concepts)
        if check and check["status"] == "withheld":
            assert concepts[yf.SHARES_END]["series"] == []
            out.add(entry["symbol"])
        elif check:
            assert concepts[yf.SHARES_END]["series"]  # série saine intacte
    return out


def test_replay_of_the_42_listings_of_d20_0_withholds_exactly_the_eight():
    assert _withheld("actions-fin-exercice-brut.json") == EXPECTED_D20_0


def test_replay_of_the_32_new_listings_of_d20_1_withholds_exactly_the_three():
    assert _withheld("actions-fin-exercice-regle-brut.json") == EXPECTED_D20_1


def test_the_withheld_block_serves_every_value_yahoo_gave_and_never_redresses():
    entry = next(e for e in _symbols("actions-fin-exercice-brut.json") if e["symbol"] == "BF-B")
    concepts = _concepts(entry)
    check = yf.withhold_shares_end(concepts)
    row = next(r for r in check["rows"] if r["year"] == 2025)
    assert row["shares_outstanding_end"] == 951_094_000
    assert row["shares_outstanding_diluted"] == 472_950_000
    assert row["ratio"] == pytest.approx(472_950_000 / 951_094_000, rel=1e-12)
    assert row["outside_band"] is True
    assert check["band"] == [0.9, 1.1]
    # La moyenne n'est PAS recopiée à la place du nombre retiré.
    assert concepts[yf.SHARES_END]["series"] == []
    assert concepts[yf.SHARES_AVG]["series"]


def test_a_year_without_an_average_is_not_checked_and_removes_nothing():
    concepts = {
        yf.SHARES_END: {"series": [{"year": 2025, "end": "2025-12-31", "value": 1_000.0}]},
        yf.SHARES_AVG: {"series": []},
    }
    assert yf.withhold_shares_end(concepts) is None
    assert concepts[yf.SHARES_END]["series"]


def test_the_band_is_closed_at_both_ends():
    def run(avg: float):
        c = {
            yf.SHARES_END: {"series": [{"year": 2025, "end": "2025-12-31", "value": 100.0}]},
            yf.SHARES_AVG: {"series": [{"year": 2025, "end": "2025-12-31", "value": avg}]},
        }
        return yf.withhold_shares_end(c)["status"]

    assert run(90.0) == "served" and run(110.0) == "served"
    assert run(89.9) == "withheld" and run(110.1) == "withheld"


def test_the_payload_names_the_withdrawal_and_counts_the_concept_as_missing():
    entry = next(e for e in _symbols("actions-fin-exercice-brut.json") if e["symbol"] == "BRK-B")
    income = {"Diluted Average Shares": {r["end"]: r["shares_outstanding_diluted"]
                                         for r in entry["years"]
                                         if r.get("shares_outstanding_diluted") is not None}}
    balance = {"Ordinary Shares Number": {r["end"]: r["shares_outstanding_end"]
                                          for r in entry["years"]
                                          if r.get("shares_outstanding_end") is not None}}
    out = yf.build_fundamentals_long(income, balance, {}, {"currency": "USD", "financialCurrency": "USD"})
    assert out["concepts"][yf.SHARES_END]["series"] == []
    assert yf.SHARES_END in out["coverage"]["missing_concepts"]
    assert out["coverage"]["shares_end_check"]["status"] == "withheld"
    assert any("shares_outstanding_end" in n for n in out["coverage"]["notes"])
    assert out["concepts"][yf.SHARES_AVG]["series"]
