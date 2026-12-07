"""D134 : une série amputée par la source est refusée en la nommant.

La veille et le jour d'une division d'actions, Yahoo rend une ligne pour trois
mois, en 200. Le gel `docs/phase0/division-historique.json` (2026-12-07) porte
les vraies lectures ; la règle du dépôt y est rejouée telle quelle.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.cache import Cache
from app.exceptions import HistoryTruncatedError, TickerNotFoundError
from app.services import truncated_history as th
from app.services import yfinance_service
from app.services.yfinance_service import YFinanceService

GEL = json.loads(
    (Path(__file__).parent.parent / "docs" / "phase0" / "division-historique.json").read_text(
        encoding="utf-8"
    )
)
LU_LE = date.fromisoformat(GEL["started_at"][:10])


def _jours(textes):
    return [date.fromisoformat(t) for t in textes or []]


def _ampute(ligne: dict, cle: str, periode: str) -> bool:
    closes = _jours(ligne.get(cle))
    start = th.expected_start(periode, ligne.get("first_trade"), LU_LE)
    if not th.looks_truncated(closes, start, LU_LE, "1d"):
        return False
    mensuel = [(date.fromisoformat(d), v) for d, v in ligne.get("monthly") or []]
    return th.proves_truncation(closes, mensuel, start, LU_LE, "1d")


@pytest.mark.parametrize("cle,periode", [("daily_1y", "1y"), ("daily_3mo", "3mo")])
def test_la_regle_separe_les_lectures_du_gel(cle, periode):
    reconnus, manques, faux = 0, [], []
    for symbole, ligne in GEL["rows"].items():
        if not ligne.get("hourly_days"):
            continue
        vrai = len(set(ligne["hourly_days"]) - set(ligne.get("daily_3mo") or [])) >= 20
        trouve = _ampute(ligne, cle, periode)
        reconnus += vrai and trouve
        if vrai and not trouve:
            manques.append(symbole)
        if trouve and not vrai:
            faux.append(symbole)
    assert (reconnus, manques, faux) == (14, [], [])


# --- le service, sur une source jouée ----------------------------------------


def _cadre(jours, volume=1000.0):
    index = pd.DatetimeIndex([pd.Timestamp(j, tz="America/New_York") for j in jours])
    colonnes = {c: [10.0] * len(jours) for c in ("Open", "High", "Low", "Close")}
    return pd.DataFrame({**colonnes, "Volume": [volume] * len(jours)}, index=index)


def _seances(depuis: date, jusqua: date):
    return [
        depuis + timedelta(n)
        for n in range((jusqua - depuis).days + 1)
        if (depuis + timedelta(n)).weekday() < 5
    ]


def _mois(aujourdhui: date):
    premier = aujourdhui.replace(day=1)
    mois = [premier]
    for _ in range(11):
        mois.append((mois[-1] - timedelta(days=1)).replace(day=1))
    return mois[::-1]


def _service(monkeypatch, quotidien, mensuel, *, first_trade=None, mensuel_leve=False):
    appels: list[tuple[str, str]] = []

    class Ticker:
        def __init__(self, symbol, session=None):
            self.history_metadata = {"currency": "USD", "firstTradeDate": first_trade}

        def history(self, period=None, interval="1d", auto_adjust=True, start=None):
            appels.append((interval, period))
            if interval == "1mo":
                if mensuel_leve:
                    raise ConnectionError("coupure")
                return mensuel
            return quotidien(period) if callable(quotidien) else quotidien

    monkeypatch.setattr(yfinance_service, "yf", SimpleNamespace(Ticker=Ticker))
    return YFinanceService(Cache()), appels


@pytest.fixture
def auj() -> date:
    return pd.Timestamp.now(tz="UTC").date()


@pytest.mark.parametrize("periode", ["1mo", "3mo", "1y", "5y", "max"])
@pytest.mark.parametrize("intervalle", ["1d", "1wk"])
def test_une_serie_amputee_est_refusee(monkeypatch, auj, periode, intervalle):
    service, _ = _service(monkeypatch, _cadre([auj]), _cadre(_mois(auj)), first_trade=1574346600)
    with pytest.raises(HistoryTruncatedError) as e:
        asyncio.run(service.get_history("SITM", period=periode, interval=intervalle))
    assert e.value.symbol == "SITM"
    assert e.value.received == 1


def test_une_serie_vide_dont_le_mensuel_est_entier_n_est_pas_introuvable(monkeypatch, auj):
    service, _ = _service(monkeypatch, _cadre([]), _cadre(_mois(auj)))
    with pytest.raises(HistoryTruncatedError):
        asyncio.run(service.get_history("SITM", period="max"))


def test_un_symbole_inconnu_reste_introuvable(monkeypatch):
    service, _ = _service(monkeypatch, _cadre([]), _cadre([]))
    with pytest.raises(TickerNotFoundError):
        asyncio.run(service.get_history("ZZZZZ", period="max"))


def test_une_serie_entiere_ne_coute_aucune_requete_de_plus(monkeypatch, auj):
    jours = _seances(auj - timedelta(days=365), auj)
    service, appels = _service(monkeypatch, _cadre(jours), _cadre(_mois(auj)), first_trade=0)
    assert len(asyncio.run(service.get_history("EOG", period="1y"))) == len(jours)
    assert appels == [("1d", "1y")]


def test_une_introduction_recente_reste_servie(monkeypatch, auj):
    cotee = auj - timedelta(days=10)
    epoch = (cotee - date(1970, 1, 1)).days * 86400
    jours = _seances(cotee, auj)
    service, appels = _service(monkeypatch, _cadre(jours), _cadre(_mois(auj)), first_trade=epoch)
    assert len(asyncio.run(service.get_history("NEUF", period="1y"))) == len(jours)
    assert appels == [("1d", "1y")]


def test_un_titre_sans_echange_reste_servi(monkeypatch, auj):
    """Le mensuel existe mais son volume est nul : rien ne prouve une amputation."""
    service, _ = _service(monkeypatch, _cadre([auj]), _cadre(_mois(auj), volume=0.0))
    assert len(asyncio.run(service.get_history("DDTDA.AX", period="1y"))) == 1


def test_preuve_illisible_la_serie_sort_comme_avant(monkeypatch, auj):
    service, _ = _service(monkeypatch, _cadre([auj]), None, mensuel_leve=True)
    assert len(asyncio.run(service.get_history("SITM", period="1y"))) == 1


def test_le_mensuel_et_l_horaire_ne_sont_pas_juges(monkeypatch, auj):
    service, appels = _service(monkeypatch, _cadre([auj]), _cadre([auj]))
    assert len(asyncio.run(service.get_history("SITM", period="1y", interval="1h"))) == 1
    assert appels == [("1h", "1y")]


# --- les routes : un 503 nommé, jamais « introuvable » ni un repli muet ------


DIVISION = {
    "symbol": "SITM", "payable_on": "2026-12-07", "ratio": 3.0,
    "new_shares": 3, "old_shares": 1,
}


@pytest.fixture
def client(monkeypatch):
    from app.main import app

    async def ampute(self, symbol, *a, **k):
        raise HistoryTruncatedError(symbol, 1, date(2025, 12, 7))

    async def profil(self, symbol):
        return {"symbol": symbol, "exchangeTimezoneName": "America/New_York", "currency": "USD"}

    monkeypatch.setattr(YFinanceService, "get_history", ampute)
    monkeypatch.setattr(YFinanceService, "get_info", profil)
    with TestClient(app) as c:
        yield c, app


def _calendrier(app, monkeypatch, reponse):
    async def get_splits(start, end):
        return reponse

    monkeypatch.setattr(app.state.yahoo_splits, "get_splits", get_splits)


@pytest.mark.parametrize(
    "chemin",
    [
        "ohlcv",
        "ohlcv?timeframe=1week",
        "technicals",
        "volatility",
        "volatility-cones",
        "risk-metrics",
    ],
)
def test_chaque_route_nomme_l_amputation(client, monkeypatch, chemin):
    c, app = client
    _calendrier(app, monkeypatch, ({"splits": [DIVISION]}, None))
    r = c.get(f"/api/v1/ticker/SITM/{chemin}")
    assert r.status_code == 503
    corps = r.json()
    assert corps["error"] == "history_truncated"
    assert corps["symbol"] == "SITM"
    assert "3 pour 1" in corps["detail"] and "07/12/2026" in corps["detail"]
    assert "introuvable" not in corps["detail"]


@pytest.mark.parametrize(
    "reponse,attendu",
    [
        (({"splits": []}, None), "Aucune division proche"),
        ((None, "yahoo_unreachable"), "Calendrier des divisions illisible"),
    ],
)
def test_sans_ligne_au_calendrier_aucune_division_n_est_affirmee(
    client, monkeypatch, reponse, attendu
):
    c, app = client
    _calendrier(app, monkeypatch, reponse)
    detail = c.get("/api/v1/ticker/SITM/ohlcv").json()["detail"]
    assert attendu in detail and "Division d'actions de" not in detail
