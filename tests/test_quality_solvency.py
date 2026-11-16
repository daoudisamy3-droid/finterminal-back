"""Bloc `solvency` de `/quality` — couverture des intérêts, dette / EBITDA (R3-1).

Deux sortes d'entrées :

- les points RÉELS de la Phase 0 (`docs/phase0/ratios-solidite-brut.json`,
  dix titres lus par `ticker_fundamentals_long` le 2026-11-16) : le module de
  l'application doit rendre, titre par titre, le statut et la valeur que la
  sonde a mesurés (`docs/phase0/ratios-solidite.json`, tableau §5.1) ;
- des payloads minimaux écrits à la main, quand une garde se lit mieux sur
  trois lignes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.quality_scores import NOT_APPLICABLE, UNCLASSIFIED, compute_quality
from tests.test_quality_scores import BASE, _payload

PHASE0 = Path(__file__).parents[1] / "docs" / "phase0"
RATIOS = ("interest_coverage", "net_debt_to_ebitda", "gross_debt_to_ebitda")


def _solvency(values, **kw):
    return compute_quality(_payload(values), **kw)["years"][0]["solvency"]


def _phase0_payload(row: dict) -> dict:
    """Les points figés d'un titre, à son exercice de référence.

    `net_income` ancre l'exercice servi (règle de `compute_quality`) et
    `assets_current` classe le bilan : ni l'un ni l'autre n'entre dans le
    calcul de solvabilité.
    """
    year = row["reference_year"]
    values = {name: {year: float(point[0])} for name, point in row["points"].items()}
    values["net_income"] = {year: 1.0}
    values["assets_current"] = {year: 1.0}
    return _payload(values)


def _phase0():
    frozen = json.loads((PHASE0 / "ratios-solidite-brut.json").read_text(encoding="utf-8"))
    measured = json.loads((PHASE0 / "ratios-solidite.json").read_text(encoding="utf-8"))
    return [(s, row, measured["rows"][s]) for s, row in frozen["symbols"].items()]


@pytest.mark.parametrize("symbol,row,expected", _phase0(), ids=[s for s, _, _ in _phase0()])
def test_the_module_replays_the_phase0_table_title_by_title(symbol, row, expected):
    served = compute_quality(_phase0_payload(row))["years"][0]
    assert served["fiscal_year"] == row["reference_year"]
    solvency = served["solvency"]
    for name in RATIOS:
        block, want = solvency[name], expected[name]
        assert block["status"] == want["status"], name
        assert block.get("reason") == want.get("reason"), name
        if want["value"] is None:
            assert block["value"] is None, name
        else:
            assert round(block["value"], 4) == pytest.approx(want["value"], abs=1e-12), name
        # La sonde nommait le manque sans l'exercice ; le module, avec.
        assert block["missing_inputs"] == [
            f"{m}[{row['reference_year']}]" for m in want.get("missing_inputs", [])
        ], name
    # La sonde fusionnait base et raison ; le module les sert côte à côte.
    phase0_basis = expected["net_debt_to_ebitda"]["current_debt_basis"]
    assert (solvency["current_debt_basis"] or solvency["current_debt_reason"]) == phase0_basis
    want_ebitda = expected["ebitda"]
    assert solvency["ebitda"] == (None if want_ebitda is None else pytest.approx(want_ebitda))


def test_phase0_decision_holds_eight_of_ten_per_ratio():
    """C1 rejoué par le module : 8 titres sur 10 servables, les mêmes deux exclus."""
    not_servable = {name: set() for name in RATIOS}
    for symbol, row, _ in _phase0():
        solvency = compute_quality(_phase0_payload(row))["years"][0]["solvency"]
        for name in RATIOS:
            if solvency[name]["status"] not in ("computed", "undefined"):
                not_servable[name].add(symbol)
    assert not_servable["interest_coverage"] == {"RIO", "MPWR"}
    assert not_servable["net_debt_to_ebitda"] == {"TMDX", "MPWR"}
    assert not_servable["gross_debt_to_ebitda"] == {"TMDX", "MPWR"}


def test_three_ratios_by_hand():
    s = _solvency({**BASE, "depreciation_amortization": {2025: 6.0},
                   "interest_expense": {2025: 2.0}})
    ebitda = 14.0 + 6.0
    assert s["ebitda"] == ebitda
    assert s["interest_coverage"]["value"] == pytest.approx(14 / 2)
    assert s["gross_debt_to_ebitda"]["value"] == pytest.approx((40 + 5) / ebitda)
    assert s["net_debt_to_ebitda"]["value"] == pytest.approx((40 + 5 - 20) / ebitda)
    assert s["gross_debt"] == 45.0 and s["net_debt"] == 25.0
    assert s["current_debt_basis"] == "debt_current" and s["current_debt_reason"] is None
    for name in RATIOS:
        assert s[name]["status"] == "computed"
        assert s[name]["definition"] == name


def test_missing_long_term_debt_is_not_zero_debt():
    """MPWR : ni dette ni intérêts publiés — `null` nommé, jamais 0."""
    values = {k: v for k, v in BASE.items() if k != "long_term_debt"}
    s = _solvency({**values, "depreciation_amortization": {2025: 6.0}})
    for name in ("net_debt_to_ebitda", "gross_debt_to_ebitda"):
        assert s[name]["value"] is None
        assert s[name]["status"] == "missing_inputs"
        assert s[name]["missing_inputs"] == ["long_term_debt[2025]"]
    assert s["interest_coverage"]["missing_inputs"] == ["interest_expense[2025]"]
    assert s["gross_debt"] is None and s["net_debt"] is None


def test_missing_cash_only_blocks_net_debt():
    values = {k: v for k, v in BASE.items() if k != "cash_and_equivalents"}
    s = _solvency({**values, "depreciation_amortization": {2025: 6.0}})
    assert s["gross_debt_to_ebitda"]["status"] == "computed"
    assert s["net_debt_to_ebitda"]["missing_inputs"] == ["cash_and_equivalents[2025]"]


def test_unreported_current_debt_counts_zero_and_says_so():
    """La règle de l'EV/EBITDA servi : comptée 0, et la raison est servie."""
    values = {k: v for k, v in BASE.items() if k != "debt_current"}
    s = _solvency({**values, "depreciation_amortization": {2025: 6.0}})
    assert s["gross_debt_to_ebitda"]["value"] == pytest.approx(40 / 20)
    assert s["current_debt_basis"] is None
    assert s["current_debt_reason"] == "current_debt_not_reported"

    both = _solvency({**values, "depreciation_amortization": {2025: 6.0},
                      "long_term_debt_current": {2025: 2.0},
                      "short_term_borrowings": {2025: 3.0}})
    # Jamais la somme des deux composantes (elles se recouvrent).
    assert both["gross_debt_to_ebitda"]["value"] == pytest.approx(40 / 20)
    assert both["current_debt_reason"] == "current_debt_components_without_total"


def test_sign_guards_and_negative_measures():
    loss = _solvency({**BASE, "operating_income": {2025: -10.0},
                      "depreciation_amortization": {2025: 4.0},
                      "interest_expense": {2025: 2.0}})
    # Perte opérationnelle : la couverture négative est une mesure (TTAN, ARDX).
    assert loss["interest_coverage"]["value"] == pytest.approx(-5.0)
    assert loss["interest_coverage"]["status"] == "computed"
    for name in ("net_debt_to_ebitda", "gross_debt_to_ebitda"):
        assert loss[name]["value"] is None
        assert loss[name]["status"] == "undefined"
        assert loss[name]["reason"] == "non_positive_ebitda"
    assert loss["ebitda"] == -6.0

    no_interest = _solvency({**BASE, "depreciation_amortization": {2025: 6.0},
                             "interest_expense": {2025: 0.0}})
    assert no_interest["interest_coverage"]["status"] == "undefined"
    assert no_interest["interest_coverage"]["reason"] == "non_positive_interest_expense"

    net_cash = _solvency({**BASE, "depreciation_amortization": {2025: 6.0},
                          "cash_and_equivalents": {2025: 100.0}})
    # Trésorerie nette (AIXA.DE, 6525.T) : servie négative.
    assert net_cash["net_debt_to_ebitda"]["value"] == pytest.approx((45 - 100) / 20)


def test_unclassified_balance_sheet_gets_not_applicable():
    """Banque : la charge d'intérêts est son coût de production, pas un levier."""
    values = {k: v for k, v in BASE.items() if k not in ("assets_current", "liabilities_current")}
    s = _solvency({**values, "depreciation_amortization": {2025: 6.0},
                   "interest_expense": {2025: 2.0}})
    for name in RATIOS:
        assert s[name]["value"] is None
        assert s[name]["status"] == NOT_APPLICABLE
        assert s[name]["reason"] == UNCLASSIFIED
    assert s["ebitda"] is None


def test_coverage_counts_and_tags_include_the_new_inputs():
    q = compute_quality(_payload({**BASE, "depreciation_amortization": {2025: 6.0},
                                  "interest_expense": {2025: 2.0}}))
    counts = q["coverage"]["scores_computed"]
    for name in RATIOS:
        assert counts[name] == 1
    assert "interest_expense" in q["input_tags"]
