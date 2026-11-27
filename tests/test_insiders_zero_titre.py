"""D42-1 — les transactions d'initiés de zéro titre.

Mesuré (`docs/phase0/ventes-vides.md`) : sur `TTAN`, 16 ventes servies à
0 action et 0 $ sont des `transactionShares` = 0 déclarés par le Form 4. Elles
ne sont pas des échanges : écartées, et comptées à part. Une quantité ABSENTE
n'est pas un zéro : la ligne reste, à `null`.
"""

from __future__ import annotations

import pandas as pd
import pytest

from app.services import discovery_metrics as dm
from app.services.edgar_smart_money import (
    compute_smart_money_signal,
    extract_market_transactions,
    split_zero_share_transactions,
)


class _Form4:
    def __init__(self, shares, price=10.0, ad="D"):
        self.market_trades = pd.DataFrame(
            [
                {
                    "AcquiredDisposed": ad,
                    "Shares": s,
                    "Price": price,
                    "Date": "2026-07-16",
                    "Security": "Common Stock",
                }
                for s in shares
            ],
            dtype=object,
        )
        self.aff10b5_one = False


def _extract(*shares):
    return extract_market_transactions(_Form4(shares), "A")


@pytest.mark.parametrize("raw", [0, 0.0, "0", "0.00", "0[F1]"])
def test_a_declared_zero_stays_a_zero(raw):
    assert _extract(raw)[0]["shares"] == 0


@pytest.mark.parametrize("raw", [None, float("nan"), "", "[F1]", pd.NA])
def test_a_missing_quantity_is_null_and_never_zero(raw):
    [row] = _extract(raw)

    assert row["shares"] is None
    assert row["value"] is None


@pytest.mark.parametrize("raw", [0.4521, "0.4521"])
def test_a_fraction_below_one_share_is_not_a_zero(raw):
    [row] = _extract(raw)

    assert row["shares"] == pytest.approx(0.4521)


def test_zero_share_rows_are_set_aside_and_counted():
    kept, excluded = split_zero_share_transactions(_extract(0, 100, None, "0"))

    assert [t["shares"] for t in kept] == [100, None]
    assert excluded == 2


def test_the_signal_carries_the_count():
    kept, excluded = split_zero_share_transactions(_extract(0, 100))

    signal = compute_smart_money_signal(kept, 1, 0, zero_share_excluded=excluded)

    assert signal["n_zero_share_excluded"] == 1
    assert signal["rule_10b5_1"]["n_disposals_discretionary"] == 1
    assert compute_smart_money_signal([], 0, 0)["n_zero_share_excluded"] == 0


def test_a_missing_quantity_nulls_the_share_sums_of_its_side_only():
    purchases = extract_market_transactions(_Form4([50], ad="A"), "B")
    signal = compute_smart_money_signal(_extract(100, None) + purchases, 2, 0)

    assert signal["shares_disposed"] is None
    assert signal["net_shares"] is None
    assert signal["shares_acquired"] == 50
    assert signal["zero_sells_flag"] is False
    split = signal["rule_10b5_1"]
    assert split["shares_disposed_discretionary"] is None
    assert split["shares_disposed_planned"] == 0
    assert split["n_disposals_discretionary"] == 2
    # Le verdict lit les quantités connues, comme avant : 100 vendus, 50 achetés.
    assert signal["verdict_reason"] == "routine_selling"


def _buy(accession, shares):
    return {
        "ACCESSION_NUMBER": accession,
        "TRANS_CODE": "P",
        "TRANS_SHARES": shares,
        "TRANS_PRICEPERSHARE": "5",
    }


def test_a_zero_share_purchase_makes_neither_a_purchase_nor_a_buyer():
    submissions = {
        "a1": {"ISSUERCIK": "1", "ISSUERTRADINGSYMBOL": "X"},
        "a2": {"ISSUERCIK": "1", "ISSUERTRADINGSYMBOL": "X"},
        "a3": {"ISSUERCIK": "2", "ISSUERTRADINGSYMBOL": "Y"},
    }
    owners = {"a1": {"111"}, "a2": {"222"}, "a3": {"333"}}

    result = dm.aggregate_insider_buys(
        submissions, owners, [_buy("a1", "10"), _buy("a2", "0.00"), _buy("a3", "0")]
    )

    assert set(result) == {1}
    assert result[1]["buyers"] == {"111"}
    assert result[1]["transactions"] == 1


def test_an_empty_quantity_is_still_a_purchase():
    result = dm.aggregate_insider_buys(
        {"a1": {"ISSUERCIK": "1"}}, {"a1": {"9"}}, [_buy("a1", "")]
    )

    assert result[1]["transactions"] == 1


def test_the_fetch_serves_the_rows_without_zeros(monkeypatch):
    """Bout en bout : la liste servie et le compte, depuis le bloc synchrone."""
    import sys
    import types
    from datetime import date

    from app.services import edgar as edgar_module

    class _Filing:
        filing_date = date.today()

        def obj(self):
            form4 = _Form4([0, 100])
            form4.insider_name = "A"
            return form4

    class _Company:
        def __init__(self, symbol):
            pass

        def get_filings(self, **kwargs):
            return [_Filing()]

    class _Limiter:
        def acquire_sync(self):
            pass

    monkeypatch.setitem(sys.modules, "edgar", types.SimpleNamespace(Company=_Company))

    out = edgar_module._fetch_smart_money_sync("TTAN", 180, 50, None, _Limiter())

    assert [t["shares"] for t in out["transactions"]] == [100]
    assert out["signal"]["n_zero_share_excluded"] == 1


def test_the_cache_shape_version_moved():
    from app.services.edgar import EDGARService

    # v6 depuis D43-1 : la forme porte aussi `n_duplicate_excluded`. Au moins v6,
    # pas « égal » : D45 (v7) change ce qui est écarté, pas cette forme, et une
    # épingle littérale tombe au bump suivant (`test_pence_total_return.py`).
    assert int(EDGARService._SMART_MONEY_CACHE_VERSION.removeprefix("v")) >= 6
