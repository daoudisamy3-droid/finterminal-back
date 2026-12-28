"""Lot 3-1a — les ratios financiers MSCI et S&P, rejoués sur le gel du lot 3-0.

Le gel `docs/phase0/filtre-sectoriel.json` porte, pour les 11 titres du panel
(détenus et suivis, relus au MCP le 2026-12-27), le bilan et le compte de
résultat du dernier exercice, les clôtures mensuelles, les nombres d'actions
datés et les divisions. Les nombres attendus sont ceux de
`docs/phase0/filtre-sectoriel.md` §2.1, à deux décimales près.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import shariah_ratios as SR

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
GEL = json.loads((PHASE0 / "filtre-sectoriel.json").read_text(encoding="utf-8"))
LAST_CLOSED_MONTH = "2026-11"  # gel lu le 2026-12-27 : décembre n'est pas clos

# §2.1, en pour cent : MSCI dette, cash, créances + cash ; S&P dette, cash ; intérêts.
TABLE_2_1 = {
    "RIO": (18.36, 5.82, 7.89, 19.31, 6.12, 0.12),
    "AIXA.DE": (0.45, 21.60, 34.17, 0.17, 8.34, 0.17),
    "EOG": (16.23, 6.56, 11.73, 12.05, 4.87, 0.92),
    "TMDX": (48.60, 45.71, 53.60, 14.84, 13.96, None),
    "TTAN": (2.94, 24.57, 27.78, None, None, 1.97),
    "BSX": (26.19, 4.50, 11.20, 9.89, 1.70, 0.14),
    "ADBE": (22.54, 22.36, 30.31, 3.92, 3.89, 1.10),
    "PODD": (29.75, 22.45, 38.47, 5.96, 4.49, 1.27),
    "NAVN": (10.20, 43.34, 55.97, None, None, 1.30),
    "RS": (16.77, 2.09, 16.93, 10.24, 1.28, 0.03),
    "MPWR": (0.48, 29.96, 36.05, 0.04, 2.80, 1.03),
}


def _serve(symbol: str, **over) -> dict:
    row = GEL["rows"][symbol]
    kwargs = dict(
        balance=row["balance"],
        fiscal_period=row["period"],
        income=row["income"],
        income_period=row["income_period"],
        monthly_close=row["monthly_close"],
        shares=row["shares"],
        splits=row["splits"],
        quote_currency=row["currency"],
        financial_currency=row["info"]["financialCurrency"],
        last_closed_month=LAST_CLOSED_MONTH,
    )
    kwargs.update(over)
    return SR.shariah_ratios(**kwargs)


def _pct(block: dict, key: str):
    return block["ratios"][key]["value_pct"]


@pytest.mark.parametrize("symbol", sorted(TABLE_2_1))
def test_msci_ratios_replay_phase0(symbol):
    debt, cash, recv, *_ = TABLE_2_1[symbol]
    msci = _serve(symbol)["msci"]
    assert _pct(msci, "total_debt") == pytest.approx(debt, abs=0.005)
    assert _pct(msci, "cash_and_interest_bearing_securities") == pytest.approx(cash, abs=0.005)
    assert _pct(msci, "receivables_and_cash") == pytest.approx(recv, abs=0.005)
    assert msci["missing_inputs"] == []


@pytest.mark.parametrize("symbol", sorted(s for s in TABLE_2_1 if s != "RIO"))
def test_sp_ratios_replay_phase0(symbol):
    """RIO à part : sa pointe de janvier 2026 s'écarte (§2.2 point 3)."""
    *_, debt, cash, _ = TABLE_2_1[symbol]
    sp = _serve(symbol)["sp"]
    if debt is None:
        assert _pct(sp, "leverage") is None and _pct(sp, "cash") is None
        assert sp["denominator"]["value"] is None
        assert sp["denominator"]["reason"] == SR.FEWER_THAN_36_MONTHS
        assert sp["ratios"]["leverage"]["reason"] == SR.FEWER_THAN_36_MONTHS
        return
    assert _pct(sp, "leverage") == pytest.approx(debt, abs=0.005)
    assert _pct(sp, "cash") == pytest.approx(cash, abs=0.005)
    assert sp["denominator"]["months_with_value"] == 36 and sp["denominator"]["reason"] is None


def test_rio_spike_is_removed_and_moves_the_average_by_the_measured_amount():
    """§2.2 point 3 : 1 996 M d'actions les 22/01 et 04/02/2026, +0,78 % sur la moyenne."""
    row = GEL["rows"]["RIO"]
    assert SR.spikes(row["shares"]) == ["2026-01-22", "2026-02-04"]
    served = _serve("RIO")["sp"]["denominator"]
    raw = sum(
        row["monthly_close"][m] * row["shares"][max(d for d in row["shares"] if d <= f"{m}-31")]
        for m in SR.month_window(LAST_CLOSED_MONTH)
    ) / 36
    assert raw / served["value"] - 1 == pytest.approx(0.0078, abs=0.00005)
    assert served["spikes_removed"] == ["2026-01-22", "2026-02-04"]
    # 19,31 % sur la moyenne brute de la Phase 0, donc 19,31 × 1,0078 une fois la pointe écartée.
    assert _pct(_serve("RIO")["sp"], "leverage") == pytest.approx(19.31 * 1.0078, abs=0.01)


def test_spikes_found_on_the_panel_are_those_of_phase0():
    """§2.2 point 3 : TMDX trois relevés en pointe, ADBE et MPWR un chacun, aucun ailleurs hors RIO."""
    counts = {s: len(SR.spikes(GEL["rows"][s]["shares"])) for s in TABLE_2_1}
    assert counts["TMDX"] == 3 and counts["ADBE"] == 1 and counts["MPWR"] == 1
    assert counts["RIO"] == 2  # une seule marche de deux relevés
    assert all(n == 0 for s, n in counts.items() if s not in {"RIO", "TMDX", "ADBE", "MPWR"})


@pytest.mark.parametrize("symbol", sorted(TABLE_2_1))
def test_interest_share_replays_phase0_and_null_is_not_zero(symbol):
    expected = TABLE_2_1[symbol][5]
    block = _serve(symbol)["interest_income_share"]
    if expected is None:
        assert block["value_pct"] is None
        assert block["reason"] == SR.INTEREST_INCOME_NOT_SERVED
    else:
        assert block["value_pct"] == pytest.approx(expected, abs=0.005)
        assert block["reason"] is None


def test_tmdx_reads_differently_under_the_two_denominators():
    """§2.1 : dette à 48,60 % de l'actif (au-delà de la sortie MSCI de 35 %), 14,84 % de la capitalisation."""
    out = _serve("TMDX")
    assert out["msci"]["ratios"]["total_debt"]["reading"] == SR.ABOVE_EXIT_BUFFER
    assert out["sp"]["ratios"]["leverage"]["reading"] == SR.BELOW_MAXIMUM


def test_ttan_and_navn_name_their_first_month_and_months_available():
    navn = _serve("NAVN")["sp"]["denominator"]
    ttan = _serve("TTAN")["sp"]["denominator"]
    assert (ttan["first_monthly_close"], ttan["months_with_value"]) == ("2024-12", 24)
    assert (navn["first_monthly_close"], navn["months_with_value"]) == ("2025-10", 14)
    # Jamais la capitalisation du jour à la place.
    assert ttan["value"] is None and navn["value"] is None


def test_cash_line_read_is_named_and_is_the_wide_one():
    """§2.2 point 4 : la ligne qui porte aussi les placements, et la réponse la nomme."""
    inputs = _serve("RIO")["inputs"]
    assert inputs["cash_and_interest_bearing_securities"]["line"] == (
        "Cash Cash Equivalents And Short Term Investments"
    )
    assert inputs["cash_and_interest_bearing_securities"]["value"] == 7452000000.0
    assert inputs["total_debt"]["line"] == "Total Debt"


# --- cas synthétiques : ce que le panel ne montre pas ------------------------


def _synthetic(**over) -> dict:
    months = SR.month_window("2026-11")
    base = dict(
        balance={
            "Total Debt": 300.0,
            "Cash Cash Equivalents And Short Term Investments": 100.0,
            "Accounts Receivable": 200.0,
            "Total Assets": 1000.0,
        },
        fiscal_period="2025-12-31",
        income={"Interest Income": 5.0, "Operating Revenue": 95.0},
        income_period="2025-12-31",
        monthly_close={m: 10.0 for m in months},
        shares={"2023-01-05": 100.0},
        splits={},
        quote_currency="USD",
        financial_currency="USD",
        last_closed_month="2026-11",
    )
    base.update(over)
    return SR.shariah_ratios(**base)


def test_missing_input_is_null_named_never_non_compliant():
    """MSCI p. 4 §2 traite l'information manquante comme une exclusion ; nous la servons inconnue."""
    out = _synthetic(balance={"Total Debt": 300.0, "Total Assets": 1000.0})
    msci = out["msci"]
    assert msci["ratios"]["total_debt"]["value_pct"] == 30.0
    assert msci["ratios"]["cash_and_interest_bearing_securities"]["value_pct"] is None
    assert msci["ratios"]["cash_and_interest_bearing_securities"]["reading"] is None
    assert msci["ratios"]["receivables_and_cash"]["value_pct"] is None
    assert set(msci["missing_inputs"]) == {
        "Cash Cash Equivalents And Short Term Investments",
        "Accounts Receivable",
    }
    assert "missing_data_rule" in msci


def test_receivables_fall_back_to_the_receivables_line_and_say_so():
    out = _synthetic(
        balance={
            "Total Debt": 300.0,
            "Cash Cash Equivalents And Short Term Investments": 100.0,
            "Receivables": 50.0,
            "Total Assets": 1000.0,
        }
    )
    assert out["inputs"]["receivables"] == {"line": "Receivables", "value": 50.0}
    assert out["msci"]["ratios"]["receivables_and_cash"]["value_pct"] == 15.0


def test_msci_readings_at_each_published_boundary():
    """MSCI p. 7 : « do not exceed », donc la borne est du côté conforme."""
    def reading(debt):
        return _synthetic(balance={
            "Total Debt": debt, "Total Assets": 10000.0,
            "Cash Cash Equivalents And Short Term Investments": 0.0, "Accounts Receivable": 0.0,
        })["msci"]["ratios"]["total_debt"]["reading"]
    assert reading(3000.0) == SR.AT_OR_BELOW_ENTRY_BUFFER
    assert reading(3001.0) == SR.BETWEEN_ENTRY_BUFFER_AND_THRESHOLD
    assert reading(3333.0) == SR.BETWEEN_ENTRY_BUFFER_AND_THRESHOLD
    assert reading(3334.0) == SR.BETWEEN_THRESHOLD_AND_EXIT_BUFFER
    assert reading(3500.0) == SR.BETWEEN_THRESHOLD_AND_EXIT_BUFFER
    assert reading(3501.0) == SR.ABOVE_EXIT_BUFFER


def test_msci_receivables_have_no_exit_buffer():
    out = _synthetic(balance={
        "Total Debt": 0.0, "Total Assets": 1000.0,
        "Cash Cash Equivalents And Short Term Investments": 400.0, "Accounts Receivable": 301.0,
    })
    ratio = out["msci"]["ratios"]["receivables_and_cash"]
    assert ratio["exit_buffer_pct"] is None
    assert ratio["reading"] == SR.ABOVE_THRESHOLD


def test_sp_readings_strict_maximum_and_two_point_buffer():
    """S&P p. 7 : « < 30 % », tampon de deux points au-dessus."""
    def reading(debt):
        # capitalisation moyenne = 10 × 100 = 1 000
        return _synthetic(balance={
            "Total Debt": debt, "Total Assets": 10000.0,
            "Cash Cash Equivalents And Short Term Investments": 0.0, "Accounts Receivable": 0.0,
        })["sp"]["ratios"]["leverage"]["reading"]
    assert reading(299.0) == SR.BELOW_MAXIMUM
    assert reading(300.0) == SR.WITHIN_TWO_POINT_BUFFER
    assert reading(320.0) == SR.WITHIN_TWO_POINT_BUFFER
    assert reading(321.0) == SR.ABOVE_TWO_POINT_BUFFER


def test_shares_before_a_split_are_scaled_to_the_quoted_basis():
    """Les clôtures de Yahoo sont ajustées des divisions, pas les nombres d'actions datés."""
    months = SR.month_window("2026-11")
    closes = {m: 5.0 for m in months}  # cours déjà divisé par deux sur tout l'historique
    out = _synthetic(
        monthly_close=closes,
        shares={"2023-01-05": 100.0, "2026-06-10": 200.0},
        splits={"2026-06-01": 2.0},
    )
    # avant la division : 100 actions × 2 = 200 à l'échelle cotée ; après : 200.
    assert out["sp"]["denominator"]["value"] == pytest.approx(1000.0)


def test_month_missing_inside_the_listing_is_named_not_averaged():
    months = SR.month_window("2026-11")
    closes = {m: 10.0 for m in months if m != "2025-06"}
    den = _synthetic(monthly_close=closes)["sp"]["denominator"]
    assert den["value"] is None
    assert den["reason"] == SR.MONTHLY_CLOSE_MISSING
    assert den["months_missing"] == ["2025-06"]


def test_shares_unknown_before_the_first_count_is_named():
    den = _synthetic(shares={"2025-01-10": 100.0})["sp"]["denominator"]
    assert den["value"] is None
    assert den["reason"] == SR.SHARES_COUNT_UNKNOWN


def test_currency_mismatch_never_divides_two_currencies():
    """Un ADR : comptes en DKK, cours en USD. Aucune conversion ici, donc `null` nommé."""
    out = _synthetic(financial_currency="DKK")
    assert out["sp"]["ratios"]["leverage"]["value_pct"] is None
    assert out["sp"]["ratios"]["leverage"]["reason"] == SR.CURRENCY_MISMATCH
    # MSCI divise deux lignes du même bilan : la devise ne joue pas.
    assert out["msci"]["ratios"]["total_debt"]["value_pct"] == 30.0


def test_non_positive_total_assets_is_not_a_ratio():
    out = _synthetic(balance={
        "Total Debt": 1.0, "Total Assets": 0.0,
        "Cash Cash Equivalents And Short Term Investments": 1.0, "Accounts Receivable": 1.0,
    })
    ratio = out["msci"]["ratios"]["total_debt"]
    assert ratio["value_pct"] is None and ratio["reason"] == SR.NON_POSITIVE_DENOMINATOR


def test_interest_share_names_its_lines_and_falls_back_to_non_operating():
    out = _synthetic(income={"Interest Income Non Operating": 5.0, "Operating Revenue": 95.0})
    block = out["interest_income_share"]
    assert block["value_pct"] == 5.0
    assert block["interest_line"] == "Interest Income Non Operating"
    assert block["revenue_line"] == "Operating Revenue"
    missing = _synthetic(income={"Interest Income": 5.0})["interest_income_share"]
    assert missing["value_pct"] is None and missing["reason"] == SR.OPERATING_REVENUE_NOT_SERVED


def test_no_overall_status_is_served():
    """Pas de verdict maison : l'état d'ensemble exige l'historique des revues et le filtre d'activité."""
    out = _synthetic()
    for key in ("compliant", "status", "verdict", "is_compliant"):
        assert key not in out and key not in out["msci"] and key not in out["sp"]
    assert out["not_served"]


def test_thresholds_cite_their_page_and_source():
    out = _synthetic()
    assert out["msci"]["source"]["sha256"].startswith("c2fb7c76")
    assert out["sp"]["source"]["sha256"].startswith("75269134")
    assert out["msci"]["ratios"]["receivables_and_cash"]["threshold_pct"] == 70.0
    assert all(r["page"] == 7 for r in out["msci"]["ratios"].values())
    assert all(r["page"] == 7 for r in out["sp"]["ratios"].values())
    assert out["sp"]["ratios"]["cash"]["maximum_pct"] == 30.0


def test_month_window_is_the_36_months_ending_at_the_last_closed_one():
    w = SR.month_window("2026-11")
    assert len(w) == 36 and w[0] == "2023-12" and w[-1] == "2026-11"
    assert SR.month_window("2026-01")[-2:] == ["2025-12", "2026-01"]
