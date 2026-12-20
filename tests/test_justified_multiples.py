"""R38-1 — multiples justifiés : le bloc rejoue la Phase 0, le payload le sert.

Les valeurs de référence sont celles de `docs/phase0/multiples-justifies.json`,
calculées par `scripts/measure_multiples_justifies.py` sur le gel
`multiples-justifies-brut.json` (13 titres lus au MCP le 2026-11-17). Le
module de l'application doit retrouver les mêmes nombres sur les mêmes
entrées.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.services import equity_models as em
from tests.test_equity_models import _payload

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
BRUT = json.loads((PHASE0 / "multiples-justifies-brut.json").read_text(encoding="utf-8"))
RESULT = json.loads((PHASE0 / "multiples-justifies.json").read_text(encoding="utf-8"))
PB_OK = RESULT["decision"]["c1"]["pb_servable"]
PE_OK = RESULT["decision"]["c1"]["pe_servable"]


def _block(symbol: str) -> dict[str, Any]:
    ev = BRUT["equity_valuation"][symbol]
    payer = ev["dividends_status"] == "payer" and ev["ddm_status"] == "computed"
    return em.justified_multiples_block(
        ev["price"], ev["r"], ev["b0"], ev["eps1"],
        ev["d0_ttm"] if payer else None,
        book_reason=None if ev["ri_status"] == "computed" else ev["ri_reason"],
        book_status=ev["ri_status"],
        dividend_reason=None if payer else ev["dividends_status"],
        dividend_status="computed" if payer else "undefined",
        g_star=ev["g_star"] if payer else None,
    )


@pytest.mark.parametrize("symbol", PB_OK)
def test_the_price_to_book_side_matches_the_phase0(symbol: str) -> None:
    ref = RESULT["rows"][symbol]
    got = _block(symbol)
    assert got["status"] == "computed"
    pb = got["price_to_book"]
    assert pb["roe_next"] == pytest.approx(ref["roe1"], abs=1e-6)
    assert pb["observed"] == pytest.approx(ref["pb_same_basis"], abs=1e-4)
    for k, v in ref["pb_grid"].items():
        assert pb["grid"][k] == pytest.approx(v, abs=1e-4)
    assert pb["swing"] == pytest.approx(ref["pb_swing"], abs=1e-4)
    assert got["implied_growth"]["price_to_book"]["value"] == pytest.approx(ref["g_pb"], abs=1e-6)


@pytest.mark.parametrize("symbol", PE_OK)
def test_the_forward_pe_side_matches_the_phase0(symbol: str) -> None:
    ref = RESULT["rows"][symbol]
    got = _block(symbol)
    pe = got["forward_pe"]
    assert pe["status"] == "computed"
    assert pe["observed"] == pytest.approx(ref["pe_forward_same_basis"], abs=1e-4)
    assert pe["payout_forward"] == pytest.approx(ref["payout_forward"], abs=1e-4)
    for k, v in ref["pe_grid"].items():
        assert pe["grid"][k] == pytest.approx(v, abs=1e-4)
    assert pe["swing"] == pytest.approx(ref["pe_swing"], abs=1e-4)
    sg = got["sustainable_growth"]
    assert sg["value"] == pytest.approx(ref["sustainable_growth"], abs=1e-6)
    assert sg["above_cost_of_equity"] is (not ref["sustainable_below_r"])
    # La croissance implicite du P/E en avant EST le Gordon inversé servi.
    assert got["implied_growth"]["forward_pe"]["value"] == ref["g_star_served"]


def test_c3_no_default_growth_and_sustainable_growth_above_r_everywhere() -> None:
    """C3 échoue : g_s dépasse r sur les six distributeurs sur six."""
    for symbol in PE_OK:
        got = _block(symbol)
        assert got["growth_by_default"] is None
        assert got["sustainable_growth"]["above_cost_of_equity"] is True


def test_the_reading_order_puts_implied_growth_first() -> None:
    """C2 : S_PE médiane 34,6 %, au-dessus des 25 % écrits d'avance."""
    keys = list(_block("EOG"))
    assert keys.index("implied_growth") < keys.index("price_to_book") < keys.index("forward_pe")


def test_a_negative_implied_growth_is_served_with_its_sign() -> None:
    """EOG −6,3 %, XOM −1,1 % : le P/B observé est sous le justifié à g = 0."""
    assert _block("EOG")["implied_growth"]["price_to_book"]["value"] < 0
    assert _block("XOM")["implied_growth"]["price_to_book"]["value"] < 0


def test_a_negative_roe_gives_a_negative_justified_pb_never_bounded() -> None:
    got = _block("ARDX")
    assert got["price_to_book"]["grid"]["0.00"] == pytest.approx(-2.9479, abs=1e-4)
    assert got["forward_pe"]["status"] == "undefined"
    assert got["forward_pe"]["reason"] == "no_dividend_rows"
    assert got["sustainable_growth"]["value"] is None


def test_a_20f_filer_keeps_the_residual_income_refusal() -> None:
    got = _block("RIO")
    assert got["status"] == "undefined"
    assert got["reason"] == "foreign_private_issuer_adr_ratio_unknown"
    assert got["price_to_book"] is None and got["forward_pe"] is None


def test_a_non_positive_forecast_eps_withholds_the_forward_pe() -> None:
    got = em.justified_multiples_block(50.0, 0.08, 10.0, -1.0, 1.0,
                                       book_reason=None, book_status="computed",
                                       dividend_reason=None, dividend_status="computed",
                                       g_star=0.05)
    assert got["forward_pe"]["status"] == "undefined"
    assert got["forward_pe"]["reason"] == "eps_next_not_positive"
    assert got["price_to_book"]["grid"]["0.00"] == pytest.approx(-0.1 / 0.08)


def test_a_grid_cell_at_or_above_r_is_null_and_the_swing_too() -> None:
    got = em.justified_multiples_block(50.0, 0.025, 10.0, 2.0, 1.0,
                                       book_reason=None, book_status="computed",
                                       dividend_reason=None, dividend_status="computed",
                                       g_star=0.0)
    assert got["price_to_book"]["grid"]["0.03"] is None
    assert got["price_to_book"]["swing"] is None
    assert got["forward_pe"]["grid"]["0.03"] is None


def test_a_price_at_book_has_no_implied_growth() -> None:
    got = em.justified_multiples_block(10.0, 0.08, 10.0, 1.0, None,
                                       book_reason=None, book_status="computed",
                                       dividend_reason="no_dividend_rows",
                                       dividend_status="undefined", g_star=None)
    ig = got["implied_growth"]["price_to_book"]
    assert ig["value"] is None and ig["reason"] == "price_equals_book"


@pytest.mark.parametrize("symbol", PB_OK)
def test_c6_the_block_stays_under_2000_bytes(symbol: str) -> None:
    size = len(json.dumps(_block(symbol), separators=(",", ":"), ensure_ascii=False).encode())
    assert size <= 2_000, size


# --- Dans le payload ----------------------------------------------------------


def test_the_payload_serves_the_block_and_its_identities_hold() -> None:
    """C4 : PB(0) × B₀ = V_RI et PE(g) × BPA₁ = la grille de Gordon servie."""
    got = _payload("KO")
    assert got["shape_version"] == "v3"
    jm = got["justified_multiples"]
    ri, ddm = got["residual_income"], got["ddm"]
    assert jm["status"] == "computed"
    assert jm["price_to_book"]["grid"]["0.00"] * ri["book_value_per_share"] == pytest.approx(
        ri["value"], rel=1e-4)
    for k, v in ddm["gordon_grid"]["values"].items():
        assert jm["forward_pe"]["grid"][k] * ri["eps_next"] == pytest.approx(v, rel=1e-4)
    assert jm["implied_growth"]["forward_pe"]["value"] == ddm["reverse_gordon"]["value"]


def test_the_payload_follows_the_d0_basis_of_the_ddm() -> None:
    got = _payload("RIO", d0_basis="regular")
    # RIO : 20-F, le residual income est refusé, donc tout le bloc l'est.
    assert got["justified_multiples"]["reason"] == "foreign_private_issuer_adr_ratio_unknown"
    ko = _payload("KO", d0_basis="regular")
    jm, ri = ko["justified_multiples"], ko["residual_income"]
    assert jm["forward_pe"]["payout_forward"] == pytest.approx(
        ko["ddm"]["d0"] / ri["eps_next"], abs=1e-4)


def test_no_recommendation_word_in_the_block() -> None:
    text = json.dumps(_payload("EOG")["justified_multiples"], ensure_ascii=False).lower()
    for word in ("acheter", "vendre", "buy", "sell", "sous-évalué", "surévalué",
                 "undervalued", "overvalued", "objectif", "target", "fair"):
        assert word not in text, word
