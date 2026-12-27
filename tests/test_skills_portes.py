"""R94 : ce que la decision sur les deux skills affirme du depot doit rester vrai.

Un document de decision qui nomme des outils se perime en silence le jour ou l'un
d'eux change de nom ou disparait : il continue de se lire comme une mesure. Ce
fichier relit la PARTIE VERIFIABLE de `docs/skills-portes.md`.

CE QU'IL NE PEUT PAS FAIRE, et c'est dit : prouver qu'un besoin declare « non
servi » le reste. Chercher l'ABSENCE d'une famille de calendrier dans le code n'a
pas de forme fiable -- c'est exactement le balayage par mots-cles qui a rendu 89
puis 81 aux deux lots precedents. L'ajout d'une famille d'agenda est en revanche
attrape par le compteur de familles.
"""

import asyncio
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
DECISION = RACINE / "docs" / "skills-portes.md"
MESURES = RACINE / "docs" / "phase0" / "r94-deux-skills-portes.md"

#: Les outils que la decision nomme comme SERVANT un besoin du skill.
OUTILS_NOMMES_SERVIS = (
    "agenda", "watchlist_calendar", "macro_fomc_meetings", "macro_calendar",
    "ticker_earnings_calendar", "ticker_event_study",
)

#: Les six familles de l'agenda au 2026-12-27. Trois recouvrent le skill, trois non.
FAMILLES_AGENDA = ("macro", "fomc", "resultats", "dividendes", "introductions", "divisions")


def _plat(p: Path) -> str:
    return " ".join(p.read_text(encoding="utf-8").split())


def _outils():
    from app.mcp_server import build_server
    return {t.name for t in asyncio.run(build_server().list_tools())}


@pytest.mark.parametrize("outil", OUTILS_NOMMES_SERVIS)
def test_chaque_outil_nomme_comme_servant_existe_VRAIMENT(outil):
    assert outil in _outils(), (
        f"la décision nomme « {outil} » comme servant un besoin de skill, et cet "
        "outil n'existe plus : remesurer avant de laisser le document le dire"
    )


def test_l_agenda_porte_TOUJOURS_ses_six_familles():
    """Le recouvrement « trois sur six » est le coeur du constat sur catalyst-calendar.

    Une septieme famille changerait le compte, et le document continuerait de dire
    trois.
    """
    # ON LIT LA STRUCTURE, PAS UNE CHAINE DANS LE FICHIER. Un defi a renomme la
    # famille « introductions » dans le dictionnaire SANS faire tomber ce test :
    # la chaine subsistait ailleurs dans le module. Un test qui cherche un mot
    # dans un source teste la redaction ; celui-ci teste le registre.
    from app.services.agenda import FAMILIES
    assert tuple(FAMILIES) == FAMILLES_AGENDA, (
        f"les familles de l'agenda ont changé : {tuple(FAMILIES)} — le constat "
        "« trois sur six » de la décision doit être remesuré"
    )


def test_l_heure_de_publication_des_resultats_est_TOUJOURS_absente():
    """C'est le seul « non servi » que le code sait prouver.

    Le jour ou une heure est servie, ce test tombe et oblige a corriger la table
    des dix-neuf besoins au lieu de la laisser mentir.
    """
    chemins = (RACINE / "app" / "services" / "earnings_routes.py",
               RACINE / "app" / "services" / "watchlist_calendar.py")
    for p in chemins:
        src = p.read_text(encoding="utf-8")
        for champ in ('"time"', '"hour"', '"before_market"', '"after_market"'):
            assert champ not in src, (
                f"{p.name} sert désormais {champ} : la table des besoins de "
                "`catalyst-calendar` annonce l'heure comme absente"
            )


def test_le_registre_d_affirmations_du_comite_existe_TOUJOURS():
    """Toute la decision sur thesis-tracker repose sur lui.

    S'il disparaissait, « on n'en reprend rien » deviendrait faux et le skill
    redeviendrait un candidat.
    """
    claims = RACINE / "app" / "services" / "committee_claims.py"
    scoring = RACINE / "app" / "services" / "committee_scoring.py"
    assert claims.exists() and scoring.exists()
    t = _plat(claims)
    assert "falsifiable" in t, (
        "committee_claims n'impose plus explicitement la falsifiabilité : la "
        "décision « thesis-tracker est déjà fait, et mieux » doit être rejouée"
    )
    assert "ajout seul" in t, "l'écriture en ajout seul n'est plus affirmée"
    assert 'COUNTED_STATE = "frozen"' in scoring.read_text(encoding="utf-8"), (
        "le solde ne compte plus le seul état figé : la comparaison avec le "
        "scorecard du skill ne tient plus"
    )


def test_la_decision_porte_l_attribution_et_la_licence():
    """Apache-2.0 : la reprise est autorisee AVEC attribution."""
    t = _plat(DECISION)
    assert "anthropics/financial-services" in t
    assert "Apache-2.0" in t
    assert "Aucune ligne de code n'a été reprise" in t


def test_la_decision_dit_les_deux_verdicts_et_les_assume():
    t = _plat(DECISION)
    assert "méthode reprise en partie" in t, "le verdict sur catalyst-calendar manque"
    assert "rien à reprendre" in t, "le verdict sur thesis-tracker manque"
    assert "3 besoins servis sur 19" in t, "le périmètre réduit n'est pas chiffré"


def test_les_mesures_consignent_que_les_DEUX_predictions_sont_FAUSSES():
    """Le lot a eu tort deux fois, en sens opposes : ca ne se tait pas."""
    t = _plat(MESURES)
    assert "MES DEUX PRÉDICTIONS SONT FAUSSES" in t
    assert "jugé les deux skills sur leur TITRE" in t, (
        "la cause commune des deux erreurs doit être écrite, pas seulement les erreurs"
    )


def test_le_troisieme_bareme_de_conviction_est_nomme():
    """High/Medium/Low apres 0-100 et notre 1 a 5 : trois echelles en trois lots."""
    for p in (DECISION, MESURES):
        t = _plat(p)
        assert "High / Medium / Low" in t or "High/Medium/Low" in t, (
            f"{p.name} : le barème du skill n'est pas nommé"
        )
    assert "1 à 5" in _plat(DECISION), "l'échelle du dépôt n'est pas rappelée"
