"""D282 — la garde de forme de Piotroski RESTE, et la mesure dit pourquoi.

LA DETTE DEMANDAIT DE LEVER LA GARDE. Elle posait que
`/ticker/{s}/shareholder-returns` et le critere << n'a pas emis d'actions >>
de Piotroski << comparent les MEMES deux nombres >>, et que le refus de
`/quality` sur la FORME du depot (`foreign_private_issuer_share_basis_unknown`,
`quality_scores.py`) etait devenu une contrainte inutile depuis que D277 rend le
plan des divisions chargeable pour un deposant etranger.

LA MESURE, faite AVANT de toucher au code, la refute sur trois points, et la
garde reste. Panel : 6 deposants 20-F (TM, NVO, E, STLA, SONY, ING) et 2 temoins
10-K (AAPL, NVDA), 6 exercices chacun, lus en production le 2026-12-25.

1. LES DEUX CHEMINS NE COMPARENT PAS LES MEMES NOMBRES.
   `/shareholder-returns` sert `shares_concept: "shares_outstanding_diluted"` —
   la moyenne ponderee DILUEE, le denominateur du BPA. Piotroski lit
   `shares_outstanding_end`, le nombre de CLOTURE. Deux concepts, deux series,
   deux dates de depot.

2. POUR LE NOMBRE DE CLOTURE, LES DEUX POINTS VIENNENT SOUVENT DU MEME DEPOT,
   et un facteur de division indexe sur les DATES DE DEPOT vaut alors 1 par
   construction : il ne peut PAS voir la division. Sony, exercice 2025 : les
   deux points sont deposes le 2025-06-20, les nombres vont de 1 261 231 889 a
   6 149 810 645, et lever la garde servirait **+387,6 %** la ou la production
   sert **−0,79 %** sur le concept dilue (deux depots d'ecart, facteur 5).

3. POUR TOYOTA, LE PLAN DE YFINANCE NE CONTIENT PAS LA DIVISION QUE LES NOMBRES
   PORTENT. La division 5:1 de septembre 2021 sur l'action ordinaire est absente
   du plan de l'ADR `TM` (sa derniere entree est de 1991) : l'ADR n'a pas ete
   divise, c'est son RATIO qui a change. Les nombres de cloture passent pourtant
   de 2 766 153 000 a 13 979 743 000. Lever la garde servirait **+405,4 %**.

   C'est le point qui tranche la phrase de la dette : << le ratio d'ADR n'entre
   pas dans un rapport de deux nombres d'actions ordinaires >> est VRAI pour les
   deux nombres, et sans objet pour le PLAN — le plan lu est celui de l'ADR, et
   il ne decrit pas les divisions de l'action ordinaire.

BILAN CHIFFRE. Lever la garde ferait gagner le critere a **29 couples
(emetteur, exercice)** sur le panel, dont **au moins 5 porteraient une division
ou un changement de perimetre, pas une emission** : TM 2021 +405,4 %,
SONY 2025 +387,6 %, SONY 2022 −80,0 %, STLA 2021 +54,8 %, STLA 2024 +23,9 %.
Seul NVO est juste sur ses six exercices, et precisement parce que sa division
de 2023 tombe ENTRE deux depots.

CE QUE CE LOT FAIT : il garde la garde, il ecrit la mesure, et il POSE DES
TESTS qui tombent si une session future la leve. Mesures :
`docs/phase0/d282-garde-de-forme-piotroski.md`.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.services import quality_scores


def _point(an: int, valeur: float, forme: str, depose: str) -> dict[str, Any]:
    # `filed` est une CHAINE ISO : `_split_factor` la decoupe (`after[:10]`).
    return {"year": an, "value": valeur, "form": forme, "filed": depose}


def _fonds(points: list[dict[str, Any]], **autres: list[dict[str, Any]]) -> dict[str, Any]:
    """Un payload `/fundamentals/long` reduit a ce que `c_shares` lit."""
    concepts: dict[str, Any] = {"shares_outstanding_end": {"series": points}}
    for nom, serie in autres.items():
        concepts[nom] = {"series": serie}
    return {"concepts": concepts, "coverage": {}}


#: Sony, exercice 2025 : les DEUX points sont deposes le MEME jour, et la
#: division 5:1 du 2024-10-09 tombe entre les deux periodes rapportees.
#: Mesure du 2026-12-25 (`docs/phase0/d282-garde-de-forme-piotroski.md`).
SONY_MEME_DEPOT = [
    _point(2025, 6_149_810_645, "20-F", "2025-06-20"),
    _point(2024, 1_261_231_889, "20-F", "2025-06-20"),
]
SONY_PLAN = [(date(2024, 10, 9), Decimal("5"))]

#: Toyota : la division 5:1 de septembre 2021 EST dans les nombres, et n'est PAS
#: dans le plan de l'ADR, dont la derniere entree est de 1991.
TM_DIVISION_ABSENTE_DU_PLAN = [
    _point(2022, 13_979_743_000, "20-F", "2022-06-23"),
    _point(2021, 2_766_153_000, "20-F", "2021-06-24"),
]
TM_PLAN = [(date(1991, 6, 25), Decimal("1.1"))]


def _critere(fonds: dict[str, Any], an: int, plan: Any) -> dict[str, Any]:
    serie = quality_scores._Series(fonds)
    bloc = quality_scores.piotroski(serie, an, True, plan, None)
    return bloc["criteria"]["no_share_issuance"]


# --- La garde tient --------------------------------------------------------


def test_la_garde_de_forme_REFUSE_un_couple_20F_meme_avec_le_plan_charge():
    """Le test qui tombe si une session future leve la garde.

    Le plan est FOURNI : la garde est posee avant le controle du plan, donc le
    refus ne tient pas a son absence. C'est la propriete a conserver.
    """
    bloc = _critere(_fonds(SONY_MEME_DEPOT), 2025, SONY_PLAN)
    assert bloc["value"] is None
    assert bloc["passed"] is None
    assert bloc["reason"] == "foreign_private_issuer_share_basis_unknown"


def test_la_garde_est_posee_AVANT_le_controle_du_plan():
    """Sans plan non plus, c'est la FORME qui est nommee, et pas le plan.

    Deux raisons distinctes existent (`split_plan_unavailable`) : les confondre
    ferait croire qu'un plan charge suffirait.
    """
    bloc = _critere(_fonds(SONY_MEME_DEPOT), 2025, None)
    assert bloc["reason"] == "foreign_private_issuer_share_basis_unknown"
    assert bloc["reason"] != "split_plan_unavailable"


def test_un_couple_10K_passe_la_garde_et_se_calcule():
    """Le controle en sens inverse : la garde n'est pas un refus general."""
    points = [
        _point(2025, 15_000_000_000, "10-K", "2025-10-31"),
        _point(2024, 15_400_000_000, "10-K", "2024-11-01"),
    ]
    bloc = _critere(_fonds(points), 2025, [])
    assert bloc["value"] == pytest.approx(15_000 / 15_400 - 1)
    assert bloc["passed"] is True
    assert bloc["reason"] is None


# --- Ce que la levee de la garde servirait ---------------------------------


def _sans_garde(points: list[dict[str, Any]], an: int, plan: Any):
    """L'arithmetique de `c_shares` APRES la garde, rejouee telle quelle."""
    serie = quality_scores._Series(_fonds(points))
    maintenant = serie.value("shares_outstanding_end", an)
    avant = serie.value("shares_outstanding_end", an - 1)
    p_now = serie.point("shares_outstanding_end", an)
    p_bef = serie.point("shares_outstanding_end", an - 1)
    facteur = quality_scores._split_factor(plan, p_bef["filed"], p_now["filed"])
    if p_now["filed"] < p_bef["filed"]:
        facteur = 1 / quality_scores._split_factor(plan, p_now["filed"], p_bef["filed"])
    ajuste = avant * facteur
    return float(maintenant / ajuste - 1) * 100, float(facteur)


def test_SONY_le_facteur_de_DEPOT_vaut_1_quand_les_deux_points_sont_du_MEME_depot():
    """Le mecanisme du point 2, epingle : la division est INVISIBLE au facteur.

    Ce n'est pas un defaut du plan — il porte bien la division du 2024-10-09 —
    c'est que l'intervalle entre les deux DATES DE DEPOT est VIDE.
    """
    variation, facteur = _sans_garde(SONY_MEME_DEPOT, 2025, SONY_PLAN)
    assert facteur == 1.0, "les deux points sont deposes le meme jour"
    assert variation == pytest.approx(387.60, abs=0.01)
    assert variation > 300, "une division 5:1 lue comme une emission de +388 %"


def test_TM_le_plan_de_l_ADR_ne_porte_PAS_la_division_de_l_action_ordinaire():
    """Le mecanisme du point 3 : ici l'intervalle de depots est bon, le PLAN est muet."""
    variation, facteur = _sans_garde(TM_DIVISION_ABSENTE_DU_PLAN, 2022, TM_PLAN)
    assert facteur == 1.0, "aucune division de l'ADR entre 2021-06-24 et 2022-06-23"
    assert variation == pytest.approx(405.39, abs=0.01)
    assert variation > 300, "la division 5:1 de 2021 lue comme une emission de +405 %"


def test_les_DEUX_mecanismes_sont_DISTINCTS_et_aucun_plan_ne_les_couvre_ensemble():
    """Pourquoi un correctif ne peut pas etre << charger le plan >>.

    Sony : le plan contient la division, l'intervalle de depots ne la contient
    pas. Toyota : l'intervalle est bon, le plan ne contient pas la division. Un
    plan plus complet reglerait Toyota et pas Sony ; un facteur indexe sur les
    PERIODES et non sur les depots reglerait Sony et pas Toyota. Les deux
    exigent une donnee que les companyfacts ne portent pas.
    """
    sony_variation, sony_facteur = _sans_garde(SONY_MEME_DEPOT, 2025, SONY_PLAN)
    tm_variation, tm_facteur = _sans_garde(TM_DIVISION_ABSENTE_DU_PLAN, 2022, TM_PLAN)
    assert sony_facteur == tm_facteur == 1.0
    assert sony_variation != pytest.approx(tm_variation)
    # Et le plan de Sony PORTE bien sa division : le defaut n'est pas le plan.
    assert any(r == Decimal("5") for _, r in SONY_PLAN)
    # Le plan de Toyota s'arrete en 1991, trente ans avant la division.
    assert max(d for d, _ in TM_PLAN).year == 1991


def test_la_RAISON_servie_ne_promet_pas_qu_un_plan_suffirait():
    """Le nom compte : il dit << base inconnue >>, pas << plan absent >>."""
    assert "share_basis_unknown" in "foreign_private_issuer_share_basis_unknown"
    bloc = _critere(_fonds(SONY_MEME_DEPOT), 2025, SONY_PLAN)
    assert "plan" not in (bloc["reason"] or "")

# --- Les deux controles que les fixtures 20-F pures ne peuvent pas porter ---


#: Un emetteur qui CHANGE de regime de depot : l'exercice courant est un 10-K,
#: le comparatif vient encore d'un 20-F. La garde regarde LES DEUX points, et
#: c'est ce couple-la qui le prouve — sur deux points 20-F, ne regarder que le
#: plus recent donnerait la meme reponse, donc ne testerait rien.
BASCULE_20F_VERS_10K = [
    _point(2025, 1_000_000_000, "10-K", "2025-03-01"),
    _point(2024, 990_000_000, "20-F", "2024-03-01"),
]


def test_la_garde_regarde_LES_DEUX_points_et_pas_seulement_le_plus_recent():
    """Un comparatif depose en 20-F suffit a refuser, meme sous un 10-K courant.

    Les deux nombres doivent etre dans la MEME base : il ne sert a rien que le
    plus recent vienne d'un depot domestique si celui d'avant n'en vient pas.
    """
    bloc = _critere(_fonds(BASCULE_20F_VERS_10K), 2025, [])
    assert bloc["value"] is None
    assert bloc["reason"] == "foreign_private_issuer_share_basis_unknown"


#: Deux 10-K que SEPARE une division 4:1 — le cas que la garde laisse passer et
#: que le facteur doit corriger. Sans facteur : +296 %, une emission inventee.
DEUX_10K_AVEC_DIVISION = [
    _point(2021, 16_000_000_000, "10-K", "2021-10-29"),
    _point(2020, 4_040_000_000, "10-K", "2020-10-30"),
]
DIVISION_4_1 = [(date(2020, 12, 1), Decimal("4"))]


def test_un_couple_10K_SEPARE_PAR_UNE_DIVISION_est_remis_dans_la_MEME_base():
    """Le controle en sens inverse du lot : la garde passe, le facteur mord.

    C'est la moitie du mecanisme que la dette voulait etendre aux deposants
    etrangers, et elle fonctionne ici parce que la division tombe ENTRE LES DEUX
    DEPOTS — la condition que ni Sony ni Toyota ne remplissent.
    """
    bloc = _critere(_fonds(DEUX_10K_AVEC_DIVISION), 2021, DIVISION_4_1)
    assert bloc["reason"] is None
    # 4 040 x 4 = 16 160, donc une legere accretion et non une emission de +296 %.
    assert bloc["value"] == pytest.approx(16_000 / 16_160 - 1, rel=1e-9)
    assert bloc["passed"] is True
    brut = 16_000 / 4_040 - 1
    assert brut == pytest.approx(2.9604, abs=1e-4), "sans facteur : +296 %"


def test_sans_le_facteur_le_meme_couple_10K_servirait_une_emission_INVENTEE():
    """Ce qui arriverait si le facteur etait retire du calcul domestique."""
    variation, facteur = _sans_garde(DEUX_10K_AVEC_DIVISION, 2021, DIVISION_4_1)
    assert facteur == 4.0, "la division tombe entre les deux depots"
    assert variation == pytest.approx(-0.9901, abs=0.01)
    sans_facteur, _ = _sans_garde(DEUX_10K_AVEC_DIVISION, 2021, [])
    assert sans_facteur == pytest.approx(296.04, abs=0.01)

