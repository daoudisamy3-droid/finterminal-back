"""Tests OFFLINE de la refonte asymétrique du signal insiders.

Principe testé : les ventes d'initiés sont majoritairement du bruit
(rémunération, diversification, fiscalité, plans 10b5-1) ; les achats
open-market portent l'information. Le verdict doit donc être asymétrique.

Fixtures issues de mesures live sur 61 tickers US (cf. PR) :

    ticker  n_buyers  n_sellers  ventes/capi (bps)  verdict attendu
    CRM            2          0               0,00  ACCUMULATION
    PFE            3          1               0,01  ACCUMULATION
    BAC            2          8               0,62  ACCUMULATION (achat prioritaire)
    TWLO           0          4             136,22  DISTRIBUTION (montant)
    JPM            0         10               0,72  DISTRIBUTION (grappe)
    AAPL           0          6               0,25  NEUTRE / routine_selling
    MSFT           0          4               0,06  NEUTRE / routine_selling
    OXY            1          0               0,00  NEUTRE / insufficient_breadth
"""

from __future__ import annotations

import pytest

from app.services.edgar_smart_money import (
    ABNORMAL_SELLING_BPS,
    ABNORMAL_SELLING_MIN_SELLERS,
    MIN_DISTINCT_INSIDERS,
    compute_smart_money_signal,
)

MEGACAP = 1_000_000_000_000.0  # 1 000 Md$, pour raisonner en bps ronds


def _tx(ttype: str, shares: int, price: float | None, insider: str) -> dict:
    return {
        "date": "2026-05-01",
        "insider": insider,
        "type": ttype,
        "shares": shares,
        "price": price,
        "value": shares * price if price is not None else None,
        "security_title": "Common Stock",
    }


def _sales(n_sellers: int, total_value: float, shares: int = 1000) -> list[dict]:
    """n vendeurs distincts se partageant `total_value`."""
    if not n_sellers:
        return []
    per_seller = total_value / n_sellers
    return [
        _tx("sale", shares, per_seller / shares, f"Seller {i}")
        for i in range(n_sellers)
    ]


def _buys(n_buyers: int, shares: int = 1000) -> list[dict]:
    return [_tx("purchase", shares, 10.0, f"Buyer {i}") for i in range(n_buyers)]


def _bps_to_value(bps: float, market_cap: float = MEGACAP) -> float:
    return market_cap * bps / 10_000


# ---------------------------------------------------------------------------
# Les trois verdicts sur profils réels
# ---------------------------------------------------------------------------


def test_routine_selling_is_neutral_not_distribution():
    """Cas de loin le plus fréquent — profil AAPL : 6 vendeurs, 0,25 bps."""
    signal = compute_smart_money_signal(
        _sales(6, _bps_to_value(0.25)), 20, 0, market_cap=MEGACAP
    )
    assert signal["verdict"] == "NEUTRE"
    assert signal["verdict_reason"] == "routine_selling"
    assert signal["net_shares"] < 0


def test_abnormal_selling_by_amount_is_distribution():
    """Profil TWLO : peu de vendeurs mais 136 bps de capitalisation."""
    signal = compute_smart_money_signal(
        _sales(4, _bps_to_value(136.0)), 30, 0, market_cap=MEGACAP
    )
    assert signal["verdict"] == "DISTRIBUTION"
    assert signal["verdict_reason"] == "abnormal_selling"
    assert "value_vs_market_cap" in signal["abnormal_selling_reasons"]
    assert signal["selling_intensity_bps"] == pytest.approx(136.0, abs=0.5)


def test_abnormal_selling_by_cluster_is_distribution():
    """Profil JPM : montant modeste (0,72 bps) mais 10 vendeurs distincts."""
    signal = compute_smart_money_signal(
        _sales(10, _bps_to_value(0.72)), 50, 0, market_cap=MEGACAP
    )
    assert signal["verdict"] == "DISTRIBUTION"
    assert "seller_cluster" in signal["abnormal_selling_reasons"]
    assert "value_vs_market_cap" not in signal["abnormal_selling_reasons"]


def test_material_buying_is_accumulation():
    """Profil CRM : 2 acheteurs, aucune vente."""
    signal = compute_smart_money_signal(_buys(2), 5, 0, market_cap=MEGACAP)
    assert signal["verdict"] == "ACCUMULATION"
    assert signal["verdict_reason"] == "material_buying"


def test_buying_wins_over_concurrent_selling():
    """Profil BAC : 2 acheteurs ET 8 vendeurs → l'achat prime.

    Un achat open-market engage l'argent personnel de l'initié : il reste
    informatif même noyé sous des ventes plus volumineuses. C'est le cœur de
    l'asymétrie, et la raison pour laquelle l'achat est testé en premier.
    """
    transactions = _buys(2) + _sales(8, _bps_to_value(0.62), shares=100_000)
    signal = compute_smart_money_signal(transactions, 50, 0, market_cap=MEGACAP)
    assert signal["net_shares"] < 0, "les ventes dominent pourtant en volume"
    assert signal["verdict"] == "ACCUMULATION"
    assert signal["verdict_reason"] == "material_buying"


def test_single_buyer_is_not_accumulation():
    """Profil OXY : un acheteur seul reste sous le seuil de matérialité."""
    signal = compute_smart_money_signal(_buys(1), 3, 0, market_cap=MEGACAP)
    assert signal["verdict"] == "NEUTRE"
    assert signal["verdict_reason"] == "insufficient_breadth"


def test_no_market_trades_unchanged():
    signal = compute_smart_money_signal([], 0, 0)
    assert signal["verdict"] == "NEUTRE"
    assert signal["verdict_reason"] == "no_market_trades"


# ---------------------------------------------------------------------------
# Bornes exactes des seuils
# ---------------------------------------------------------------------------


def test_bps_threshold_boundary_is_inclusive():
    at_threshold = _sales(2, _bps_to_value(ABNORMAL_SELLING_BPS))
    below = _sales(2, _bps_to_value(ABNORMAL_SELLING_BPS - 0.5))
    assert (
        compute_smart_money_signal(at_threshold, 5, 0, market_cap=MEGACAP)["verdict"]
        == "DISTRIBUTION"
    )
    assert (
        compute_smart_money_signal(below, 5, 0, market_cap=MEGACAP)["verdict"]
        == "NEUTRE"
    )


def test_seller_cluster_boundary_is_inclusive():
    at_threshold = _sales(ABNORMAL_SELLING_MIN_SELLERS, 1000.0)
    below = _sales(ABNORMAL_SELLING_MIN_SELLERS - 1, 1000.0)
    assert (
        compute_smart_money_signal(at_threshold, 50, 0, market_cap=MEGACAP)["verdict"]
        == "DISTRIBUTION"
    )
    assert (
        compute_smart_money_signal(below, 50, 0, market_cap=MEGACAP)["verdict"]
        == "NEUTRE"
    )


# ---------------------------------------------------------------------------
# Capitalisation absente
# ---------------------------------------------------------------------------


def test_missing_market_cap_disables_the_amount_criterion_only():
    """Sans capitalisation, le critère montant est inopérant — jamais faussé."""
    signal = compute_smart_money_signal(
        _sales(4, 5_000_000_000.0), 30, 0, market_cap=None
    )
    assert signal["selling_intensity_bps"] is None
    assert signal["abnormal_selling_reasons"] == []
    assert signal["verdict_reason"] == "routine_selling"


def test_missing_market_cap_still_allows_cluster_detection():
    signal = compute_smart_money_signal(
        _sales(ABNORMAL_SELLING_MIN_SELLERS, 1000.0), 50, 0, market_cap=None
    )
    assert signal["verdict"] == "DISTRIBUTION"
    assert signal["abnormal_selling_reasons"] == ["seller_cluster"]


def test_intensity_is_none_not_zero_when_undefined():
    """Discipline null vs 0 : intensité inconnue n'est pas intensité nulle."""
    no_cap = compute_smart_money_signal(_buys(2), 5, 0, market_cap=None)
    assert no_cap["selling_intensity_bps"] is None
    zero_cap = compute_smart_money_signal(
        _sales(2, 1000.0), 5, 0, market_cap=0
    )
    assert zero_cap["selling_intensity_bps"] is None


# ---------------------------------------------------------------------------
# Champs additifs et non-régression de schéma
# ---------------------------------------------------------------------------


def test_thresholds_are_exposed_for_audit():
    """ExpandableCalc : le seuil doit être lisible, pas magique."""
    signal = compute_smart_money_signal(_buys(2), 5, 0, market_cap=MEGACAP)
    assert signal["thresholds"] == {
        "min_distinct_buyers": MIN_DISTINCT_INSIDERS,
        "abnormal_selling_bps": ABNORMAL_SELLING_BPS,
        "abnormal_selling_min_sellers": ABNORMAL_SELLING_MIN_SELLERS,
    }
    assert signal["market_cap_usd"] == MEGACAP


def test_legacy_fields_are_all_preserved():
    """Ajouts uniquement : aucun champ existant ne disparaît."""
    signal = compute_smart_money_signal(
        _sales(3, 30_000.0), 10, 1, market_cap=MEGACAP
    )
    for field in (
        "verdict", "verdict_reason", "net_shares", "net_value",
        "shares_acquired", "shares_disposed", "value_acquired", "value_disposed",
        "n_buyers", "n_sellers", "distinct_insiders", "zero_sells_flag",
        "window_start", "window_end", "window_truncated",
        "window_days_requested", "window_days_effective",
        "filings_count", "filings_failed",
    ):
        assert field in signal, field


def test_verdict_vocabulary_unchanged_for_front():
    """Le front mappe ACCUMULATION/DISTRIBUTION/NEUTRE : aucun verdict nouveau."""
    cases = [
        _buys(2),
        _sales(ABNORMAL_SELLING_MIN_SELLERS, 1000.0),
        _sales(2, 1000.0),
        [],
        _buys(1),
    ]
    for transactions in cases:
        verdict = compute_smart_money_signal(
            transactions, 10, 0, market_cap=MEGACAP
        )["verdict"]
        assert verdict in {"ACCUMULATION", "DISTRIBUTION", "NEUTRE"}


def test_breadth_vocabulary_never_leaks_into_insider_flow():
    """Aucun verdict BREADTH_* ne doit sortir du signal insiders."""
    signal = compute_smart_money_signal(_buys(2), 5, 0, market_cap=MEGACAP)
    assert not str(signal["verdict"]).startswith("BREADTH_")
