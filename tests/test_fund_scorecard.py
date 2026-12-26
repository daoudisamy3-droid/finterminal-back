"""Notation du portefeuille fictif — taux de réussite, coefficient d'information, alpha.

Logique pure : aucune base, aucun réseau, aucun mock. Les chiffres de ce
fichier sont des FIXTURES construites pour exercer une règle — rangs ex aequo,
séance incomplète, jour d'entrée, jour de sortie — et non des mesures de
marché. Les SEUILS, eux, ne sont pas des fixtures : ils sont dérivés d'un
critère écrit dans le module, et deux d'entre eux sont ceux que le dépôt a déjà
mesurés pour `/ticker/{s}/risk-metrics`.

Ce que ces tests verrouillent avant tout : **à la livraison, la quasi-totalité
du scorecard est `null`**. C'est la bonne réponse, pas un trou — un taux de
réussite sur trois propositions et un IC sur cinq ne sont pas des chiffres,
ce sont des nombres.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from app.services.fund_scorecard import (
    MIN_CLOSED_FOR_HIT_RATE,
    MIN_PROPOSALS_FOR_IC,
    REASON_NO_CONVICTION_SPREAD,
    average_ranks,
    book_levels,
    build_scorecard,
    chain_linked_returns,
    hit_rate_block,
    horizon_return,
    information_coefficient,
    realized_return,
)
from app.services.risk_metrics import (
    MIN_SESSIONS_MEAN,
    MIN_SESSIONS_REGRESSION,
    REASON_INSUFFICIENT_HISTORY,
)


def _position(**kwargs: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 1,
        "proposal_id": 1,
        "symbol": "MPWR",
        "quote_symbol": "MPWR",
        "currency": "USD",
        "entry_date": date(2026, 10, 20),
        "entry_price": 100.0,
        "entry_fx_rate_to_eur": 1.0,
        "quantity": 10.0,
        "exit_date": None,
        "exit_price": None,
        "exit_fx_rate_to_eur": None,
    }
    base.update(kwargs)
    return base


def _valuation(**kwargs: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "position_id": 1,
        "session_date": date(2026, 10, 21),
        "close_native": 110.0,
        "currency": "USD",
        "fx_rate_to_eur": 1.0,
        "value_eur": 1100.0,
        "cost_eur": 1000.0,
        "pnl_eur": 100.0,
    }
    base.update(kwargs)
    return base


# --- Le rendement d'une proposition -----------------------------------------


def test_le_rendement_realise_est_celui_de_la_LIGNE_en_euros_change_compris():
    """Le change entre dans le rendement, parce que le livre est tenu en euros.

    Une ligne américaine qui monte de 10 % pendant que le dollar perd 10 % n'a
    rien rapporté au livre, et c'est ce que le poste doit porter : il a choisi
    une ligne étrangère, pas seulement une entreprise.
    """
    position = _position(
        entry_price=100.0, entry_fx_rate_to_eur=1.0, exit_price=110.0, exit_fx_rate_to_eur=0.9
    )
    assert realized_return(position) == pytest.approx(110.0 * 0.9 / 100.0 - 1.0)


def test_le_rendement_NET_paie_un_frais_a_chaque_jambe_sur_le_montant_de_son_ordre():
    """`#1317` : 1 % à l'achat sur le montant acheté, 1 % à la vente sur le
    montant vendu. La quantité se simplifie encore : c'est un rapport de prix
    multiplié par (1 − f)/(1 + f)."""
    position = _position(exit_price=110.0, exit_fx_rate_to_eur=1.0)
    net = realized_return(position, fee_rate=0.01)
    assert net == pytest.approx(1100.0 * 0.99 / (1000.0 * 1.01) - 1.0)
    assert realized_return(position) == pytest.approx(0.10), "le brut reste servi"


def test_un_aller_retour_A_PLAT_est_une_PERTE_nette_de_deux_frais():
    position = _position(exit_price=100.0, exit_fx_rate_to_eur=1.0)
    assert realized_return(position) == pytest.approx(0.0)
    assert realized_return(position, fee_rate=0.01) == pytest.approx(0.99 / 1.01 - 1.0)
    assert realized_return(position, fee_rate=0.01) < -0.019


def test_le_scorecard_sert_le_NET_sous_les_cles_lues_par_l_ecran_et_le_BRUT_a_cote():
    """Une ligne à +1 % brut est une perte nette : elle compte comme une
    réussite en brut et comme un échec en net. Les deux sont servis, le net
    sous les clés que l'écran lit déjà."""
    from app.services.fund_limits import LIMITS

    proposals = [{"id": 1, "role": "FO", "action": "BUY", "conviction": 3.0,
                  "horizon_days": 90, "symbol": "MPWR"}]
    positions = [_position(exit_date=date(2026, 10, 22), exit_price=101.0,
                           exit_fx_rate_to_eur=1.0)]
    bloc = build_scorecard(proposals, positions, [], {}, as_of=date(2026, 10, 23))["overall"]
    fee = LIMITS["assumed_fee_rate"]
    net_pct = (101.0 * (1 - fee) / (100.0 * (1 + fee)) - 1.0) * 100
    assert bloc["mean_realized_return_pct"]["observations"] == 1
    assert bloc["hit_rate"]["observations"] == 1
    assert bloc["hit_rate_gross"]["observations"] == 1
    assert bloc["mean_realized_return_pct_gross"]["observations"] == 1
    assert bloc["hit_rate_vs_benchmark_gross"]["observations"] == 0
    # Sous le seuil de 25 soldes, `value` est null : le calcul se vérifie sur
    # la fonction elle-même, la forme sur le bloc.
    assert hit_rate_block([net_pct / 100] * MIN_CLOSED_FOR_HIT_RATE)["value"] == 0.0
    assert hit_rate_block([0.01] * MIN_CLOSED_FOR_HIT_RATE)["value"] == 1.0


def test_au_seuil_le_taux_NET_et_le_taux_BRUT_divergent_sur_les_petits_gains():
    from app.services.fund_limits import LIMITS

    n = MIN_CLOSED_FOR_HIT_RATE
    proposals = [{"id": i, "role": "FO", "action": "BUY", "conviction": 3.0,
                  "horizon_days": 90, "symbol": "X"} for i in range(1, n + 1)]
    # Une ligne sur cinq gagne 10 % brut, les autres 1 % : toutes gagnent en
    # brut, seules les premières en net.
    positions = [
        _position(id=i, proposal_id=i, exit_date=date(2026, 10, 22),
                  exit_price=110.0 if i % 5 == 0 else 101.0, exit_fx_rate_to_eur=1.0)
        for i in range(1, n + 1)
    ]
    bloc = build_scorecard(proposals, positions, [], {}, as_of=date(2026, 10, 23))["overall"]
    assert bloc["hit_rate_gross"]["value"] == 1.0
    assert bloc["hit_rate"]["value"] == pytest.approx(5 / n)
    fee = LIMITS["assumed_fee_rate"]
    nets = [(110.0 if i % 5 == 0 else 101.0) * (1 - fee) / (100.0 * (1 + fee)) - 1.0
            for i in range(1, n + 1)]
    assert bloc["mean_realized_return_pct"]["value"] == pytest.approx(sum(nets) / n * 100)
    assert bloc["mean_realized_return_pct_gross"]["value"] == pytest.approx(
        (5 * 10.0 + (n - 5) * 1.0) / n
    )


def test_la_convention_SERT_les_frais_et_ce_qui_en_est_net():
    from app.services.fund_limits import LIMITS

    payload = build_scorecard([], [], [], {}, as_of=date(2026, 10, 23))
    fees = payload["convention"]["fees"]
    assert fees["assumed_fee_rate"] == LIMITS["assumed_fee_rate"]
    assert fees["charged_on"] == "buy_and_sell"
    assert fees["fee_basis"] == "order_amount"
    # D241-2 : le livre séance par séance est net lui aussi, depuis que la
    # mesure a montré que la première cohorte a toujours sa séance d'entrée
    # valorisée au coût (`docs/phase0/d241-2-premiere-cohorte.md`).
    assert fees["net_of_fees"] == [
        "hit_rate", "hit_rate_vs_benchmark", "mean_realized_return_pct",
        "book.twr_pct", "book.drawdown", "book.regression",
    ]
    assert fees["book_returns"] == "net"
    assert fees["decision"] == "#1317"
    texte = " ".join(payload["caveats"])
    assert "Aucun frais de courtage" not in texte, "la note « aucun frais » est fausse depuis #1317"
    assert "1 % à l'achat et 1 % à la vente" in texte


def test_une_position_OUVERTE_n_a_PAS_de_rendement_realise():
    """`null`, jamais la valorisation du jour : « réalisé » veut dire soldé.

    Mélanger les deux ferait dépendre le taux de réussite d'un poste de l'heure
    à laquelle on le regarde.
    """
    assert realized_return(_position()) is None


def test_le_rendement_a_l_horizon_se_lit_a_la_premiere_seance_APRES_l_echeance():
    """Et il reste `null` tant que l'horizon n'est pas écoulé.

    C'est la mesure comparable entre postes : un horizon de 30 jours et un de
    500 jours ne se jugent pas sur la même fenêtre, et « jusqu'à la sortie »
    mélangerait les deux.
    """
    position = _position(entry_date=date(2026, 10, 20))
    valuations = [
        _valuation(session_date=date(2026, 10, 21), value_eur=1100.0),
        _valuation(session_date=date(2026, 11, 20), value_eur=1250.0),
    ]
    assert horizon_return(position, 30, valuations) == pytest.approx(0.25)
    assert horizon_return(position, 400, valuations) is None


def test_le_rendement_a_l_horizon_ne_lit_jamais_une_seance_ANTERIEURE():
    """Un horizon non atteint ne se solde pas avec la dernière valeur connue.

    Ce serait la connaissance du futur à l'envers : juger une proposition à
    cinq jours sur une promesse à six mois.
    """
    position = _position(entry_date=date(2026, 10, 20))
    valuations = [_valuation(session_date=date(2026, 10, 21), value_eur=9999.0)]
    assert horizon_return(position, 180, valuations) is None


# --- Taux de réussite -------------------------------------------------------


def test_le_taux_de_reussite_est_null_sous_son_seuil_et_dit_ce_qui_manque():
    bloc = hit_rate_block([0.1, -0.05, 0.2])
    assert bloc["value"] is None
    assert bloc["unavailable_reason"] == REASON_INSUFFICIENT_HISTORY
    assert bloc["observations"] == 3
    assert bloc["observations_required"] == MIN_CLOSED_FOR_HIT_RATE


def test_le_taux_de_reussite_au_seuil_est_SERVI():
    rendements = [0.1] * 15 + [-0.1] * (MIN_CLOSED_FOR_HIT_RATE - 15)
    bloc = hit_rate_block(rendements)
    assert bloc["value"] == pytest.approx(15 / MIN_CLOSED_FOR_HIT_RATE)
    assert bloc["unavailable_reason"] is None


def test_un_rendement_EXACTEMENT_nul_n_est_PAS_une_reussite():
    """`> 0` et non `>= 0`. Une ligne qui n'a rien rapporté n'a pas gagné.

    Avec les frais réels du compte — mesurés à 52 % du gain total — un zéro est
    même une perte. On ne les modélise pas ici, mais on ne compte pas un zéro
    du bon côté.
    """
    rendements = [0.0] * MIN_CLOSED_FOR_HIT_RATE
    assert hit_rate_block(rendements)["value"] == 0.0


def test_le_seuil_du_taux_de_reussite_vient_d_un_critere_ECRIT():
    """±10 points au pire : `0,5 / racine(n) <= 0,10` donne n >= 25.

    L'erreur-type d'une proportion vaut au pire `0,5/√n`. Le seuil n'est donc
    pas un chiffre rond choisi à la main : c'est celui qui borne l'incertitude
    du taux à dix points, et le module porte le calcul.
    """
    assert MIN_CLOSED_FOR_HIT_RATE == 25


# --- Coefficient d'information ----------------------------------------------


def test_les_rangs_moyennent_les_EX_AEQUO():
    """Trois convictions à 4 partagent les rangs 2, 3 et 4 : 3,0 chacune.

    Sans moyenne des ex aequo, l'ordre d'arrivée des propositions déciderait du
    rang, donc du coefficient du poste.
    """
    assert average_ranks([1.0, 4.0, 4.0, 4.0, 5.0]) == [1.0, 3.0, 3.0, 3.0, 5.0]


def test_un_classement_parfait_rend_un_IC_de_1():
    convictions = [1.0, 2.0, 3.0, 4.0, 5.0] * 4
    rendements = [-0.2, -0.1, 0.0, 0.1, 0.2] * 4
    bloc = information_coefficient(convictions, rendements)
    assert bloc["value"] == pytest.approx(1.0)


def test_un_classement_exactement_inverse_rend_un_IC_de_moins_1():
    convictions = [1.0, 2.0, 3.0, 4.0, 5.0] * 4
    rendements = [0.2, 0.1, 0.0, -0.1, -0.2] * 4
    assert information_coefficient(convictions, rendements)["value"] == pytest.approx(-1.0)


def test_l_IC_est_un_SPEARMAN_et_pas_un_PEARSON():
    """Une relation monotone mais très convexe : Spearman 1, Pearson non.

    Le poste a parfaitement CLASSÉ ses idées ; l'IC mesure ça, pas l'amplitude.
    Un Pearson dirait « 0,7 » et on lui reprocherait une non-linéarité qui ne
    lui appartient pas.
    """
    convictions = [1.0, 2.0, 3.0, 4.0, 5.0] * 4
    rendements = [0.001, 0.002, 0.004, 0.02, 0.9] * 4
    assert information_coefficient(convictions, rendements)["value"] == pytest.approx(1.0)


def test_sans_dispersion_de_conviction_l_IC_est_null_avec_SA_raison():
    """Un poste qui met 4 partout n'a pas classé : son IC n'est pas défini.

    Ce n'est PAS un manque d'historique — d'où une raison distincte. Les
    confondre ferait croire qu'attendre suffira.
    """
    convictions = [4.0] * MIN_PROPOSALS_FOR_IC
    rendements = [0.01 * i for i in range(MIN_PROPOSALS_FOR_IC)]
    bloc = information_coefficient(convictions, rendements)
    assert bloc["value"] is None
    assert bloc["unavailable_reason"] == REASON_NO_CONVICTION_SPREAD


def test_l_IC_est_null_sous_son_seuil():
    bloc = information_coefficient([1.0, 5.0, 3.0], [0.1, 0.2, 0.0])
    assert bloc["value"] is None
    assert bloc["unavailable_reason"] == REASON_INSUFFICIENT_HISTORY
    assert bloc["observations_required"] == MIN_PROPOSALS_FOR_IC


def test_le_seuil_de_l_IC_est_le_MEME_CRITERE_que_le_beta_du_depot():
    """Écart-type ≤ 0,25, comme `MIN_SESSIONS_REGRESSION`.

    `1/√(n−1) ≤ 0,25` donne n ≥ 17. Le critère est celui que la Phase 0 de
    `risk-performance` a retenu pour le bêta : on ne change pas d'exigence
    statistique d'un bloc à l'autre du même payload.
    """
    assert MIN_PROPOSALS_FOR_IC == 17


def test_l_IC_sert_son_t_de_Student_et_son_nombre_d_observations():
    convictions = [1.0, 2.0, 3.0, 4.0, 5.0] * 4
    rendements = [-0.2, 0.1, 0.0, 0.05, 0.2] * 4
    bloc = information_coefficient(convictions, rendements)
    assert bloc["observations"] == 20
    assert bloc["t_statistic"] is not None


def test_un_IC_de_1_ne_sert_PAS_un_t_infini():
    """`t = ρ·√((n−2)/(1−ρ²))` explose à ρ = ±1 : `null`, jamais `inf`.

    Un `inf` sérialisé en JSON est soit un crash, soit `Infinity`, qu'aucun
    consommateur ne sait lire. Et il se lirait comme une certitude absolue.
    """
    convictions = [1.0, 2.0, 3.0, 4.0, 5.0] * 4
    rendements = [-0.2, -0.1, 0.0, 0.1, 0.2] * 4
    bloc = information_coefficient(convictions, rendements)
    assert bloc["value"] == pytest.approx(1.0)
    assert bloc["t_statistic"] is None


# --- La valeur du livre, séance par séance ----------------------------------


def test_une_seance_ou_UNE_ligne_ouverte_n_est_pas_valorisee_est_ECARTEE():
    """Jamais un total partiel : il se lirait comme une baisse du livre.

    Même contrat que le mercredi incomplet de la liquidité nette — un point
    n'existe que si TOUTES ses composantes existent. Sans cette règle, une
    ligne muette un jour ferait un faux krach, puis un faux rebond le
    lendemain.
    """
    positions = [_position(id=1, proposal_id=1), _position(id=2, proposal_id=2)]
    valuations = [
        _valuation(position_id=1, session_date=date(2026, 10, 21), value_eur=1100.0),
        _valuation(position_id=2, session_date=date(2026, 10, 21), value_eur=900.0),
        _valuation(position_id=1, session_date=date(2026, 10, 22), value_eur=1200.0),
        _valuation(position_id=2, session_date=date(2026, 10, 22), value_eur=None),
    ]
    levels, skipped = book_levels(positions, valuations)
    assert levels == {date(2026, 10, 21): 2000.0}
    assert skipped == [date(2026, 10, 22)]


def test_une_ligne_soldee_sort_du_livre_apres_sa_seance_de_sortie():
    """Et sa dernière valorisation COMPTE, le jour même.

    Une position soldée le 22 était exposée pendant la séance du 22 : la
    retirer dès ce jour-là attribuerait au livre une composition qu'il n'a
    jamais eue.
    """
    positions = [
        _position(id=1, proposal_id=1, exit_date=date(2026, 10, 22), exit_price=120.0,
                  exit_fx_rate_to_eur=1.0),
        _position(id=2, proposal_id=2),
    ]
    valuations = [
        _valuation(position_id=1, session_date=date(2026, 10, 22), value_eur=1200.0),
        _valuation(position_id=2, session_date=date(2026, 10, 22), value_eur=900.0),
        _valuation(position_id=2, session_date=date(2026, 10, 23), value_eur=950.0),
    ]
    levels, skipped = book_levels(positions, valuations)
    assert levels == {date(2026, 10, 22): 2100.0, date(2026, 10, 23): 950.0}
    assert skipped == []


# --- LE PIÈGE CENTRAL : une ligne qui entre n'est pas une performance -------


def test_une_ligne_qui_ENTRE_ne_fabrique_AUCUN_rendement():
    """Le défaut que `/portfolio/history` documente : la valeur monte quand on verse.

    Deux lignes plates à 1 000 €, la seconde ouverte le 22 : la valeur BRUTE du
    livre double, et la lecture naïve annoncerait +100 % de performance pour
    une séance où rien n'a bougé. Le rendement chaîné rend 0.
    """
    positions = [
        _position(id=1, proposal_id=1, entry_date=date(2026, 10, 20)),
        _position(id=2, proposal_id=2, entry_date=date(2026, 10, 22)),
    ]
    valuations = [
        _valuation(position_id=1, session_date=date(2026, 10, 21), value_eur=1000.0),
        _valuation(position_id=1, session_date=date(2026, 10, 22), value_eur=1000.0),
        _valuation(position_id=2, session_date=date(2026, 10, 22), value_eur=1000.0),
    ]
    levels, _ = book_levels(positions, valuations)
    assert levels == {date(2026, 10, 21): 1000.0, date(2026, 10, 22): 2000.0}

    days, returns = chain_linked_returns(positions, valuations)
    assert days == [date(2026, 10, 22)]
    assert returns == [pytest.approx(0.0)]


def test_une_ligne_qui_SORT_ne_fabrique_AUCUNE_perte():
    """Symétrique du précédent, et c'est le sens qui compte le plus.

    Une ligne soldée fait tomber la valeur brute du livre de moitié : lu
    naïvement, c'est un krach de 52 % le lendemain d'une vente. La vente du 22
    est bien comptée dans le rendement du 22 (+5 %), et la séance du 23 ne porte
    que la ligne qui restait.
    """
    positions = [
        _position(id=1, proposal_id=1, entry_date=date(2026, 10, 20),
                  exit_date=date(2026, 10, 22), exit_price=110.0, exit_fx_rate_to_eur=1.0),
        _position(id=2, proposal_id=2, entry_date=date(2026, 10, 20)),
    ]
    valuations = [
        _valuation(position_id=1, session_date=date(2026, 10, 21), value_eur=1000.0),
        _valuation(position_id=2, session_date=date(2026, 10, 21), value_eur=1000.0),
        _valuation(position_id=1, session_date=date(2026, 10, 22), value_eur=1100.0),
        _valuation(position_id=2, session_date=date(2026, 10, 22), value_eur=1000.0),
        _valuation(position_id=2, session_date=date(2026, 10, 23), value_eur=1000.0),
    ]
    days, returns = chain_linked_returns(positions, valuations)
    assert days == [date(2026, 10, 22), date(2026, 10, 23)]
    assert returns[0] == pytest.approx(0.05)
    assert returns[1] == pytest.approx(0.0)


def test_le_drawdown_porte_sur_l_INDICE_CHAINE_et_pas_sur_la_valeur_du_livre():
    """Sinon l'ouverture d'une ligne effacerait un drawdown réel.

    Ici la ligne unique perd 10 % le 22, puis une seconde ligne entre le 23 :
    la valeur brute remonte au-dessus de son point de départ, alors que le
    livre est toujours en perte. Le drawdown servi doit rester négatif.
    """
    positions = [
        _position(id=1, proposal_id=1, entry_date=date(2026, 10, 20)),
        _position(id=2, proposal_id=2, entry_date=date(2026, 10, 23)),
    ]
    valuations = [
        _valuation(position_id=1, session_date=date(2026, 10, 21), value_eur=1000.0),
        _valuation(position_id=1, session_date=date(2026, 10, 22), value_eur=900.0),
        _valuation(position_id=1, session_date=date(2026, 10, 23), value_eur=900.0),
        _valuation(position_id=2, session_date=date(2026, 10, 23), value_eur=1000.0),
    ]
    proposals = [
        {"id": 1, "role": "FO", "action": "BUY", "conviction": 4.0, "horizon_days": 90,
         "symbol": "A"},
        {"id": 2, "role": "FO", "action": "BUY", "conviction": 4.0, "horizon_days": 90,
         "symbol": "B"},
    ]
    book = build_scorecard(
        proposals, positions, valuations, {}, as_of=date(2026, 10, 23)
    )["book"]
    assert book["value_eur"] == 1900.0
    assert book["twr_pct_gross"] == pytest.approx(-10.0)
    # D241-2 : le TWR et le drawdown servis sont NETS. La seconde ligne paie
    # son achat le 23 (1 000 € × 1,01 au dénominateur) ; la première, dont la
    # séance d'entrée (le 20) n'est pas valorisée ici, ne paie rien et est
    # comptée sous `fees_not_charged`.
    from app.services.fund_limits import LIMITS

    fee = LIMITS["assumed_fee_rate"]
    net = (0.9 * 1900.0 / (900.0 + 1000.0 * (1 + fee)) - 1.0) * 100
    assert book["twr_pct"] == pytest.approx(net)
    assert book["drawdown"]["max_drawdown_pct"] == pytest.approx(net)
    assert book["fees_not_charged"] == {"entry": 1, "exit": 0}


# --- Le scorecard complet ---------------------------------------------------


def test_le_scorecard_sert_UNE_LIGNE_PAR_POSTE_et_un_total():
    proposals = [
        {"id": 1, "role": "FO · actions", "action": "BUY", "conviction": 4.0,
         "horizon_days": 180, "symbol": "MPWR"},
        {"id": 2, "role": "MO · risque", "action": "BUY", "conviction": 2.0,
         "horizon_days": 90, "symbol": "KEX"},
    ]
    positions = [_position(id=1, proposal_id=1), _position(id=2, proposal_id=2)]
    payload = build_scorecard(proposals, positions, [], {}, as_of=date(2026, 10, 23))
    roles = {bloc["role"] for bloc in payload["by_role"]}
    assert roles == {"FO · actions", "MO · risque"}
    assert payload["overall"]["proposals"] == 2


def test_le_scorecard_compte_les_trois_etats_separement():
    proposals = [
        {"id": i, "role": "FO", "action": "BUY", "conviction": 3.0,
         "horizon_days": 90, "symbol": "X"}
        for i in (1, 2, 3)
    ]
    positions = [
        _position(id=1, proposal_id=1),  # ouverte
        _position(id=2, proposal_id=2, entry_price=None, quantity=None),  # en attente
        _position(id=3, proposal_id=3, exit_date=date(2026, 10, 22), exit_price=120.0,
                  exit_fx_rate_to_eur=1.0),  # soldée
    ]
    bloc = build_scorecard(proposals, positions, [], {}, as_of=date(2026, 10, 23))["overall"]
    assert (bloc["open"], bloc["pending_entry"], bloc["closed"]) == (1, 1, 1)


def test_l_alpha_du_livre_passe_par_les_SEUILS_MESURES_du_depot():
    """378 séances pour un bêta, 756 pour un alpha : les valeurs de la Phase 0.

    Elles ne sont pas redécidées ici. Le livre fictif n'a pas d'historique plus
    respectable que le portefeuille réel, et deux exigences différentes dans le
    même dépôt pour la même statistique seraient indéfendables.
    """
    payload = build_scorecard([], [], [], {}, as_of=date(2026, 10, 23))
    regression = payload["book"]["regression"]
    assert regression["beta"]["observations_required"] == MIN_SESSIONS_REGRESSION
    assert regression["alpha_annualized_pct"]["observations_required"] == MIN_SESSIONS_MEAN
    assert regression["alpha_annualized_pct"]["value"] is None


def test_un_livre_vide_ne_leve_pas_et_ne_sert_aucun_zero_deguise():
    payload = build_scorecard([], [], [], {}, as_of=date(2026, 10, 23))
    assert payload["overall"]["proposals"] == 0
    assert payload["by_role"] == []
    assert payload["book"]["sessions"] == 0
    assert payload["book"]["twr_pct"] is None


def test_la_convention_du_livre_est_SERVIE_et_pas_seulement_documentee():
    """Un lecteur de l'API n'a pas à ouvrir le dépôt pour savoir sur quoi il lit.

    Même règle que `fx.approximation` du bloc risque et que `assumptions` de
    `/portfolio/performance`.
    """
    convention = build_scorecard([], [], [], {}, as_of=date(2026, 10, 23))["convention"]
    assert convention["price_series"] == "close_split_adjusted_only"
    assert convention["total_return_rule"] == "price_only_both_sides"
    assert convention["book_currencies"] == ["EUR", "USD"]
    assert "scoring_library" in convention
