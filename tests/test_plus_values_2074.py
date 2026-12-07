"""Lot 29-1 : les plus-values au format 2074, module pur et route, hors réseau."""

import json
from datetime import date
from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.routes import portfolio as routes
from app.services.capital_gains import capital_gains, cessions_2074
from scripts.measure_contrat_transactions import SERVED
from scripts.measure_plus_values_2074 import FX_HISTORY

AS_OF = date(2026, 12, 1)
SPEC = json.loads(SERVED.read_text(encoding="utf-8"))
# Le gel D62-0 donne les dollars pour un euro (`B`) : la forme du jeu BCE.
USD = {d: v["B"] for d, v in json.loads(FX_HISTORY.read_text(encoding="utf-8"))["taux"].items()}


def _op(day, kind, q, price, fees=0.0, isin="FR0000000001", ticker="X", currency="EUR"):
    return {
        "date": day,
        "transaction_type": kind,
        "isin": isin,
        "ticker": ticker,
        "quantity": q,
        "unit_price": price,
        "fees": fees,
        "currency": currency,
    }


def _run(txs, fx=None, splits=None, **kwargs):
    return capital_gains(txs, fx=fx or {}, splits=splits or {}, as_of=AS_OF, **kwargs)


def test_les_quatre_ventes_du_compte_redonnent_le_total_de_la_phase_0() -> None:
    lines = _run(SPEC["transactions"], fx={"USD": USD})["lines"]

    assert [x["isin"] for x in lines] == [
        "US22788C1053",
        "US6701002056",
        "CA92919F1036",
        "CA92919F1036",
    ]
    assert [x["l524_result_eur"] for x in lines if x["ticker"] == "CRWD"] == [0.82]
    assert [x["l524_result_eur"] for x in lines if x["ticker"] == "NVO"] == [-0.64]
    assert round(sum(x["l524_result_eur"] for x in lines), 2) == -5.71


def test_les_lignes_512_a_524_et_les_frais_hors_de_la_520() -> None:
    txs = [
        _op("2025-01-02", "BUY", 10, 100, fees=4),
        _op("2026-03-02", "SELL", 5, 120, fees=2),
    ]

    (line,) = _run(txs)["lines"]

    assert line["l512_date"] == "2026-03-02"
    assert line["year"] == 2026
    assert line["l514_unit_sale_price_eur"] == 120
    assert line["l515_quantity"] == 5
    assert line["l516_gross_sale_eur"] == 600
    assert line["l517_sale_fees_eur"] == 2
    assert line["l518_net_sale_eur"] == 598
    assert line["l520_pmp_eur"] == 100
    assert line["l521_acquisition_price_eur"] == 500
    assert line["l522_acquisition_fees_eur"] == 2
    assert line["l523_cost_eur"] == 502
    assert line["l524_result_eur"] == 96
    assert line["unavailable_reason"] is None
    assert line["to_verify"] == []


def test_un_jour_sans_fixing_ne_prend_pas_le_voisin() -> None:
    txs = [
        _op("2026-01-02", "BUY", 2, 100, currency="USD"),
        _op("2026-02-02", "SELL", 1, 110, currency="USD"),
    ]

    # Le fixing de la VEILLE de l'achat existe : il ne sert pas.
    (line,) = _run(txs, fx={"USD": {"2026-01-01": 1.2, "2026-02-02": 1.1}})["lines"]

    assert line["l524_result_eur"] is None
    assert line["l520_pmp_eur"] is None
    # La cession elle-même a son change : ses lignes restent.
    assert line["l516_gross_sale_eur"] == 100
    assert line["unavailable_reason"] == "no_ecb_fixing_on_acquisition:2026-01-02"


def test_une_vente_sans_fixing_garde_son_prix_de_revient() -> None:
    txs = [
        _op("2026-01-02", "BUY", 2, 100),
        _op("2026-02-02", "SELL", 1, 110, currency="USD"),
    ]

    (line,) = _run(txs, fx={"USD": {}})["lines"]

    assert line["l521_acquisition_price_eur"] == 100
    assert line["l516_gross_sale_eur"] is None
    assert line["l524_result_eur"] is None
    assert line["unavailable_reason"] == "no_ecb_fixing_on_sale"


def test_bce_muette_se_distingue_d_un_jour_sans_fixing() -> None:
    txs = [
        _op("2026-01-02", "BUY", 1, 100, currency="USD"),
        _op("2026-02-02", "SELL", 1, 110, currency="USD"),
    ]

    (line,) = _run(txs, fx={"USD": None})["lines"]

    assert line["unavailable_reason"] == "ecb_unavailable"


def test_le_stock_solde_efface_un_achat_sans_change() -> None:
    txs = [
        _op("2025-01-02", "BUY", 1, 100, currency="USD"),
        _op("2025-02-03", "SELL", 1, 100),
        _op("2025-03-03", "BUY", 1, 50),
        _op("2025-04-01", "SELL", 1, 60),
    ]

    first, second = _run(txs, fx={"USD": {}})["lines"]

    assert first["l524_result_eur"] is None
    assert second["l524_result_eur"] == 10


def test_la_vente_au_dela_du_stock_est_refusee_et_la_suite_aussi() -> None:
    txs = [
        _op("2026-01-02", "BUY", 1, 10),
        _op("2026-02-02", "SELL", 2, 10),
        _op("2026-03-02", "BUY", 5, 10),
        _op("2026-04-01", "SELL", 1, 10),
    ]

    first, second = _run(txs)["lines"]

    assert first["unavailable_reason"] == "sale_exceeds_stock"
    assert first["l524_result_eur"] is None
    assert first["l521_acquisition_price_eur"] is None
    assert second["unavailable_reason"] == "earlier_sale_exceeds_stock"
    assert second["l524_result_eur"] is None


def test_la_serie_est_l_isin_et_une_ligne_sans_isin_ne_se_devine_pas() -> None:
    isin = "DE000A0WMPJ6"
    txs = [
        _op("2026-01-02", "BUY", 1, 30, ticker="AIXA", isin=isin),
        _op("2026-01-05", "BUY", 1, 40, ticker="AIXA.DE", isin=isin),
        _op("2026-02-02", "SELL", 1, 40, ticker="AIXA.DE", isin=isin),
    ]
    (line,) = _run(txs)["lines"]
    assert line["l520_pmp_eur"] == 35

    # Un achat saisi sans ISIN peut appartenir à la série : elle n'est plus sûre.
    txs.append(_op("2026-01-06", "BUY", 1, 99, ticker="AIXA", isin=None))
    (line,) = _run(txs)["lines"]
    assert line["l524_result_eur"] is None
    assert line["unavailable_reason"] == "operation_without_isin"


def test_un_split_entre_achat_et_vente_change_la_base_pas_le_cout() -> None:
    txs = [
        _op("2026-01-02", "BUY", 1, 400),
        _op("2026-03-02", "SELL", 1, 120),
    ]

    (line,) = _run(txs, splits={"X": [(date(2026, 2, 2), 4.0)]})["lines"]

    assert line["l515_quantity"] == 1
    assert line["l520_pmp_eur"] == 100
    assert line["l524_result_eur"] == 20


def test_un_split_posterieur_aux_deux_ne_change_rien() -> None:
    txs = [_op("2026-01-02", "BUY", 2, 400), _op("2026-03-02", "SELL", 1, 500)]

    (line,) = _run(txs, splits={"X": [(date(2026, 6, 1), 4.0)]})["lines"]

    assert line["l520_pmp_eur"] == 400
    assert line["l524_result_eur"] == 100


def test_les_points_a_verifier_d_une_ligne() -> None:
    txs = [
        _op("2026-01-02", "BUY", 1, 30),
        _op("2026-02-02", "BUY", 1, 30),
        _op("2026-02-02", "SELL", 0.5, 1, fees=1),
    ]

    (line,) = _run(txs, split_failures={"X"})["lines"]

    assert line["l518_net_sale_eur"] == -0.5
    assert line["to_verify"] == [
        "negative_net_sale",
        "same_day_buy_before_sale",
        "splits_unavailable",
    ]


def test_la_reponse_dit_ses_limites_et_aucun_impot() -> None:
    payload = _run(SPEC["transactions"], fx={"USD": USD})

    assert payload["form"] == "2074"
    assert payload["fx_set"] == "ecb_reference"
    assert {i["item"] for i in payload["to_verify"]} == {
        "settlement_date_not_entered",
        "exchange_rate_source",
        "broker_may_compute",
    }
    assert "realized_pnl_eur" in payload["realized_pnl_note"]
    assert "jour de la lecture" not in payload["realized_pnl_note"].replace("\n", " ")
    assert "tax_due" not in json.dumps(payload)


def test_cessions_2074_garde_le_calcul_en_decimal() -> None:
    ops = [_op("1", "BUY", 3, 10), _op("2", "SELL", 3, 10)]

    (row,) = cessions_2074(ops, lambda op: Decimal(1))

    assert row["l524_result"] == Decimal(0)


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _Row:
    def __init__(self, data):
        self.data = data

    def to_dict(self):
        return dict(self.data)


class _DB:
    async def execute(self, _query):
        return _Result([_Row(t) for t in SPEC["transactions"]])


class _Yfinance:
    async def get_splits(self, symbol):
        if symbol == "CRWD":
            raise RuntimeError("muet")
        return {}


class _Ecb:
    def __init__(self):
        self.calls = []

    async def get_eurusd_reference_rates(self, start, end, *, ttl=None):
        self.calls.append((start, end))
        return USD


def test_la_route_lit_le_carnet_et_nomme_les_splits_muets() -> None:
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_db] = lambda: _DB()
    app.state.yfinance = _Yfinance()
    app.state.ecb = ecb = _Ecb()

    r = TestClient(app).get("/api/v1/portfolio/capital-gains")

    assert r.status_code == 200
    lines = {x["ticker"]: x for x in r.json()["lines"]}
    assert "splits_unavailable" in lines["CRWD"]["to_verify"]
    assert "splits_unavailable" not in lines["NVO"]["to_verify"]
    assert len(ecb.calls) == 1
