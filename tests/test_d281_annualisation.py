"""D281 — annualiser par le nombre d'observations, pas par le nombre de seances.

LE DEFAUT. `merge_stale` compose une seance reportee avec la seance fraiche
suivante : la chaine compte alors MOINS d'observations que de seances, et chacune
couvre PLUS d'une seance. `own_block` et `relative_block` les annualisaient
toutes par racine(252), ce qui sur-annualise d'un facteur racine(seances /
observations).

LA MESURE REFAITE AVANT DE CODER, production, fenetre 1 an, au 2026-12-24 :

  seances 212, observations 203, fusionnees 7, EN ATTENTE 1
  -> seances COUVERTES = 203 + 7 = 210, et non 211
  volatilite du portefeuille   31,984383 %  ->  31,446793 %   ecart 0,538 pt (+1,71 %)
  ecart de suivi (199 obs)     26,771890 %  ->  26,061291 %   ecart 0,711 pt (+2,73 %)

LA DETTE SE TROMPAIT D'UNE SEANCE, ET CE LOT LA CORRIGE. Elle annoncait
<< 203 observations pour 211 seances >>, donc +1,95 % et +2,97 %. 211 est le
nombre de seances de la CHAINE DE STATISTIQUES (212 moins la premiere, qui n'a
pas de rendement) — il compte la seance EN ATTENTE, que precisement AUCUNE
observation ne couvre. Le bon denominateur est 210, et l'effet servi est donc
plus petit que predit : 0,538 point au lieu de 0,612, 0,711 au lieu de 0,773.
La prediction a ete refaite AVANT d'ecrire le correctif, pas apres : c'est
pour cela qu'elle est ici et non dans un commentaire d'apres-coup.

L'INDICE : 205 observations pour 205 seances EN PRODUCTION, aucune fusion, donc
aucun de ses chiffres ne bouge. Mais c'est un etat du portefeuille et pas une
propriete de l'indice — dans la fixture des tests il REPORTE des seances et son
facteur vaut 244,696. Sharpe, Sortino et ratio d'information sont `null` faute
d'historique : l'effet ne porte donc que sur deux chiffres servis.

CE QUE CE LOT N'EST PAS. L'approximation etait DEJA declaree dans `assumptions`
(<< Annualisation par racine(252) par observation, y compris pour une
observation fusionnee sur deux seances >>) : ce n'etait pas un chiffre faux
cache, c'etait une approximation nommee dont la TAILLE n'avait pas ete mesuree.
C'est la mesure, et non la relecture, qui a justifie de la corriger.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pytest

from app.services import portfolio_performance as pp
from app.services.risk import ANNUALIZATION_FACTOR


def _chaine(n: int, depart: date = date(2026, 1, 5)) -> list[tuple[date, float]]:
    """Une chaine deterministe : des rendements qui ne sont ni nuls ni egaux."""
    return [
        (depart + timedelta(days=i), 0.004 * math.sin(i) - 0.0003 * (i % 7))
        for i in range(n)
    ]


# --- Le facteur ------------------------------------------------------------


def test_sans_fusion_le_facteur_vaut_252_AU_BIT_PRES():
    """LE controle du lot : la correction ne doit toucher QUE les chaines fusionnees.

    Pas << environ 252 >> : le MEME flottant. `observations == sessions_covered`
    donne un quotient de 1,0 exactement, donc `252 * 1.0`, et l'empreinte
    flottante est identique a celle de l'entier.
    """
    for n in (2, 5, 42, 205, 211):
        facteur = pp.annualization_for(n, n)
        assert facteur == float(ANNUALIZATION_FACTOR)
        assert repr(facteur) == repr(float(ANNUALIZATION_FACTOR))
        assert math.sqrt(facteur) == math.sqrt(ANNUALIZATION_FACTOR)


def test_le_facteur_est_252_fois_le_rapport_observations_sur_seances():
    assert pp.annualization_for(203, 210) == pytest.approx(252 * 203 / 210)
    assert pp.annualization_for(203, 210) == pytest.approx(243.6)
    assert pp.annualization_for(203, 210) < 252
    # Le rapport mesure en production : 1,0345 seance par observation.
    assert 210 / 203 == pytest.approx(1.0345, abs=1e-4)


def test_le_facteur_est_le_SEUL_terme_qui_change_et_l_ecart_est_CELUI_MESURE():
    """L'ampleur servie, epinglee : +1,95 % sur la volatilite, +2,97 % sur l'ecart.

    La volatilite est proportionnelle a racine(facteur), donc le rapport de
    sur-annualisation vaut racine(seances / observations) et ne depend ni des
    rendements ni de leur ordre.
    """
    sur_vol = math.sqrt(252 / pp.annualization_for(203, 210))
    assert sur_vol == pytest.approx(math.sqrt(210 / 203))
    assert (sur_vol - 1.0) * 100 == pytest.approx(1.71, abs=0.01)
    # L'ecart de suivi comptait 199 observations pour les MEMES 210 seances
    # couvertes : 199 + 11 fondues = 210.
    sur_te = math.sqrt(252 / pp.annualization_for(199, 210))
    assert (sur_te - 1.0) * 100 == pytest.approx(2.73, abs=0.01)
    # Les deux chiffres SERVIS se retrouvent au centieme de point pres.
    assert 31.984383 / 31.446793 == pytest.approx(sur_vol, abs=1e-5)
    assert 26.771890 / 26.061291 == pytest.approx(sur_te, abs=1e-5)


def test_la_PREDICTION_DE_LA_DETTE_comptait_la_seance_EN_ATTENTE():
    """Ce test existe pour que l'ecart de 0,24 point ne soit pas re-decouvert.

    La dette divisait par 211 — la longueur de la chaine de statistiques — la ou
    le denominateur juste est 210, la seance en attente n'etant couverte par
    aucune observation. Les deux derivations sont epinglees cote a cote.
    """
    predit = (math.sqrt(252 / pp.annualization_for(203, 211)) - 1.0) * 100
    mesure = (math.sqrt(252 / pp.annualization_for(203, 210)) - 1.0) * 100
    assert predit == pytest.approx(1.95, abs=0.01)
    assert mesure == pytest.approx(1.71, abs=0.01)
    assert predit > mesure, "compter une seance de trop SURESTIME la correction"
    # 212 seances, 1 en attente, et la premiere n'a pas de rendement.
    assert 212 - 1 - 1 == 210
    assert 203 + 7 == 210, "203 observations plus 7 seances fondues"


def test_sans_observation_ou_sans_seance_le_facteur_est_rendu_NU():
    """Un quotient par zero remplacerait une absence par une erreur."""
    for obs, seances in ((0, 0), (0, 5), (5, 0), (-1, 5), (5, -1)):
        assert pp.annualization_for(obs, seances) == float(ANNUALIZATION_FACTOR)


def test_le_facteur_ne_depasse_JAMAIS_252_pour_une_chaine_reelle():
    """`merge_stale` ne peut que REDUIRE le nombre d'observations, jamais l'augmenter."""
    for obs in range(1, 212):
        assert pp.annualization_for(obs, 211) <= 252.0


# --- L'effet sur les blocs -------------------------------------------------


def test_own_block_annualise_par_le_facteur_qu_on_lui_DONNE():
    """203 observations, parce que la volatilité exige `MIN_SESSIONS_DISPERSION`
    (189) : en dessous, le bloc RETIENT la mesure et sert `None`, donc une chaîne
    courte ne peut pas prouver l'annualisation. C'est le même seuil qui a obligé
    D275 à construire 25 lignes soldées.
    """
    chaine = _chaine(203)
    nu = pp.own_block(chaine, None, annualized_return=0.1)
    reduit = pp.own_block(
        chaine, None, annualized_return=0.1, annualization=pp.annualization_for(203, 210)
    )
    vol_nu = nu["volatility_annualized_pct"]["value"]
    vol_reduit = reduit["volatility_annualized_pct"]["value"]
    assert vol_nu is not None, "203 observations passent le seuil de dispersion"
    assert vol_reduit < vol_nu
    assert vol_reduit / vol_nu == pytest.approx(math.sqrt(203 / 210))
    # L'ampleur SERVIE : 1,71 % de sur-annualisation, le chiffre MESURÉ.
    assert (vol_nu / vol_reduit - 1.0) * 100 == pytest.approx(1.71, abs=0.01)


def test_own_block_SANS_facteur_rend_EXACTEMENT_ce_qu_il_rendait():
    """Le defaut de l'argument est le comportement d'avant, au bit pres."""
    chaine = _chaine(203)
    sans = pp.own_block(chaine, None, annualized_return=0.1)
    avec_252 = pp.own_block(
        chaine, None, annualized_return=0.1, annualization=float(ANNUALIZATION_FACTOR)
    )
    assert repr(sans["volatility_annualized_pct"]["value"]) == repr(avec_252["volatility_annualized_pct"]["value"])


def test_relative_block_annualise_lui_aussi_par_le_facteur_donne():
    """199 observations : celles de l'écart de suivi mesuré en production."""
    p = [v for _, v in _chaine(199)]
    b = [v * 0.8 + 0.0002 for v in p]
    nu = pp.relative_block(p, b, None)
    reduit = pp.relative_block(p, b, None, annualization=pp.annualization_for(199, 210))
    te_nu = nu["tracking_error_pct"]["value"]
    te_reduit = reduit["tracking_error_pct"]["value"]
    assert te_nu is not None
    assert te_reduit / te_nu == pytest.approx(math.sqrt(199 / 210))
    assert (te_nu / te_reduit - 1.0) * 100 == pytest.approx(2.73, abs=0.01)
    # Le beta et la correlation sont SANS unite de temps : ils ne bougent pas.
    assert repr(reduit["beta"]["value"]) == repr(nu["beta"]["value"])
    assert repr(reduit["correlation"]["value"]) == repr(nu["correlation"]["value"])


def test_le_BETA_et_la_CORRELATION_ne_sont_JAMAIS_annualises():
    """Le controle qui prouve qu'on n'a pas touche a ce qui n'a pas d'unite de temps."""
    p = [v for _, v in _chaine(199)]
    b = [v * 0.8 + 0.0002 for v in p]
    for facteur in (252.0, 240.0, 100.0, 1.0):
        bloc = pp.relative_block(p, b, None, annualization=facteur)
        reference = pp.relative_block(p, b, None, annualization=252.0)
        assert repr(bloc["beta"]["value"]) == repr(reference["beta"]["value"])
        assert repr(bloc["correlation"]["value"]) == repr(reference["correlation"]["value"])

# --- Ce que le PAYLOAD sert ------------------------------------------------


def _payload():
    from tests.test_portfolio_performance import _build

    return _build()


def test_les_TROIS_blocs_servent_le_facteur_qu_ils_ont_EMPLOYE():
    """Un facteur applique et non servi serait un chiffre qu'on ne peut pas refaire."""
    out = _payload()
    for chemin in ("portfolio", "benchmark", "relative"):
        bloc = out[chemin]
        assert "annualization_factor_effective" in bloc, chemin
        assert isinstance(bloc["annualization_factor_effective"], float), chemin
        assert 0 < bloc["annualization_factor_effective"] <= 252.0, chemin


def test_le_facteur_NOMINAL_reste_252_et_dit_qu_il_n_est_pas_celui_applique():
    """Changer le nominal aurait casse tous les consommateurs de `method`."""
    methode = _payload()["method"]
    assert methode["annualization_factor"] == 252
    assert "annualization_factor_effective" in methode["annualization_factor_note"]
    assert "252" in methode["annualization_factor_note"]


def test_le_facteur_SERVI_se_REFAIT_depuis_coverage():
    """La promesse de la note : un lecteur refait le calcul sans rien deviner."""
    out = _payload()
    couverture = out["coverage"]
    observations = couverture["statistics_returns"]
    seances = couverture["sessions"]
    fusionnees = couverture["merged_sessions"]
    attente = couverture["pending_tail_sessions"]
    # Les statistiques demarrent a la DEUXIEME seance : la premiere n'a pas de
    # rendement. Les seances couvertes sont donc `sessions - 1 - attente`.
    couvertes = seances - 1 - attente
    assert observations + fusionnees == couvertes, (
        "chaque seance couverte est soit une observation, soit fondue dans une"
    )
    attendu = 252 * observations / couvertes if couvertes else 252.0
    assert out["portfolio"]["annualization_factor_effective"] == pytest.approx(attendu)


def test_le_facteur_de_la_chaine_JOINTE_est_le_PLUS_PETIT_des_trois():
    """Les deux cotes doivent etre frais : elle porte le plus de fusions.

    Egalite admise — aucune fusion nulle part donne 252 partout.
    """
    out = _payload()
    assert out["relative"]["annualization_factor_effective"] <= (
        out["portfolio"]["annualization_factor_effective"]
    )
    assert out["relative"]["annualization_factor_effective"] <= (
        out["benchmark"]["annualization_factor_effective"]
    )


def test_le_bloc_INDICE_bouge_DANS_LA_FIXTURE_et_PAS_en_production():
    """Le contrôle demandé par la dette — et il corrige la dette.

    La dette affirme : << la volatilité du benchmark n'est PAS touchée (205 obs
    pour 205 séances, aucune fusion) >>. C'est vrai EN PRODUCTION, et faux dans
    la fixture, où l'indice reporte des séances : son facteur effectif y vaut
    **244,696** et non 252. L'affirmation portait donc sur un état du
    portefeuille, pas sur une propriété de l'indice — un indice qui reporte une
    clôture voit ses chiffres bouger, comme le portefeuille, et c'est correct.

    Ce que ce test verrouille est donc l'invariant VRAI : le facteur de l'indice
    est exactement `252 × observations / séances couvertes`, et il vaut 252,0 au
    bit près quand — et seulement quand — rien n'est reporté.
    """
    out = _payload()
    indice = out["benchmark"]
    if indice.get("unavailable_reason") is not None:
        pytest.skip("pas d'indice servi dans cette fixture")
    facteur = indice["annualization_factor_effective"]
    reportees = indice["carried_forward_sessions"]
    if reportees == 0:
        assert repr(facteur) == repr(252.0), "sans report, le MÊME flottant"
    else:
        assert facteur < 252.0
        assert facteur == pytest.approx(244.69565217391303), (
            "la fixture reporte des séances d'indice : mesure épinglée"
        )
        assert reportees > 0


def test_SANS_AUCUN_REPORT_le_payload_entier_annualise_par_252_AU_BIT_PRES():
    """L'invariant que la dette demandait, posé là où il est vérifiable.

    On rejoue le payload en déclarant qu'aucune séance n'est reportée : les trois
    facteurs doivent alors être le MÊME flottant que 252,0, donc aucun chiffre
    servi ne peut avoir bougé — c'est `252 * 1.0`, et non une valeur approchée.
    """
    import copy

    from tests.test_portfolio_performance import FIXTURE, _build

    # `stale_portfolio` se DÉDUIT des points (`stale_lines`) : on retire le
    # drapeau plutôt que d'injecter un ensemble, pour passer par le vrai chemin.
    points = copy.deepcopy(FIXTURE["history"]["points"])
    retires = 0
    for point in points:
        if point.pop("stale_lines", None):
            retires += 1
    assert retires > 0, "la fixture DOIT porter des séances reportées, sinon rien n'est testé"

    out = _build(points)
    assert out["coverage"]["merged_sessions"] == 0
    assert out["coverage"]["pending_tail_sessions"] == 0
    assert repr(out["portfolio"]["annualization_factor_effective"]) == repr(252.0)
    if out["benchmark"].get("unavailable_reason") is None and not out["benchmark"][
        "carried_forward_sessions"
    ]:
        for chemin in ("benchmark", "relative"):
            assert repr(out[chemin]["annualization_factor_effective"]) == repr(252.0), chemin

def test_une_seance_en_ATTENTE_EN_FIN_DE_CHAINE_sort_du_denominateur():
    """Le defi que les tests precedents laissaient passer, et il vise L'ERREUR DE LA DETTE.

    La fixture n'a aucune seance en attente cote portefeuille
    (`pending_tail_sessions == 0`) : les deux denominateurs — avec et sans la
    queue — y coincident, donc aucun test bati sur elle ne peut distinguer
    `len(stats_chain)` de `len(stats_chain) - own_pending`. C'est exactement la
    forme du defaut que ce lot corrige : un terme JUSTE par accident de fixture.

    On marque donc la DERNIERE seance reportee, ce qui la laisse sans seance
    fraiche ou se fondre, et on verifie que le facteur servi tombe.
    """
    import copy

    from tests.test_portfolio_performance import AS_OF, FIXTURE, _build

    reference = _build()
    assert reference["coverage"]["pending_tail_sessions"] == 0, (
        "si la fixture se met a porter une queue, ce test ne mesure plus rien"
    )
    derniere = reference["coverage"]["last_session"]
    assert derniere == AS_OF.isoformat()

    # La DERNIERE SEANCE DE LA FENETRE, et pas le dernier point du fichier : la
    # fixture porte des points au-dela de `as_of`, que `build_performance` coupe.
    points = copy.deepcopy(FIXTURE["history"]["points"])
    marques = [point for point in points if point["date"] == derniere]
    assert len(marques) == 1
    marques[0]["stale_lines"] = ["RIO"]

    out = _build(points)
    couverture = out["coverage"]
    attente = couverture["pending_tail_sessions"]
    assert attente == 1, "la derniere seance reportee reste EN ATTENTE"

    observations = couverture["statistics_returns"]
    fondues = couverture["merged_sessions"]
    couvertes = observations + fondues
    assert couvertes == couverture["sessions"] - 1 - attente

    servi = out["portfolio"]["annualization_factor_effective"]
    assert servi == pytest.approx(252 * observations / couvertes)
    # Et il est STRICTEMENT plus grand que si la queue etait comptee couverte :
    # c'est le 0,24 point d'ecart entre la prediction de la dette et la mesure.
    assert servi > 252 * observations / (couvertes + attente)


def test_CHAQUE_bloc_derive_son_facteur_de_SES_PROPRES_compteurs():
    """Le defi ou la chaine jointe empruntait le facteur du portefeuille.

    Les trois chaines ne fusionnent pas les memes seances — la jointe en fusionne
    le plus, les deux cotes devant etre frais — donc les trois facteurs doivent
    DIFFERER, et chacun se refaire depuis les compteurs de SON bloc.
    """
    out = _payload()

    rel = out["relative"]
    assert rel["annualization_factor_effective"] == pytest.approx(
        252 * rel["observations"] / (rel["observations"] + rel["merged_sessions"])
    )

    # Le bloc INDICE ne permet PAS cette derivation, et le dire vaut mieux que
    # l'affirmer : `carried_forward_sessions` compte les seances reportees sur TOUT
    # le calendrier, premiere seance comprise, alors que la chaine de statistiques
    # commence a la deuxieme. Mesure dans la fixture : 134 observations, 5 seances
    # reportees, et un facteur de 244,696 = 252 x 134 / 138 — donc 138 couvertes et
    # non 139, l'un des cinq reports tombant sur la premiere seance. On verifie
    # donc ce qu'on peut : le sens, et la borne.
    bench = out["benchmark"]
    if bench.get("unavailable_reason") is None:
        facteur_indice = bench["annualization_factor_effective"]
        assert facteur_indice <= 252.0
        if bench["carried_forward_sessions"]:
            assert facteur_indice < 252.0
        assert facteur_indice == pytest.approx(244.69565217391303)

    couverture = out["coverage"]
    assert out["portfolio"]["annualization_factor_effective"] == pytest.approx(
        252 * couverture["statistics_returns"]
        / (couverture["statistics_returns"] + couverture["merged_sessions"])
    )

    facteurs = {
        out["portfolio"]["annualization_factor_effective"],
        bench["annualization_factor_effective"],
        rel["annualization_factor_effective"],
    }
    assert len(facteurs) == 3, (
        "les trois chaines fusionnent differemment : un facteur partage serait emprunte"
    )

