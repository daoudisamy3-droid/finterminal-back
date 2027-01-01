"""R149 — la sonde des sources de budget, dette et réserves des États.

Hors réseau : le calcul de couverture, le choix du panel et les deux pièges
mesurés le 2027-01-01 (code pays vide de la source 22, séries reconduites)."""

from __future__ import annotations

import io
import json

from scripts.measure_p25_sources_etats import (
    annee,
    choisir_panel,
    classer,
    constante_depuis,
    couverture,
    ecart_sources,
    lire_bm,
    lire_eia_reserves,
    lire_sdmx,
    valeurs_repetees,
)


def test_annee_lit_les_trois_formes_de_periode():
    assert annee("2024") == 2024
    assert annee("2024Q3") == 2024
    assert annee("2024-Q3") == 2024
    assert annee("") is None
    assert annee("NaN") is None


def test_classement_aux_seuils_ecrits_avant_la_mesure():
    assert classer(40) == "utilisable"
    assert classer(30) == "utilisable"
    assert classer(29) == "partielle"
    assert classer(15) == "partielle"
    assert classer(14) == "insuffisante"


def test_une_prevision_ne_rend_pas_un_pays_recent():
    # La Syrie s'arrête en 2010 au FMI mais une prévision 2030 ne doit pas
    # la faire passer pour couverte.
    c = couverture({"SYR": {2010: 30.0, 2030: 50.0}, "FRA": {1980: 21.3, 2025: 116.0}}, ["FRA", "SYR", "SSD"])
    assert c["pays_recents"] == 1
    assert c["pays_valeur_ancienne"] == {"SYR": 2010}
    assert c["pays_sans_valeur"] == ["SSD"]
    assert c["pays_avec_annees_au_dela_de_2026"] == 1
    assert c["plus_ancienne_annee"] == 1980


def test_une_ligne_nulle_de_la_banque_mondiale_n_est_pas_une_valeur():
    lignes = [
        {"countryiso3code": "FRA", "date": "2024", "value": None},
        {"countryiso3code": "FRA", "date": "2023", "value": 110.5},
    ]
    assert lire_bm(lignes) == {"FRA": {2023: 110.5}}


def test_la_source_22_sans_code_iso3_se_lit_par_country_id():
    # Mesuré : `countryiso3code` vide sur chaque ligne de la source 22.
    lignes = [
        {"country": {"id": "FRA"}, "countryiso3code": "", "date": "2026Q1", "value": 1.0},
        {"country": {"id": "FRA"}, "countryiso3code": "", "date": "2026Q2", "value": 2.0},
    ]
    # Une série trimestrielle garde la dernière valeur de l'année.
    assert lire_bm(lignes) == {"FRA": {2026: 2.0}}


def test_le_panel_exclut_les_agregats_et_prend_la_derniere_annee_remplie():
    pib = [
        {"countryiso3code": "WLD", "country": {"value": "Monde"}, "date": "2025", "value": 1e14},
        {"countryiso3code": "USA", "country": {"value": "États-Unis"}, "date": "2025", "value": 3e13},
        {"countryiso3code": "FRA", "country": {"value": "France"}, "date": "2025", "value": 3e12},
        {"countryiso3code": "FRA", "country": {"value": "France"}, "date": "2026", "value": 3.1e12},
    ]
    import scripts.measure_p25_sources_etats as m

    ancien = m.PANEL_MIN_PAYS
    m.PANEL_MIN_PAYS = 2
    try:
        annee_pib, panel = choisir_panel(pib, {"USA", "FRA"})
    finally:
        m.PANEL_MIN_PAYS = ancien
    # 2026 n'a qu'un pays : l'année retenue est 2025, et le Monde n'y est pas.
    assert annee_pib == 2025
    assert [p["iso3"] for p in panel] == ["USA", "FRA"]


def test_le_sdmx_sans_valeur_ne_compte_pas():
    xml = (
        b'<m:StructureSpecificData xmlns:m="x"><m:DataSet>'
        b'<Series COUNTRY="FRA" INDICATOR="GGXWDG_NGDP">'
        b'<Obs TIME_PERIOD="1980" OBS_VALUE="21.300088"/><Obs TIME_PERIOD="1981"/>'
        b"</Series></m:DataSet></m:StructureSpecificData>"
    )
    [(attrs, valeurs)] = lire_sdmx(xml)
    assert attrs["COUNTRY"] == "FRA"
    assert valeurs == {1980: 21.300088}


def test_l_ecart_entre_producteurs_est_releve_sur_les_pays_communs():
    e = ecart_sources({"FRA": {2023: 110.0}, "JPN": {2023: 240.0}}, {"FRA": {2023: 109.5}, "USA": {2023: 1.0}}, 2023)
    assert e["pays_communs"] == 1
    assert e["ecarts_pts"] == {"FRA": 0.5}


def test_une_serie_reconduite_est_nommee():
    assert valeurs_repetees({"USA": {2023: 1.0, 2024: 1.0, 2025: 1.0}, "FRA": {2023: 1.0, 2024: 2.0, 2025: 2.0}}) == ["USA"]
    assert constante_depuis({2008: 5.0, 2014: 4.0, 2015: 4.0, 2025: 4.0}) == 2014
    assert constante_depuis({}) is None


def test_le_fichier_eia_ne_garde_que_les_reserves_du_panel():
    lignes = [
        {"series_id": "INTL.7-6-USA-MST.A", "name": "Coal reserves, United States, Annual",
         "data": [["2025", 273243.9], ["2024", "NA"]]},
        {"series_id": "INTL.7-6-XYZ-MST.A", "name": "Coal reserves, Nowhere, Annual", "data": [["2025", 1]]},
        {"series_id": "INTL.57-1-USA-TBPD.A", "name": "Crude oil production, United States, Annual", "data": []},
    ]
    texte = io.StringIO("\n".join(json.dumps(l) for l in lignes) + "\n")
    infos, charbon = lire_eia_reserves(texte, ["USA"])
    assert infos == {"series_de_reserves_par_produit": {"Coal reserves": 2}}
    # « NA » n'est pas une valeur.
    assert charbon == {"USA": {2025: 273243.9}}
