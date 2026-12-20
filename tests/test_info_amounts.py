"""R9-1 — les six montants de `.info` servis dans leur devise, à côté des ratios.

Les lignes viennent du gel RÉEL de la Phase 0
(`docs/phase0/info-normalisees-brut.json`, lu le 2026-11-16) : `NVO` sert un
EV de 271,68 G qui additionne une capitalisation en USD et une dette en DKK.
"""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import pytest

from app.exceptions import EntityWithoutXBRLFactsError, SourceUnavailableError, TickerNotFoundError
from app.services import info_amounts as module
from app.services.info_amounts import (
    ACCOUNT_AMOUNTS,
    info_amounts,
    read_free_cash_flow,
    trailing_free_cash_flow,
)
from scripts import measure_info_normalisees as m
from tests.test_quote_hygiene import _DownFMP, _make_client, _StubYF

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "info-normalisees-brut.json"
ROWS = json.loads(FROZEN.read_text(encoding="utf-8"))["symbols"]


def test_the_account_amounts_are_the_four_the_phase0_found_in_account_currency():
    """La liste se relit dans la mesure : les montants de la feuille, sans l'EV."""
    assert set(ACCOUNT_AMOUNTS.values()) == set(m.TARGET) - {"enterpriseValue", "floatShares"}


def test_nvo_serves_its_amounts_in_dkk_and_withholds_the_mixed_ev():
    out = info_amounts(ROWS["NVO"])

    assert out["currency"] == "DKK"
    assert out["enterpriseValue"] is None
    assert out["withheld"] == ["enterpriseValue"]
    assert out["reason"] == "quote_and_financial_currency_differ"
    for k in ACCOUNT_AMOUNTS:
        assert out[k] == ROWS["NVO"][ACCOUNT_AMOUNTS[k]], k
    assert out["ebitda"] == 181555003392


def test_the_copenhagen_listing_serves_the_ev_and_the_same_account_amounts():
    out = info_amounts(ROWS["NOVO-B.CO"])

    assert out["enterpriseValue"] == ROWS["NOVO-B.CO"]["enterpriseValue"]
    assert out["reason"] is None and out["withheld"] == []
    # §5.2 : écart 0 entre les deux cotations, la devise des comptes est une.
    for k in ACCOUNT_AMOUNTS:
        assert out[k] == info_amounts(ROWS["NVO"])[k], k


def test_rio_l_quoted_in_pence_withholds_the_ev_and_keeps_the_usd_amounts():
    out_l, out = info_amounts(ROWS["RIO.L"]), info_amounts(ROWS["RIO"])

    assert out_l["enterpriseValue"] is None
    assert out_l["reason"] == "quote_and_financial_currency_differ"
    assert out_l["currency"] == "USD"
    assert out["enterpriseValue"] == 154444103680
    for k in ACCOUNT_AMOUNTS:
        assert out_l[k] == out[k], k


def test_the_ev_is_served_as_yahoo_serves_it_never_recomputed():
    """C3 ne s'est pas déclenché : 6525.T reste à 10,3 % de ses composantes."""
    for sym in m.PANEL_A:
        assert info_amounts(ROWS[sym])["enterpriseValue"] == ROWS[sym]["enterpriseValue"], sym
    row = ROWS["6525.T"]
    parts = row["marketCap"] + row["totalDebt"] - row["totalCash"]
    assert abs(row["enterpriseValue"] / parts - 1) > 0.05


def test_the_float_is_a_raw_count_and_rio_contradicts_its_share_count():
    """C4 : 1 432 M de flottant pour 1 255 M d'actions, aucune part servie."""
    out = info_amounts(ROWS["RIO"])

    assert out["floatShares"] == 1432362316
    assert out["float_exceeds_shares_outstanding"] is True
    assert not any("float" in k.lower() and k not in {"floatShares", "float_exceeds_shares_outstanding"} for k in out)
    assert info_amounts(ROWS["EOG"])["float_exceeds_shares_outstanding"] is False


def test_a_missing_float_stays_null_and_says_nothing_about_the_share_count():
    out = info_amounts(ROWS["AIXA.DE"])

    assert out["floatShares"] is None
    assert out["float_exceeds_shares_outstanding"] is None


def test_the_period_is_served_beside_as_dates_not_guessed():
    out = info_amounts(ROWS["NVO"])

    assert out["mostRecentQuarter"] == "2026-09-30"
    assert out["lastFiscalYearEnd"] == "2025-12-31"


def test_an_unknown_account_currency_withholds_every_amount_rather_than_guesses():
    info = {"currency": "USD", "ebitda": 1.0e9, "totalDebt": 2.0e9, "enterpriseValue": 5.0e9, "floatShares": 10}
    out = info_amounts(info)

    assert out["currency"] is None
    assert out["reason"] == "currency_unknown"
    assert out["enterpriseValue"] is None and out["ebitda"] is None and out["totalDebt"] is None
    assert out["withheld"] == ["enterpriseValue", *ACCOUNT_AMOUNTS]
    # Le flottant est un nombre d'actions : aucune devise ne le touche.
    assert out["floatShares"] == 10


def test_a_zero_is_a_measure_and_a_non_number_is_an_absence():
    info = {"currency": "EUR", "financialCurrency": "EUR", "totalDebt": 0, "totalCash": "n/a",
            "ebitda": float("nan"), "freeCashflow": True, "mostRecentQuarter": "2026-09-30"}
    out = info_amounts(info)

    assert out["totalDebt"] == 0
    assert out["totalCash"] is None
    assert out["ebitda"] is None
    assert out["leveredFreeCashflow"] is None
    assert out["mostRecentQuarter"] is None


def test_the_block_stays_light():
    """§5.5 : 274 octets au plus pour les six clés ; le bloc servi reste sous 600."""
    for sym, row in ROWS.items():
        size = len(json.dumps(info_amounts(row), separators=(",", ":")).encode())
        assert size < 600, (sym, size)


def test_the_route_serves_the_block_beside_the_ratios_on_the_yfinance_path():
    fmp, yfsvc = _DownFMP(), _StubYF(dict(ROWS["NVO"]))
    response = _make_client(fmp, yfsvc).get("/api/v1/ticker/NVO/ratios")

    assert response.status_code == 200
    data = response.json()["data"]
    amounts = data["amounts"]
    assert amounts["currency"] == "DKK"
    assert amounts["enterpriseValue"] is None
    assert amounts["ebitda"] == 181555003392
    assert amounts["mostRecentQuarter"] == "2026-09-30"
    # Comptes en DKK : la SEC n'est pas lue, et l'absence est nommée.
    assert amounts["freeCashflow"] is None
    assert amounts["freeCashflow_unavailable_reason"] == "not_us_gaap_usd"
    assert amounts["leveredFreeCashflow"] == ROWS["NVO"]["freeCashflow"]
    # D13 inchangé à côté.
    assert data["enterpriseToEbitda"] is None
    assert data["currency_check"]["reason"] == "quote_and_financial_currency_differ"
    assert not math.isnan(amounts["totalDebt"])


# --- D229 : le flux libre vient des comptes déposés --------------------------

#: `KO` relu le 2026-12-20 dans les companyfacts (fenêtre arrêtée au 2026-10-02).
KO = {
    "end": "2026-10-02", "reason": None,
    "concepts": {
        "operating_cash_flow": {"value": 16227000000.0, "reason": None, "basis": "rolled"},
        "capex": {"value": 1945000000.0, "reason": None, "basis": "rolled"},
    },
}
DAY = date(2026, 12, 20)


class _Edgar:
    def __init__(self, result) -> None:
        self.result, self.calls = result, []

    async def get_fundamentals_long(self, symbol: str) -> dict:
        self.calls.append(symbol)
        if isinstance(self.result, Exception):
            raise self.result
        return {"trailing_twelve_months": self.result}


def test_yahoo_free_cashflow_is_never_served_under_the_plain_name():
    out = info_amounts(ROWS["EOG"])

    assert "freeCashflow" not in out
    assert out["leveredFreeCashflow"] == ROWS["EOG"]["freeCashflow"]


def test_free_cash_flow_is_operating_minus_capex_over_the_proven_window():
    out = trailing_free_cash_flow(KO, DAY)

    assert out["freeCashflow"] == 14282000000.0
    assert out["freeCashflow_window_end"] == "2026-10-02"
    assert out["freeCashflow_unavailable_reason"] is None


def test_missing_capex_is_not_a_zero_capex():
    """`JPM` : pas d'investissements publiés, donc pas de flux libre."""
    cells = {**KO["concepts"], "capex": {"value": None, "reason": "no_fiscal_year_value", "basis": None}}
    out = trailing_free_cash_flow({**KO, "concepts": cells}, DAY)

    assert out["freeCashflow"] is None
    assert out["freeCashflow_unavailable_reason"] == "no_fiscal_year_value"


def test_a_window_a_newer_report_should_have_replaced_is_refused():
    out = trailing_free_cash_flow(KO, date(2027, 6, 1))

    assert out["freeCashflow"] is None
    assert out["freeCashflow_unavailable_reason"] == "trailing_window_too_old"


@pytest.mark.anyio
@pytest.mark.parametrize(("error", "reason"), [
    (SourceUnavailableError("edgar", "HTTP 503"), "source_unavailable"),
    (TickerNotFoundError(), "out_of_coverage"),
    (EntityWithoutXBRLFactsError("OP", "1", "x", "us-gaap", []), "entity_without_xbrl_facts"),
])
async def test_a_silent_sec_names_the_reason_and_never_raises(error, reason):
    out = await read_free_cash_flow("KO", "USD", _Edgar(error))

    assert out["freeCashflow"] is None
    assert out["freeCashflow_unavailable_reason"] == reason


@pytest.mark.anyio
async def test_a_slow_sec_does_not_hold_the_ratios(monkeypatch):
    import asyncio

    class Slow:
        async def get_fundamentals_long(self, symbol: str) -> dict:
            await asyncio.sleep(30)
            raise AssertionError("la borne n'a pas coupé")

    monkeypatch.setattr(module, "SEC_TIMEOUT_SECONDS", 0.01)
    out = await read_free_cash_flow("KO", "USD", Slow())

    assert out["freeCashflow_unavailable_reason"] == "source_unavailable"


@pytest.mark.anyio
async def test_the_sec_is_only_asked_for_dollar_accounts_and_plausible_symbols():
    edgar = _Edgar(KO)

    assert (await read_free_cash_flow("RIO.L", "USD", edgar))["freeCashflow_unavailable_reason"] == "out_of_coverage"
    assert (await read_free_cash_flow("NVO", "DKK", edgar))["freeCashflow_unavailable_reason"] == "not_us_gaap_usd"
    assert edgar.calls == []


def test_the_route_serves_both_flows_side_by_side(monkeypatch):
    class Today(module.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 20, tzinfo=tz)

    monkeypatch.setattr(module, "datetime", Today)
    info = {"currency": "USD", "financialCurrency": "USD", "freeCashflow": 4345999872}
    client = _make_client(_DownFMP(), _StubYF(info))
    client.app.state.edgar = _Edgar(KO)
    amounts = client.get("/api/v1/ticker/KO/ratios").json()["data"]["amounts"]

    assert amounts["freeCashflow"] == 14282000000.0
    assert amounts["leveredFreeCashflow"] == 4345999872
