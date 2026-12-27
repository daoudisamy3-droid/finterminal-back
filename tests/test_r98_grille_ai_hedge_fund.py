"""R98 — ce que la relecture du 27/12 a mesure, et les DEUX erreurs du lot.

Ce fichier ne teste pas du code : il verrouille des MESURES, et surtout deux
aveux. Un lot qui s'est trompe et dont l'aveu peut etre efface sans qu'un test
tombe n'a rien appris -- c'est le defaut meme que ce lot documente.

La prose du depot est coupee a 80 colonnes : toute phrase un peu longue traverse
un retour a la ligne. D'ou `_plat`, deja necessaire en R93.
"""

from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
MESURES = RACINE / "docs" / "phase0" / "r98-grille-ai-hedge-fund.md"
VEILLE = RACINE / "docs" / "parallele" / "veille"
FICHE_AHF = VEILLE / "P8-ai-hedge-fund.md"
FICHE_FR = VEILLE / "P8-FinRobot.md"


def _plat(chemin: Path) -> str:
    """Le texte sur une seule ligne, pour qu'un `in` traverse les coupures."""
    return " ".join(chemin.read_text(encoding="utf-8").split())


# --------------------------------------------------------------------------
# LE DEFAUT CENTRAL DU LOT : les fiches existaient deja
# --------------------------------------------------------------------------

def test_le_lot_n_a_PAS_cree_de_fiche_en_doublon():
    """Le coeur de l'affaire : une seule fiche par depot, celle du 15/12.

    R98 en avait ecrit deux de plus sous le prefixe P13. Elles ont ete
    supprimees et leurs apports verses en post-scriptum. Ce test interdit
    qu'elles reviennent -- par ce nom-la ou par un autre prefixe.
    """
    noms = {p.name.lower() for p in VEILLE.glob("*.md")}
    doublons = {n for n in noms
                if ("ai-hedge-fund" in n or "finrobot" in n)
                and not n.startswith("p8-")}
    assert not doublons, (
        f"fiche(s) en doublon des fiches P8 du 15/12 : {sorted(doublons)}"
    )


def test_les_deux_fiches_du_15_12_sont_la_avec_leur_note():
    plat_a, plat_f = _plat(FICHE_AHF), _plat(FICHE_FR)
    assert "retenu (18/20)" in plat_a
    assert "retenu (17/20)" in plat_f
    assert "15/12/2026" in plat_a and "15/12/2026" in plat_f


def test_le_document_de_mesures_avoue_que_les_fiches_existaient():
    plat = _plat(MESURES)
    assert "LES DEUX FICHES EXISTAIENT DÉJÀ" in plat
    assert "jamais mesurés" in plat, "la phrase fausse de la file doit etre citee"
    assert "C'était faux" in plat


def test_l_aveu_nomme_le_lot_qui_avait_DEJA_trouve_ce_defaut():
    """Repeter un defaut qu'on vient de documenter est l'information utile."""
    plat = _plat(MESURES)
    assert "R93" in plat
    assert "au lot suivant" in plat


def test_la_lecon_est_qu_une_lecon_ecrite_n_est_pas_un_controle():
    plat = _plat(MESURES)
    assert "une leçon écrite ne protège de rien tant qu'elle n'est pas un contrôle" in plat
    assert "lister `docs/parallele/veille/`" in plat, (
        "la garde qui manque doit etre NOMMEE, sinon l'aveu ne sert a rien"
    )


@pytest.mark.parametrize("fiche", [FICHE_AHF, FICHE_FR])
def test_chaque_fiche_porte_le_post_scriptum_date(fiche):
    plat = _plat(fiche)
    assert "Relecture du 2026-12-27 (R98)" in plat


def test_aucune_note_n_a_ete_revisee():
    plat = _plat(MESURES)
    assert "Aucune note n'a été révisée" in plat
    plat_f = _plat(FICHE_FR)
    assert "ne sont pas\nrévisés" in FICHE_FR.read_text(encoding="utf-8") \
        or "ne sont pas révisés" in plat_f


# --------------------------------------------------------------------------
# LA SECONDE ERREUR : la porte B, et pourquoi la fiche du 15/12 avait raison
# --------------------------------------------------------------------------

def test_l_erreur_sur_la_porte_b_est_ecrite_et_non_effacee():
    plat = _plat(MESURES)
    assert "LA PORTE B DE FINROBOT, OÙ LE LOT S'EST TROMPÉ SUR LE FOND" in plat
    assert "Le raisonnement est faux" in plat


def test_la_regle_qui_corrige_l_erreur_est_enoncee():
    """Sans cette phrase, l'aveu n'apprend rien a la prochaine fiche."""
    for chemin in (MESURES, FICHE_FR):
        plat = _plat(chemin)
        assert "la case qu'on sert" in plat.lower(), (
            f"{chemin.name} : la porte B juge l'adequation A LA CASE, pas la "
            "nature du produit fini du depot"
        )


def test_la_citation_du_15_12_qui_avait_raison_est_reprise():
    for chemin in (MESURES, FICHE_FR):
        plat = _plat(chemin)
        assert "sert de contre-exemple nommé" in plat


def test_le_precedent_mal_invoque_est_nomme_et_distingue():
    plat = _plat(MESURES)
    assert "claude-equity-research" in plat
    assert "le verdict" in plat and "la chose à reprendre" in plat


def test_la_contradiction_interne_de_finrobot_reste_nommee():
    """Le seul apport de R98 sur ce point : une formulation, pas un verdict."""
    plat = _plat(FICHE_FR)
    assert "Never refuse to call" in plat
    assert 'There is no "review" / "abstain" option' in plat
    assert "there is no lower bound" in plat


# --------------------------------------------------------------------------
# L'APPORT REEL : le defaut d'ingestion, et ses DEUX marqueurs distincts
# --------------------------------------------------------------------------

def test_la_commande_d_ingestion_porte_le_drapeau_mesure():
    plat = _plat(FICHE_AHF)
    assert "PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest" in plat, (
        "la commande entiere doit etre epinglee : la seule VARIABLE est aussi "
        "citee dans la prose, donc une garde qui la cherche ne prouve rien"
    )


def test_le_controle_du_defaut_est_une_commande_et_non_une_intention():
    for chemin in (FICHE_AHF, FICHE_FR, MESURES):
        plat = _plat(chemin)
        assert 'grep -c "Error reading file with"' in plat, (
            f"{chemin.name} : le controle doit etre la COMMANDE qui mesure"
        )


def test_le_defaut_cp1252_est_chiffre_sur_les_deux_depots():
    plat = _plat(MESURES)
    assert "| `ai-hedge-fund` | 136 | 136 | **6** | 0 |" in plat
    assert "| `FinRobot` | 649 | 649 | **111** | 0 |" in plat


def test_le_compte_annonce_identique_est_la_raison_d_etre_du_controle():
    plat = _plat(MESURES)
    assert "Le compte annoncé est identique des deux côtés" in plat


def test_les_six_fichiers_perdus_sont_NOMMES():
    """Un defaut chiffre sans ses fichiers ne se rejoue pas."""
    plat = _plat(MESURES)
    for f in ("hedge_fund/README.md", "paper_view.py", "test_paper_view.py"):
        assert f in plat, f"fichier perdu non nomme : {f}"
    assert "Un README, une fois de plus" in plat


def test_LE_SECOND_MARQUEUR_DE_GITINGEST_N_EST_PAS_CORRIGE_PAR_LE_DRAPEAU():
    """La nuance qui empeche d'annoncer un correctif plus large qu'il n'est.

    `VISION.md` sort en `[Binary file]` AVEC le drapeau comme SANS. La fiche du
    15/12 l'avait note, et elle avait raison : les deux marqueurs ont des causes
    distinctes.
    """
    for chemin in (MESURES, FICHE_AHF):
        plat = _plat(chemin)
        assert "[Binary file]" in plat
        assert "ne corrige que le second" in plat, (
            f"{chemin.name} : il faut dire que le drapeau ne repare PAS ce cas"
        )
    plat = _plat(FICHE_AHF)
    assert "la fiche du 15/12 avait raison" in plat.lower()


def test_le_defaut_est_compte_sur_QUATRE_depots_sur_quatre():
    plat = _plat(MESURES)
    assert "Quatre dépôts sur quatre" in plat
    assert "pyvar" in plat and "claude-equity-research" in plat


def test_le_git_clone_ne_perd_rien_et_c_est_dit():
    """La fiche du 15/12 a lu par clone : elle n'est donc pas concernee."""
    plat = _plat(FICHE_FR)
    assert "git clone" in plat
    assert "ne perd rien" in plat


# --------------------------------------------------------------------------
# Le schema contre le code, et les deux dependances payantes
# --------------------------------------------------------------------------

def test_l_ecart_entre_le_schema_et_le_code_est_chiffre():
    for chemin in (FICHE_FR, MESURES):
        plat = _plat(chemin)
        assert "47 fois" in plat
        assert "2026-11-03" in plat and "2026-12-24" in plat


def test_le_schema_de_ahf_est_credite_du_commit_INGERE():
    plat = _plat(MESURES)
    assert "4b9a91e" in plat
    assert "le commit même qui a été ingéré" in plat


def test_les_deux_portes_a_sont_opposees_et_mesurees():
    plat = _plat(MESURES)
    assert "Pay Financial Datasets per call" in plat, (
        "la dependance payante a l'appel doit etre citee mot pour mot"
    )
    assert "trousseau" in plat and "optionnel" in plat
    assert "yfinance" in plat and "edgartools" in plat


# --------------------------------------------------------------------------
# Le bilan, et l'anteriorite du protocole
# --------------------------------------------------------------------------

def test_le_bilan_dit_ce_que_le_lot_a_COUTE():
    plat = _plat(MESURES)
    assert "Ce qu'il a coûté" in plat
    assert "deux fiches écrites en doublon" in plat
    assert "un verdict erroné" in plat


def test_la_racine_commune_des_deux_defauts_est_nommee():
    plat = _plat(MESURES)
    assert "une contrainte citée n'est pas une contrainte mesurée" in plat
    assert "R91" in plat and "R93" in plat


def test_les_criteres_ont_ete_poses_avant_toute_lecture():
    plat = _plat(MESURES)
    assert "888a2b4d" in plat, (
        "le commit du protocole doit etre nomme : seule preuve que les "
        "predictions precedent la mesure"
    )


def test_c2_est_classee_juste_sur_le_fait_et_fausse_sur_la_consequence():
    plat = _plat(MESURES)
    assert "Un fait juste et une conséquence fausse" in plat
