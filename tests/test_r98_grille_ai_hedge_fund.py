"""R98 — les deux depots passes a la grille, et ce que les mesures epinglent.

Ce fichier ne teste pas du code : il verrouille des MESURES ecrites dans trois
documents. Un lot de veille dont les chiffres peuvent etre effaces sans qu'un
test tombe n'est pas un lot mesure, c'est un lot raconte.

La prose de ce depot est coupee a 80 colonnes : toute phrase un peu longue
traverse un retour a la ligne. D'ou `_plat`, deja necessaire en R93.
"""

from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
MESURES = RACINE / "docs" / "phase0" / "r98-grille-ai-hedge-fund.md"
FICHE_AHF = RACINE / "docs" / "parallele" / "veille" / "P13-ai-hedge-fund.md"
FICHE_FR = RACINE / "docs" / "parallele" / "veille" / "P13-finrobot.md"


def _plat(chemin: Path) -> str:
    """Le texte sur une seule ligne, pour qu'un `in` traverse les coupures."""
    return " ".join(chemin.read_text(encoding="utf-8").split())


def test_les_trois_documents_existent():
    for chemin in (MESURES, FICHE_AHF, FICHE_FR):
        assert chemin.exists(), f"document absent : {chemin}"
        assert chemin.stat().st_size > 3000, f"document trop court : {chemin}"


# --------------------------------------------------------------------------
# La doctrine des trois outils, dans CHAQUE fiche
# --------------------------------------------------------------------------

@pytest.mark.parametrize("fiche", [FICHE_AHF, FICHE_FR])
def test_chaque_fiche_porte_les_trois_outils_de_la_doctrine(fiche):
    plat = _plat(fiche)
    assert "Gitingest" in plat, "le premier outil de la doctrine n'est pas nomme"
    assert "gitdiagram.com/" in plat, "le schema n'est pas cite par son URL"
    assert "gh api" in plat, "la fiche d'identite n'est pas attribuee a `gh api`"


@pytest.mark.parametrize("fiche", [FICHE_AHF, FICHE_FR])
def test_chaque_fiche_nomme_le_commit_lu(fiche):
    """Une lecture qui ne dit pas ce qu'elle a lu ne se rejoue pas."""
    plat = _plat(fiche)
    assert "Commit lu" in plat
    assert ("4b9a91e472ba" in plat) or ("6b1a4f7588b9" in plat)


@pytest.mark.parametrize("fiche", [FICHE_AHF, FICHE_FR])
def test_chaque_fiche_jure_n_avoir_rien_execute(fiche):
    plat = _plat(fiche)
    assert "n'a été exécuté" in plat, (
        "l'interdit central de la doctrine de Daoudi -- ne jamais lancer le code "
        "d'un depot ingere -- doit etre affirme dans la fiche, pas seulement tenu"
    )


# --------------------------------------------------------------------------
# LA COMMANDE CORRIGEE. Le piege de R93 : la seule VARIABLE est aussi citee
# dans la prose, donc une garde qui la cherche n'importe ou ne prouve rien.
# On epingle la commande ENTIERE, et le controle qui l'accompagne.
# --------------------------------------------------------------------------

def test_la_commande_d_ingestion_porte_le_drapeau_mesure_par_r93():
    plat = _plat(FICHE_AHF)
    assert "PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest" in plat, (
        "la commande doit porter PYTHONUTF8=1 EN TETE : sans lui, Gitingest "
        "remplace en silence le contenu de certains fichiers"
    )


def test_le_controle_du_defaut_est_une_commande_et_non_une_intention():
    for chemin in (FICHE_AHF, MESURES):
        plat = _plat(chemin)
        assert 'grep -c "Error reading file with"' in plat, (
            f"{chemin.name} : le controle doit etre la COMMANDE qui mesure le "
            "defaut, pas une phrase qui le decrit"
        )


def test_le_compte_annonce_est_identique_des_deux_cotes_et_c_est_dit():
    """Le fait central : rien ne distingue les deux ingestions sans le grep."""
    plat = _plat(MESURES)
    assert "Le compte annoncé est identique des deux côtés" in plat


# --------------------------------------------------------------------------
# C3 : les chiffres du defaut, dans la table des mesures
# --------------------------------------------------------------------------

def test_le_defaut_cp1252_est_chiffre_sur_les_deux_depots():
    plat = _plat(MESURES)
    # ai-hedge-fund : 136 fichiers annonces, 6 erreurs sans, 0 avec
    assert "| `ai-hedge-fund` | 136 | 136 | **6** | 0 |" in plat
    # FinRobot : 649 annonces, 111 erreurs sans, 0 avec
    assert "| `FinRobot` | 649 | 649 | **111** | 0 |" in plat


def test_le_volume_perdu_par_finrobot_est_chiffre():
    plat = _plat(FICHE_FR)
    assert "5 001 028" in plat and "8 186 700" in plat, (
        "les octets des deux ingestions doivent etre servis : c'est la mesure "
        "du volume perdu, 58 % du contenu"
    )
    assert "111" in plat


def test_le_defaut_est_compte_sur_QUATRE_depots_sur_quatre():
    """La portee de la lecon de R93 se MESURE, elle ne se suppose pas."""
    plat = _plat(MESURES)
    assert "Quatre dépôts sur quatre" in plat
    assert "pyvar" in plat and "claude-equity-research" in plat, (
        "les deux depots de R93 doivent etre nommes : c'est ce qui fait de "
        "quatre-sur-quatre une mesure et non une impression"
    )


# --------------------------------------------------------------------------
# C2 : la porte du verdict, et la contradiction interne de FinRobot
# --------------------------------------------------------------------------

def test_l_interdiction_de_s_abstenir_est_citee_mot_pour_mot():
    """Le motif exact qui ecarte FinRobot. Sans la citation, c'est une opinion."""
    plat = _plat(FICHE_FR)
    assert "Never refuse to call" in plat
    assert 'There is no "review" / "abstain" option' in plat


def test_la_contradiction_interne_de_finrobot_est_nommee():
    plat = _plat(FICHE_FR)
    assert "there is no lower bound" in plat, (
        "l'agent taureau a le droit de rendre une liste vide : c'est la moitie "
        "de la contradiction"
    )
    assert "n'a pas le droit de s'abstenir" in plat


def test_le_contrat_d_abstention_de_ahf_est_cite_mot_pour_mot():
    plat = _plat(FICHE_AHF)
    assert "a broken snapshot must never" in plat
    assert "metadata.abstained=True" in plat


def test_la_table_de_c2_oppose_les_deux_depots_sur_l_abstention():
    plat = _plat(MESURES)
    assert "L'abstention est-elle permise ?" in plat
    assert "**OUI, de première classe**" in plat
    assert "**NON, interdite**" in plat


# --------------------------------------------------------------------------
# Les portes, les notes, et la regle qui les separe
# --------------------------------------------------------------------------

def test_les_deux_notes_sont_identiques_et_les_decisions_opposees():
    plat = _plat(MESURES)
    assert "| `virattt/ai-hedge-fund` | **15 / 20** |" in plat
    assert "| `AI4Finance-Foundation/FinRobot` | **15 / 20** |" in plat
    assert "**RETENU — structure seulement**" in plat
    assert "**ÉCARTÉ**" in plat


def test_la_regle_qui_separe_la_note_de_la_decision_est_ecrite():
    plat = _plat(MESURES)
    assert "une note mesure l'intérêt, les portes décident" in plat


def test_finrobot_est_ecarte_malgre_la_MEILLEURE_porte_a_des_deux():
    """Le point contre-intuitif du lot : la porte A de l'ecarte est l'ouverte."""
    plat = _plat(MESURES)
    assert "FinRobot a la meilleure porte A des deux" in plat
    plat_fiche = _plat(FICHE_FR)
    assert "yfinance" in plat_fiche and "edgartools" in plat_fiche


def test_la_dependance_payante_de_ahf_est_citee_mot_pour_mot():
    plat = _plat(FICHE_AHF)
    assert "Pay Financial Datasets" in plat and "per call" in plat, (
        "la doctrine de Daoudi impose de signaler toute dependance a un service "
        "payant ; ici elle est ecrite dans le pyproject.toml du depot"
    )


# --------------------------------------------------------------------------
# La regle de decision ecrite AVANT la mesure, et ce qu'elle a change
# --------------------------------------------------------------------------

def test_l_ecart_entre_le_schema_et_le_code_est_chiffre():
    """La regle « le code tranche » a mordu : elle doit porter sa mesure."""
    for chemin in (FICHE_FR, MESURES):
        plat = _plat(chemin)
        assert "47 fois" in plat, f"{chemin.name} : le compte des `judge` manque"
        assert "zéro" in plat and "schéma" in plat


def test_la_peremption_du_schema_de_finrobot_est_datee():
    plat = _plat(FICHE_FR)
    assert "2026-11-03" in plat
    assert "2026-12-24" in plat, "la date du dernier commit doit etre a cote"
    assert "sept semaines" in plat


def test_le_schema_de_ahf_est_credite_du_commit_qui_a_ete_LU():
    """Un schema produit depuis le commit lu est verifiable ; les autres, non."""
    plat = _plat(FICHE_AHF)
    assert "4b9a91e" in plat
    assert "le même que celui lu ici" in plat


# --------------------------------------------------------------------------
# Les quatre interdits, et l'aveu
# --------------------------------------------------------------------------

def test_le_lot_dit_ce_qu_il_refuse_de_reprendre():
    plat = _plat(MESURES)
    assert "une formule publiée se transcrit, du code ne se recopie pas" in plat \
        or "Et refuse" in plat
    assert "un verdict d'achat" in plat


def test_aucune_note_existante_n_a_ete_revisee():
    plat = _plat(MESURES)
    assert "Aucune des quatre notes de R93 n'a été retouchée" in plat


def test_le_protocole_avoue_s_etre_trompe_sur_le_nom_de_ses_portes():
    """Le defaut du lot est ecrit, pas efface. C'est la regle du chantier."""
    plat = _plat(MESURES)
    assert "le protocole s'est trompé sur le nom de ses propres portes" in plat
    assert "une contrainte citée n'est pas une contrainte mesurée" in plat


def test_les_trois_criteres_ont_ete_poses_avant_toute_lecture():
    plat = _plat(MESURES)
    assert "888a2b4d" in plat, (
        "le commit du protocole doit etre nomme : c'est la seule preuve que les "
        "predictions precedent la mesure"
    )
