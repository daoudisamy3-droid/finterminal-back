"""Lot 20-2 — les clôtures du portefeuille recoupées par TwelveData.

Hors réseau. La décision testée est celle de `docs/phase0/controle-clotures.md`
§2 et §4, écrite avant la mesure : seuil de 10 points de base, ligne refusée
servie `checked: false` avec `second_source_not_covered`, jamais une troisième
source.
"""

import asyncio
from datetime import date, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.routes.portfolio as portfolio_routes
from app.db.database import get_db
from app.services import close_verification as cv
from app.services import portfolio_close_check as pcc
from app.services.twelvedata import TwelveDataClient
from tests.conftest import FakeCache, attach_mock

UNTIL = date(2026, 12, 24)


def _sessions(n: int, last: date = UNTIL) -> list[date]:
    """`n` jours ouvrés finissant à `last`."""
    out: list[date] = []
    day = last
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day)
        day -= timedelta(days=1)
    return sorted(out)


def _td_payload(closes: dict[date, float]) -> dict[str, Any]:
    # Forme mesurée : chaînes, ordre descendant.
    return {
        "status": "ok",
        "values": [
            {"datetime": d.isoformat(), "close": f"{v:.2f}"}
            for d, v in sorted(closes.items(), reverse=True)
        ],
    }


# --- la forme de symbole demandée -------------------------------------------


def test_un_suffixe_mesure_part_en_racine_et_place():
    assert cv.second_source_params("AIXA.DE") == {"symbol": "AIXA", "mic_code": "XETR"}
    assert cv.second_source_params("ISDW.L") == {"symbol": "ISDW", "mic_code": "XLON"}
    assert cv.second_source_params("RIO") == {"symbol": "RIO"}
    # Place non mesurée : aucune supposition, le symbole part tel quel.
    assert cv.second_source_params("MC.PA") == {"symbol": "MC.PA"}


# --- une ligne ---------------------------------------------------------------


def test_soixante_seances_comparees_et_pas_une_de_plus():
    days = _sessions(80)
    ref = {d: 100.0 for d in days}
    line = pcc.line_report(
        "RIO", ref, dict(ref), until=UNTIL, params={"symbol": "RIO"}, refusal=None
    )
    assert line["checked"] is True
    assert line["compared"] == 60
    assert line["window"] == [days[-60].isoformat(), UNTIL.isoformat()]
    # Les séances TwelveData d'avant la fenêtre ne sont pas « d'un seul côté ».
    assert line["only_second"] == []
    assert line["disagreements"] == []
    assert line["max_abs_bps"] == 0.0


def test_le_seuil_est_dix_points_de_base_pas_celui_du_fonds():
    days = _sessions(60)
    ref = {d: 100.0 for d in days}
    second = dict(ref)
    second[days[10]] = 100.05  # 5 bp : signalé par le fonds (1 bp), pas ici
    second[days[20]] = 100.15  # 15 bp : signalé
    line = pcc.line_report(
        "EOG", ref, second, until=UNTIL, params={"symbol": "EOG"}, refusal=None
    )
    assert [d["session_date"] for d in line["disagreements"]] == [days[20].isoformat()]
    assert line["disagreements"][0]["ecart_bps"] == pytest.approx(15.0)
    assert line["max_abs_bps"] == pytest.approx(15.0)
    # Le fonds garde son seuil : le module commun n'a pas bougé pour lui.
    fonds = cv.check_one("EOG", days[10], 100.0, 100.05)
    assert fonds.verdict == cv.DISAGREE


def test_une_seance_apres_la_derniere_cloture_n_entre_pas():
    days = _sessions(60)
    ref = {d: 50.0 for d in days}
    ref[UNTIL + timedelta(days=3)] = 999.0  # bougie du jour, pas encore close
    second = dict(ref)
    second[UNTIL + timedelta(days=3)] = 1.0
    line = pcc.line_report("TMDX", ref, second, until=UNTIL, params=None, refusal=None)
    assert line["window"][1] == UNTIL.isoformat()
    assert line["disagreements"] == []


def test_les_seances_d_un_seul_cote_sont_nommees():
    days = _sessions(60)
    ref = {d: 20.0 for d in days}
    second = {d: 20.0 for d in days if d != days[5]}
    line = pcc.line_report("TTAN", ref, second, until=UNTIL, params=None, refusal=None)
    assert line["only_reference"] == [days[5].isoformat()]
    assert line["compared"] == 59


def test_une_ligne_refusee_n_est_pas_un_accord():
    days = _sessions(60)
    ref = {d: 35.0 for d in days}
    line = pcc.line_report(
        "AIXA.DE", ref, None, until=UNTIL,
        params={"symbol": "AIXA", "mic_code": "XETR"}, refusal=cv.REASON_NOT_COVERED,
    )
    assert line["checked"] is False
    assert line["unavailable_reason"] == "second_source_not_covered"
    assert line["max_abs_bps"] is None
    assert line["compared"] == 0


def test_le_refus_se_lit_dans_le_statut_http():
    assert pcc.refusal_reason(None, 404) == "second_source_not_covered"
    assert pcc.refusal_reason(None, None) == "second_source_silent"
    assert pcc.refusal_reason({"status": "ok", "values": []}, None) == "second_source_silent"
    assert pcc.refusal_reason(_td_payload({UNTIL: 1.0}), None) is None


# --- l'assemblage --------------------------------------------------------------


def _reference(ticker: str, period: str) -> dict[date, float]:
    return {d: 100.0 for d in _sessions(70)}


def test_collect_sur_le_portefeuille_du_jour():
    calls: list[dict[str, str]] = []

    async def try_ts(params: dict[str, str], outputsize: int):
        calls.append(params)
        assert outputsize == pcc.OUTPUTSIZE
        if params.get("mic_code"):
            return None, 404
        return _td_payload({d: 100.0 for d in _sessions(90)}), None

    async def load(ticker: str, period: str):
        return _reference(ticker, period)

    payload = asyncio.run(
        pcc.collect(
            ["RIO", "AIXA.DE", "EOG"], load_reference=load, try_time_series=try_ts, until=UNTIL
        )
    )
    assert {"symbol": "AIXA", "mic_code": "XETR"} in calls
    assert payload["lines_checked"] == 2
    assert payload["lines_not_checked"] == [
        {"ticker": "AIXA.DE", "unavailable_reason": "second_source_not_covered"}
    ]
    assert payload["disagreements"] == 0
    assert payload["tolerance_bps"] == 10.0
    assert pcc.cacheable(payload) is True


def test_sans_cle_rien_n_est_demande():
    async def load(ticker: str, period: str):
        return _reference(ticker, period)

    payload = asyncio.run(
        pcc.collect(["RIO"], load_reference=load, try_time_series=None, until=UNTIL)
    )
    assert payload["lines"][0]["unavailable_reason"] == "second_source_unconfigured"


def test_une_source_muette_ne_se_met_pas_en_cache():
    async def try_ts(params, outputsize):
        return None, None

    async def load(ticker: str, period: str):
        return _reference(ticker, period)

    payload = asyncio.run(
        pcc.collect(["RIO"], load_reference=load, try_time_series=try_ts, until=UNTIL)
    )
    assert payload["lines"][0]["unavailable_reason"] == "second_source_silent"
    assert pcc.cacheable(payload) is False


def test_sans_ligne_ouverte_la_reponse_le_dit():
    payload = pcc.build_payload([], UNTIL)
    assert payload["lines"] == []
    assert payload["unavailable_reason"] == "no_open_position"


# --- le client : distinguer le refus de la panne -------------------------------


class _NoLimiter:
    async def acquire(self) -> None:
        return None


def _client(handler) -> TwelveDataClient:
    c = TwelveDataClient(api_key="test", cache=FakeCache(), limiter=_NoLimiter())
    attach_mock(c, handler)
    return c


def test_le_client_rend_le_404_du_symbole_refuse():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["mic_code"] == "XETR"
        return httpx.Response(
            404,
            json={"code": 404, "status": "error",
                  "message": "This symbol is available starting with the Grow or Venture plan."},
        )

    c = _client(handler)
    assert asyncio.run(c.time_series_attempt({"symbol": "AIXA", "mic_code": "XETR"}, 90)) == (None, 404)


def test_le_client_rend_le_404_porte_dans_le_corps():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"code": 404, "status": "error", "message": "invalid"})

    c = _client(handler)
    assert asyncio.run(c.time_series_attempt({"symbol": "ZZZ"}, 90)) == (None, 404)


def test_le_client_rend_la_serie_ou_une_panne_sans_statut():
    def ok(request: httpx.Request) -> httpx.Response:
        assert request.url.params["outputsize"] == "90"
        return httpx.Response(200, json=_td_payload({UNTIL: 12.5}))

    payload, status = asyncio.run(_client(ok).time_series_attempt({"symbol": "RIO"}, 90))
    assert status is None and payload["values"][0]["close"] == "12.50"

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    assert asyncio.run(_client(down).time_series_attempt({"symbol": "RIO"}, 90)) == (None, None)


# --- la route -----------------------------------------------------------------


class _FakeTD:
    api_key = "k"

    async def time_series_attempt(self, params, outputsize):
        if params.get("mic_code"):
            return None, 404
        closes = {d: 100.0 for d in _sessions(90)}
        closes[_sessions(60)[30]] = 101.0  # 100 bp : signalé
        return _td_payload(closes), None


class _FakeService:
    async def _load_close_series(self, ticker: str, period: str):
        return {d: 100.0 for d in _sessions(70)}


@pytest.fixture
def client(monkeypatch) -> TestClient:
    async def open_tickers(db: Any) -> list[str]:
        return ["AIXA.DE", "EOG", "RIO", "TMDX", "TTAN"]

    monkeypatch.setattr(portfolio_routes, "_open_tickers", open_tickers)
    monkeypatch.setattr(portfolio_routes, "last_closed_session_date", lambda: UNTIL)
    app = FastAPI()
    app.include_router(portfolio_routes.router)
    app.state.twelvedata = _FakeTD()

    async def _db():
        yield None

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[portfolio_routes.get_portfolio_service] = lambda: _FakeService()
    return TestClient(app)


def test_la_route_sert_chaque_ligne_ouverte(client):
    body = client.get("/api/v1/portfolio/close-check").json()
    assert body["as_of"] == UNTIL.isoformat()
    assert [line["ticker"] for line in body["lines"]] == ["AIXA.DE", "EOG", "RIO", "TMDX", "TTAN"]
    assert body["lines_checked"] == 4
    assert body["lines_not_checked"][0]["unavailable_reason"] == "second_source_not_covered"
    # Une séance à 100 bp sur chacune des quatre lignes couvertes.
    assert body["disagreements"] == 4
    eog = next(line for line in body["lines"] if line["ticker"] == "EOG")
    assert eog["disagreements"][0]["ecart_bps"] == pytest.approx(100.0)
