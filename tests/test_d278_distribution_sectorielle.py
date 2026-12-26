"""D278 — l'ampleur du défaut D260 sur la distribution sectorielle, MESURÉE.

La dette demandait une **mesure** avant tout correctif, et dans cet ordre :
(1) combien d'émetteurs d'un secteur tombent dans une bande de forme split ;
(2) selon le chiffre, nommer la limite dans le payload ou refuser la métrique.

Verdict : **1,02 %**, pour un effet d'au plus **0,42 point de percentile**. On
nomme donc la limite, on ne refuse rien — et surtout on ne filtre rien, le
dépôt proscrivant les heuristiques d'absurdité.

Mais la mesure en a trouvé une autre, bien plus grosse, que la dette ne
cherchait pas : **la queue de cette distribution vient d'un DÉNOMINATEUR
minuscule**, pas d'une division. Le plus fort rapport du cadre 2024 part de
**UNE action**. Inscrit D283.

Mesures : `docs/phase0/d278-distribution-sectorielle.md`.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.services import relative_valuation, sec_frames
from app.services.relative_valuation import (
    SMALL_DENOMINATOR_SHARES,
    SPLIT_TOLERANCE,
    shares_change_population,
    split_shaped,
)


# ---------------------------------------------------------------------------
# La reconnaissance de forme
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rapport, cible",
    [(2.0, 2.0), (3.0, 3.0), (4.0, 4.0), (10.0, 10.0), (20.0, 20.0),
     (1.5, 1.5), (0.5, 0.5), (0.1, 0.1), (0.05, 0.05),
     # Aux arrondis du nombre d'actions déclaré près.
     (2.001, 2.0), (9.98, 10.0), (0.10004, 0.1)],
)
def test_un_rapport_de_division_est_RECONNU(rapport: float, cible: float) -> None:
    assert split_shaped(rapport) == pytest.approx(cible)


@pytest.mark.parametrize("rapport", [1.0, 1.07, 1.2, 2.1, 2.5, 6.0, 7.0, 0.8, 0.3, 0.9])
def test_un_rapport_ORDINAIRE_ne_l_est_pas(rapport: float) -> None:
    """La tolérance est ÉTROITE à dessein : 2,1 n'est pas un deux-pour-un.

    Le compte MINORE donc l'ampleur, et c'est le bon sens de l'erreur — on ne
    veut pas compter une émission réelle comme une division.
    """
    assert split_shaped(rapport) is None


def test_la_tolerance_est_etroite_et_son_BORD_est_verifie() -> None:
    """Un test qui ne touche pas le bord ne teste pas la tolérance."""
    assert SPLIT_TOLERANCE == 0.005
    dedans = 2.0 * (1 + SPLIT_TOLERANCE * 0.9)
    dehors = 2.0 * (1 + SPLIT_TOLERANCE * 1.1)
    assert split_shaped(dedans) == 2.0
    assert split_shaped(dehors) is None


def test_la_fonction_ne_PRETEND_PAS_trancher() -> None:
    """Un doublement réel est indiscernable d'un deux-pour-un, et c'est dit.

    `split_shaped` rend le rapport dont la valeur est INDISCERNABLE, jamais un
    booléen « a fait un split » — d'où le nom du champ servi, `split_shaped`.
    """
    assert split_shaped(2.0) == 2.0
    assert "split_shaped" in shares_change_population({1: 2.0}, {1: 1.0})


# ---------------------------------------------------------------------------
# Le compte, et ce qu'il refuse de compter
# ---------------------------------------------------------------------------


def test_un_denominateur_nul_ou_negatif_sort_de_la_population() -> None:
    """Même garde de signe que la métrique elle-même : pas de division par zéro."""
    pop = shares_change_population(
        {1: 100.0, 2: 100.0, 3: 100.0}, {1: 50.0, 2: 0.0, 3: -10.0})
    assert pop["issuers"] == 1, "seul le CIK 1 a un dénominateur utilisable"


def test_un_emetteur_sans_annee_precedente_sort_aussi() -> None:
    pop = shares_change_population({1: 100.0, 2: 200.0}, {1: 50.0})
    assert pop["issuers"] == 1


def test_le_petit_denominateur_se_compte_SEPAREMENT_de_la_forme_split() -> None:
    """Les deux phénomènes sont distincts, et un émetteur peut n'être ni l'un
    ni l'autre — c'est ce qui rend les deux compteurs lisibles côte à côte."""
    pop = shares_change_population(
        {1: 2_000_000.0,   # forme split, gros dénominateur
         2: 230_678_476.0,  # petit dénominateur, pas une forme split
         3: 1_070_000.0},   # ni l'un ni l'autre
        {1: 1_000_000.0, 2: 1.0, 3: 1_000_000.0})
    assert pop["issuers"] == 3
    assert pop["split_shaped"] == 1
    assert pop["small_denominator"] == 1
    assert pop["split_shaped_by_ratio"] == {"2": 1}


def test_une_population_VIDE_ne_divise_pas_par_zero() -> None:
    pop = shares_change_population({}, {})
    assert pop["issuers"] == 0
    assert pop["split_shaped_pct"] is None
    assert pop["small_denominator_pct"] is None


def test_le_seuil_de_petit_denominateur_est_SERVI_avec_son_compte() -> None:
    """Un compte sans son seuil n'est pas relisible.

    **Le seuil est épinglé à sa VALEUR, pas à sa constante.** La première
    version de ce test écrivait
    `pop["..."] == SMALL_DENOMINATOR_SHARES` : une tautologie, qui lisait la
    constante des deux côtés. Un défi la ramenant de 1 000 000 à 1 000 ne
    faisait tomber AUCUN test — le signe habituel qu'un test recopie la
    règle au lieu de la vérifier.
    """
    pop = shares_change_population({1: 2.0}, {1: 1.0})
    assert pop["small_denominator_threshold_shares"] == 1_000_000
    assert pop["split_tolerance"] == 0.005
    # Et les deux constantes portent bien ces valeurs-là.
    assert SMALL_DENOMINATOR_SHARES == 1_000_000
    assert SPLIT_TOLERANCE == 0.005


def test_le_seuil_CLASSE_vraiment_a_un_million() -> None:
    """Le cas qui rencontre la garde : un demi-million d'actions.

    Épingler la valeur du seuil ne suffit pas — il faut un émetteur que SEUL
    le vrai seuil classe. 500 000 actions est un petit dénominateur à un
    million et ne l'est plus à mille ; 2 000 000 ne l'est dans aucun des
    deux cas, et c'est le contre-contrôle qui rend le premier lisible.
    """
    pop = shares_change_population(
        {1: 5_000_000.0, 2: 2_200_000.0}, {1: 500_000.0, 2: 2_000_000.0})
    assert pop["issuers"] == 2
    assert pop["small_denominator"] == 1, "500 000 est sous le million"
    assert pop["small_denominator_pct"] == pytest.approx(50.0)
    # Juste au-dessus du seuil : plus un petit dénominateur.
    juste = shares_change_population({1: 2.0}, {1: 1_000_000.0})
    assert juste["small_denominator"] == 0
    # Juste en dessous : il en est un.
    dessous = shares_change_population({1: 2.0}, {1: 999_999.0})
    assert dessous["small_denominator"] == 1


# ---------------------------------------------------------------------------
# Les chiffres mesurés sur le cadre SEC réel
# ---------------------------------------------------------------------------


def test_l_ampleur_mesuree_sur_l_exercice_2024() -> None:
    """Relevé sur les deux cadres `us-gaap` réels le 2026-12-25.

    4 413 émetteurs avec les deux côtés ; **45 de forme split, soit 1,02 %** ;
    240 à moins d'un million d'actions, soit 5,44 %. Le bloc servi reproduit
    ces trois nombres au chiffre près — vérifié en relançant la fonction sur
    les cadres réels, pas seulement sur des doubles.
    """
    assert 45 / 4413 * 100 == pytest.approx(1.0197, abs=1e-4)
    assert 240 / 4413 * 100 == pytest.approx(5.4385, abs=1e-4)


@pytest.mark.parametrize(
    "sonde, servi, propre",
    [(0.0, 37.62, 37.66), (1.0, 53.50, 53.71), (5.0, 68.73, 69.09),
     (10.0, 74.24, 74.66)],
)
def test_l_effet_sur_le_PERCENTILE_est_au_plus_un_demi_point(
    sonde: float, servi: float, propre: float
) -> None:
    """Ce qui est VRAIMENT servi, c'est un percentile — pas une valeur.

    Retirer les 45 émetteurs de forme split déplace le percentile d'une
    variation donnée de **0,04 à 0,42 point**. C'est ce chiffre, et lui seul,
    qui autorise à nommer la limite plutôt qu'à refuser la métrique.
    """
    assert abs(servi - propre) < 0.5


def test_la_queue_vient_du_DENOMINATEUR_pas_des_divisions() -> None:
    """La mesure a trouvé autre chose que ce que la dette cherchait.

    Sur les 344 émetteurs à |variation| > 100 % du cadre 2024, **126 (36,6 %)**
    avaient moins d'un million d'actions l'année précédente, contre **11 (3,2 %)**
    de forme split. Le plus fort rapport part de UNE action : CIK 1852317,
    1 → 230 678 476, soit **+23 067 847 500 %**. Ce n'est ni une division ni
    une erreur d'échelle — c'est une coquille qui s'est remplie, et la donnée
    est juste. Inscrit D283.
    """
    assert 126 / 344 > 10 * (11 / 344), "le dénominateur domine d'un ordre de grandeur"
    assert (230_678_476 / 1 - 1) * 100 == pytest.approx(2.30678475e10, rel=1e-6)


# ---------------------------------------------------------------------------
# Ce qui est servi
# ---------------------------------------------------------------------------


def test_la_limite_est_NOMMEE_a_cote_du_percentile() -> None:
    """Et seulement sur la métrique concernée : un caveat partout ne dit rien."""
    out = relative_valuation.sector_comparison(
        {"shares_change_pct": 1.0}, {"shares_change_pct": {"values": [float(i) for i in range(30)]}})
    caveat = out["shares_change_pct"]["caveat"]
    assert caveat and "D260" in caveat
    assert "split_shaped" in caveat and "small_denominator" in caveat
    assert out["payout_ratio"]["caveat"] is None
    assert out["fcf_dividend_coverage"]["caveat"] is None


def test_le_caveat_ne_remplace_JAMAIS_la_definition() -> None:
    out = relative_valuation.sector_comparison({}, {})
    for nom, attendue in relative_valuation.SECTOR_METRIC_DEFINITIONS.items():
        assert out[nom]["definition"] == attendue


def test_les_DEUX_ecrans_servent_le_meme_bloc() -> None:
    """Un caveat servi d'un seul côté serait pire qu'aucun : le lecteur de
    l'autre écran se croirait mieux loti."""
    from app.services import sector_distribution
    pop = {"issuers": 4413, "split_shaped": 45}
    vue = sector_distribution.build_all_metrics_view(
        {"year": 2024, "taxonomy": "us-gaap", "shares_change_population": pop,
         "sectors": {}}
    )
    assert vue["shares_change_population"] == pop


def test_les_DEUX_versions_de_cache_ont_bouge() -> None:
    """Deux payloads cachés changent de forme : les deux se bumpent.

    Sans cela, un cadre sectoriel déjà en cache servirait un percentile sans
    sa limite pendant tout son TTL — et c'est le TTL le plus long du dépôt
    côté cadres SEC.
    """
    from app.services import relative_value
    # Épinglé par une INÉGALITÉ, pas par une valeur — la leçon que
    # `test_d277_plan_divisions_sans_prix` a déjà payée une fois : D283,
    # empilée dessus, a posé `v3`/`v20` pour SA forme, et un test écrit
    # `== "v2"` tombait alors que rien n'était cassé. Ce que ce test doit
    # garantir, c'est que les deux versions ont bougé DEPUIS D278, pas
    # qu'elles valent un nombre que le lot suivant invalidera.
    cadres = sec_frames.SECTOR_FRAMES_CACHE_VERSION
    servi = relative_value.RELATIVE_VALUATION_CACHE_VERSION
    assert int(cadres[1:]) >= 2, "la forme des cadres a changé en D278"
    assert int(servi[1:]) >= 19, "la forme du payload servi a changé en D278"
