"""Journal du portefeuille fictif — la garde de saisie et la règle de non-connaissance du futur.

Logique pure : aucun test de ce fichier n'ouvre de base, ne monte de
mock et ne touche au réseau. C'est la propriété que `app/services/fund_journal.py`
existe pour avoir — un chemin d'écriture dont la garde ne se vérifie qu'en
production est un chemin d'écriture non testé.

**Les dates de séance de ce fichier sont des fixtures**, pas des mesures de
marché : la règle testée est celle de l'horloge et de l'ordre, pas celle d'un
titre particulier. Les deux fuseaux employés (`America/New_York`,
`Europe/Berlin`) sont en revanche les deux SEULS que `_MARKET_CLOSE_LOCAL`
tabule (`app/services/risk.py`), et c'est cette table qui tranche l'heure de
clôture — la réutiliser plutôt que d'en écrire une seconde est l'objet du
test `test_la_regle_d_entree_lit_la_table_de_cloture_du_module_risque`.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

import pytest

from app.services.fund_journal import (
    ACTION_BUY,
    ACTION_EXIT,
    BOOK_CURRENCIES,
    DEFAULT_NOTIONAL_EUR,
    MAX_CONVICTION,
    MIN_CONVICTION,
    STATUS_CLOSED,
    STATUS_OPEN,
    STATUS_PENDING_ENTRY,
    FundJournalError,
    entry_session,
    position_status,
    quantity_for,
    validate_proposal,
)

# --- Fixtures de saisie -----------------------------------------------------

#: Une proposition minimale valide. Les champs obligatoires et RIEN d'autre.
VALID: dict[str, Any] = {
    "symbol": "MPWR",
    "role": "FO · analyste actions",
    "action": ACTION_BUY,
    "conviction": 4.0,
    "horizon_days": 180,
    "thesis": "Marge brute en hausse six trimestres de suite, dette nette négative.",
}

# Les cinq séances d'une semaine ordinaire, plus le lundi suivant.
SESSIONS: list[date] = [
    date(2026, 10, 19),
    date(2026, 10, 20),
    date(2026, 10, 21),
    date(2026, 10, 22),
    date(2026, 10, 23),
    date(2026, 10, 26),
]


# --- La garde de saisie -----------------------------------------------------


def test_une_saisie_minimale_complete_passe_et_prend_les_defauts():
    fields = validate_proposal(VALID)
    assert fields["symbol"] == "MPWR"
    assert fields["action"] == ACTION_BUY
    # Le notionnel est une CONVENTION du livre fictif, pas une donnée : elle a
    # un défaut nommé, et la valeur retenue est écrite dans la ligne pour que
    # changer la convention ne réécrive pas le passé.
    assert fields["notional_eur"] == DEFAULT_NOTIONAL_EUR


def test_le_symbole_est_normalise_en_majuscules():
    assert validate_proposal({**VALID, "symbol": "mpwr"})["symbol"] == "MPWR"


@pytest.mark.parametrize("champ", ["symbol", "role", "action", "thesis"])
def test_un_champ_obligatoire_vide_une_fois_strippe_est_refuse(champ: str):
    """`--role "   "` satisfait argparse et pas la garde. C'est le cas visé.

    Même défaut que `--source "   "` sur `set_halal_status` : une ligne qui
    affirme une proposition sans dire qui la porte ni pourquoi.
    """
    with pytest.raises(FundJournalError):
        validate_proposal({**VALID, champ: "   "})


@pytest.mark.parametrize("champ", ["symbol", "role", "action", "thesis", "conviction"])
def test_un_champ_obligatoire_absent_est_refuse(champ: str):
    incomplet = {k: v for k, v in VALID.items() if k != champ}
    with pytest.raises(FundJournalError):
        validate_proposal(incomplet)


def test_une_action_inconnue_est_refusee():
    with pytest.raises(FundJournalError):
        validate_proposal({**VALID, "action": "SHORT"})


def test_les_deux_seules_actions_sont_acceptees():
    for action in (ACTION_BUY, ACTION_EXIT):
        assert validate_proposal({**VALID, "action": action})["action"] == action


@pytest.mark.parametrize(
    "conviction", [MIN_CONVICTION - 0.01, MAX_CONVICTION + 0.01, 0.0, -3.0, 99.0]
)
def test_une_conviction_hors_bornes_est_refusee(conviction: float):
    """La conviction est le SIGNAL de l'IC : hors échelle, elle fausse un rang.

    Un `0` ou un `99` ne sont pas « une conviction faible » et « une conviction
    forte » : ce sont deux valeurs qui déplacent le coefficient de Spearman du
    poste sans que personne n'ait voulu le dire.
    """
    with pytest.raises(FundJournalError):
        validate_proposal({**VALID, "conviction": conviction})


def test_les_deux_bornes_de_conviction_sont_ACCEPTEES():
    for conviction in (MIN_CONVICTION, MAX_CONVICTION):
        assert validate_proposal({**VALID, "conviction": conviction})["conviction"] == conviction


@pytest.mark.parametrize("horizon", [0, -1, 10_000])
def test_un_horizon_hors_bornes_est_refuse(horizon: int):
    with pytest.raises(FundJournalError):
        validate_proposal({**VALID, "horizon_days": horizon})


@pytest.mark.parametrize("notional", [0.0, -1.0])
def test_un_notionnel_nul_ou_negatif_est_refuse(notional: float):
    """Une ligne de zéro euro est invisible et indiscernable d'une ligne jamais saisie."""
    with pytest.raises(FundJournalError):
        validate_proposal({**VALID, "notional_eur": notional})


def test_un_horodatage_fourni_par_l_appelant_est_REFUSE():
    """Le point le plus important de la garde, et il n'est pas évident.

    L'horodatage d'une proposition ne peut pas venir de celui qui propose :
    c'est la seule valeur qu'un processus qui se juge lui-même ne doit pas
    pouvoir choisir. Il vient du serveur de base (`server_default=func.now()`),
    et accepter un champ `recorded_at` en entrée ruinerait « prix d'entrée =
    première clôture APRÈS la proposition » sans qu'aucun test ne casse.
    """
    with pytest.raises(FundJournalError):
        validate_proposal({**VALID, "recorded_at": "2026-10-20T09:00:00Z"})


def test_un_champ_inconnu_est_refuse_plutot_qu_ignore():
    """Un champ ignoré en silence se lit comme un champ pris en compte."""
    with pytest.raises(FundJournalError):
        validate_proposal({**VALID, "target_price": 420.0})


def test_la_garde_ne_mute_jamais_son_entree():
    avant = dict(VALID)
    validate_proposal(VALID)
    assert VALID == avant


# --- La règle de non-connaissance du futur ----------------------------------


def test_une_proposition_faite_pendant_la_seance_entre_a_la_cloture_DU_JOUR():
    """10:00 à New York : la clôture du jour est encore à venir, elle compte.

    C'est le cas que la règle naïve « la séance suivante » rate : elle ferait
    perdre une séance à chaque proposition du matin, et le prix d'entrée
    porterait un jour de nouvelles que la proposition ne connaissait pas.
    """
    when = datetime(2026, 10, 20, 14, 0, tzinfo=timezone.utc)  # 10:00 ET
    assert entry_session(when, SESSIONS, "America/New_York") == date(2026, 10, 20)


def test_une_proposition_faite_apres_la_cloture_entre_a_la_seance_SUIVANTE():
    when = datetime(2026, 10, 20, 21, 0, tzinfo=timezone.utc)  # 17:00 ET
    assert entry_session(when, SESSIONS, "America/New_York") == date(2026, 10, 21)


def test_une_proposition_du_samedi_entre_le_LUNDI():
    """Le week-end se traverse par les SÉANCES SERVIES, pas par un calendrier.

    Rien n'est tabulé ici : la liste des séances vient de la série de prix, donc
    un jour férié se comporte comme un week-end sans qu'on ait à le connaître.
    """
    when = datetime(2026, 10, 24, 14, 0, tzinfo=timezone.utc)  # samedi
    assert entry_session(when, SESSIONS, "America/New_York") == date(2026, 10, 26)


def test_une_proposition_du_vendredi_soir_entre_le_LUNDI():
    when = datetime(2026, 10, 23, 22, 0, tzinfo=timezone.utc)  # vendredi 18:00 ET
    assert entry_session(when, SESSIONS, "America/New_York") == date(2026, 10, 26)


def test_la_regle_d_entree_lit_la_table_de_cloture_du_module_risque():
    """Même instant, deux places, deux séances d'entrée différentes.

    18:00 UTC vaut 20:00 à Berlin — après la clôture tabulée de 18:00 locale,
    enchère comprise — et 14:00 à New York, avant celle de 16:00. La ligne
    allemande n'entre donc que le lendemain, l'américaine le jour même, et
    c'est `_MARKET_CLOSE_LOCAL` (`app/services/risk.py`) qui le décide : la
    règle lit cette table, elle n'en écrit pas une seconde.
    """
    when = datetime(2026, 10, 20, 18, 0, tzinfo=timezone.utc)
    assert entry_session(when, SESSIONS, "Europe/Berlin") == date(2026, 10, 21)
    assert entry_session(when, SESSIONS, "America/New_York") == date(2026, 10, 20)


def test_un_fuseau_non_tabule_SAUTE_le_jour_de_la_proposition():
    """Plus tard, jamais faux — mais dans l'autre sens que `last_closed_session_date`.

    Tokyo n'est pas dans la table : on n'invente pas son heure de clôture. Et
    la prudence ne va pas du même côté ici que dans le module risque. Là-bas la
    question est « quelle barre est sûrement CLOSE ? », et on répond en
    reculant d'un jour ; ici elle est « quelle clôture est sûrement À VENIR ? »,
    et reculer d'un jour rendrait éligible une séance déjà close — la
    connaissance du futur exactement. On saute donc le jour local de la
    proposition en entier : 11:00 à Tokyo le 20 entre au 21.
    """
    when = datetime(2026, 10, 20, 2, 0, tzinfo=timezone.utc)  # 11:00 à Tokyo
    assert entry_session(when, SESSIONS, "Asia/Tokyo") == date(2026, 10, 21)


def test_aucune_seance_posterieure_rend_None_et_pas_la_derniere_connue():
    """Pas d'entrée possible n'est pas « entrée à la dernière clôture connue ».

    C'est le même invariant que `close_on_or_before` dans l'autre sens : une
    valeur n'est jamais datée après sa propre date de référence, et une entrée
    n'est jamais datée AVANT la proposition qui la demande.
    """
    when = datetime(2026, 10, 27, 14, 0, tzinfo=timezone.utc)
    assert entry_session(when, SESSIONS, "America/New_York") is None


def test_une_liste_de_seances_vide_rend_None():
    when = datetime(2026, 10, 20, 14, 0, tzinfo=timezone.utc)
    assert entry_session(when, [], "America/New_York") is None


def test_les_seances_sont_triees_avant_d_etre_lues():
    """Une série de prix n'arrive pas toujours triée, et la règle est un ORDRE."""
    melangees = list(reversed(SESSIONS))
    when = datetime(2026, 10, 20, 21, 0, tzinfo=timezone.utc)
    assert entry_session(when, melangees, "America/New_York") == date(2026, 10, 21)


def test_un_horodatage_naif_est_refuse():
    """Un instant sans fuseau ne se compare pas à une heure de clôture.

    Le laisser passer reviendrait à le lire en heure locale de la machine qui
    fait le calcul : la règle de non-connaissance du futur dépendrait alors du
    poste qui valorise.
    """
    with pytest.raises(FundJournalError):
        entry_session(datetime(2026, 10, 20, 14, 0), SESSIONS, "America/New_York")


# --- Taille de la ligne fictive ---------------------------------------------


def test_la_quantite_est_le_notionnel_converti_puis_divise_par_le_prix():
    # 1 000 € sur une ligne à 50 $ avec 1 $ = 0,862 € : 1000 / (50 × 0,862).
    quantity = quantity_for(1000.0, 50.0, 0.862)
    assert quantity == pytest.approx(1000.0 / (50.0 * 0.862))


def test_une_ligne_en_euros_ne_convertit_rien():
    assert quantity_for(1000.0, 40.0, 1.0) == pytest.approx(25.0)


@pytest.mark.parametrize(
    "prix, taux", [(0.0, 1.0), (-1.0, 1.0), (50.0, 0.0), (50.0, -0.8)]
)
def test_un_prix_ou_un_taux_non_strictement_positif_rend_None(prix: float, taux: float):
    """`null`, jamais une quantité infinie ni négative — doctrine `null ≠ 0`."""
    assert quantity_for(1000.0, prix, taux) is None


def test_la_quantite_est_fractionnaire_et_ne_s_arrondit_pas():
    """Le courtier réel exécute des fractions (0,007 action mesurée en base).

    Arrondir à l'entier ferait du livre fictif un livre d'une autre taille que
    celle annoncée, et l'écart serait d'autant plus grand que le titre est cher.
    """
    quantity = quantity_for(1000.0, 737.0, 1.0)
    assert quantity != round(quantity)


# --- L'état d'une position se DÉRIVE ----------------------------------------


def test_les_trois_etats_se_derivent_des_colonnes_et_ne_sont_pas_stockes():
    """Un `status` écrit en base serait faux dès l'écriture suivante.

    Même raison que l'état de péremption de `halal_status` : la seule donnée
    qui ne mente pas sur elle-même est celle qu'on recalcule à la lecture.
    """
    assert position_status({"entry_price": None, "exit_price": None}) == STATUS_PENDING_ENTRY
    assert position_status({"entry_price": 50.0, "exit_price": None}) == STATUS_OPEN
    assert position_status({"entry_price": 50.0, "exit_price": 61.0}) == STATUS_CLOSED


def test_une_sortie_sans_entree_est_un_etat_IMPOSSIBLE_et_leve():
    """Il n'existe pas de position soldée qui n'a jamais été ouverte.

    Lever plutôt que de rendre `CLOSED` : la seule façon d'obtenir cette ligne
    est un défaut de code, et un état impossible servi comme un état normal
    noierait ce défaut dans le payload.
    """
    with pytest.raises(FundJournalError):
        position_status({"entry_price": None, "exit_price": 61.0})


# --- La limite de devise, nommée plutôt que masquée -------------------------


def test_le_livre_fictif_ne_porte_que_les_devises_que_le_depot_sait_convertir():
    """`("EUR", "USD")`, exactement comme `transactions`.

    Mesuré ailleurs dans le dépôt et non rediscuté ici : `_resolve_fx_rate`
    n'a que deux chemins, et une devise de plus acceptée serait le taux du
    dollar appliqué en silence à une monnaie qui n'est pas le dollar. Une
    proposition sur une ligne en yens est donc ENREGISTRÉE — le journal est un
    journal — mais sa position reste en attente d'entrée avec sa raison.
    """
    assert BOOK_CURRENCIES == ("EUR", "USD")
