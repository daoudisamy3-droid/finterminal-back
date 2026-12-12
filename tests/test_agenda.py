"""L'agenda unifié (R71) : une seule liste, et rien qui disparaisse sans être dit.

Fixture : les six réponses servies par la production le 2026-12-12.
Mesures : `docs/phase0/agenda.md`. Décision : `docs/agenda.md`.
"""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.database import Base
from app.db.models import Transaction, WatchlistItem
from app.routes import agenda as route
from app.routes import macro, markets, portfolio, watchlist
from app.services import agenda
from app.services.watchlist_calendar import build_item

JOUR = date(2026, 12, 12)
PANNEAUX = json.loads(
    (Path(__file__).parent / "fixtures" / "agenda" / "panneaux_2026_12_12.json")
    .read_text(encoding="utf-8")
)
CHEMINS = {
    "macro": (macro, "macro_calendar"),
    "fomc": (macro, "fomc_meetings"),
    "watchlist": (watchlist, "watchlist_calendar"),
    "dividendes": (portfolio, "get_dividends_calendar"),
    "ipo": (markets, "ipo_calendar"),
    "splits": (markets, "splits_calendar"),
}


def _resultat(symbol, jour):
    def voie(d):
        return {"source": "yfinance" if d else "none", "next_date": d, "source_value": d,
                "unavailable_reason": None if d else "not_published", "skipped_sources": {}}
    return build_item(symbol, voie(None), voie(jour))


@pytest.fixture
def servir(monkeypatch):
    """Rejoue la vraie route sur les panneaux gelés ; un panneau peut lever."""
    panneaux = copy.deepcopy(PANNEAUX)
    appels: dict = {"detenus": None, "detenus_rep": None}
    monkeypatch.setattr(route, "today_local", lambda: JOUR)

    for nom, (module, fonction) in CHEMINS.items():
        async def faux(*_a, _nom=nom, **_k):
            rep = panneaux[_nom]
            if isinstance(rep, Exception):
                raise rep
            return rep
        monkeypatch.setattr(module, fonction, faux)

    async def detenus(_request, symbols, _today):
        appels["detenus"] = symbols
        if isinstance(appels["detenus_rep"], Exception):
            raise appels["detenus_rep"]
        return [_resultat(s, "2027-02-25" if s == "EOG" else None) for s in symbols]

    monkeypatch.setattr(watchlist, "earnings_rows", detenus)

    def lancer(days=90):
        return asyncio.run(route.agenda_route(SimpleNamespace(), days=days, db=None))

    return SimpleNamespace(panneaux=panneaux, appels=appels, lancer=lancer)


def _famille(rep, fid):
    return next(f for f in rep["families"] if f["id"] == fid)


def test_les_six_familles_sortent_en_une_liste_datee(servir):
    rep = servir.lancer()
    assert [f["id"] for f in rep["families"]] == list(agenda.FAMILIES)
    assert rep["families_served"] == 6
    dates = [e["date"] for e in rep["entries"]]
    assert dates == sorted(dates)
    assert min(e["days_until"] for e in rep["entries"]) >= 0
    # 11 macro, 1 réunion, 5 résultats suivis et EOG, 2 dividendes d'EOG.
    assert rep["count"] == len(dates) == 11 + 1 + 6 + 2
    assert rep["window"] == {"start": "2026-12-12", "end": "2027-03-12", "days": 90}


def test_aucune_ligne_ne_disparait_sans_etre_comptee(servir):
    for f in servir.lancer()["families"]:
        assert f["rows_read"] == sum(
            f[f"rows_{k}"] for k in ("in_window", "past", "beyond", "undated", "out_of_scope")
        ), f["id"]
    f = _famille(servir.lancer(), "fomc")
    assert (f["rows_read"], f["rows_in_window"], f["rows_past"], f["rows_beyond"]) == (9, 1, 1, 7)


def test_les_titres_DETENUS_ont_leur_publication(servir):
    """Aucun titre détenu n'est dans la liste suivie : sans cela, l'agenda
    annonçait le dividende d'EOG et taisait ses résultats."""
    rep = servir.lancer()
    assert servir.appels["detenus"] == ["AIXA.DE", "EOG", "RIO", "TMDX", "TTAN"]
    eog = [e for e in rep["entries"] if e["symbol"] == "EOG"]
    assert [e["kind"] for e in eog] == ["ex_dividend", "dividend_payment", "earnings"]
    assert all(e["held"] is True and e["watched"] is False for e in eog)


def test_deux_dates_candidates_restent_UN_evenement(servir):
    bsx = [e for e in servir.lancer()["entries"] if e["symbol"] == "BSX"]
    assert len(bsx) == 1
    assert bsx[0]["status"] == "estimated"
    assert bsx[0]["date"] == "2027-02-02"
    assert bsx[0]["candidate_dates"] == ["2027-02-02", "2027-02-10"]


def test_le_silence_de_FRED_apres_le_31_decembre_est_visible(servir):
    """Mesuré : 90 jours demandés, rien de daté après le 31/12 — ni emploi ni CPI."""
    f = _famille(servir.lancer(), "macro")
    assert f["last_date"] == "2026-12-31"
    assert f["covered_until"] == "2027-03-12"


def test_un_calendrier_coupe_ne_couvre_que_sa_derniere_ligne(servir):
    servir.panneaux["macro"]["data"]["truncated"] = True
    f = _famille(servir.lancer(), "macro")
    assert (f["covered_until"], f["covers_window"]) == ("2026-12-31", False)


def test_un_mois_de_couverture_ne_se_lit_pas_comme_trois(servir):
    rep = servir.lancer()
    assert _famille(rep, "introductions")["covered_until"] == "2027-01-11"
    assert _famille(rep, "divisions")["covered_until"] == "2027-01-11"
    assert not _famille(rep, "divisions")["covers_window"]
    assert _famille(servir.lancer(days=20), "divisions")["covers_window"]


def test_les_divisions_des_autres_sont_comptees_pas_servies(servir):
    f = _famille(servir.lancer(), "divisions")
    assert (f["rows_in_window"], f["rows_out_of_scope"], f["empty_reason"]) == (
        0, 4, "nothing_in_window",
    )
    servir.panneaux["splits"]["data"]["splits"][1]["symbol"] = "BSX"
    div = [e for e in servir.lancer()["entries"] if e["family"] == "divisions"]
    assert [(e["symbol"], e["kind"], e["days_until"]) for e in div] == [("BSX", "split", 2)]


def test_un_detachement_passe_garde_son_paiement_a_venir(servir):
    """Le `status` du panneau dit `past` ; l'argent, lui, n'est pas encore versé."""
    rio = servir.panneaux["dividendes"]["items"][1]
    rio["dividend_payment"]["date"] = "2026-12-20"
    rio_entries = [e for e in servir.lancer()["entries"] if e["symbol"] == "RIO"]
    assert [(e["kind"], e["days_until"]) for e in rio_entries] == [("dividend_payment", 8)]


def test_deux_lignes_d_une_cotation_font_UN_dividende(servir):
    for i in servir.panneaux["dividendes"]["items"]:
        if i["quote_symbol"] == "AIXA.DE":
            i["ex_dividend"]["date"] = "2027-01-04"
    aixa = [e for e in servir.lancer()["entries"] if e["symbol"] == "AIXA.DE"]
    assert len(aixa) == 1
    assert aixa[0]["details"]["lines"] == ["AIXA", "AIXA.DE"]


def test_aujourd_hui_compte_et_hier_non(servir):
    servir.panneaux["ipo"]["data"] = [
        {"date": "2026-12-11", "symbol": "HIER", "name": "Hier"},
        {"date": "2026-12-12", "symbol": "JOUR", "name": "Jour"},
        {"date": None, "symbol": "SANS", "name": "Sans date"},
    ]
    rep = servir.lancer()
    ipo = [e for e in rep["entries"] if e["family"] == "introductions"]
    assert [(e["symbol"], e["days_until"]) for e in ipo] == [("JOUR", 0)]
    f = _famille(rep, "introductions")
    assert (f["rows_past"], f["rows_undated"]) == (1, 1)


@pytest.mark.parametrize(
    "panneau, famille",
    [("macro", "macro"), ("fomc", "fomc"), ("ipo", "introductions"),
     ("splits", "divisions"), ("dividendes", "dividendes")],
)
def test_un_calendrier_qui_leve_n_emporte_pas_les_autres(servir, panneau, famille):
    servir.panneaux[panneau] = RuntimeError("muet")
    rep = servir.lancer()
    f = _famille(rep, famille)
    assert (f["served"], f["unavailable_reason"]) == (False, "panel_unavailable")
    assert f["empty_reason"] == "source_unavailable"
    assert f["rows_read"] is None and f["last_date"] is None
    assert rep["families_served"] == 5


def test_une_source_muette_garde_la_raison_du_panneau(servir):
    servir.panneaux["macro"] = {
        "source": "none", "data": {"releases": [], "unavailable_reason": "fred_key_missing"},
    }
    servir.panneaux["fomc"] = {"source": "none", "data": None, "unavailable_reason": "x"}
    servir.panneaux["splits"] = HTTPException(status_code=503)
    rep = servir.lancer()
    assert _famille(rep, "macro")["unavailable_reason"] == "fred_key_missing"
    assert _famille(rep, "fomc")["unavailable_reason"] == "x"
    assert _famille(rep, "divisions")["unavailable_reason"] == "panel_http_503"


def test_des_titres_illisibles_sont_nommes_dans_les_familles_qui_en_dependent(servir):
    servir.panneaux["dividendes"] = RuntimeError("base muette")
    rep = servir.lancer()
    assert _famille(rep, "resultats")["partial"] == ["held_titles_unavailable"]
    assert _famille(rep, "divisions")["partial"] == ["held_titles_unavailable"]
    assert all(e["held"] is None for e in rep["entries"])

    servir.panneaux["watchlist"] = RuntimeError("base muette")
    rep = servir.lancer()
    assert _famille(rep, "resultats")["served"] is False
    assert _famille(rep, "divisions")["unavailable_reason"] == "titles_unavailable"


def test_la_panne_des_titres_detenus_se_voit(servir):
    servir.appels["detenus_rep"] = RuntimeError("muet")
    f = _famille(servir.lancer(), "resultats")
    assert f["served"] and f["partial"] == ["held_titles_earnings_unavailable"]


def test_un_titre_muet_est_nomme_et_tous_muets_font_une_panne(servir):
    items = servir.panneaux["dividendes"]["items"]
    items[4]["unavailable_reason"] = "source_unavailable"
    assert _famille(servir.lancer(), "dividendes")["silent_symbols"] == ["TMDX"]
    for i in items:
        i["unavailable_reason"] = "source_unavailable"
    f = _famille(servir.lancer(), "dividendes")
    assert f["served"] is False and f["empty_reason"] == "source_unavailable"


def test_aucune_heure_aucun_avis(servir):
    texte = json.dumps(servir.lancer(), ensure_ascii=False).lower()
    for mot in ("acheter", "vendre", "recommand", "important", '"time"', '"heure"'):
        assert mot not in texte, mot


def test_les_deux_lectures_de_la_base_se_suivent(tmp_path, monkeypatch):
    """Vraies routes, vraie base : deux requêtes en parallèle sur une même
    `AsyncSession` font lever la seconde (D154)."""
    monkeypatch.setattr(route, "today_local", lambda: date.today())

    class Yahoo:
        async def get_calendar(self, symbol):
            return {}

    async def scenario():
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{tmp_path / 'agenda.db'}", pool_pre_ping=True
        )
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        etat = SimpleNamespace(fmp=None, finnhub=None, yfinance=Yahoo(), cache=None)
        request = SimpleNamespace(app=SimpleNamespace(state=etat))
        try:
            async with sessions() as db:
                db.add(WatchlistItem(symbol="BSX"))
                db.add(Transaction(
                    date=date(2026, 1, 5), transaction_type="BUY", ticker="EOG", quantity=1,
                    unit_price=100, currency="USD", fx_rate_to_eur=0.9, fees=0,
                    net_cash_flow=-100,
                ))
                await db.commit()
                return await route.agenda_route(request, days=90, db=db)
        finally:
            await engine.dispose()

    rep = asyncio.run(scenario())
    div, res = _famille(rep, "dividendes"), _famille(rep, "resultats")
    assert div["served"] is True and div["rows_undated"] == 2
    # Les deux listes sont lues ; aucune source de résultats : la panne est dite.
    assert res["silent_symbols"] == ["BSX", "EOG"] and res["partial"] == []


def test_l_horizon_est_borne_avant_tout_appel(monkeypatch):
    from app.db.database import get_db
    from app.main import app

    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)
    client = TestClient(app)
    assert client.get("/api/v1/agenda?days=0").status_code == 422
    assert client.get("/api/v1/agenda?days=91").status_code == 422
