"""R97 : la matrice poste x outil, et l'arithmetique qui la date.

La matrice vit dans un artefact que le pilote ne lit pas (#1096) : elle est
transcrite dans docs/postes/matrice-poste-outil.json. Ces tests verrouillent
ce que la Phase 0 affirme du COUPLE transcription / code, et surtout ils
rendent visible le jour ou la transcription se perime a son tour.
"""

import asyncio
import json
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MATRICE = RACINE / "docs" / "postes" / "matrice-poste-outil.json"
MESURES = RACINE / "docs" / "phase0" / "r97-matrice-poste-outil.md"

#: Les douze outils que l'artefact attribue a un poste par un ENCART « en prod »
#: et jamais dans un tableau de cadence. Releve a l'oeil, assume comme tel dans
#: les limites de la Phase 0 -- mais l'arithmetique ci-dessous le recoupe.
ATTRIBUES_PAR_ENCART = frozenset({
    "fund_book", "fund_proposals", "fund_scorecard", "fund_committee",
    "fund_committee_scores", "portfolio_sizing", "portfolio_order_ticket",
    "exclusions_check", "exclusions_list", "exclusions_sources", "tickers_batch",
    "macro_regime_stress",
})

#: Le compte d'outils que l'artefact affiche lui-meme, a sa date du 15/11/2026.
OUTILS_A_LA_DATE_DE_L_ARTEFACT = 93


def _matrice() -> dict:
    return json.loads(MATRICE.read_text(encoding="utf-8"))


def _outils_enregistres() -> set[str]:
    from app.mcp_server import build_server
    return {t.name for t in asyncio.run(build_server().list_tools())}


def _lus_par_cadence(m: dict) -> set[str]:
    return {o for p in m["postes"].values() for c in p["cadences"].values() for o in c}


def test_la_matrice_porte_SEIZE_postes_et_la_repartition_annoncee():
    """1 + 7 + 3 + 5, exactement ce que la boite de faits de l'artefact annonce."""
    postes = _matrice()["postes"]
    assert len(postes) == 16, f"{len(postes)} postes transcrits, l'artefact en annonce 16"
    compte: dict[str, int] = {}
    for p in postes.values():
        compte[p["office"]] = compte.get(p["office"], 0) + 1
    assert compte == {"gestion": 1, "front": 7, "middle": 3, "back": 5}, compte


def test_aucun_outil_de_la_matrice_n_a_DISPARU_du_serveur():
    """Zero fantome a la mesure. Un outil retire sans que la matrice suive le dirait.

    C'est le sens le plus utile de ce fichier : il ne verifie pas que la matrice
    est a jour -- elle ne l'est pas -- mais qu'elle ne nomme rien d'INEXISTANT.
    """
    nommes = _lus_par_cadence(_matrice()) | ATTRIBUES_PAR_ENCART
    fantomes = sorted(nommes - _outils_enregistres())
    assert not fantomes, (
        f"la matrice nomme {len(fantomes)} outil(s) que list_tools() ne rend plus : "
        f"{fantomes} — un outil renommé ou retiré, et la feuille d'équipe le dit encore"
    )


def test_les_douze_outils_d_encart_sont_TOUS_absents_des_cadences():
    """Si l'un entre dans une cadence, la demonstration arithmetique change."""
    cadences = _lus_par_cadence(_matrice())
    entres = sorted(ATTRIBUES_PAR_ENCART & cadences)
    assert not entres, (
        f"{entres} est passé d'un encart à une cadence : le compte de 81 nommés et "
        "l'égalité 81 + 12 = 93 de la Phase 0 doivent être remesurés"
    )


def test_l_ARITHMETIQUE_qui_date_l_artefact_tient_toujours():
    """81 nommes + 12 d'encart = 93, et 146 - 93 = les orphelins sans mention.

    Ce test tombe des qu'un outil est ajoute au serveur SANS entrer dans la
    matrice -- et c'est exactement ce qu'on veut voir, parce que c'est le defaut
    que le lot a mesure : un inventaire qui cesse d'etre vrai sans que personne
    n'ecrive rien de faux.
    """
    outils = _outils_enregistres()
    cadences = _lus_par_cadence(_matrice())
    couverts_a_l_epoque = len(cadences) + len(ATTRIBUES_PAR_ENCART)
    assert couverts_a_l_epoque == OUTILS_A_LA_DATE_DE_L_ARTEFACT, (
        f"{len(cadences)} nommés en cadence + {len(ATTRIBUES_PAR_ENCART)} en encart "
        f"= {couverts_a_l_epoque}, et l'artefact affichait "
        f"{OUTILS_A_LA_DATE_DE_L_ARTEFACT} : l'égalité qui DATE l'artefact est rompue, "
        "donc la conclusion « à sa date il couvrait tout » doit être rejouée"
    )
    sans_mention = outils - cadences - ATTRIBUES_PAR_ENCART
    assert len(sans_mention) == len(outils) - OUTILS_A_LA_DATE_DE_L_ARTEFACT, (
        f"{len(sans_mention)} orphelins sans mention pour "
        f"{len(outils)} - {OUTILS_A_LA_DATE_DE_L_ARTEFACT} = "
        f"{len(outils) - OUTILS_A_LA_DATE_DE_L_ARTEFACT} outils postérieurs : les deux "
        "ne coïncident plus, donc un outil ANTÉRIEUR à l'artefact est sorti de la "
        "matrice, ou un outil a été retiré du serveur"
    )


def test_un_SEUL_poste_n_a_aucun_outil_et_il_se_definit_par_reference():
    """Le controleur des rapports rejoue « les outils cites ». Pas un trou : une definition."""
    m = _matrice()
    vides = [n for n, p in m["postes"].items()
             if not {o for c in p["cadences"].values() for o in c}]
    assert vides == ["bo-controleur-rapports"], vides
    assert "outils_par_reference" in m["postes"]["bo-controleur-rapports"], (
        "le poste sans outil doit porter la raison écrite de son absence"
    )


def test_le_SEUL_parametre_de_filtre_de_la_matrice_est_celui_du_data_officer():
    """La colonne « filtres » demandee par la ligne est quasi vide, et ca se verrouille."""
    postes = _matrice()["postes"]
    avec = {n: p["filtres"] for n, p in postes.items() if p.get("filtres")}
    assert list(avec) == ["bo-data-officer"], (
        f"les postes portant un filtre sont {list(avec)} : la Phase 0 affirme qu'il "
        "n'y en a qu'un, à remesurer si la matrice s'est enrichie"
    )
    assert avec["bo-data-officer"] == {"health": "deep=true"}


def test_la_transcription_NOMME_sa_source_et_la_raison_de_son_existence():
    s = " ".join(_matrice()["_source"].split())
    assert "Équipe du fonds FinTerminal" in s
    assert "1794760160-befa" in s, "la version de l'artefact doit être citée"
    assert "#1096" in s, (
        "la raison d'être du fichier — le pilote ne lit pas les artefacts — doit y être"
    )


def test_les_mesures_consignent_les_deux_refutations_ET_l_arithmetique():
    t = " ".join(MESURES.read_text(encoding="utf-8").split())
    assert "C1 — RÉFUTÉE : la matrice existe" in t
    assert "44,5 %, pas « plus de la moitié »" in t, (
        "C2 est fausse de cinq points et demi : la Phase 0 doit le dire, pas l'arrondir"
    )
    assert "l'artefact couvrait la TOTALITÉ de ses 93 outils" in t
    assert "il est PÉRIMÉ" in t, (
        "la distinction faux / périmé est la conclusion du lot"
    )
    assert "n'est pas exécutable" in t, (
        "le trou des paramètres de filtre doit être écrit"
    )
    assert "les y rattacher serait une décision, et elle n'est pas dans ce lot" in t
