"""Tests OFFLINE de la logique de signal Smart Money.

Fixtures à la main, aucun réseau. Vérifie :
- ACCUMULATION / DISTRIBUTION / NEUTRE
- price=None NE défaut PAS à 0 (règle zéro-défaut)
- Agrégats bruts (shares/value A vs D, n_buyers/n_sellers, zero_sells_flag)
- Fenêtre de dates (window_start/end)
- Propagation filings_count / filings_failed
"""

from __future__ import annotations

import pytest

from app.services.edgar_smart_money import compute_smart_money_signal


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


def test_accumulation_simple():
    txs = [_tx("purchase", 1000, 50.0, "Alice"), _tx("purchase", 500, 51.0, "Bob")]
    s = compute_smart_money_signal(txs, filings_count=2, filings_failed=0)
    assert s["verdict"] == "ACCUMULATION"
    assert s["net_shares"] == 1500
    assert s["shares_acquired"] == 1500
    assert s["shares_disposed"] == 0
    assert s["value_acquired"] == pytest.approx(1000 * 50 + 500 * 51)
    assert s["value_disposed"] is None  # pas de ventes : reste None
    assert s["net_value"] is None  # car value_disposed None
    assert s["n_buyers"] == 2
    assert s["n_sellers"] == 0
    assert s["zero_sells_flag"] is True


def test_distribution():
    txs = [_tx("sale", 2000, 100.0), _tx("purchase", 500, 99.0)]
    s = compute_smart_money_signal(txs, 2, 0)
    assert s["verdict"] == "DISTRIBUTION"
    assert s["net_shares"] == -1500
    assert s["shares_disposed"] == 2000
    assert s["shares_acquired"] == 500
    assert s["net_value"] == pytest.approx(500 * 99 - 2000 * 100)
    assert s["zero_sells_flag"] is False


def test_neutre_no_open_market():
    s = compute_smart_money_signal([], filings_count=0, filings_failed=0)
    assert s["verdict"] == "NEUTRE"
    assert s["shares_acquired"] == 0
    assert s["shares_disposed"] == 0
    assert s["window_start"] is None
    assert s["window_end"] is None
    assert s["n_buyers"] == 0
    assert s["n_sellers"] == 0
    assert s["zero_sells_flag"] is True  # 0 == 0


def test_neutre_balanced():
    txs = [_tx("purchase", 1000, 50.0), _tx("sale", 1000, 50.0)]
    s = compute_smart_money_signal(txs, 2, 0)
    assert s["verdict"] == "NEUTRE"
    assert s["net_shares"] == 0
    assert s["net_value"] == pytest.approx(0.0)


def test_price_none_does_not_default_to_zero():
    """Critique : value=None doit propager, jamais être traité comme 0."""
    txs = [_tx("purchase", 1000, None), _tx("purchase", 500, 50.0)]
    # le second a value = 500 * 50 = 25000 ; le premier value=None
    s = compute_smart_money_signal(txs, filings_count=1, filings_failed=0)
    assert s["shares_acquired"] == 1500  # shares restent agrégées
    assert s["value_acquired"] is None    # value contaminé par le None
    assert s["net_value"] is None
    assert s["verdict"] == "ACCUMULATION"  # signal basé sur shares, intact


def test_window_dates_min_max():
    txs = [
        _tx("purchase", 100, 1.0, date="2026-01-15"),
        _tx("sale", 50, 1.0, date="2026-05-20"),
        _tx("purchase", 200, 1.0, date="2026-03-10"),
    ]
    s = compute_smart_money_signal(txs, 3, 0)
    assert s["window_start"] == "2026-01-15"
    assert s["window_end"] == "2026-05-20"


def test_filings_failed_propagated_in_payload():
    s = compute_smart_money_signal([], filings_count=10, filings_failed=3)
    assert s["filings_count"] == 10
    assert s["filings_failed"] == 3
    # Pas de trade open-market → NEUTRE même si des filings ont échoué
    assert s["verdict"] == "NEUTRE"


def test_n_buyers_dedup_par_insider():
    txs = [
        _tx("purchase", 100, 10.0, insider="Alice"),
        _tx("purchase", 200, 11.0, insider="Alice"),
        _tx("purchase", 300, 12.0, insider="Bob"),
    ]
    s = compute_smart_money_signal(txs, 1, 0)
    assert s["n_buyers"] == 2  # Alice et Bob (déduplication)
    assert s["shares_acquired"] == 600


def test_non_open_market_types_ignored():
    """Si un appelant passe accidentellement des types non open-market, ignorés."""
    txs = [
        _tx("purchase", 100, 10.0),
        {"type": "award", "shares": 1000, "price": 0, "value": 0,
         "insider": "X", "date": "2026-05-15"},
        {"type": "tax", "shares": 500, "price": None, "value": None,
         "insider": "Y", "date": "2026-05-15"},
    ]
    s = compute_smart_money_signal(txs, 1, 0)
    assert s["shares_acquired"] == 100  # award/tax ignorés
    assert s["shares_disposed"] == 0
    assert s["verdict"] == "ACCUMULATION"
