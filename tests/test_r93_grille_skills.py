"""R93 : la grille sur 20 sur les quatre collections, et le défaut de l'outil.

Protocole poussé AVANT toute lecture : `docs/phase0/r93-grille-skills-communaute.md`.
Aucun code des dépôts ingérés n'est exécuté, ici ni ailleurs : ce fichier ne lit
que nos propres documents.
"""

from __future__ import annotations

from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
VEILLE = RACINE / "docs" / "parallele" / "veille"
MESURES = RACINE / "docs" / "phase0" / "r93-grille-skills-communaute.md"

def _plat(chemin: Path) -> str:
    """Le texte sur une seule ligne.

    La prose de ce dépôt est coupée à 80 colonnes : toute phrase un peu longue
    traverse un retour à la ligne, et un `in` tout simple ne la trouve pas. Deux
    de ces tests sont tombés là-dessus avant d'être écrits ainsi.
    """
    return " ".join(chemin.read_text(encoding="utf-8").split())

#: Les quatre dépôts que l'onglet Veille nomme, et le verdict de chacun.
CANDIDATS = {
    "P13-claude-trading-skills.md": "RETENU (17/20)",
    "P13-finance-skills.md": "RETENU (16/20)",
    "P13-pyvar.md": "RETENU (14/20)",
    "P13-claude-equity-research.md": "ÉCARTÉ (porte B fermée)",
}


def test_les_QUATRE_candidats_ont_leur_fiche_et_leur_verdict() -> None:
    """Écarté compte autant que retenu : la raison est écrite dans les deux cas."""
    for nom, verdict in CANDIDATS.items():
        titre = (VEILLE / nom).read_text(encoding="utf-8").splitlines()[0]
        assert verdict in titre, f"{nom} : {titre!r}"


def test_les_QUATRE_fiches_portent_les_TROIS_outils_de_la_doctrine() -> None:
    """C'est le trou que R93 a comblé : deux fiches sur quatre n'avaient jamais vu
    Gitingest, le premier des trois. Elles avaient lu fichier par fichier, ce qui
    est légitime mais n'est pas la même lecture.
    """
    for nom in CANDIDATS:
        texte = (VEILLE / nom).read_text(encoding="utf-8").lower()
        for outil in ("gitingest", "gitdiagram", "gh api"):
            assert outil in texte, f"{nom} : {outil} absent"


def test_les_deux_fiches_completees_NOMMENT_leur_commit_lu() -> None:
    """Un dépôt se relit ; une ingestion sans son commit ne se rejoue pas."""
    for nom, commit in (
        ("P13-pyvar.md", "1329fa847f74b4c0fd7a1cbf3b0975edd4306dd6"),
        ("P13-claude-equity-research.md", "79543f4670087041fa4a2480f9805f377c0e3c41"),
    ):
        assert commit in (VEILLE / nom).read_text(encoding="utf-8")


def test_les_deux_verdicts_n_ont_PAS_bouge_apres_la_lecture_entiere() -> None:
    """C1. Aucune note n'est révisée pour justifier le lot : rejouer la grille avec
    plus d'indulgence serait pire que ne pas la rejouer.
    """
    for nom in ("P13-pyvar.md", "P13-claude-equity-research.md"):
        assert "Le verdict ne bouge pas" in _plat(VEILLE / nom), nom


def test_la_PREDICTION_C2_est_ECRITE_comme_REFUTEE() -> None:
    """Je prédisais qu'une lecture entière trouverait ce que la lecture fichier par
    fichier avait manqué. Elle n'a rien trouvé de tel, et c'est la bonne nouvelle
    du lot : les deux fiches étaient exhaustives.
    """
    texte = MESURES.read_text(encoding="utf-8")
    assert "| **C2** | au moins un dépôt porte quelque chose que sa fiche ne nomme pas | **RÉFUTÉE** |" in texte
    assert "La prédiction est réfutée dans son propre terme" in _plat(MESURES)


def test_le_DEFAUT_DE_L_OUTIL_est_mesure_des_DEUX_cotes() -> None:
    """Le rendement réel du lot. Sans `PYTHONUTF8=1`, Gitingest annonce ses
    fichiers lus et remplace le contenu de certains par un message d'erreur
    cp1252 — sur `pyvar`, douze skills au lieu de treize ; sur
    `claude-equity-research`, **le README** et `docs/installation.md`.

    Un chiffre sans sa mesure n'est pas une mesure : les deux colonnes du tableau
    doivent y être, pas seulement la bonne.
    """
    texte = MESURES.read_text(encoding="utf-8")
    for mesure in (
        "| `pyvar` — skills comptés au frontmatter | **12** | **13** |",
        "| `claude-equity-research` — jetons annoncés | 27,7k | **32,2k** |",
        "Error reading file with 'cp1252'",
        "FILE: README.md",
        "docs/installation.md",
    ):
        assert mesure in texte, mesure


def test_la_COMMANDE_corrigee_et_son_CONTROLE_sont_ecrits() -> None:
    """Une variable posée ne prouve rien : sans le contrôle, rien ne distingue une
    ingestion complète d'une ingestion amputée — même compte de fichiers, nombre
    de jetons crédible.
    """
    texte = MESURES.read_text(encoding="utf-8")
    assert "PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest" in texte
    assert 'grep -c "Error reading file with"' in texte
    assert "doit rendre 0" in texte
    # Et la COMMANDE corrigée doit être dans les deux fiches relues : c'est là
    # qu'on la recopiera. **Un défi a mis cette garde à zéro** : elle cherchait
    # `PYTHONUTF8=1` n'importe où, et la variable est aussi NOMMÉE dans la prose
    # de chaque fiche — la retirer de la commande passait donc inaperçu. On
    # épingle la ligne entière, qui est ce qui se recopie.
    commande = "PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest"
    for nom in ("P13-pyvar.md", "P13-claude-equity-research.md"):
        assert commande in _plat(VEILLE / nom), nom


def test_la_LICENCE_de_chaque_candidat_est_NOMMEE() -> None:
    """La doctrine l'exige sans condition : licence absente = tous droits réservés,
    idée seulement ; AGPL = idée seulement.
    """
    for nom, licence in (
        ("P13-pyvar.md", "Apache-2.0"),
        ("P13-claude-equity-research.md", "MIT"),
        ("P13-claude-trading-skills.md", "MIT"),
        ("P13-finance-skills.md", "MIT"),
    ):
        assert licence in (VEILLE / nom).read_text(encoding="utf-8"), nom

    # ET dans le TABLEAU du document de mesures, qui est l'endroit où la doctrine
    # exige le signalement. **Un défi a mis cette garde à zéro** : elle ne lisait
    # que les fiches, donc effacer la licence du tableau passait inaperçu.
    mesures = _plat(MESURES)
    for ligne in (
        "| `pyvar` | **Apache-2.0** | oui | non | non |",
        "| `claude-equity-research` | **MIT** | oui | non | **non** |",
    ):
        assert ligne in mesures, ligne


def test_l_ABSENCE_de_produit_payant_cache_est_AFFIRMEE_et_SOURCEE() -> None:
    """« Rien à signaler » n'est une information que si on sait sur quoi elle porte
    — et il a fallu récupérer le README pour pouvoir l'écrire.
    """
    mesures = _plat(MESURES)
    assert "No API keys needed" in mesures
    assert "Paid subscription required" in mesures
    assert "Rien à signaler" in mesures
    # L'affirmation vit AUSSI dans la fiche, qui est ce qu'on relira pour décider.
    assert "Aucun produit payant caché" in _plat(VEILLE / "P13-claude-equity-research.md")


def test_AUCUN_code_ingere_n_est_execute_ni_recopie_ni_installe() -> None:
    """Les quatre interdits du lot, écrits là où on les relira."""
    texte = MESURES.read_text(encoding="utf-8")
    for promesse in (
        "Aucun code d'un dépôt ingéré n'exécuté",
        "Aucun code recopié",
        "Aucun skill installé",
        "Aucune note révisée",
    ):
        assert promesse in texte, promesse
