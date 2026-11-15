"""Une source muette ne doit pas rougir le job pour toujours — mais une liste
SERVIE qui vieillit doit le rougir.

Défaut mesuré le 2026-11-14 : l'OHCHR a répondu **403**, le job est sorti en 1 et
`cron-exclusions` est resté **rouge** alors que trois listes avaient été
réécrites le même jour et que l'OHCHR servait toujours la sienne. Un code non nul
permanent est exactement l'alarme que `scripts/check_schedules.py` nomme
destructrice de toutes les autres — et c'est pour cette raison que l'arriéré
amont y sort déjà en code 0.

Ce fichier verrouille la règle dans les DEUX sens : le silence tolérable ne
rougit pas, et la liste périmée rougit. Sans la seconde moitié, on aurait
remplacé une alarme toujours allumée par une alarme jamais allumée.
"""

from __future__ import annotations

from app.services.exclusion_ingest import (
    OUTCOME_REFUSED,
    OUTCOME_UNCHANGED,
    OUTCOME_UNREACHABLE,
    OUTCOME_WRITTEN,
)
from scripts.refresh_exclusions import verdict

SEUIL = 10


def _muette(age: int | None) -> dict[str, object]:
    return {"outcome": OUTCOME_UNREACHABLE, "served_age_days": age}


def test_une_source_REFUSEE_rougit_toujours():
    """Format changé : plus personne ne sait ce qu'on sert. Jamais toléré."""
    refusees, perimees, fraiches = verdict({"klp": {"outcome": OUTCOME_REFUSED}}, SEUIL)
    assert refusees == ["klp"]
    assert perimees == []
    assert fraiches == []


def test_une_source_muette_dont_la_liste_est_FRAICHE_ne_rougit_pas():
    refusees, perimees, fraiches = verdict({"ohchr": _muette(7)}, SEUIL)
    assert fraiches == ["ohchr"]
    assert refusees == []
    assert perimees == []


def test_au_seuil_EXACT_la_source_reste_fraiche():
    """Le seuil est un maximum toléré, pas une borne déjà franchie."""
    _, perimees, fraiches = verdict({"ohchr": _muette(SEUIL)}, SEUIL)
    assert fraiches == ["ohchr"]
    assert perimees == []


def test_une_source_muette_dont_la_liste_a_VIEILLI_rougit():
    """Une liste périmée AUTORISE ce qu'elle devrait exclure."""
    _, perimees, fraiches = verdict({"ohchr": _muette(SEUIL + 1)}, SEUIL)
    assert perimees == ["ohchr"]
    assert fraiches == []


def test_une_source_muette_qui_n_a_JAMAIS_rien_ecrit_rougit_tout_de_suite():
    """`None` n'est pas « récent » : on ne sert rien du tout, c'est le pire cas."""
    _, perimees, fraiches = verdict({"ohchr": _muette(None)}, SEUIL)
    assert perimees == ["ohchr"]
    assert fraiches == []


def test_une_source_SAINE_n_est_dans_aucune_des_trois_listes():
    sources = {
        "eu_fsf": {"outcome": OUTCOME_WRITTEN},
        "klp": {"outcome": OUTCOME_UNCHANGED},
    }
    assert verdict(sources, SEUIL) == ([], [], [])


def test_le_cas_REEL_du_2026_11_14_ne_rougit_plus():
    """Le passage exact qui a mis le service au rouge, rejoué.

    Trois listes réécrites (ONU CS, UE, FCDO), trois inchangées, et l'OHCHR
    muette avec une liste du 2026-11-08, soit six jours.
    """
    sources = {
        "afsc": {"outcome": OUTCOME_UNCHANGED},
        "ohchr": _muette(6),
        "klp": {"outcome": OUTCOME_UNCHANGED},
        "ofac_ns_cmic": {"outcome": OUTCOME_UNCHANGED},
        "un_sc": {"outcome": OUTCOME_WRITTEN},
        "eu_fsf": {"outcome": OUTCOME_WRITTEN},
        "uk_fcdo": {"outcome": OUTCOME_WRITTEN},
    }
    refusees, perimees, fraiches = verdict(sources, SEUIL)
    assert refusees == []
    assert perimees == []
    assert fraiches == ["ohchr"]


def test_une_refusee_et_une_muette_fraiche_rougissent_quand_meme():
    """La tolérance accordée à la muette n'absout pas la refusée."""
    sources = {"ohchr": _muette(1), "klp": {"outcome": OUTCOME_REFUSED}}
    refusees, perimees, fraiches = verdict(sources, SEUIL)
    assert refusees == ["klp"]
    assert fraiches == ["ohchr"]
    assert perimees == []
