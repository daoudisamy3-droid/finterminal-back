"""D33 — le passif reconstruit, servi à part et nommé comme tel.

Décision de Daoudi du 2026-12-27 (option A, `#1421`). La règle est celle de
la Phase 0 (`docs/phase0/passif-reconstruit.md`) ; `EOG_passif.json` et
`KEX_passif.json` sont des extraits du bulk SEC du 2026-11-23, écrits par
`scripts/measure_passif_reconstruit_servi.py --fixture`, jamais à la main.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import xbrl_facts
from app.services.quality_scores import compute_quality
from app.services.tear_sheet import _quality

ROOT = Path(__file__).parent / "fixtures" / "quality"


def _fundamentals(symbol: str) -> dict:
    facts = json.loads((ROOT / f"{symbol}_passif.json").read_text(encoding="utf-8"))
    return xbrl_facts.extract_fundamentals(facts)


def _facts(**tags: float) -> dict:
    """Un bilan 10-K au 31/12/2025, déposé le 2026-02-20."""
    row = {"end": "2025-12-31", "filed": "2026-02-20", "form": "10-K", "fy": 2025, "fp": "FY"}
    gaap = {t: {"units": {"USD": [{**row, "val": v}]}} for t, v in tags.items()}
    return {"cik": 1, "entityName": "Test", "facts": {"us-gaap": gaap}}


def _block(facts: dict) -> dict:
    return xbrl_facts.extract_fundamentals(facts)["liabilities_reconstructed"]


def test_eog_is_rebuilt_to_the_published_yahoo_total():
    """Phase 0 : 51 799 − 29 833 = 21 966 M$, le total que Yahoo publie."""
    f = _fundamentals("EOG")
    assert f["concepts"]["liabilities"]["series"] == []
    block = f["liabilities_reconstructed"]
    row = next(r for r in block["series"] if r["year"] == 2025)
    assert row["value"] == 21_966_000_000.0
    assert row["components"] == {"LiabilitiesAndStockholdersEquity": 51_799_000_000.0,
                                 "StockholdersEquity": 29_833_000_000.0}
    assert row["minority_interest_filed"] is False
    assert block["within_1_percent"] == 0.9536
    # Lu dans le dépôt de chaque total : tous les exercices, et 2022 recoupé
    # au MCP (Yahoo, « Total Liabilities Net Minority Interest »).
    assert block["withheld"] == []
    assert next(r for r in block["series"] if r["year"] == 2022)["value"] == 16_592_000_000.0


def test_kirby_reads_equity_with_minority_interest():
    row = next(r for r in _fundamentals("KEX")["liabilities_reconstructed"]["series"]
               if r["year"] == 2025)
    assert row["value"] == pytest.approx(2_625_252_000.0)
    assert row["minority_interest_filed"] is True


def test_eog_z_double_prime_is_served_and_says_reconstructed():
    quality = compute_quality(_fundamentals("EOG"))
    year = quality["years"][0]
    z2 = year["altman"]["z_double_prime"]
    assert year["fiscal_year"] == 2025
    assert z2["value"] is not None
    assert z2["missing_inputs"] == []
    assert z2["reconstructed_inputs"] == ["liabilities[2025]"]
    assert z2["x4"] == pytest.approx(29_833 / 21_966)
    assert quality["liabilities_reconstruction"]["doc"] == "docs/phase0/passif-reconstruit.md"
    # Les scores qui ne lisent pas le passif total ne s'en réclament pas.
    for name in ("springate", "grover", "beneish"):
        assert year[name]["reconstructed_inputs"] == []
        assert "liabilities[2025]" not in year[name]["missing_inputs"]


def test_tear_sheet_carries_the_reconstructed_mark():
    body = {"data": compute_quality(_fundamentals("EOG"))}
    altman = _quality(body, "sec")["altman_z"]
    assert altman["reconstructed_inputs"] == ["liabilities[2025]"]


def test_a_published_total_is_never_replaced():
    block = _block(_facts(Liabilities=70.0, LiabilitiesAndStockholdersEquity=100.0,
                          StockholdersEquity=20.0))
    assert block["series"] == [] and block["withheld"] == []


@pytest.mark.parametrize("tags, reason", [
    ({"StockholdersEquity": 20.0}, None),  # pas de total passif + fonds propres : rien
    ({"LiabilitiesAndStockholdersEquity": 100.0}, "equity_not_filed"),
    ({"LiabilitiesAndStockholdersEquity": 100.0, "StockholdersEquity": 100.0}, "non_positive"),
    ({"LiabilitiesAndStockholdersEquity": 100.0, "StockholdersEquity": 80.0,
      "LiabilitiesCurrent": 30.0}, "below_current_liabilities"),
])
def test_failed_reconstruction_is_null_with_its_reason(tags, reason):
    block = _block(_facts(**tags))
    assert block["series"] == []
    assert block["withheld"] == ([] if reason is None else [{"year": 2025, "reason": reason}])


def test_temporary_equity_is_subtracted():
    block = _block(_facts(LiabilitiesAndStockholdersEquity=100.0, StockholdersEquity=20.0,
                          MinorityInterest=5.0,
                          TemporaryEquityCarryingAmountAttributableToParent=10.0))
    assert block["series"][0]["value"] == 65.0
    assert block["series"][0]["minority_interest_filed"] is True


def test_components_are_read_in_the_filing_of_the_total():
    """Les fonds propres redéposés par un 10-K plus récent ne s'y mêlent pas."""
    facts = _facts(LiabilitiesAndStockholdersEquity=100.0, StockholdersEquity=20.0)
    rows = facts["facts"]["us-gaap"]["StockholdersEquity"]["units"]["USD"]
    rows.append({**rows[0], "filed": "2027-02-20", "val": 25.0})
    assert _block(facts)["series"][0]["value"] == 80.0
    rows.pop(0)
    assert _block(facts)["withheld"] == [{"year": 2025, "reason": "equity_not_filed"}]


def test_a_component_filed_twice_with_two_values_is_withheld():
    facts = _facts(LiabilitiesAndStockholdersEquity=100.0, StockholdersEquity=20.0)
    rows = facts["facts"]["us-gaap"]["StockholdersEquity"]["units"]["USD"]
    rows.append({**rows[0], "val": 21.0})
    assert _block(facts)["withheld"] == [
        {"year": 2025, "reason": "component_filed_twice_with_two_values"}]


def test_ifrs_issuer_gets_no_reconstruction():
    row = {"end": "2025-12-31", "filed": "2026-03-01", "form": "20-F", "fy": 2025, "fp": "FY"}
    facts = {"cik": 2, "entityName": "Ifrs", "facts": {"ifrs-full": {
        "Assets": {"units": {"EUR": [{**row, "val": 100.0}]}},
        "Equity": {"units": {"EUR": [{**row, "val": 40.0}]}},
    }}}
    block = _block(facts)
    assert block["reason"] == "measured_on_us_gaap_only"
    assert block["series"] == []
