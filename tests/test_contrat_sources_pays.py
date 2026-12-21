"""R113 / P24-1 — le contrat de champ des quatre parseurs par pays, épinglé.

**Aucun réseau.** Ces tests rejouent le panneau gelé
`docs/phase0/contrat-sources-pays.json`, produit par
`python -m scripts.measure_contrat_sources_pays`. Mesures et arbitrages :
`docs/phase0/contrat-sources-pays.md`.

Ce qu'ils verrouillent, et pourquoi chacun compte :

1. **Le parseur SDMX unique ne tient pas.** La décision d'accès écrivait « un
   parseur SDMX 2.1 couvre le FMI et l'OCDE » : mesuré, l'un sert du XML,
   l'autre du SDMX-JSON 1.0 avec `structure` sous `data`. Deux parseurs.
2. **Un `200` ne prouve rien** — et la forme la plus coûteuse est ici : 3 273
   octets, le bon type de contenu, **zéro observation**.
3. **Trois conventions d'absence, dont deux opposées**, chacune avec son piège
   de comptage ou de décalage.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

PANNEAU = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "contrat-sources-pays.json"


@pytest.fixture(scope="module")
def panneau() -> dict:
    return json.loads(PANNEAU.read_text(encoding="utf-8"))


def test_le_panneau_est_commite_avec_ses_cinq_sources(panneau):
    for cle in ("fmi", "ocde", "eurostat", "banque_mondiale", "tresor", "trous"):
        assert cle in panneau, cle


# ---------------------------------------------------------------------------
# C4 : le parseur SDMX unique TOMBE
# ---------------------------------------------------------------------------


def test_le_FMI_et_l_OCDE_ne_servent_PAS_le_meme_format(panneau):
    """L'hypothèse « un parseur couvre les deux » est démentie par les types."""
    fmi = panneau["fmi"]["type"]
    ocde = panneau["ocde"]["type"]
    assert "xml" in fmi, fmi
    assert "json" in ocde, ocde
    assert fmi.split(";")[0] != ocde.split(";")[0]


def test_l_OCDE_range_structure_SOUS_data_comme_la_Bundesbank(panneau):
    """Deuxième fois que l'analogie « même forme SDMX » se dément."""
    assert panneau["ocde"]["structure_sous_data"] is True
    assert sorted(panneau["ocde"]["cles_racine"]) == ["data", "errors", "meta"]


def test_les_deux_SDMX_n_ont_ni_le_meme_nombre_ni_le_meme_porteur_de_dimensions(panneau):
    """7 attributs XML d'un côté, 14 dimensions d'observation de l'autre."""
    assert len(panneau["fmi"]["dimensions_serie"]) == 7
    assert panneau["ocde"]["dimensions_nb"] == 14
    assert panneau["ocde"]["dimensions_obs"][-1] == "TIME_PERIOD"
    assert "TIME_PERIOD" not in panneau["fmi"]["dimensions_serie"]


def test_l_unite_de_l_OCDE_est_une_DIMENSION_et_pas_un_attribut(panneau):
    """Donc deux unités cohabitent : une série lue sans fixer cette dimension
    mélange des grandeurs."""
    assert panneau["ocde"]["unite_est_dimension"] is True
    assert panneau["ocde"]["unite_est_attribut"] is False


# ---------------------------------------------------------------------------
# Le piège du lot : un 200 substantiel et vide
# ---------------------------------------------------------------------------


def test_un_mauvais_ordre_de_dimensions_rend_200_et_PAS_400(panneau):
    """La veille avait mesuré 400. Le contrat d'erreur du producteur a changé :
    un refus propre est devenu un succès d'apparence substantielle."""
    m = panneau["fmi_mauvais_ordre"]
    assert m["http"] == 200
    assert m["refuse"] is False, "ce n'est PLUS un refus, et c'est le piège"
    assert m["octets"] > 3000, "et il ne ressemble pas a une absence"
    assert "xml" in m["type"]


def test_le_seul_juge_est_le_NOMBRE_D_OBSERVATIONS(panneau):
    """Même type, même ordre de grandeur d'octets, et pourtant l'un contient
    une série et l'autre rien. Un parseur de cette famille ne conclut ni sur le
    statut, ni sur la taille, ni sur le type."""
    bon, mauvais = panneau["fmi"], panneau["fmi_mauvais_ordre"]
    assert bon["http"] == mauvais["http"] == 200
    assert bon["type"] == mauvais["type"]
    assert bon["nb_obs"] == 52
    assert "nb_obs" not in mauvais or not mauvais.get("nb_obs")


def test_un_403_de_l_OCDE_n_est_PAS_un_refus_d_acces(panneau):
    c = panneau["ocde_cle_courte"]
    assert c["http"] == 403
    assert "Not enough key values" in c["corps"]
    assert c["403_est_une_erreur_de_requete"] is True


# ---------------------------------------------------------------------------
# C3 : trois conventions d'absence, deux opposées
# ---------------------------------------------------------------------------


def test_la_banque_mondiale_SERT_la_ligne_et_met_value_a_null(panneau):
    """Donc compter les lignes surestime la couverture : 66 lignes dont 58
    vides se lisent comme 66 points."""
    t = panneau["trous"]["banque_mondiale_NY.GDP.MKTP.CD_SSD"]
    assert t["nb_lignes"] == 66
    assert t["lignes_value_nulle"] == 58
    assert t["la_ligne_existe_quand_meme"] is True
    assert t["exemple"]["value"] is None
    assert t["exemple"]["obs_status"] == "", "le statut n'explique RIEN"


def test_eurostat_OMET_l_index_de_value_et_un_zip_decalerait_tout(panneau):
    """Le piège exact : 20 valeurs posées sur 51 années attribueraient chaque
    chiffre à une mauvaise année, et resteraient plausibles."""
    t = panneau["trous"]["eurostat_nama_10_gdp_ME"]
    assert t["nb_periodes"] == 51
    assert t["nb_valeurs"] == 20
    assert t["periodes_absentes_de_value"] == 31
    assert t["zip_positionnel_decalerait"] is True


def test_le_FMI_ne_sert_PAS_l_observation_absente_la_serie_est_plus_courte(panneau):
    """Troisième convention, incompatible avec les deux autres."""
    for pays, bornes in (("SSD", ["2012", "2031"]), ("SYR", ["1990", "2010"])):
        t = panneau["trous"][f"fmi_{pays}"]
        assert t["bornes"] == bornes
        assert t["sans_valeur"] == 0
        assert t["annees_absentes_entre_les_bornes"] == []


def test_les_trois_conventions_sont_bien_TROIS_et_non_une(panneau):
    """Le resume du critere : aucune des trois ne se deduit d'une autre."""
    bm = panneau["trous"]["banque_mondiale_NY.GDP.MKTP.CD_SSD"]
    eu = panneau["trous"]["eurostat_nama_10_gdp_ME"]
    fmi = panneau["trous"]["fmi_SSD"]
    # La Banque mondiale garde la ligne ; Eurostat retire l'index ; le FMI
    # raccourcit la serie.
    assert bm["la_ligne_existe_quand_meme"] and bm["lignes_value_nulle"] > 0
    assert eu["nb_valeurs"] < eu["nb_periodes"]
    assert fmi["sans_valeur"] == 0 and fmi["nb_obs"] < 52


# ---------------------------------------------------------------------------
# Les contrats de champ des deux sources triviales
# ---------------------------------------------------------------------------


def test_le_tresor_sert_TOUS_ses_montants_en_chaines(panneau):
    types = panneau["tresor"]["types_servis"]
    assert set(types.values()) == {"str"}, types
    assert panneau["tresor"]["periode_format"].count("-") == 2, "date ISO"


def test_la_banque_mondiale_sert_une_LISTE_DE_DEUX_entete_puis_lignes(panneau):
    bm = panneau["banque_mondiale"]
    assert bm["forme"].startswith("liste de 2")
    assert "lastupdated" in bm["entete"]
    assert set(bm["champs_ligne"]) >= {"date", "value", "obs_status", "unit", "decimal"}
    assert isinstance(bm["exemple_ligne"]["date"], str), "le millesime est une CHAINE"


def test_eurostat_porte_son_ordre_de_dimensions_et_son_unite_en_clair(panneau):
    eu = panneau["eurostat"]
    assert eu["version_jsonstat"] == "2.0"
    assert eu["dimensions_ordre"] == ["freq", "unit", "sector", "na_item", "geo", "time"]
    assert len(eu["dimensions_ordre"]) == len(eu["dimensions_taille"])
    assert eu["type_value"] == "dict", "un dictionnaire INDEXE, pas un tableau"
    assert eu["unite"] == ["Percentage of gross domestic product (GDP)"]


# ---------------------------------------------------------------------------
# Les règles que la sonde s'impose
# ---------------------------------------------------------------------------


def test_la_sonde_declare_n_avoir_ni_cle_ni_contournement(panneau):
    r = panneau["regles"]
    assert r["aucune_cle"] is True
    assert r["aucun_contournement_robot"] is True
    assert "non lu" in r["oecd_terms_of_use"]


def test_aucune_valeur_de_la_banque_mondiale_n_est_epinglee_ici(panneau):
    """Elle a BOUGÉ entre la grille d'accès et ce lot (révision du 2026-12-16).
    Ce test existe pour que personne ne vienne en figer une : le contrat porte
    sur la FORME, jamais sur le chiffre."""
    assert panneau["banque_mondiale"]["entete"]["lastupdated"]
    assert panneau["banque_mondiale"]["valeur_1960"] is not None
