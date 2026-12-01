"""Lot 29-0 : la sonde des plus-values au format 2074, hors réseau."""

import json
from decimal import Decimal

import pytest

from scripts import measure_plus_values_2074 as m


def _op(date, kind, q, price, fees=0, isin="FR0000000001", ticker="X", currency="EUR", rate=1):
    return {
        "date": date,
        "transaction_type": kind,
        "isin": isin,
        "ticker": ticker,
        "quantity": q,
        "unit_price": price,
        "fees": fees,
        "currency": currency,
        "fx_rate_to_eur": rate,
    }


# BOFiP BOI-RPPM-PVBMI-20-10-20-40 § 50, exemples 1 et 2, à la lettre.
BOFIP = [
    _op("N-01", "BUY", 100, 95),
    _op("N-03", "BUY", 200, 105),
    _op("N-04", "BUY", 100, 107),
    _op("N-08-07", "SELL", 150, 110),
    _op("N-09-09", "BUY", 50, 100),
    _op("N-09-11", "BUY", 300, "107.50"),
    _op("N-09-12", "SELL", 200, 108),
]


@pytest.fixture(scope="module")
def result():
    spec = json.loads(m.SERVED.read_text(encoding="utf-8"))
    fixings = json.loads(m.FX_HISTORY.read_text(encoding="utf-8"))["taux"]
    served = json.loads(m.SERVED_PNL.read_text(encoding="utf-8"))
    return m.measure(spec, fixings, served)


def test_bofip_example_gives_103_then_105():
    first, second = m.cessions_2074(BOFIP, m.stored_rate)
    assert first["l520_pmp"] == Decimal(103)
    assert first["l524_result"] == Decimal(1050)
    # Le stock restant (250 à 103 €) entre tel quel dans le PMP suivant.
    assert second["l520_pmp"] == Decimal(105)
    assert second["l524_result"] == Decimal(600)


def test_notice_example_gives_105_and_2250():
    ops = [_op("2020", "BUY", 100, 95), _op("2022", "BUY", 200, 110), _op("2025", "SELL", 150, 120)]
    (row,) = m.cessions_2074(ops, m.stored_rate)
    assert row["l520_pmp"] == Decimal(105)
    assert row["l524_result"] == Decimal(2250)


def test_first_in_first_out_is_not_what_is_computed():
    # FIFO donnerait 150 × 110 − (100 × 95 + 50 × 105) = 1 750 € à l'exemple 1.
    first = m.cessions_2074(BOFIP, m.stored_rate)[0]
    assert first["l524_result"] != Decimal(1750)


def test_fees_stay_out_of_line_520_and_go_to_522_pro_rata():
    ops = [_op("1", "BUY", 10, 100, fees=4), _op("2", "SELL", 5, 120, fees=2)]
    (row,) = m.cessions_2074(ops, m.stored_rate)
    assert row["l520_pmp"] == Decimal(100)
    assert row["l522_acquisition_fees"] == Decimal(2)
    assert row["l517_sale_fees"] == Decimal(2)
    assert row["l524_result"] == Decimal(600) - 2 - 500 - 2


def test_each_amount_is_converted_at_its_own_operation_rate():
    ops = [
        _op("1", "BUY", 1, 100, currency="USD", rate="0.80"),
        _op("2", "SELL", 1, 100, currency="USD", rate="0.90"),
    ]
    (row,) = m.cessions_2074(ops, m.stored_rate)
    # Même cours en dollars : le gain en euros est tout entier de change.
    assert row["l521_acquisition_price"] == Decimal(80)
    assert row["l518_net_sale"] == Decimal(90)
    assert row["l524_result"] == Decimal(10)


def test_the_series_is_the_isin_not_the_ticker():
    ops = [
        _op("1", "BUY", 1, 30, ticker="AIXA", isin="DE000A0WMPJ6"),
        _op("2", "BUY", 1, 40, ticker="AIXA.DE", isin="DE000A0WMPJ6"),
        _op("3", "SELL", 1, 40, ticker="AIXA.DE", isin="DE000A0WMPJ6"),
    ]
    (row,) = m.cessions_2074(ops, m.stored_rate)
    assert row["l520_pmp"] == Decimal(35)


def test_a_sale_beyond_the_stock_is_refused():
    (row,) = m.cessions_2074(
        [_op("1", "BUY", 1, 10), _op("2", "SELL", 2, 10)], m.stored_rate
    )
    assert row["unavailable_reason"] == "sale_exceeds_stock"
    assert row["l524_result"] is None


def test_deposited_sources_are_unchanged():
    assert m.check_deposited() == []


def test_a_changed_source_is_named(tmp_path):
    (tmp_path / "impots-notice-2074-2026.pdf").write_bytes(b"autre")
    assert set(m.check_deposited(tmp_path)) == set(m.DEPOSITED)


def test_the_four_sales_of_the_account_are_replayed(result):
    assert [r["isin"] for r in result["cessions_stored_rate"]] == [
        "US22788C1053",
        "US6701002056",
        "CA92919F1036",
        "CA92919F1036",
    ]


def test_served_realized_pnl_is_not_the_2074_result(result):
    # Mesuré le 2026-12-01 : NVO servi −1,72 €, ligne 524 +0,13 € au change
    # enregistré. Le signe change : le gain de change n'est pas dans le servi.
    nvo = next(p for p in result["per_isin"] if p["isin"] == "US6701002056")
    assert nvo["served_realized_pnl_eur"] < 0 < nvo["l524_stored_rate"]
    assert result["totals"] == {
        "served_realized_pnl_eur": -7.58,
        "l524_stored_rate": -4.98,
        "l524_ecb_rate": -5.71,
    }


def test_aixtron_has_two_cost_prices_by_ticker_and_one_by_isin(result):
    (row,) = result["same_nature"]
    assert row["isin"] == "DE000A0WMPJ6"
    assert row["pmp_by_ticker"] == {"AIXA": 31.4472, "AIXA.DE": 35.6}
    assert row["pmp_by_isin"] == 33.5222
