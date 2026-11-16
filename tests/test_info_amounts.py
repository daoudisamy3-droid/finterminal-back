"""R9-1 — les six montants de `.info` servis dans leur devise, à côté des ratios.

Les lignes viennent du gel RÉEL de la Phase 0
(`docs/phase0/info-normalisees-brut.json`, lu le 2026-11-16) : `NVO` sert un
EV de 271,68 G qui additionne une capitalisation en USD et une dette en DKK.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from app.services.info_amounts import ACCOUNT_AMOUNTS, info_amounts
from scripts import measure_info_normalisees as m
from tests.test_quote_hygiene import _DownFMP, _make_client, _StubYF

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "info-normalisees-brut.json"
ROWS = json.loads(FROZEN.read_text(encoding="utf-8"))["symbols"]


def test_the_account_amounts_are_the_four_the_phase0_found_in_account_currency():
    """La liste se relit dans la mesure : les montants de la feuille, sans l'EV."""
    assert set(ACCOUNT_AMOUNTS) == set(m.TARGET) - {"enterpriseValue", "floatShares"}


def test_nvo_serves_its_amounts_in_dkk_and_withholds_the_mixed_ev():
    out = info_amounts(ROWS["NVO"])

    assert out["currency"] == "DKK"
    assert out["enterpriseValue"] is None
    assert out["withheld"] == ["enterpriseValue"]
    assert out["reason"] == "quote_and_financial_currency_differ"
    for k in ACCOUNT_AMOUNTS:
        assert out[k] == ROWS["NVO"][k], k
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
    assert out["freeCashflow"] is None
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
    # D13 inchangé à côté.
    assert data["enterpriseToEbitda"] is None
    assert data["currency_check"]["reason"] == "quote_and_financial_currency_differ"
    assert not math.isnan(amounts["totalDebt"])
