"""Validation du moteur PMP sur les données réelles du portefeuille.

Tolérance ±0.05 sur les montants (arrondis de saisie / frais).
"""

import pytest

from app.services.portfolio_engine import compute_positions

TOL = 0.05


def _by_ticker(result, key, ticker):
    for pos in result[key]:
        if pos["ticker"] == ticker:
            return pos
    raise AssertionError(f"{ticker} absent de {key}")


def test_rio_open_with_dividend():
    txs = [
        {"date": "05/03/2026", "transaction_type": "BUY", "ticker": "RIO",
         "quantity": 0.265625, "unit_price": 93.44, "currency": "USD", "fees": 1.16},
        {"date": "06/03/2026", "transaction_type": "BUY", "ticker": "RIO",
         "quantity": 0.27606007, "unit_price": 90.56, "currency": "USD", "fees": 0},
        {"date": "16/04/2026", "transaction_type": "DIVIDEND", "ticker": "RIO",
         "currency": "USD", "dividend_amount": 0.66},
    ]
    pos = _by_ticker(compute_positions(txs), "open_positions", "RIO")
    assert pos["status"] == "OPEN"
    assert pos["quantity_held"] == pytest.approx(0.54168507, abs=1e-6)
    assert pos["total_invested_native"] == pytest.approx(50.98, abs=TOL)
    assert pos["pru"] == pytest.approx(94.11, abs=TOL)
    assert pos["dividends_received_native"] == pytest.approx(0.66, abs=TOL)


def test_eog_open_two_buys():
    txs = [
        {"date": "20/04/2026", "transaction_type": "BUY", "ticker": "EOG",
         "quantity": 0.19409938, "unit_price": 128.8, "currency": "USD", "fees": 0},
        {"date": "20/04/2026", "transaction_type": "BUY", "ticker": "EOG",
         "quantity": 0.18491768, "unit_price": 128.76, "currency": "USD", "fees": 1.17},
    ]
    pos = _by_ticker(compute_positions(txs), "open_positions", "EOG")
    assert pos["status"] == "OPEN"
    assert pos["quantity_held"] == pytest.approx(0.37901706, abs=1e-6)
    assert pos["total_invested_native"] == pytest.approx(49.98, abs=TOL)
    assert pos["pru"] == pytest.approx(131.87, abs=TOL)


def test_voxr_open_single_buy():
    txs = [
        {"date": "06/05/2026", "transaction_type": "BUY", "ticker": "VOXR",
         "quantity": 5.27240773, "unit_price": 5.69, "currency": "USD", "fees": 0},
    ]
    pos = _by_ticker(compute_positions(txs), "open_positions", "VOXR")
    assert pos["status"] == "OPEN"
    assert pos["quantity_held"] == pytest.approx(5.27240773, abs=1e-6)
    assert pos["total_invested_native"] == pytest.approx(30.00, abs=TOL)
    assert pos["pru"] == pytest.approx(5.69, abs=TOL)


def test_aixa_open_eur_with_dividend():
    txs = [
        {"date": "10/03/2026", "transaction_type": "BUY", "ticker": "AIXA",
         "quantity": 0.52875082, "unit_price": 30.26, "currency": "EUR", "fees": 1},
        {"date": "12/03/2026", "transaction_type": "BUY", "ticker": "AIXA",
         "quantity": 0.33516315, "unit_price": 32.79, "currency": "EUR", "fees": 1},
        {"date": "12/03/2026", "transaction_type": "BUY", "ticker": "AIXA",
         "quantity": 0.13744654, "unit_price": 32.74, "currency": "EUR", "fees": 1},
        {"date": "19/05/2026", "transaction_type": "DIVIDEND", "ticker": "AIXA",
         "currency": "EUR", "dividend_amount": 0.11},
    ]
    pos = _by_ticker(compute_positions(txs), "open_positions", "AIXA")
    assert pos["status"] == "OPEN"
    assert pos["quantity_held"] == pytest.approx(1.00136051, abs=1e-6)
    assert pos["total_invested_native"] == pytest.approx(34.49, abs=TOL)
    assert pos["pru"] == pytest.approx(34.44, abs=TOL)
    assert pos["dividends_received_native"] == pytest.approx(0.11, abs=TOL)
    assert pos["weighted_fx_rate"] == pytest.approx(1.0, abs=1e-9)


def test_crwd_closed_gain():
    txs = [
        {"date": "03/03/2026", "transaction_type": "BUY", "ticker": "CRWD",
         "quantity": 0.06466465, "unit_price": 386.61, "currency": "USD", "fees": 0},
        {"date": "05/03/2026", "transaction_type": "SELL", "ticker": "CRWD",
         "quantity": 0.06466465, "unit_price": 419.86, "currency": "USD", "fees": 1.17},
    ]
    pos = _by_ticker(compute_positions(txs), "closed_positions", "CRWD")
    assert pos["status"] == "CLOSED"
    assert pos["quantity_held"] == pytest.approx(0.0, abs=1e-9)
    assert pos["realized_pnl_native"] == pytest.approx(0.98, abs=TOL)


def test_nvo_closed_loss():
    txs = [
        {"date": "03/03/2026", "transaction_type": "BUY", "ticker": "NVO",
         "quantity": 1.58420186, "unit_price": 36.46, "currency": "USD", "fees": 1.16},
        {"date": "05/03/2026", "transaction_type": "BUY", "ticker": "NVO",
         "quantity": 1.02335129, "unit_price": 38.97, "currency": "USD", "fees": 1.16},
        {"date": "16/03/2026", "transaction_type": "SELL", "ticker": "NVO",
         "quantity": 2.60755315, "unit_price": 38.06, "currency": "USD", "fees": 1.16},
    ]
    pos = _by_ticker(compute_positions(txs), "closed_positions", "NVO")
    assert pos["status"] == "CLOSED"
    assert pos["quantity_held"] == pytest.approx(0.0, abs=1e-9)
    assert pos["realized_pnl_native"] == pytest.approx(-1.88, abs=TOL)


def test_full_portfolio_split_open_closed():
    txs = [
        {"date": "05/03/2026", "transaction_type": "BUY", "ticker": "RIO",
         "quantity": 0.265625, "unit_price": 93.44, "currency": "USD", "fees": 1.16},
        {"date": "06/03/2026", "transaction_type": "BUY", "ticker": "RIO",
         "quantity": 0.27606007, "unit_price": 90.56, "currency": "USD", "fees": 0},
        {"date": "16/04/2026", "transaction_type": "DIVIDEND", "ticker": "RIO",
         "currency": "USD", "dividend_amount": 0.66},
        {"date": "06/05/2026", "transaction_type": "BUY", "ticker": "VOXR",
         "quantity": 5.27240773, "unit_price": 5.69, "currency": "USD", "fees": 0},
        {"date": "03/03/2026", "transaction_type": "BUY", "ticker": "CRWD",
         "quantity": 0.06466465, "unit_price": 386.61, "currency": "USD", "fees": 0},
        {"date": "05/03/2026", "transaction_type": "SELL", "ticker": "CRWD",
         "quantity": 0.06466465, "unit_price": 419.86, "currency": "USD", "fees": 1.17},
    ]
    result = compute_positions(txs)
    open_tickers = {p["ticker"] for p in result["open_positions"]}
    closed_tickers = {p["ticker"] for p in result["closed_positions"]}
    assert open_tickers == {"RIO", "VOXR"}
    assert closed_tickers == {"CRWD"}
