"""Lot 26-3 — le dividende versé mais pas saisi (`docs/phase0/saisie-fraicheur.md` §1).

Rejoué sur les 46 lignes réelles et les montants par action figés au lot 22-0 :
au 2026-11-30, exactement RIO (détaché le 14/08) et EOG (le 16/10) manquent.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.routes import portfolio as routes
from app.services.dividend_reconciliation import (
    PAID_WITHIN_DAYS,
    parse_dividends,
    unrecorded_payments,
)

GEL = json.loads(
    (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "phase0"
        / "contrat-transactions-served.json"
    ).read_text(encoding="utf-8")
)
TXS = GEL["transactions"]
PLAN = {t: parse_dividends(d) for t, d in GEL["dividends_per_share"].items()}
# Les titres sans détachement : la source a répondu, par une liste vide.
for tx in TXS:
    if tx["ticker"] != "CASH":
        PLAN.setdefault(tx["ticker"], [])


def _run(as_of: date, plan=PLAN, txs=TXS):
    return unrecorded_payments(txs, plan, as_of=as_of)


def test_les_deux_dividendes_de_la_phase_0_et_eux_seuls() -> None:
    payload = _run(date(2026, 11, 30))

    assert payload["missing_count"] == 2
    rio, eog = payload["missing"]
    assert (rio["ticker"], rio["ex_date"], rio["paid_by"]) == (
        "RIO",
        "2026-08-14",
        "2026-09-24",
    )
    assert round(rio["gross_expected"], 3) == 1.143
    assert rio["currency"] == "USD"
    assert (eog["ticker"], eog["ex_date"], eog["paid_by"]) == (
        "EOG",
        "2026-10-16",
        "2026-11-26",
    )
    assert round(eog["gross_expected"], 3) == 0.387
    assert payload["unavailable"] == []


def test_le_dernier_jour_du_delai_n_est_pas_encore_un_oubli() -> None:
    assert PAID_WITHIN_DAYS == 41

    veille = _run(date(2026, 11, 26))
    assert [r["ticker"] for r in veille["missing"]] == ["RIO"]
    assert "EOG" in [r["ticker"] for r in veille["awaiting"]]

    lendemain = _run(date(2026, 11, 27))
    assert [r["ticker"] for r in lendemain["missing"]] == ["RIO", "EOG"]


def test_deux_tickers_d_un_meme_isin_se_rapprochent_ensemble() -> None:
    """AIXA et AIXA.DE : le dividende saisi sous l'un répond au détachement de l'autre."""
    payload = _run(date(2026, 11, 30))

    lignes = payload["missing"] + payload["awaiting"]
    assert not [r for r in lignes if r["isin"] == "DE000A0WMPJ6"]


def test_une_source_muette_est_nommee_pas_comptee_a_zero() -> None:
    payload = _run(date(2026, 11, 30), plan={**PLAN, "RIO": None})

    assert [r["ticker"] for r in payload["missing"]] == ["EOG"]
    assert payload["unavailable"] == [{"tickers": ["RIO"], "isin": "US7672041008"}]


def test_portefeuille_vide() -> None:
    payload = _run(date(2026, 11, 30), plan={}, txs=[])

    assert payload["missing"] == [] and payload["missing_count"] == 0
    assert payload["awaiting"] == [] and payload["unavailable"] == []


class _Row:
    def __init__(self, tx):
        self.tx = tx

    def to_dict(self):
        return self.tx


class _Result:
    def scalars(self):
        return self

    def all(self):
        return [_Row(t) for t in TXS]


class _DB:
    async def execute(self, _query):
        return _Result()


class _Yahoo:
    def __init__(self):
        self.calls: list[str] = []

    async def get_splits(self, symbol):
        return {}

    async def get_dividends(self, symbol):
        self.calls.append(symbol)
        return GEL["dividends_per_share"].get(symbol, {})


def test_la_route_lit_le_carnet_et_les_montants_par_titre() -> None:
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_db] = lambda: _DB()
    app.state.yfinance = _Yahoo()

    r = TestClient(app).get("/api/v1/portfolio/dividends/unrecorded")

    assert r.status_code == 200
    assert {"RIO", "EOG"} <= {line["ticker"] for line in r.json()["missing"]}
    assert "CASH" not in app.state.yfinance.calls
