"""D13 — les ratios de `/ratios` qui mêlent deux devises sont retirés, nommés.

Les lignes viennent du gel RÉEL de la Phase 0
(`docs/phase0/ratios-devises-brut.json`, lu le 2026-11-16) : `NVO` sert
`enterpriseToEbitda` 1,496 quand `NOVO-B.CO`, mêmes comptes, sert 7,248.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.services.ratio_currency import (
    MIXED_CURRENCY_RATIOS,
    withhold_mixed_currency_ratios,
)
from scripts import measure_ratios_devises as m
from tests.test_quote_hygiene import _DownFMP, _make_client, _StubYF

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "ratios-devises-brut.json"
ROWS = json.loads(FROZEN.read_text(encoding="utf-8"))["symbols"]


def _ratios(info: dict) -> dict:
    return {k: info.get(k) for k in m.RATIO_KEYS if k in info}


def test_the_withheld_list_is_exactly_what_the_phase0_did_not_find_sane():
    """La liste se relit dans la mesure, jamais de mémoire : touchées + indéterminées."""
    decision = m.measure(json.loads(FROZEN.read_text(encoding="utf-8")))["decision"]
    assert set(MIXED_CURRENCY_RATIOS) == set(decision["touched"]) | set(decision["undetermined"])
    assert set(MIXED_CURRENCY_RATIOS).isdisjoint(decision["sane"])
    assert len(MIXED_CURRENCY_RATIOS) == 8


def test_nvo_quoted_in_usd_with_dkk_accounts_loses_the_mixed_ratios_and_names_why():
    info = ROWS["NVO"]
    out = withhold_mixed_currency_ratios(info, _ratios(info))

    for k in MIXED_CURRENCY_RATIOS:
        assert out[k] is None, k
    # Les ratios sains restent servis, à la valeur de la source.
    assert out["returnOnEquity"] == info["returnOnEquity"]
    assert out["profitMargins"] == info["profitMargins"]
    assert out["beta"] == info["beta"]
    check = out["currency_check"]
    assert check["reason"] == "quote_and_financial_currency_differ"
    assert check["quote_currency"] == "USD" and check["financial_currency"] == "DKK"
    assert check["withheld"] == list(MIXED_CURRENCY_RATIOS)


def test_the_copenhagen_listing_keeps_every_ratio():
    info = ROWS["NOVO-B.CO"]
    out = withhold_mixed_currency_ratios(info, _ratios(info))

    assert out["enterpriseToEbitda"] == 7.248
    assert out["trailingPE"] == info["trailingPE"]
    assert out["currency_check"]["withheld"] == []
    assert out["currency_check"]["reason"] is None


def test_pence_are_brought_to_the_pound_before_comparing():
    """RIO.L cote en GBp, comptes en USD : deux devises. RIO, USD et USD : une."""
    out_l = withhold_mixed_currency_ratios(ROWS["RIO.L"], _ratios(ROWS["RIO.L"]))
    assert out_l["currency_check"]["quote_unit"] == "GBP"
    assert out_l["priceToSalesTrailing12Months"] is None

    out = withhold_mixed_currency_ratios(ROWS["RIO"], _ratios(ROWS["RIO"]))
    assert out["currency_check"]["withheld"] == []
    assert out["priceToSalesTrailing12Months"] == ROWS["RIO"]["priceToSalesTrailing12Months"]


def test_a_listing_quoted_in_pence_with_pound_accounts_is_one_currency():
    info = {"currency": "GBp", "financialCurrency": "GBP", "trailingPE": 12.0}
    out = withhold_mixed_currency_ratios(info, {"trailingPE": 12.0})
    assert out["trailingPE"] == 12.0
    assert out["currency_check"]["withheld"] == []


def test_an_unknown_currency_withholds_rather_than_guesses():
    info = {"currency": "USD", "trailingPE": 20.0, "beta": 1.1}
    out = withhold_mixed_currency_ratios(info, {"trailingPE": 20.0, "beta": 1.1})
    assert out["trailingPE"] is None
    assert out["beta"] == 1.1
    assert out["currency_check"]["reason"] == "currency_unknown"
    assert out["currency_check"]["financial_currency"] is None


def test_the_route_serves_the_check_end_to_end_on_the_yfinance_path():
    fmp, yfsvc = _DownFMP(), _StubYF(dict(ROWS["NVO"]))
    response = _make_client(fmp, yfsvc).get("/api/v1/ticker/NVO/ratios")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["enterpriseToEbitda"] is None
    assert data["returnOnEquity"] == ROWS["NVO"]["returnOnEquity"]
    assert data["currency_check"]["reason"] == "quote_and_financial_currency_differ"
