"""D131 — la performance du portefeuille, lignes vendues comprises.

`totals.total_pnl_eur` ne somme que les lignes ouvertes, et l'accueil le montrait
comme la « performance totale depuis l'origine ». `totals.all_lines` compte tout
ce qui a été acheté, chaque mouvement au change de son jour
(`docs/phase0/performance-toutes-lignes.md`).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.services.portfolio_engine import compute_all_lines_result
from scripts.measure_performance_toutes_lignes import RESULTS, SERVED, TRANSACTIONS, measure
from tests.test_portfolio_summary import _buy, _FakeDB, _FakeYFinance, _quote, _service, run


def _sell(ticker: str, currency: str, qty: float, price: float, fx: float, **extra: Any):
    return dict(
        _buy(ticker, currency, qty, price, fx),
        id=2,
        date="2024-02-15",
        transaction_type="SELL",
        net_cash_flow=qty * price,
        **extra,
    )


def _totals(txs: list[dict[str, Any]], yfinance: _FakeYFinance, eurusd: float | None = 1.25):
    return run(_service(yfinance, eurusd).get_portfolio_summary(_FakeDB(txs)))["totals"]


def test_the_real_book_gives_back_the_account_to_the_cent():
    """+37,76 € toutes lignes, contre +42,67 € pour les seules lignes ouvertes."""
    txs = json.loads(TRANSACTIONS.read_text(encoding="utf-8"))["transactions"]
    served = json.loads(SERVED.read_text(encoding="utf-8"))
    block = compute_all_lines_result(
        txs,
        open_tickers={p["ticker"] for p in served["open_positions"]},
        current_value_eur=served["totals"]["current_value_eur"],
    )

    assert round(block["pnl_eur"], 2) == 37.76
    assert round(block["closed_lines_eur"], 2) == -4.91
    assert round(block["open_lines_eur"], 2) == 42.67
    assert round(block["pnl_pct"] * 100, 2) == 8.80
    cash = served["totals"]["cash_diagnostics"]
    account = (
        cash["computed_eur"]
        + served["totals"]["current_value_eur"]
        - cash["deposits_eur"]
        + cash["withdrawals_eur"]
    )
    assert block["pnl_eur"] == pytest.approx(account, abs=0.02)


def test_the_frozen_measure_is_the_one_the_script_gives():
    txs = json.loads(TRANSACTIONS.read_text(encoding="utf-8"))["transactions"]
    served = json.loads(SERVED.read_text(encoding="utf-8"))
    frozen = json.loads(RESULTS.read_text(encoding="utf-8"))
    result = measure(txs, served)
    assert result["c1_b_passes"] and not result["c1_a_passes"] and result["c3_passes"]
    assert frozen["b_flows"] == pytest.approx(result["b_flows"])


def test_a_sold_line_counts_at_the_rates_of_its_own_days():
    """Acheté 100 $ à 0,80, vendu 110 $ à 0,90 : +19 €, quel que soit le spot."""
    txs = [
        _buy("VENDU", "USD", 1.0, 100.0, 0.80),
        _sell("VENDU", "USD", 1.0, 110.0, 0.90),
        _buy("EOG", "USD", 1.0, 100.0, 0.80),
    ]
    totals = _totals(txs, _FakeYFinance(EOG=_quote(120.0)))
    block = totals["all_lines"]

    assert block["closed_lines_eur"] == pytest.approx(19.0)
    assert block["open_lines_eur"] == pytest.approx(16.0)  # 120 / 1,25 - 80
    assert block["pnl_eur"] == pytest.approx(35.0)
    assert block["purchases_eur"] == pytest.approx(160.0)
    assert block["pnl_pct"] == pytest.approx(35.0 / 160.0)
    assert block["unavailable_reason"] is None
    # Le total des lignes ouvertes garde sa définition.
    assert totals["total_pnl_eur"] == pytest.approx(16.0)


def test_without_any_sale_it_is_the_open_total():
    totals = _totals([_buy("EOG", "USD", 2.0, 100.0, 0.9)], _FakeYFinance(EOG=_quote(120.0)))
    assert totals["all_lines"]["pnl_eur"] == pytest.approx(totals["total_pnl_eur"])
    assert totals["all_lines"]["pnl_pct"] == pytest.approx(totals["total_pnl_pct"])
    assert totals["all_lines"]["closed_lines_eur"] == 0.0


def test_a_partial_sale_is_not_lost():
    """`total_pnl_eur` ne porte pas le gain d'un allègement ; le réalisé, si (D132)."""
    txs = [_buy("EOG", "USD", 2.0, 100.0, 0.8), _sell("EOG", "USD", 1.0, 150.0, 0.8)]
    totals = _totals(txs, _FakeYFinance(EOG=_quote(100.0)))

    assert totals["total_pnl_eur"] == pytest.approx(0.0)
    assert totals["realized_pnl_eur"] == pytest.approx(40.0)
    assert totals["all_lines"]["pnl_eur"] == pytest.approx(40.0)


def test_an_unpriced_open_line_gives_null_and_its_reason():
    txs = [
        _buy("EOG", "USD", 1.0, 100.0, 0.8),
        _buy("AIXA", "EUR", 1.0, 40.0, 1.0),
        _buy("VENDU", "USD", 1.0, 100.0, 0.80),
        _sell("VENDU", "USD", 1.0, 110.0, 0.90),
    ]
    totals = _totals(txs, _FakeYFinance(EOG=_quote(120.0)))
    block = totals["all_lines"]

    assert block["pnl_eur"] is None and block["pnl_pct"] is None
    assert block["open_lines_eur"] is None
    assert block["unavailable_reason"] == "no_valuation"
    assert block["closed_lines_eur"] == pytest.approx(19.0), "la part vendue reste connue"
    assert totals["fees_pct_of_total_pnl"] is None


def test_an_unpriced_open_line_leaves_no_open_lines_percentage():
    """D141 : 16 € gagnés sur EOG (80 € investis), AIXA (40 €) sans cours.

    Avant : 16 / 120 = 13,33 %, le résultat d'une ligne divisé par le coût des
    deux — ni le 20 % d'EOG, ni le résultat du livre. Même règle qu'`all_lines`
    et que le XIRR : une ligne ouverte non valorisée rend le total inconnu.
    """
    txs = [_buy("EOG", "USD", 1.0, 100.0, 0.8), _buy("AIXA", "EUR", 1.0, 40.0, 1.0)]
    totals = _totals(txs, _FakeYFinance(EOG=_quote(120.0)))

    assert totals["unpriced_lines"] == 1
    assert totals["total_pnl_eur"] is None
    assert totals["total_pnl_pct"] is None
    assert totals["total_pnl_unavailable_reason"] == "no_valuation"
    # Les faits restent servis : ce qui a été investi, et ce qui est valorisé.
    assert totals["invested_eur"] == pytest.approx(120.0)
    assert totals["capital_pnl_eur"] == pytest.approx(16.0)


def test_every_open_line_priced_keeps_the_open_lines_percentage():
    txs = [_buy("EOG", "USD", 1.0, 100.0, 0.8), _buy("AIXA", "EUR", 1.0, 40.0, 1.0)]
    # AIXA se cote sous `AIXA.DE`, que la doublure range sous `AIXA_DE`.
    # `currency="EUR"` est OBLIGATOIRE (D271) : `_quote` estampille `USD` par
    # défaut, et depuis que `/summary` compare la devise de cotation à celle de
    # la position, une ligne achetée en euros cotée en dollars n'est plus
    # valorisée — à juste titre. Les six autres appels `AIXA_DE=_quote(...)`
    # du dépôt portaient déjà l'option ; celui-ci l'avait oubliée, et rien ne
    # lisait le champ pour le dire.
    totals = _totals(
        txs, _FakeYFinance(EOG=_quote(120.0), AIXA_DE=_quote(50.0, currency="EUR"))
    )

    assert totals["total_pnl_eur"] == pytest.approx(26.0)
    assert totals["total_pnl_pct"] == pytest.approx(26.0 / 120.0)
    assert totals["total_pnl_unavailable_reason"] is None


def test_everything_sold_keeps_a_zero_open_lines_result():
    """Plus aucune ligne ouverte : rien n'est non valorisé, le total reste 0,00 €."""
    txs = [_buy("VENDU", "USD", 1.0, 100.0, 0.80), _sell("VENDU", "USD", 1.0, 110.0, 0.90)]
    totals = _totals(txs, _FakeYFinance(), None)
    assert totals["total_pnl_eur"] == pytest.approx(0.0)
    assert totals["total_pnl_pct"] is None
    assert totals["total_pnl_unavailable_reason"] is None


def test_an_order_without_a_rate_gives_null_and_its_reason():
    txs = [_buy("EOG", "USD", 1.0, 100.0, 0.8), _buy("TMDX", "USD", 1.0, 70.0, None)]
    yfinance = _FakeYFinance(EOG=_quote(120.0), TMDX=_quote(80.0))
    block = _totals(txs, yfinance)["all_lines"]

    assert block["pnl_eur"] is None and block["closed_lines_eur"] is None
    assert block["purchases_eur"] is None
    assert block["unavailable_reason"] == "fx_unknown"


def test_everything_sold_is_still_a_result():
    """Plus rien en portefeuille : la valeur est 0, pas inconnue."""
    txs = [_buy("VENDU", "USD", 1.0, 100.0, 0.80), _sell("VENDU", "USD", 1.0, 110.0, 0.90)]
    block = _totals(txs, _FakeYFinance(), None)["all_lines"]
    assert block["pnl_eur"] == pytest.approx(19.0)


def test_an_empty_book_has_no_result():
    block = _totals([], _FakeYFinance())["all_lines"]
    assert block["pnl_eur"] is None
    assert block["unavailable_reason"] == "no_cash_flow"


def test_a_dividend_not_entered_is_named():
    """Un dividende détaché et jamais saisi manque au total : la ligne est nommée."""
    yfinance = _FakeYFinance(
        EOG=_quote(120.0), dividends={"EOG": {"2024-03-01": 1.0}}
    )
    block = _totals([_buy("EOG", "USD", 1.0, 100.0, 0.8)], yfinance)["all_lines"]
    assert block["pnl_eur"] == pytest.approx(16.0)
    assert block["lines_with_unrecorded_dividends"] == ["EOG"]


def test_fees_are_compared_to_a_result_of_the_same_scope():
    """Les frais de TOUTES les lignes, divisés par le résultat de TOUTES les lignes."""
    sold = _sell("VENDU", "USD", 1.0, 110.0, 0.90)
    sold["fees"] = 10.0
    sold["net_cash_flow"] = 100.0
    txs = [
        _buy("VENDU", "USD", 1.0, 100.0, 0.80),
        sold,
        _buy("EOG", "USD", 1.0, 100.0, 0.80),
    ]
    totals = _totals(txs, _FakeYFinance(EOG=_quote(120.0)))
    assert totals["all_lines"]["pnl_eur"] == pytest.approx(26.0)
    assert totals["fees_pct_of_total_pnl"] == pytest.approx(9.0 / 26.0)
