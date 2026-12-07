"""D132 — le réalisé d'une vente ne bouge plus avec le dollar du jour.

`realized_pnl_eur` convertissait un résultat en dollars au change de la LECTURE :
NVO, vendue en mars, sortait à -1,73 € au lieu de +0,13 €. Il prend maintenant
les flux de `totals.all_lines`, chacun au change de son opération
(`docs/phase0/performance-toutes-lignes.md`).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.services.portfolio_engine import compute_all_lines_result, compute_positions
from scripts.measure_performance_toutes_lignes import TRANSACTIONS
from tests.test_portfolio_all_lines import _sell
from tests.test_portfolio_splits import CRWD_SPLIT
from tests.test_portfolio_summary import _buy, _FakeDB, _FakeYFinance, _quote, _service, run


def _summary(txs: list[dict[str, Any]], yfinance: Any = None, eurusd: float | None = 1.25):
    service = _service(yfinance or _FakeYFinance(), eurusd)
    return run(service.get_portfolio_summary(_FakeDB(txs)))


@pytest.mark.parametrize("splits", [None, {"CRWD": CRWD_SPLIT}])
def test_the_real_book_at_the_rates_of_its_own_days(splits):
    txs = json.loads(TRANSACTIONS.read_text(encoding="utf-8"))["transactions"]
    computed = compute_positions(txs, splits=splits)
    closed = {p["ticker"]: p["realized_pnl_eur"] for p in computed["closed_positions"]}

    assert {t: round(v, 2) for t, v in closed.items()} == {
        "CRWD": 0.96,
        "NVO": 0.13,
        "VOXR": -6.08,
    }
    assert all(p["realized_pnl_eur"] == 0.0 for p in computed["open_positions"])

    # Au dividende de VOXR près, c'est la part vendue de `all_lines`.
    block = compute_all_lines_result(
        [tx for tx in txs if tx["transaction_type"] != "DIVIDEND"],
        open_tickers={p["ticker"] for p in computed["open_positions"]},
        current_value_eur=0.0,
    )
    assert sum(closed.values()) == pytest.approx(block["closed_lines_eur"], abs=1e-9)


@pytest.mark.parametrize("eurusd", [1.0, 1.25, None])
def test_the_dollar_of_the_day_changes_nothing(eurusd):
    """Acheté 100 $ à 0,80, vendu 110 $ à 0,90 : +19 €, même sans cours du dollar."""
    txs = [_buy("VENDU", "USD", 1.0, 100.0, 0.80), _sell("VENDU", "USD", 1.0, 110.0, 0.90)]
    payload = _summary(txs, eurusd=eurusd)

    assert payload["closed_positions"][0]["realized_pnl_eur"] == pytest.approx(19.0)
    assert payload["closed_positions"][0]["realized_pnl_native"] == pytest.approx(10.0)
    assert payload["totals"]["realized_pnl_eur"] == pytest.approx(19.0)


def test_the_gain_in_dollars_can_be_a_loss_in_euros():
    txs = [_buy("VENDU", "USD", 1.0, 100.0, 0.90), _sell("VENDU", "USD", 1.0, 105.0, 0.80)]
    line = _summary(txs)["closed_positions"][0]
    assert line["realized_pnl_native"] == pytest.approx(5.0)
    assert line["realized_pnl_eur"] == pytest.approx(-6.0)


@pytest.mark.parametrize("missing", ["buy", "sell"])
def test_an_order_without_a_rate_gives_null_on_its_line_and_on_the_total(missing):
    txs = [
        _buy("A", "USD", 1.0, 100.0, None if missing == "buy" else 0.8),
        _sell("A", "USD", 1.0, 110.0, None if missing == "sell" else 0.9),
        _buy("B", "USD", 1.0, 100.0, 0.8),
        _sell("B", "USD", 1.0, 110.0, 0.9),
    ]
    payload = _summary(txs)
    closed = {p["ticker"]: p["realized_pnl_eur"] for p in payload["closed_positions"]}

    assert closed["A"] is None
    assert closed["B"] == pytest.approx(19.0)
    assert payload["totals"]["realized_pnl_eur"] is None, "pas de total amputé"


def test_a_purchase_without_a_rate_and_never_sold_does_not_hide_the_others():
    txs = [
        _buy("TMDX", "USD", 1.0, 70.0, None),
        _buy("B", "USD", 1.0, 100.0, 0.8),
        _sell("B", "USD", 1.0, 110.0, 0.9),
    ]
    payload = _summary(txs, _FakeYFinance(TMDX=_quote(80.0)))
    assert payload["open_positions"][0]["realized_pnl_eur"] == 0.0
    assert payload["totals"]["realized_pnl_eur"] == pytest.approx(19.0)


def test_a_partial_sale_is_on_its_open_line_and_in_the_total():
    """Deux achats à 100 $ (0,80 puis 0,90), un titre vendu 150 $ à 0,90.

    Le titre sorti coûte la moyenne, 85 € : +50 €. Le reste garde 85 €.
    """
    txs = [
        _buy("EOG", "USD", 1.0, 100.0, 0.80),
        dict(_buy("EOG", "USD", 1.0, 100.0, 0.90), date="2024-01-20"),
        _sell("EOG", "USD", 1.0, 150.0, 0.90),
    ]
    payload = _summary(txs, _FakeYFinance(EOG=_quote(120.0)))
    line, totals = payload["open_positions"][0], payload["totals"]

    assert line["realized_pnl_native"] == pytest.approx(50.0)
    assert line["realized_pnl_eur"] == pytest.approx(50.0)
    assert line["invested_eur"] == pytest.approx(85.0)
    assert totals["realized_pnl_eur"] == pytest.approx(50.0)
    # Sans dividende, détenu + réalisé = tout.
    assert totals["total_pnl_eur"] + totals["realized_pnl_eur"] == pytest.approx(
        totals["all_lines"]["pnl_eur"]
    )


def test_a_line_sold_then_bought_again_keeps_its_first_result():
    """Rachetée, la ligne redevient ouverte : son premier résultat disparaissait."""
    txs = [
        _buy("EOG", "USD", 1.0, 100.0, 0.80),
        _sell("EOG", "USD", 1.0, 110.0, 0.90),
        dict(_buy("EOG", "USD", 1.0, 100.0, 0.80), date="2024-03-15"),
    ]
    payload = _summary(txs, _FakeYFinance(EOG=_quote(100.0)))
    assert payload["closed_positions"] == []
    assert payload["open_positions"][0]["realized_pnl_eur"] == pytest.approx(19.0)
    assert payload["totals"]["realized_pnl_eur"] == pytest.approx(19.0)


def test_no_sale_is_a_measured_zero():
    payload = _summary([_buy("EOG", "USD", 1.0, 100.0, 0.8)], _FakeYFinance(EOG=_quote(120.0)))
    assert payload["totals"]["realized_pnl_eur"] == 0.0
