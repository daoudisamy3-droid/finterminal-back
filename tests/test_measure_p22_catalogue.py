"""R157 : le catalogue des badges ne dit jamais « aucune source » sans la mesure qui l'a montre, et un outil vide n'est pas un outil absent."""

import copy
import json

from scripts import measure_p22_catalogue as m

GEL = json.loads(m.GEL.read_text(encoding="utf-8"))


def test_le_tableau_de_S20_compte_39_badges_et_non_28():
    assert sum(len(v) for v in m.BADGES.values()) == 39
    assert len(m.GRAPHIQUES) == 12


def test_une_case_sans_mesure_est_non_mesure_et_pas_ecartee():
    # Rien n'a ete cherche pour la courbe des echeances : jamais « aucune source ».
    assert m.cellule(GEL, "or", "echeances")["statut"] == "non_mesure"
    # La cle de l'USDA, elle, est mesuree (R108) : ecartee, avec sa raison.
    assert m.cellule(GEL, "ble", "stocks") == {"statut": "ecartee", "debut": None, "par": "usda"}


def test_un_outil_qui_repond_no_rows_est_branche_vide():
    assert m.cellule(GEL, "el_nino", "tres_long_terme")["statut"] == "branche_vide"
    g = copy.deepcopy(GEL)
    g["sources"]["oni"]["etat"] = "ok"
    g["sources"]["oni"]["badges"]["el_nino"] = {"cle": "roni", "debut": "1950-01", "fin": "2026-11"}
    c = m.cellule(g, "el_nino", "tres_long_terme")
    assert (c["statut"], c["debut"]) == ("servi", "1950-01")


def test_une_serie_mensuelle_ne_sert_que_partiellement_le_prix_recent():
    assert m.cellule(GEL, "cacao", "prix_recent")["statut"] == "partiel"
    assert m.cellule(GEL, "cacao", "volatilite")["statut"] == "partiel"
    assert m.cellule(GEL, "or", "prix_recent")["statut"] == "servi"


def test_une_jambe_non_lue_ne_fait_pas_passer_un_lien():
    g = copy.deepcopy(GEL)
    del g["sources"]["pink_sheet"]["badges"]["argent"]
    del g["sources"]["quotidien"]["badges"]["argent"]
    # Reste or / taux reel et or / dollar, dont la date n'a pas ete lue : pas servi.
    assert m.cellule(g, "or", "liens")["statut"] == "non_mesure"


def test_les_cases_sans_objet_sont_fixees_par_famille():
    assert m.cellule(GEL, "indice_fao", "cftc")["statut"] == "sans_objet"
    assert m.cellule(GEL, "cuivre", "liens")["statut"] == "sans_objet"  # S20 ne nomme aucun lien


def test_sans_gel_la_mesure_sort_en_3(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "GEL", tmp_path / "absent.json")
    assert m.main([]) == 3
