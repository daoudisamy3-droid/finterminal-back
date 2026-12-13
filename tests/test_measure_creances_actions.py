"""Sonde de la dette D159 : les trois valeurs candidates, et la sortie 3."""

from __future__ import annotations

from app.services.xbrl_facts import USGAAP, fiscal_year_ends
from scripts import measure_creances_actions as m

END = "2025-12-31"


def _facts(**tags):
    """Un 10-K par valeur : {tag: [(valeur, dépôt)]}, plus une durée annuelle."""
    gaap = {"Revenues": {"units": {"USD": [
        {"val": 1, "start": "2025-01-01", "end": END, "filed": "2026-02-01", "accn": "a", "form": "10-K"}]}}}
    for tag, rows in tags.items():
        unit = "shares" if "Shares" in tag else "USD"
        gaap[tag] = {"units": {unit: [
            {"val": v, "end": END, "filed": filed, "accn": "a", "form": "10-K"} for v, filed in rows]}}
    return {"facts": {USGAAP: gaap}}


def _candidates(facts):
    return m.candidates(facts, "USD", fiscal_year_ends(facts))


def test_bsx_values_are_the_filed_ones():
    out = _candidates(_facts(
        AccountsNotesAndLoansReceivableNetCurrent=[(2926, "2026-02-01")],
        AccountsReceivableGrossCurrent=[(3058, "2026-02-01")],
        AllowanceForDoubtfulAccountsReceivableCurrent=[(132, "2026-02-01")],
        CommonStockSharesIssued=[(1_746_290_165, "2026-02-01")],
        TreasuryStockCommonShares=[(263_289_848, "2026-02-01")],
    ))
    assert out["A1"] == out["A2"] == {2025: 2926.0}
    assert out["B"] == {2025: 1_483_000_317.0}


def test_a2_needs_the_identity_and_b_never_assumes_zero_treasury():
    out = _candidates(_facts(
        AccountsNotesAndLoansReceivableNetCurrent=[(2926, "2026-02-01")],
        AccountsReceivableGrossCurrent=[(4000, "2026-02-01")],
        AllowanceForDoubtfulAccountsReceivableCurrent=[(132, "2026-02-01")],
        CommonStockSharesIssued=[(100, "2026-02-01")],
    ))
    assert out["A1"] == {2025: 2926.0}
    assert out["A2"] == {}
    assert out["B"] == {}


def test_both_share_legs_come_from_the_same_filing():
    """Actions émises redéposées après une division, actions propres non."""
    out = _candidates(_facts(
        CommonStockSharesIssued=[(100, "2026-02-01"), (1000, "2027-02-01")],
        TreasuryStockShares=[(10, "2026-02-01")],
    ))
    assert out["B"] == {2025: 90.0}


def test_missing_archive_exits_3_and_writes_nothing(tmp_path):
    out = tmp_path / "out.json"
    assert m.main(["--archive", str(tmp_path / "absent.zip"), "--out", str(out)]) == 3
    assert not out.exists()
