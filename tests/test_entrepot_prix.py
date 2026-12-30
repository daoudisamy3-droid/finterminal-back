"""R119-1 (S24/S25) : l'entrepôt de prix, écrit puis lu, sur la collecte réelle de R118.

La fixture (`tests/fixtures/entrepot_prix/`, écrite par
`scripts/fixture_entrepot_prix.py`) porte quatre titres choisis par ce qu'ils
testent : REGN et SNDK (les tests de S25), MBGL (coté après le 18/06/2026 :
un exclu), SMX (que Yahoo ne sert pas : un sans-donnée).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from app.services import entrepot_prix as ep
from scripts import remplir_entrepot_prix as rp

FIX = Path(__file__).parent / "fixtures" / "entrepot_prix"
DEBUT, FIN = date(2026, 6, 19), date(2026, 12, 18)


def _titres() -> list[dict]:
    return json.loads((FIX / "titres.json").read_text(encoding="utf-8"))


def _seances() -> pd.DataFrame:
    d = pd.read_csv(FIX / "seances.csv")
    d["date"] = pd.to_datetime(d["date"]).dt.date
    return d


def _bati(racine: Path, seances: pd.DataFrame | None = None, titres: list[dict] | None = None) -> Path:
    titres = titres or _titres()
    seances = _seances() if seances is None else seances
    ep.ecrire_titres(racine, titres)
    d, _ = rp.mettre_en_forme(seances, {t["symbole"]: t for t in titres}, "2026-12-28T19:30:00+00:00")
    for i, (_, g) in enumerate(d.groupby("symbole"), start=1):
        ep.ecrire_lot(racine, i, g)
    ep.compacter(racine)
    return racine


@pytest.fixture
def entrepot(tmp_path):
    return _bati(tmp_path / "entrepot")


def _ligne(rep, symbole):
    return next(x for x in rep["lignes"] if x["symbole"] == symbole)


def test_regn_rendement_de_s25(entrepot):
    rep = ep.universe_returns(entrepot, start=DEBUT, end=FIN)
    regn = _ligne(rep, "REGN")
    # S25 : +69,2 %, mesuré le 19/12 de 608,61 à 1 029,90 $.
    assert regn["prix_debut"] == pytest.approx(608.61, abs=0.005)
    assert regn["prix_fin"] == pytest.approx(1029.90, abs=0.005)
    assert round(regn["rendement"], 3) == 0.692
    assert regn["premiere_seance"] == "2026-06-18"


def test_seance_de_reference_est_la_derniere_de_la_place(entrepot):
    rep = ep.universe_returns(entrepot, start=DEBUT, end=FIN)
    # Le 19/06/2026 est Juneteenth : la séance de référence est le 18 (R118).
    assert rep["fenetre"]["seances_de_reference"]["Nasdaq"] == {"debut": "2026-06-18", "fin": "2026-12-18"}


def test_sndk_sans_artefact_de_division(entrepot):
    rep = ep.universe_returns(entrepot, start=DEBUT, end=FIN)
    sndk = _ligne(rep, "SNDK")
    assert round(sndk["rendement"], 3) == -0.662
    assert "division" in sndk["drapeaux"]
    # Une division 8:1 mal ajustée ferait un drawdown d'environ -87,5 % en un jour,
    # au-delà du pire réel de la fenêtre ; le drawdown servi reste celui des cours.
    assert sndk["drawdown_max"] > -0.8


def test_tout_est_compte(entrepot):
    rep = ep.universe_returns(entrepot, start=DEBUT, end=FIN)
    assert rep["univers"] == 4
    assert rep["servis"] + rep["exclus"]["nombre"] + rep["sans_donnee"]["nombre"] == rep["univers"]
    assert rep["exclus"]["symboles"] == ["MBGL"]
    assert rep["sans_donnee"]["symboles"] == ["SMX"]
    assert {x["symbole"] for x in rep["lignes"]} == {"REGN", "SNDK"}
    assert "biais du survivant non corrigé" in rep["biais_survivant"]


def test_tri_distribution_et_parts_egales(entrepot):
    rep = ep.universe_returns(entrepot, start=DEBUT, end=FIN, sort="rendement", order="asc")
    assert [x["symbole"] for x in rep["lignes"]] == ["SNDK", "REGN"]
    r = sorted(x["rendement"] for x in rep["lignes"])
    assert rep["rendement_parts_egales"] == pytest.approx(sum(r) / 2, abs=1e-6)
    assert rep["distribution"]["mediane"] == pytest.approx(sum(r) / 2, abs=1e-6)
    assert rep["distribution"]["part_en_hausse"] == 0.5


def test_filtre_place(entrepot):
    rep = ep.universe_returns(entrepot, start=DEBUT, end=FIN, place="NYSE")
    assert rep["univers"] == 1 and rep["servis"] == 0 and rep["exclus"]["symboles"] == ["MBGL"]


def test_horizon_et_fin_par_defaut(entrepot):
    rep = ep.universe_returns(entrepot, horizon="6m")
    # Fin par défaut : la dernière séance de l'entrepôt (24/12/2026 dans la fixture).
    assert rep["fenetre"]["fin_demandee"] == "2026-12-24"
    assert rep["fenetre"]["debut_demande"] == "2026-06-24"


def test_trou_et_incomplet_nommes_sans_rien_retirer(tmp_path):
    s = _seances()
    s = s[~((s["symbole"] == "REGN") & (s["date"] == date(2026, 9, 15)))]
    s = s[~((s["symbole"] == "SNDK") & (s["date"] > date(2026, 12, 10)))]
    racine = _bati(tmp_path / "e", s)
    rep = ep.universe_returns(racine, start=DEBUT, end=FIN)
    assert "trou" in _ligne(rep, "REGN")["drapeaux"]
    sndk = _ligne(rep, "SNDK")
    assert "incomplet" in sndk["drapeaux"] and sndk["derniere_seance"] == "2026-12-10"
    assert rep["servis"] == 2


def test_prix_fige(tmp_path):
    s = _seances()
    masque = (s["symbole"] == "REGN") & (s["date"] >= date(2026, 9, 1)) & (s["date"] <= date(2026, 9, 8))
    s.loc[masque, "cloture"] = 700.0
    rep = ep.universe_returns(_bati(tmp_path / "e", s), start=DEBUT, end=FIN)
    assert "prix_fige" in _ligne(rep, "REGN")["drapeaux"]
    assert "prix_fige" not in _ligne(rep, "SNDK")["drapeaux"]


def test_entrepot_absent(tmp_path, monkeypatch):
    monkeypatch.delenv("ENTREPOT_PRIX_DIR", raising=False)
    with pytest.raises(ep.EntrepotAbsent):
        ep.universe_returns(start=DEBUT, end=FIN)
    with pytest.raises(ep.EntrepotAbsent):
        ep.universe_returns(tmp_path, start=DEBUT, end=FIN)


@pytest.mark.parametrize("kw", [
    {"start": DEBUT, "horizon": "6m"}, {}, {"start": DEBUT, "limit": ep.LIMIT_MAX + 1},
    {"start": DEBUT, "sort": "nom"}, {"horizon": "7m"}, {"start": FIN, "end": DEBUT},
])
def test_parametres_refuses(entrepot, kw):
    with pytest.raises(ValueError):
        ep.universe_returns(entrepot, **kw)


def test_page_pleine_sous_le_plafond_mcp(tmp_path):
    # Charge, pas donnée : REGN recopié sous LIMIT_MAX symboles. Bornes au-dessus du
    # pire mesuré le 2026-12-30 sur les 6 019 émetteurs de la SEC : nom de 71
    # caractères (GJP), symbole de 7 ; ici 100 et 9. Les quatre drapeaux, que les
    # copies ne portent pas, sont ajoutés au compte ligne par ligne.
    s = _seances()
    regn = s[s["symbole"] == "REGN"]
    n = ep.LIMIT_MAX
    copies = pd.concat([regn.assign(symbole=f"R{i:04d}.WS") for i in range(n)], ignore_index=True)
    titres = [{"symbole": f"R{i:04d}.WS", "cik": i, "nom": "N" * 100, "place": "Nasdaq", "devise": "USD"}
              for i in range(n)]
    # Et 1 000 titres sans aucune séance : la liste servie s'arrête à SYMBOLES_MAX.
    titres += [{"symbole": f"V{i:04d}.WS", "cik": 10_000 + i, "nom": "V", "place": "Nasdaq", "devise": "USD"}
               for i in range(1000)]
    racine = _bati(tmp_path / "e", copies, titres)
    rep = ep.universe_returns(racine, start=DEBUT, end=FIN, limit=n)
    assert len(rep["lignes"]) == n
    assert rep["sans_donnee"]["nombre"] == 1000 and len(rep["sans_donnee"]["symboles"]) == ep.SYMBOLES_MAX
    assert rep["sans_donnee"]["liste_complete"] is False
    drapeaux = len(json.dumps(["division", "prix_fige", "trou", "incomplet"], separators=(",", ":")))
    taille = len(json.dumps(rep, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + n * drapeaux
    assert taille < 204_800, taille


def test_summary_ne_sert_que_le_haut(entrepot):
    rep = ep.universe_returns(entrepot, start=DEBUT, end=FIN, mode="summary", limit=1, offset=1)
    assert [x["symbole"] for x in rep["lignes"]] == ["REGN"]
    assert rep["pagination"]["offset"] == 0


# --- la route et l'outil MCP (R119-2) ---------------------------------------

ROUTE = "/api/v1/markets/universe/returns"


def _app():
    from fastapi import FastAPI

    from app.routes.markets import router

    app = FastAPI()
    app.include_router(router)
    return app


def _client():
    from fastapi.testclient import TestClient

    return TestClient(_app())


def test_route_entrepot_absent_503_nomme(monkeypatch, tmp_path):
    monkeypatch.delenv("ENTREPOT_PRIX_DIR", raising=False)
    r = _client().get(ROUTE, params={"horizon": "6m"})
    assert r.status_code == 503 and r.json()["error"] == "entrepot_absent"
    # Posée mais vide (le volume monté, rien de rempli) : le même refus, pas une liste vide.
    monkeypatch.setenv("ENTREPOT_PRIX_DIR", str(tmp_path))
    r = _client().get(ROUTE, params={"horizon": "6m"})
    assert r.status_code == 503 and r.json()["error"] == "entrepot_absent"


def test_route_sert_regn_de_s25(monkeypatch, entrepot):
    monkeypatch.setenv("ENTREPOT_PRIX_DIR", str(entrepot))
    r = _client().get(ROUTE, params={"start": "2026-06-19", "end": "2026-12-18"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "entrepot_prix"
    regn = _ligne(body["data"], "REGN")
    assert round(regn["rendement"], 3) == 0.692
    assert body["data"]["fenetre"]["seances_de_reference"]["Nasdaq"]["debut"] == "2026-06-18"
    d = body["data"]
    assert d["servis"] + d["exclus"]["nombre"] + d["sans_donnee"]["nombre"] == d["univers"] == 4


@pytest.mark.parametrize("params", [
    {"start": "2026-06-19", "horizon": "6m"}, {}, {"horizon": "7m"},
    {"start": "2026-12-18", "end": "2026-06-19"}, {"horizon": "6m", "sort": "nom"},
    {"horizon": "6m", "limit": ep.LIMIT_MAX + 1}, {"horizon": "6m", "offset": -1},
    {"start": "19/06/2026"},
])
def test_route_parametres_refuses_en_422(monkeypatch, entrepot, params):
    monkeypatch.setenv("ENTREPOT_PRIX_DIR", str(entrepot))
    assert _client().get(ROUTE, params=params).status_code == 422


def test_outil_mcp_relaie_la_route(monkeypatch):
    import asyncio

    import app.mcp_tools_data as tools_mod
    from app.mcp_server import build_server

    vus: list = []

    async def faux_relais(path, params=None, narrow_with=None, app=None):
        vus.append((path, params))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(tools_mod, "relay_get", faux_relais)
    server = build_server()
    asyncio.run(server.call_tool("universe_returns", {"horizon": "6m"}))
    asyncio.run(server.call_tool("universe_returns", {
        "start": "2026-06-19", "end": "2026-12-18", "place": "Nasdaq", "sort": "drawdown",
        "order": "asc", "limit": 10, "offset": 20, "mode": "summary",
    }))
    # Un paramètre absent n'est pas envoyé : `horizon=None` serait lu « None » par la route.
    assert vus[0] == (ROUTE, {"horizon": "6m", "sort": "rendement", "order": "desc", "limit": 50,
                              "offset": 0, "mode": "full"})
    assert vus[1] == (ROUTE, {"start": "2026-06-19", "end": "2026-12-18", "place": "Nasdaq",
                              "sort": "drawdown", "order": "asc", "limit": 10, "offset": 20,
                              "mode": "summary"})


def test_page_pleine_traverse_le_relais_mcp(monkeypatch, tmp_path):
    # Bout en bout, par le vrai relais : une page de LIMIT_MAX lignes passe le plafond
    # mesuré sur les octets SERVIS (enveloppe comprise), donc `http_status` 200.
    import asyncio

    from app.mcp_server import relay_get

    s = _seances()
    regn = s[s["symbole"] == "REGN"]
    n = ep.LIMIT_MAX
    copies = pd.concat([regn.assign(symbole=f"R{i:04d}.WS") for i in range(n)], ignore_index=True)
    titres = [{"symbole": f"R{i:04d}.WS", "cik": i, "nom": "N" * 100, "place": "Nasdaq", "devise": "USD"}
              for i in range(n)]
    racine = _bati(tmp_path / "e", copies, titres)
    monkeypatch.setenv("ENTREPOT_PRIX_DIR", str(racine))
    rep = asyncio.run(relay_get(ROUTE, params={"start": "2026-06-19", "end": "2026-12-18", "limit": n},
                                app=_app()))
    assert rep["http_status"] == 200, rep
    assert len(rep["body"]["data"]["lignes"]) == n


# --- le remplissage --------------------------------------------------------


def test_univers_regle_de_r118():
    raw = {"fields": ["cik", "name", "ticker", "exchange"], "data": [
        [872589, "REGENERON PHARMACEUTICALS, INC.", "REGN", "Nasdaq"],
        [872589, "REGENERON PHARMACEUTICALS, INC.", "REGN-X", "Nasdaq"],
        [1, "Hors place", "OTCX", "OTC"],
        [2, "Sans symbole", "", "NYSE"],
    ]}
    assert [u["symbole"] for u in rp.univers_depuis(raw)] == ["REGN"]


def test_remplir_reprend_sans_relire_et_compte(tmp_path):
    titres = _titres()
    s = _seances()
    appels: list[list[str]] = []

    def lire_lot(lot):
        appels.append(lot)
        return s[s["symbole"].isin(lot)].reset_index(drop=True)

    racine = tmp_path / "e"
    rp.TAILLE_LOT, ancien = 2, rp.TAILLE_LOT
    try:
        code, bilan = rp.remplir(racine, lire_univers=lambda: titres, lire_lot=lire_lot, pause_s=0)
        assert code == 0 and bilan["symboles"] == 3 and bilan["univers"] == 4
        # Une reprise ne relit ni l'univers (figé) ni un lot déjà écrit.
        n = len(appels)
        code, bilan = rp.remplir(racine, lire_univers=lambda: pytest.fail("univers relu"), lire_lot=lire_lot,
                                 pause_s=0)
        assert code == 0 and len(appels) == n and bilan["lots_deja_ecrits"] == 2
    finally:
        rp.TAILLE_LOT = ancien
    rep = ep.universe_returns(racine, start=DEBUT, end=FIN)
    assert round(_ligne(rep, "REGN")["rendement"], 3) == 0.692


def test_remplir_lot_vide_compte_et_relu(tmp_path):
    titres = [t for t in _titres() if t["symbole"] in ("REGN", "SMX")]
    s = _seances()
    appels = []

    def lire_lot(lot):
        appels.append(tuple(lot))
        return s[s["symbole"].isin(lot)].reset_index(drop=True)

    rp.TAILLE_LOT, ancien = 1, rp.TAILLE_LOT
    try:
        code, bilan = rp.remplir(tmp_path / "e", lire_univers=lambda: titres, lire_lot=lire_lot, pause_s=0)
    finally:
        rp.TAILLE_LOT = ancien
    assert code == 0
    assert appels.count(("SMX",)) == rp.ESSAIS
    assert bilan["lots_vides"] == [2]


def test_remplir_source_muette_n_ecrit_rien(tmp_path):
    def muette():
        raise OSError("dns")

    racine = tmp_path / "e"
    assert rp.remplir(racine, lire_univers=muette, lire_lot=lambda lot: pd.DataFrame(), pause_s=0)[0] == 3
    assert not (racine / "univers.json").exists()
    titres = _titres()
    assert rp.remplir(racine, lire_univers=lambda: titres, lire_lot=lambda lot: pd.DataFrame(), pause_s=0)[0] == 3
    assert not (racine / "seances").exists()


def test_prix_non_positif_rejete_et_compte():
    s = _seances().head(3).copy()
    s.loc[s.index[0], "cloture_ajustee"] = 0.0
    titres = {t["symbole"]: t for t in _titres()}
    d, rejetees = rp.mettre_en_forme(s, titres, "x")
    assert rejetees == 1 and len(d) == 2
