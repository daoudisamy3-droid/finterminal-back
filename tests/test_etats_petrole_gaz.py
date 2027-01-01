"""R149-5d : réserves de pétrole et de gaz des États, la photo de 2021 du Factbook.

Le jeu est un fichier versionné (`app/data/etats_petrole_gaz.json`), écrit par
`scripts/build_etats_petrole_gaz.py` depuis 40 fiches RÉELLES. Aucun réseau, aucune
base : ces tests lisent le fichier tel qu'il est servi et le recoupent avec le gel
de la Phase 0 (`docs/phase0/etats-petrole-gaz.json`), qui en est la mesure.
"""

import json
import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import etats_petrole_gaz as route
from app.services import etats_petrole_gaz

GEL = json.loads(
    (Path(__file__).parent.parent / "docs" / "phase0" / "etats-petrole-gaz.json").read_text(encoding="utf-8")
)


@pytest.fixture()
def client() -> TestClient:
    app = FastAPI()
    app.include_router(route.router)
    return TestClient(app)


def test_le_fichier_redit_le_gel_de_la_phase_0_pays_par_pays():
    pays = etats_petrole_gaz.dataset()["countries"]
    assert set(pays) == set(GEL["panel"])
    for iso3, mesure in GEL["panel"].items():
        for famille, cle in (("petrole", "oil"), ("gaz", "gas")):
            m, servi = mesure[famille], pays[iso3][cle]
            if m["etat"] == "valeur":
                assert servi["value"] == pytest.approx(m["valeur"], rel=1e-9), (iso3, cle)
                assert servi["year"] == m["annee"] == 2021
                assert servi["text"] == m["texte"]
                assert servi["absent_reason"] is None
            else:
                assert servi["value"] is None and servi["year"] is None, (iso3, cle)
                assert servi["absent_reason"] == "non publié dans la fiche"


def test_chaque_fiche_porte_son_empreinte_et_aucun_zero_n_est_fabrique():
    for e in etats_petrole_gaz.dataset()["countries"].values():
        assert re.fullmatch(r"[0-9a-f]{64}", e["sha256"]), e["iso3"]
        assert e["fiche"].endswith(".json")
        for cle in ("oil", "gas"):
            assert e[cle]["value"] != 0, (e["iso3"], cle)


def test_les_mesures_de_la_phase_0_sont_servies_telles_quelles(client):
    r = client.get("/api/v1/macro/states/petroleum-gas/SAU").json()
    assert r["source"] == "cia_factbook"
    d = r["data"]
    assert d["oil"]["value"] == 258_600_000_000 and d["oil"]["text"] == "258.6 billion barrels (2021 est.)"
    assert d["gas"]["value"] == 9_423_000_000_000
    assert d["oil"]["year"] == d["gas"]["year"] == 2021


def test_chaque_reponse_dit_que_la_photo_est_figee_et_la_source_fermee(client):
    for url in ("/api/v1/macro/states/petroleum-gas/FRA", "/api/v1/macro/states/petroleum-gas"):
        d = client.get(url).json()["data"]
        assert d["as_of"] == 2021 and d["frozen_at_source"] is True
        assert d["served_from"] == "static_file"
        assert "Feb 2026" in d["source_closed"] and d["source_closed_since"] == "2026-02"
        assert d["units"] == {"oil": "barrels", "gas": "cubic_meters"}
        assert "CC0" in d["licence"]["text"] and "public domain" in d["licence"]["phrase"]
        assert re.fullmatch(r"[0-9a-f]{40}", d["copy"]["commit"])
        # Rien ne se vérifie jamais : aucune fraîcheur ne doit être inventée.
        assert not {"checked_on", "checked_age_days", "stale"} & set(d)
        assert "photos de 2021" in d["rule"]


def test_un_champ_absent_est_null_avec_sa_raison_jamais_zero(client):
    suisse = client.get("/api/v1/macro/states/petroleum-gas/che").json()["data"]
    assert suisse["oil"]["value"] is None and suisse["gas"]["value"] is None
    assert suisse["oil"]["absent_reason"] == "non publié dans la fiche"
    afrique_du_sud = client.get("/api/v1/macro/states/petroleum-gas/ZAF").json()["data"]
    assert afrique_du_sud["oil"]["value"] is not None and afrique_du_sud["gas"]["value"] is None


def test_le_classement_va_du_plus_grand_stock_au_plus_petit_sans_valeur_en_fin(client):
    d = client.get("/api/v1/macro/states/petroleum-gas").json()["data"]
    assert len(d["countries"]) == 40
    assert d["countries_with_oil"] == 34 and d["countries_with_gas"] == 35
    valeurs = [c["oil"]["value"] for c in d["countries"]]
    avec = [v for v in valeurs if v is not None]
    assert avec == sorted(avec, reverse=True)
    assert valeurs[: len(avec)] == avec and all(v is None for v in valeurs[len(avec):])
    assert d["countries"][0]["iso3"] == "SAU"


def test_un_pays_hors_panel_est_404(client):
    assert client.get("/api/v1/macro/states/petroleum-gas/ZZZ").status_code == 404
    assert client.get("/api/v1/macro/states/petroleum-gas/FR").status_code == 422
