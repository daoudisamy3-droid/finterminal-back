"""Lot 18-0 : la sonde du pont de performance, hors réseau, sur son gel."""

import copy
import json
from datetime import date

import pytest

from scripts import measure_pont_performance as m


@pytest.fixture(scope="module")
def spec():
    return json.loads(m.SERVED.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def frozen():
    return json.loads(m.SERIES.read_text(encoding="utf-8"))


def test_le_gel_redonne_le_twr_servi(spec, frozen):
    check = m.reproduce(spec, frozen)
    assert check["ok"]
    assert check["gap_pp"] <= m.TOLERANCE_PP
    assert check["sessions"] == spec["served"]["sessions"]


def test_un_gel_ampute_est_refuse(spec, frozen):
    # Une ligne détenue sans clôture rend des points incomplets : le gel ne
    # redonne plus la chaîne servie, et `--freeze` n'écrirait rien (code 2).
    broken = copy.deepcopy(frozen)
    broken["closes"]["TTAN"] = {}
    assert not m.reproduce(spec, broken)["ok"]


@pytest.mark.parametrize("fx_key", ["fx_yfinance", "fx_ecb"])
def test_les_marches_du_pont_s_additionnent_au_twr_net(spec, frozen, fx_key):
    r = m.bridge(spec, frozen, fx_key)
    b = r["bridge_pp"]
    steps = b["A_price_local_gross"] + b["B_plus_dividends"] + b["C_plus_fx"] + b["D_minus_fees"]
    assert steps == pytest.approx(b["total_net"], abs=1e-9)
    assert r["bridge_carino_daily_pp"]["sum"] == pytest.approx(b["total_net"], abs=1e-9)
    # Le change ligne par ligne, lié par Carino, redonne la marche C.
    assert r["fx_by_line_sum_pp"] == pytest.approx(b["C_plus_fx"], abs=1e-9)
    # Une ligne en euros n'a aucun effet de change : 0 mesuré, pas absent.
    assert r["fx_by_line_pp"]["AIXA.DE"] == 0.0


def test_le_pont_yfinance_tombe_sur_le_twr_servi(spec, frozen):
    r = m.bridge(spec, frozen, "fx_yfinance")
    assert r["bridge_pp"]["total_net"] == pytest.approx(spec["served"]["twr_cumulative_pct"], abs=1e-6)
    assert r["served_chain_gap_pp"] < 1e-9


def test_les_frais_rendus_sont_les_frais_observes():
    txs = [
        {"id": 1, "date": "2026-03-03", "transaction_type": "BUY", "ticker": "X", "quantity": 1,
         "unit_price": 10, "currency": "USD", "fees": 1.0, "net_cash_flow": -11.0,
         "fx_rate_to_eur": 0.5, "dividend_amount": None},
        {"id": 2, "date": "2026-03-04", "transaction_type": "SELL", "ticker": "X", "quantity": 1,
         "unit_price": 12, "currency": "USD", "fees": 1.0, "net_cash_flow": 11.0,
         "fx_rate_to_eur": 0.5, "dividend_amount": None},
        {"id": 3, "date": "2026-03-05", "transaction_type": "DIVIDEND", "ticker": "X", "quantity": None,
         "unit_price": None, "currency": "USD", "fees": 0, "net_cash_flow": 0.2,
         "fx_rate_to_eur": 0.5, "dividend_amount": 0.2},
    ]
    # Depuis 18-1, la sonde lit `gross_flows` dans le module servi.
    flows, fees = m.PB.gross_flows(txs)
    assert fees == pytest.approx(1.0)
    assert flows == [
        (date(2026, 3, 3), pytest.approx(-5.0), "BUY"),
        (date(2026, 3, 4), pytest.approx(6.0), "SELL"),
        (date(2026, 3, 5), pytest.approx(0.1), "DIVIDEND"),
    ]
