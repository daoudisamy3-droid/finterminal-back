"""Tests OFFLINE de la logique de signal Smart Money.

Fixtures à la main, aucun réseau. Couvre :
- Seuil de matérialité MIN_DISTINCT_INSIDERS = 2 (anti "1 director seul")
- ACCUMULATION / DISTRIBUTION / NEUTRE + verdict_reason machine-lisible
- Fix sémantique null vs 0 : côté sans transactions → value=0, prix manquant → None
- net_value calculé dès que les deux côtés sont non-None
- Propagation window_truncated
- Agrégats bruts (shares/value A vs D, n_buyers/n_sellers, distinct_insiders)
- Fenêtre dates min/max
- Propagation filings_count / filings_failed
"""

from __future__ import annotations

import pytest

from app.services.edgar_smart_money import (
    MIN_DISTINCT_INSIDERS,
    compute_smart_money_signal,
)


def _tx(
    type: str,
    shares: int,
    price: float | None = None,
    insider: str = "Alice",
    date: str | None = "2026-05-15",
) -> dict:
    value = shares * price if price is not None else None
    return {
        "type": type,
        "shares": shares,
        "price": price,
        "value": value,
        "insider": insider,
        "date": date,
    }


# ---------------------------------------------------------------------------
# Seuil de matérialité
# ---------------------------------------------------------------------------


def test_min_distinct_insiders_constant_is_2():
    assert MIN_DISTINCT_INSIDERS == 2


def test_single_insider_seller_is_routine_selling():
    """1 director qui vend → NEUTRE. Le motif est `routine_selling` depuis la
    refonte asymétrique : une vente isolée et modeste est du bruit, pas un
    manque de breadth."""
    txs = [_tx("sale", 5000, 100.0, insider="LoneDirector")]
    s = compute_smart_money_signal(txs, filings_count=1, filings_failed=0)
    assert s["verdict"] == "NEUTRE"
    assert s["verdict_reason"] == "routine_selling"
    assert s["distinct_insiders"] == 1
    # Les agrégats restent EXPOSÉS (ExpandableCalc côté front)
    assert s["shares_disposed"] == 5000
    assert s["value_disposed"] == pytest.approx(500000.0)


def test_two_distinct_sellers_stay_neutral():
    """Deux vendeurs ordinaires ne suffisent plus à déclencher DISTRIBUTION.

    Avant la refonte, toute vente nette produisait DISTRIBUTION — donc
    DISTRIBUTION pour 10 tickers sur 10 mesurés en prod.
    """
    txs = [
        _tx("sale", 2000, 100.0, insider="Alice"),
        _tx("sale", 1000, 99.0, insider="Bob"),
    ]
    s = compute_smart_money_signal(txs, 2, 0)
    assert s["verdict"] == "NEUTRE"
    assert s["verdict_reason"] == "routine_selling"
    assert s["distinct_insiders"] == 2
    assert s["net_shares"] == -3000


def test_two_distinct_buyers_accumulation():
    txs = [
        _tx("purchase", 1000, 50.0, insider="Alice"),
        _tx("purchase", 500, 51.0, insider="Bob"),
    ]
    s = compute_smart_money_signal(txs, 2, 0)
    assert s["verdict"] == "ACCUMULATION"
    assert s["verdict_reason"] == "material_buying"
    assert s["distinct_insiders"] == 2
    assert s["net_shares"] == 1500


def test_balanced_with_breadth_returns_neutre_balanced():
    """2 insiders distincts, net == 0 → NEUTRE / balanced (PAS insufficient_breadth)."""
    txs = [
        _tx("purchase", 1000, 50.0, insider="Alice"),
        _tx("sale", 1000, 50.0, insider="Bob"),
    ]
    s = compute_smart_money_signal(txs, 2, 0)
    assert s["verdict"] == "NEUTRE"
    assert s["verdict_reason"] == "balanced"
    assert s["distinct_insiders"] == 2
    assert s["net_shares"] == 0
    assert s["net_value"] == pytest.approx(0.0)


def test_no_market_trades_returns_neutre_no_market_trades():
    s = compute_smart_money_signal([], filings_count=0, filings_failed=0)
    assert s["verdict"] == "NEUTRE"
    assert s["verdict_reason"] == "no_market_trades"
    assert s["distinct_insiders"] == 0
    assert s["window_start"] is None
    assert s["window_end"] is None


# ---------------------------------------------------------------------------
# Fix sémantique null vs 0
# ---------------------------------------------------------------------------


def test_zero_purchases_value_is_zero_not_none():
    """0 achats + ventes prixées → value_acquired = 0 (vrai zéro), net_value calculé."""
    txs = [
        _tx("sale", 2000, 100.0, insider="Alice"),
        _tx("sale", 1000, 99.0, insider="Bob"),
    ]
    s = compute_smart_money_signal(txs, 2, 0)
    assert s["shares_acquired"] == 0
    assert s["value_acquired"] == 0.0  # zéro, PAS None
    assert s["value_disposed"] == pytest.approx(299000.0)
    assert s["net_value"] == pytest.approx(0.0 - 299000.0)  # calculable


def test_missing_price_keeps_side_null():
    """1 transaction avec prix manquant → value de ce côté = None (distinct de 0)."""
    txs = [
        _tx("purchase", 1000, None, insider="Alice"),
        _tx("purchase", 500, 50.0, insider="Bob"),
    ]
    s = compute_smart_money_signal(txs, 1, 0)
    assert s["shares_acquired"] == 1500
    assert s["value_acquired"] is None  # contaminé par price=None
    assert s["value_disposed"] == 0.0  # zéro côté ventes (aucune transaction)
    assert s["net_value"] is None  # un côté inconnu → net inconnu
    assert s["verdict"] == "ACCUMULATION"  # signal sur shares intact
    assert s["verdict_reason"] == "material_buying"


def test_zero_sales_value_disposed_is_zero():
    """Aucune vente → value_disposed = 0, net_value = value_acquired."""
    txs = [
        _tx("purchase", 1000, 50.0, insider="Alice"),
        _tx("purchase", 500, 51.0, insider="Bob"),
    ]
    s = compute_smart_money_signal(txs, 2, 0)
    assert s["value_disposed"] == 0.0
    assert s["value_acquired"] == pytest.approx(75500.0)
    assert s["net_value"] == pytest.approx(75500.0)


# ---------------------------------------------------------------------------
# Window truncated
# ---------------------------------------------------------------------------


def test_window_truncated_propagated_true():
    txs = [
        _tx("purchase", 100, 1.0, insider="Alice"),
        _tx("purchase", 200, 1.0, insider="Bob"),
    ]
    s = compute_smart_money_signal(
        txs, filings_count=50, filings_failed=0, window_truncated=True
    )
    assert s["window_truncated"] is True


def test_window_truncated_defaults_false():
    s = compute_smart_money_signal([], filings_count=0, filings_failed=0)
    assert s["window_truncated"] is False


# ---------------------------------------------------------------------------
# Agrégats + métadonnées
# ---------------------------------------------------------------------------


def test_n_buyers_dedup_par_insider_avec_breadth():
    txs = [
        _tx("purchase", 100, 10.0, insider="Alice"),
        _tx("purchase", 200, 11.0, insider="Alice"),
        _tx("purchase", 300, 12.0, insider="Bob"),
    ]
    s = compute_smart_money_signal(txs, 1, 0)
    assert s["n_buyers"] == 2
    assert s["distinct_insiders"] == 2
    assert s["shares_acquired"] == 600
    assert s["verdict"] == "ACCUMULATION"


def test_non_open_market_types_ignored():
    """Award/tax/exercise ne comptent NI pour le signal NI pour distinct_insiders."""
    txs = [
        _tx("purchase", 100, 10.0, insider="Alice"),
        _tx("purchase", 200, 11.0, insider="Bob"),
        {"type": "award", "shares": 1000, "price": 0, "value": 0,
         "insider": "Carol", "date": "2026-05-15"},
        {"type": "tax", "shares": 500, "price": None, "value": None,
         "insider": "Dave", "date": "2026-05-15"},
    ]
    s = compute_smart_money_signal(txs, 1, 0)
    assert s["shares_acquired"] == 300
    assert s["shares_disposed"] == 0
    assert s["distinct_insiders"] == 2  # Carol/Dave ignorés
    assert s["verdict"] == "ACCUMULATION"


def test_window_dates_min_max():
    txs = [
        _tx("purchase", 100, 1.0, insider="Alice", date="2026-01-15"),
        _tx("sale", 50, 1.0, insider="Bob", date="2026-05-20"),
        _tx("purchase", 200, 1.0, insider="Alice", date="2026-03-10"),
    ]
    s = compute_smart_money_signal(txs, 3, 0)
    assert s["window_start"] == "2026-01-15"
    assert s["window_end"] == "2026-05-20"


def test_filings_failed_propagated_in_payload():
    s = compute_smart_money_signal([], filings_count=10, filings_failed=3)
    assert s["filings_count"] == 10
    assert s["filings_failed"] == 3
    assert s["verdict"] == "NEUTRE"
    assert s["verdict_reason"] == "no_market_trades"


# ---------------------------------------------------------------------------
# Fenêtre demandée vs fenêtre réellement couverte
# ---------------------------------------------------------------------------


def test_window_days_requested_and_effective_are_propagated():
    s = compute_smart_money_signal(
        [],
        filings_count=0,
        filings_failed=0,
        window_days_requested=180,
        window_days_effective=180,
    )
    assert s["window_days_requested"] == 180
    assert s["window_days_effective"] == 180


def test_window_days_effective_can_be_shorter_than_requested():
    """Cas CRWD observé en prod : 180 j demandés, ~65 j réellement couverts.

    Le cap de filings rebind la fenêtre. Le payload doit l'annoncer au lieu de
    laisser croire que les 180 jours ont été honorés.
    """
    txs = [
        _tx("sale", 100, 10.0, insider="Alice", date="2026-06-09"),
        _tx("sale", 50, 10.0, insider="Bob", date="2026-08-13"),
    ]
    s = compute_smart_money_signal(
        txs,
        filings_count=50,
        filings_failed=0,
        window_truncated=True,
        window_days_requested=180,
        window_days_effective=65,
    )
    assert s["window_truncated"] is True
    assert s["window_days_requested"] == 180
    assert s["window_days_effective"] == 65
    assert s["window_days_effective"] < s["window_days_requested"]


def test_window_days_fields_default_to_none_when_unknown():
    """Appel sans les fenêtres → None, jamais une valeur inventée."""
    s = compute_smart_money_signal([], filings_count=0, filings_failed=0)
    assert s["window_days_requested"] is None
    assert s["window_days_effective"] is None
