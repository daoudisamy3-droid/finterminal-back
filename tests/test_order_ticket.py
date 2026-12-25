"""Lot 8b-1 — fiche d'ordre : frais observé, équilibre, verdict à sens unique.

Les nombres attendus sont ceux de la Phase 0 (`docs/phase0/fiche-ordre.md`
§1), relus sur les transactions FIGÉES le 2026-11-09 depuis le MCP — le même
fichier que le script de mesure, donc la même vérité.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app.db.database import get_db
from app.routes import portfolio as portfolio_routes

from app.services.order_ticket import FEE_LIMIT_RATIO, compute_order_ticket

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "fiche-ordre-transactions.json"


def _frozen() -> list[dict]:
    raw = json.loads(FROZEN.read_text(encoding="utf-8"))
    return [dict(zip(raw["columns"], row)) for row in raw["rows"]]


def _order(id_, type_="BUY", qty=1.0, price=50.0, fees=1.0, currency="EUR",
           fx=1.0, net="auto", date="2026-10-01"):
    gross = qty * price
    if net == "auto":
        net = (-gross if type_ == "BUY" else gross) - fees
    return {"id": id_, "date": date, "transaction_type": type_, "ticker": "X",
            "currency": currency, "quantity": qty, "unit_price": price,
            "fees": fees, "net_cash_flow": net, "fx_rate_to_eur": fx}


def test_compte_reel_phase0():
    out = compute_order_ticket(_frozen(), None)
    fee = out["order_fee"]
    assert fee["orders_reconciled"] == 19
    assert fee["orders_excluded"] == []
    assert fee["orders_paid"] == 14 and fee["orders_free"] == 5
    assert fee["paid_orders_over_limit"] == 14
    assert fee["observed_fee_eur_values"] == [0.99, 1.0, 1.01]
    # Phase 0 §1 annonçait 99,70 € : la médiane y était prise sur des frais
    # ARRONDIS à quatre décimales (0,99705). Sur les frais exacts, elle vaut
    # 0,997063 €, d'où 99,71 €. Aucun ordre du compte n'a dépassé 87 €.
    assert fee["break_even_amount_eur"] == 99.71
    assert fee["basis"] == "observed" and fee["free_rule_known"] is False
    assert out["limit_exceeded"] is None
    assert out["limit_verdict_reason"] == "no_amount"
    assert out["unavailable_reason"] is None


def test_au_dessus_du_seuil_le_verdict_se_conclut():
    out = compute_order_ticket(_frozen(), 50.0)
    assert out["order_fee_ratio_if_paid"] == pytest.approx(0.997 / 50, abs=1e-4)
    assert out["limit_exceeded"] is True
    assert out["limit_verdict_reason"] is None


def test_sous_le_seuil_le_verdict_reste_null_jamais_false():
    """Le frais d'ordre est une borne BASSE : sous 1 %, le coût complet n'est pas connu."""
    out = compute_order_ticket(_frozen(), 500.0)
    assert out["order_fee_ratio_if_paid"] < FEE_LIMIT_RATIO
    assert out["limit_exceeded"] is None
    # Lot 8c-1 : le barème est désormais connu, donc la borne basse comprend sa
    # commission — mais elle reste une BORNE, le bid/ask de change et les TTF à
    # liste officielle s'y ajouteraient. La raison le dit au lieu de prétendre
    # que le coût complet est inconnu.
    assert out["limit_verdict_reason"] == "complete_cost_is_a_lower_bound"
    assert out["missing_components"] == [
        "fx_bid_ask_spread",
        "order_fee_line_unexplained",
        "net_acquisition_basis_for_financial_transaction_taxes",
    ]


def test_un_ordre_qui_ne_se_recoupe_pas_est_ecarte_et_nomme():
    txs = [_order(1), _order(2, net=-60.0), _order(3, net=None)]
    fee = compute_order_ticket(txs, None)["order_fee"]
    assert fee["orders_reconciled"] == 1
    assert [e["id"] for e in fee["orders_excluded"]] == [2, 3]
    assert "écart de rapprochement" in fee["orders_excluded"][0]["reason"]
    assert "net_cash_flow absent" in fee["orders_excluded"][1]["reason"]


def test_un_ordre_sans_taux_n_est_pas_converti_par_defaut():
    fee = compute_order_ticket([_order(1, currency="USD", fx=None)], None)["order_fee"]
    assert fee["orders_reconciled"] == 0
    assert "fx_rate_to_eur absent" in fee["orders_excluded"][0]["reason"]


def test_frais_converti_au_taux_de_son_ordre():
    fee = compute_order_ticket([_order(1, currency="USD", fees=1.15, fx=0.87)], None)["order_fee"]
    assert fee["observed_fee_eur"] == pytest.approx(1.0005, abs=1e-4)


def test_aucun_ordre_paye_rend_null_jamais_zero():
    out = compute_order_ticket([_order(1, fees=0.0)], 100.0)
    assert out["order_fee"]["observed_fee_eur"] is None
    assert out["order_fee"]["break_even_amount_eur"] is None
    assert out["order_fee_ratio_if_paid"] is None
    assert out["limit_exceeded"] is None
    assert out["unavailable_reason"] == "no_paid_order"
    assert out["limit_verdict_reason"] == "no_paid_order"


def test_les_mouvements_de_tresorerie_et_dividendes_ne_sont_pas_des_ordres():
    txs = [_order(1), {"id": 2, "transaction_type": "DEPOSIT", "currency": "EUR",
                       "fees": 0.0, "net_cash_flow": 50.0, "fx_rate_to_eur": 1.0}]
    assert compute_order_ticket(txs, None)["order_fee"]["orders_reconciled"] == 1


class _Tx:
    def __init__(self, row: dict) -> None:
        self._row = row

    def to_dict(self) -> dict:
        return self._row


class _Session:
    """Lecture seule : rend les transactions figées, ne sait rien écrire."""

    async def execute(self, _stmt):
        rows = [_Tx(r) for r in _frozen()]

        class _Result:
            def scalars(self):
                return self

            def all(self):
                return rows

        return _Result()


def _route_client() -> TestClient:
    app = FastAPI()
    app.include_router(portfolio_routes.router)

    async def _db():
        yield _Session()

    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def test_route_sert_la_fiche_et_refuse_un_montant_nul():
    client = _route_client()
    ok = client.get("/api/v1/portfolio/order-ticket", params={"amount_eur": 50})
    assert ok.status_code == 200
    body = ok.json()
    # v4 au lot 8c-1 : le barème publié entre dans la forme, sous
    # `published_schedule`. v3 était l'écart estimé, sous `spread`.
    # v5 (D232) : `spread.measurement_floor` est celui du titre, plus une constante.
    # v6 (D275) : voir `ORDER_TICKET_SHAPE_VERSION`.
    assert body["shape_version"] == 6
    # Sans `symbol`, aucun écart n'est demandé : `null`, pas un bloc vide.
    assert body["spread"] is None
    assert body["session"] == {"exchange": None, "date": body["session"]["date"],
                               "session": None, "unavailable_reason": "no_exchange"}
    assert body["limit_exceeded"] is True
    assert body["order_fee"]["orders_reconciled"] == 19
    for montant in (0, -5):
        bad = client.get("/api/v1/portfolio/order-ticket", params={"amount_eur": montant})
        assert bad.status_code == 422


def test_route_sert_la_seance_de_la_place_demandee():
    client = _route_client()
    ok = client.get("/api/v1/portfolio/order-ticket",
                    params={"exchange": "xnys", "session_date": "2026-11-26"})
    assert ok.status_code == 200
    session = ok.json()["session"]
    assert session["exchange"] == "XNYS" and session["is_session"] is False
    assert session["session"]["date"] == "2026-11-27"


def test_route_refuse_une_place_non_recoupee():
    """XPAR existe dans `exchange_calendars`, mais la Phase 0 ne l'a pas recoupée."""
    bad = _route_client().get("/api/v1/portfolio/order-ticket", params={"exchange": "XPAR"})
    assert bad.status_code == 422


def test_l_outil_mcp_ne_transmet_que_les_parametres_donnes(monkeypatch):
    """`None` n'est jamais transmis : il deviendrait la chaîne « None »."""
    import asyncio

    from mcp.server.fastmcp import FastMCP

    import app.mcp_tools_data as module

    calls: list[tuple] = []

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-order-ticket")
    module.register(server)
    asyncio.run(server.call_tool("portfolio_order_ticket", {}))
    asyncio.run(server.call_tool("portfolio_order_ticket",
                                 {"exchange": "XETR", "session_date": "2026-12-24"}))
    assert calls == [
        ("/api/v1/portfolio/order-ticket", None),
        ("/api/v1/portfolio/order-ticket", {"exchange": "XETR", "session_date": "2026-12-24"}),
    ]


# ---------------------------------------------------------------------------
# Lot 8b-3 — l'écart estimé sur la fiche
# ---------------------------------------------------------------------------


class _YfSeries:
    """Une série OHLC quotidienne non ajustée, comme `get_history` la rend."""

    def __init__(self, rows, boom=False):
        self._rows = rows
        self._boom = boom
        self.calls = []

    async def get_history(self, symbol, period="max", interval="1d", *, auto_adjust=True):
        self.calls.append({"symbol": symbol, "period": period, "auto_adjust": auto_adjust})
        if self._boom:
            raise RuntimeError("série muette")
        return self._rows


def _simulated(days: int, spread: float = 0.01) -> list[dict]:
    import numpy as np

    rng = np.random.default_rng(20261109)
    ticks = 390
    steps = rng.normal(0.0, 0.02 / np.sqrt(ticks), size=days * ticks)
    p = np.cumsum(steps)
    side = rng.choice([-1.0, 1.0], size=p.size)
    obs = np.exp(p + side * spread / 2.0).reshape(days, ticks)
    return [
        {
            "Date": f"2026-01-{i % 28 + 1:02d}",
            "Open": float(obs[i, 0]),
            "High": float(obs[i].max()),
            "Low": float(obs[i].min()),
            "Close": float(obs[i, -1]),
        }
        for i in range(days)
    ]


def _client_with_series(series) -> TestClient:
    client = _route_client()
    client.app.state.yfinance = series
    return client


def test_la_fiche_sert_lecart_estime_quand_un_titre_est_demande():
    series = _YfSeries(_simulated(300))
    body = _client_with_series(series).get(
        "/api/v1/portfolio/order-ticket", params={"symbol": "AIXA"}
    ).json()
    spread = body["spread"]
    assert spread["unavailable_reason"] is None
    assert spread["sessions"] == 252 and spread["sessions_dropped"] == 0
    assert spread["spread_estimate"] is not None
    assert spread["simulation_band"]["true_spread"] == 0.010
    # Le ticker du portefeuille est RÉSOLU en symbole de cotation, et la série
    # est demandée NON AJUSTÉE : les deux sont des décisions, donc des tests.
    assert series.calls == [{"symbol": "AIXA.DE", "period": "2y", "auto_adjust": False}]
    assert spread["symbol"] == "AIXA" and spread["quote_symbol"] == "AIXA.DE"


def test_lecart_nentre_PAS_dans_le_verdict_de_frais():
    """Le seuil de la cellule porte sur le FRAIS. Y ajouter une estimation à
    bande de ±19 % ferait franchir le seuil au gré du bruit."""
    sans = _route_client().get(
        "/api/v1/portfolio/order-ticket", params={"amount_eur": 500}
    ).json()
    avec = _client_with_series(_YfSeries(_simulated(300))).get(
        "/api/v1/portfolio/order-ticket", params={"amount_eur": 500, "symbol": "AIXA"}
    ).json()
    assert avec["spread"]["spread_estimate"] is not None
    for champ in ("limit_exceeded", "limit_verdict_reason", "order_fee_ratio_if_paid",
                  "cost_scope", "missing_components"):
        assert avec[champ] == sans[champ]


def test_une_serie_muette_ne_tue_pas_la_fiche():
    """`VOXR.DE` lève chez yfinance — mesuré deux fois, lot 7a et lot 8b-3. La
    fiche doit rester servie, avec la raison nommée."""
    body = _client_with_series(_YfSeries([], boom=True)).get(
        "/api/v1/portfolio/order-ticket", params={"symbol": "VOXR"}
    ).json()
    assert body["order_fee"]["orders_reconciled"] == 19
    assert body["spread"]["spread_estimate"] is None
    assert body["spread"]["unavailable_reason"] == "source_unavailable"
