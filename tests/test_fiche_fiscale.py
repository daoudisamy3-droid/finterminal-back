"""Lot 27-1 — la fiche fiscale servie (`docs/phase0/fiche-fiscale.md` §5).

Rejouée sur les 46 lignes réelles et les montants par action figés au lot 22-0.
"""

from __future__ import annotations

import json
from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.routes import portfolio as routes
from app.services.tax_sheet import tax_sheet
from tests.test_dividendes_non_saisis import GEL, PLAN, TXS, _DB, _Yahoo

AS_OF = date(2026, 11, 30)


def _cotations(txs):
    """D273 : la devise de COTATION de chaque titre, lue sur ses ordres.

    `tax_sheet` refuse de juger le reçu / brut tant que la cotation est inconnue ;
    ces tests portent sur le jugement lui-même, donc la cotation est celle des ordres.
    """
    return {
        t["ticker"]: t["currency"]
        for t in txs
        if t.get("transaction_type") in ("BUY", "SELL") and t.get("currency")
    }


def _run(plan=PLAN, txs=TXS, as_of=AS_OF):
    return tax_sheet(txs, plan, as_of=as_of, quote_currencies=_cotations(txs))


class _YahooCotation(_Yahoo):
    async def get_info(self, symbol):
        return {"currency": "USD"}


def _div(ident, day, amount, currency="USD"):
    return {
        "id": ident,
        "date": day,
        "ticker": "XYZ",
        "isin": "US0000000001",
        "transaction_type": "DIVIDEND",
        "dividend_amount": amount,
        "currency": currency,
    }


def _buy(day="2025-01-02"):
    return {
        "id": 1,
        "date": day,
        "ticker": "XYZ",
        "isin": "US0000000001",
        "transaction_type": "BUY",
        "quantity": 1.0,
        "currency": "USD",
    }


def test_chaque_ligne_etablie_cite_et_chaque_point_ouvert_est_nul() -> None:
    payload = _run()

    assert payload["counts"] == {"established": 8, "to_verify": 6}
    for item in payload["items"]:
        if item["status"] == "established":
            assert item["source"] and item["value"] is not None
        else:
            assert item["value"] is None


def test_rio_et_eog_prouvent_l_absence_de_prelevement_francais() -> None:
    levy = _run()["french_levy"]

    assert levy["verdict"] == "no_french_levy_observed"
    assert levy["threshold"] == 0.814
    assert sorted(
        j["ticker"] for j in levy["judged"] if j["proves_no_french_levy"]
    ) == ["EOG", "RIO"]
    assert len(levy["judged"]) == 4


def test_l_echeancier_donne_le_15_du_mois_suivant_et_nomme_les_non_saisis() -> None:
    schedule = _run()["schedule_2778_div"]

    dated = {(x["paid_on"], x["due_on"]) for x in schedule["lines"] if x["paid_on"]}
    assert {
        ("2026-04-16", "2026-05-15"),
        ("2026-05-19", "2026-06-15"),
        ("2026-07-15", "2026-08-15"),
        ("2026-08-03", "2026-09-15"),
    } <= dated
    entered = sum(1 for t in TXS if t["transaction_type"] == "DIVIDEND")
    assert sum(1 for x in schedule["lines"] if x["paid_on"]) == entered
    missing = [x for x in schedule["lines"] if x["paid_on"] is None]
    assert {(x["ticker"], x["ex_date"]) for x in missing} == {
        ("RIO", "2026-08-14"),
        ("EOG", "2026-10-16"),
    }
    assert all(
        x["due_on"] is None and x["due_unavailable_reason"] == "dividend_not_entered"
        for x in missing
    )
    assert schedule["conditional_on"] == [
        "payer_established_in_france",
        "household_rfr_vs_threshold",
    ]


def test_un_versement_pas_encore_en_retard_n_est_pas_dit_oublie() -> None:
    lines = _run(as_of=date(2026, 11, 26))["schedule_2778_div"]["lines"]

    eog = next(x for x in lines if x["ex_date"] == "2026-10-16")
    assert eog["due_unavailable_reason"] == "payment_not_late_yet"


def test_aucun_montant_d_impot_n_est_servi() -> None:
    text = json.dumps(_run())

    assert "income_tax_at" not in text and "social_at" not in text


def test_une_source_muette_garde_les_echeances_saisies() -> None:
    payload = _run(plan={**PLAN, "RIO": None})

    assert payload["unavailable"] == [{"tickers": ["RIO"], "isin": "US7672041008"}]
    assert "2026-05-15" in {x["due_on"] for x in payload["schedule_2778_div"]["lines"]}
    assert "RIO" not in {j["ticker"] for j in payload["french_levy"]["judged"]}


def test_avant_2026_le_seuil_ne_s_applique_pas() -> None:
    """18,6 % vaut depuis le 1.1.2026 : un versement antérieur n'est pas jugé."""
    txs = [_buy(), _div(2, "2025-04-10", 0.95)]
    plan = {"XYZ": [(date(2025, 3, 10), 1.0)]}

    levy = _run(plan=plan, txs=txs)["french_levy"]

    assert levy["verdict"] == "undecided"
    assert levy["judged"][0]["proves_no_french_levy"] is None
    assert levy["judged"][0]["reason"] == "paid_before_social_rate_from"


def test_un_recu_plus_grand_que_le_brut_ne_prouve_rien() -> None:
    """Quantité manquante ou dividende exceptionnel : le rapport est faux."""
    txs = [_buy(), _div(2, "2026-04-10", 2.0)]
    plan = {"XYZ": [(date(2026, 3, 10), 1.0)]}

    line = _run(plan=plan, txs=txs)["french_levy"]["judged"][0]

    assert line["proves_no_french_levy"] is None
    assert line["reason"] == "received_above_gross"


def test_deux_devises_ne_se_divisent_pas() -> None:
    txs = [_buy(), _div(2, "2026-04-10", 0.9, currency="EUR")]
    plan = {"XYZ": [(date(2026, 3, 10), 1.0)]}

    line = _run(plan=plan, txs=txs)["french_levy"]["judged"][0]

    assert line["received_over_gross"] is None
    assert line["reason"] == "currency_mismatch"


def test_portefeuille_vide() -> None:
    payload = _run(plan={}, txs=[])

    assert payload["schedule_2778_div"]["lines"] == []
    assert payload["french_levy"]["verdict"] == "undecided"
    assert payload["counts"]["established"] == 8


def test_la_route_sert_la_fiche() -> None:
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_db] = lambda: _DB()
    app.state.yfinance = _YahooCotation()

    r = TestClient(app).get("/api/v1/portfolio/tax-sheet")

    assert r.status_code == 200
    assert r.json()["french_levy"]["verdict"] == "no_french_levy_observed"
    assert "CASH" not in app.state.yfinance.calls
    assert GEL["transactions"]
