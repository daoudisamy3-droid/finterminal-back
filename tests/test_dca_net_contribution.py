"""D65-1 — les retraits du mois et l'apport net, à côté des versements.

Décision de Daoudi au ticket `#654` (2026-11-28) : les vrais retraits sont suivis
dans un « apport net » SÉPARÉ ; la cible reste jugée sur les versements.

Le livre est le réel (`transactions_2026_09_13.json`, 46 lignes), les montants
attendus sont ceux de `python -m scripts.measure_type_change`.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from app.services.portfolio_dca import DEGRADED_FX_UNKNOWN, compute_dca

FIXTURE = Path(__file__).parent / "fixtures" / "portfolio" / "transactions_2026_09_13.json"
TARGET = {"min_eur": 150.0, "max_eur": None}
TODAY = date(2026, 11, 28)


def book() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def months(rows: list[dict[str, Any]], today: date = TODAY) -> dict[str, Any]:
    return {m["month"]: m for m in compute_dca(rows, TARGET, today)["months"]}


def _tx(ttype: str, day: str, amount: float, **overrides: Any) -> dict[str, Any]:
    row = {
        "id": 900, "date": day, "transaction_type": ttype, "ticker": "CASH",
        "currency": "EUR", "net_cash_flow": amount, "fx_rate_to_eur": 1.0,
    }
    row.update(overrides)
    return row


def test_the_real_months_serve_withdrawals_and_net_beside_deposits() -> None:
    served = months(book())
    expected = {
        "2026-03": (225.08, 84.78, 140.30),
        "2026-07": (18.72, 52.53, -33.81),
        "2026-08": (127.79, 62.93, 64.86),
        "2026-09": (256.84, 70.00, 186.84),
    }
    for key, (deposited, withdrawn, net) in expected.items():
        month = served[key]
        assert (month["deposited_eur"], month["withdrawn_eur"], month["net_eur"]) == (
            deposited, withdrawn, net,
        ), key


def test_the_target_is_still_judged_on_deposits_alone() -> None:
    """Mars : 225,08 € versés, 84,78 € retirés — toujours `within_target`."""
    march = months(book())["2026-03"]
    assert march["net_eur"] < TARGET["min_eur"]
    assert march["status"] == "within_target"
    assert march["gap_eur"] == 0.0


def test_a_month_without_a_withdrawal_serves_a_measured_zero() -> None:
    april = months(book())["2026-04"]
    assert april["withdrawn_eur"] == 0.0
    assert april["withdrawals_count"] == 0
    assert april["withdrawals"] == []
    assert april["net_eur"] == 0.0


def test_each_withdrawal_is_listed_at_the_rate_of_its_day() -> None:
    march = months(book())["2026-03"]
    assert march["withdrawals_count"] == len(march["withdrawals"]) > 0
    line = march["withdrawals"][0]
    assert set(line) == {"id", "date", "currency", "amount", "fx_rate_to_eur", "amount_eur"}


def test_a_month_with_only_a_withdrawal_shows_it() -> None:
    rows = [_tx("DEPOSIT", "2026-01-05", 100.0), _tx("WITHDRAWAL", "2026-02-10", 40.0)]
    february = months(rows, date(2026, 3, 1))["2026-02"]
    assert february["deposited_eur"] == 0.0
    assert february["withdrawn_eur"] == 40.0
    assert february["net_eur"] == -40.0
    assert february["status"] == "no_deposit"


def test_a_withdrawal_without_a_rate_nulls_the_withdrawn_and_the_net_only() -> None:
    rows = [
        _tx("DEPOSIT", "2026-01-05", 100.0),
        _tx("WITHDRAWAL", "2026-01-10", 40.0, currency="USD", fx_rate_to_eur=None),
    ]
    january = months(rows, date(2026, 2, 1))["2026-01"]
    assert january["deposited_eur"] == 100.0
    assert january["degraded_reason"] is None
    assert january["withdrawn_eur"] is None
    assert january["net_eur"] is None
    assert january["withdrawals_degraded_reason"] == DEGRADED_FX_UNKNOWN


def test_a_deposit_without_a_rate_nulls_the_net_but_not_the_withdrawn() -> None:
    rows = [
        _tx("DEPOSIT", "2026-01-05", 100.0, currency="USD", fx_rate_to_eur=None),
        _tx("WITHDRAWAL", "2026-01-10", 40.0),
    ]
    january = months(rows, date(2026, 2, 1))["2026-01"]
    assert january["deposited_eur"] is None
    assert january["withdrawn_eur"] == 40.0
    assert january["net_eur"] is None
    assert january["withdrawals_degraded_reason"] is None


def test_the_net_is_the_difference_of_the_two_served_totals() -> None:
    """Les trois colonnes doivent tomber juste à l'écran, au centime."""
    for month in compute_dca(book(), TARGET, TODAY)["months"]:
        assert month["net_eur"] == round(
            month["deposited_eur"] - month["withdrawn_eur"], 2
        ), month["month"]


def test_conversion_legs_are_neither_deposits_nor_withdrawals() -> None:
    rows = book()
    for row in rows:
        if row["id"] in (41, 42):
            row["transaction_type"] = "FX_CONVERSION_OUT"
        elif row["id"] == 43:
            row["transaction_type"] = "FX_CONVERSION_IN"
    march = months(rows)["2026-03"]
    assert (march["deposited_eur"], march["withdrawn_eur"], march["net_eur"]) == (
        153.32, 12.04, 141.28,
    )


def test_a_withdrawal_before_the_first_month_is_counted_not_dropped_silently() -> None:
    rows = [_tx("WITHDRAWAL", "2025-12-20", 40.0), _tx("DEPOSIT", "2026-01-05", 100.0)]
    payload = compute_dca(rows, TARGET, date(2026, 2, 1))
    assert payload["months"][0]["month"] == "2026-01"
    assert payload["coverage"]["withdrawals_before_first_month"] == 1
    assert compute_dca(book(), TARGET, TODAY)["coverage"]["withdrawals_before_first_month"] == 0


def test_the_shape_changed() -> None:
    assert compute_dca(book(), TARGET, TODAY)["shape_version"] == "v2"
    assert compute_dca([], None, TODAY)["coverage"]["withdrawals_before_first_month"] is None


def test_the_mcp_tool_says_what_the_net_is() -> None:
    import asyncio

    from app.mcp_server import build_server

    tools = asyncio.run(build_server().list_tools())
    note = next(t.description for t in tools if t.name == "portfolio_dca")
    for word in ("apport net", "withdrawn_eur", "net_eur", "FX_CONVERSION"):
        assert word in note, word
