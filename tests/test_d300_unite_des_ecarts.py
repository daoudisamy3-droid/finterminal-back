"""D300 — un écart de deux taux est en POINTS, et le catalogue le dit enfin.

D268 avait posé la règle et corrigé les courbes, ALFRED et `/macro/us/series` ;
le catalogue de `/macro/us/extended` était resté en dehors. Ces tests épinglent
ce qui a changé, ce qui n'a **pas** changé, et surtout ce que le correctif
laisse volontairement en place.
"""

from __future__ import annotations

from app.services import unit_labels
from app.services.macro_extended import (
    CORE_IN_GROUPS,
    EXTENDED_SERIES,
    SPREAD_SERIES,
    SPREAD_UNIT,
)

TOUT = {**EXTENDED_SERIES, **CORE_IN_GROUPS}


def test_the_spread_unit_is_derived_never_a_copied_string() -> None:
    """L'étiquette vient de `unit_labels`, pour qu'il n'y ait qu'un seul endroit.

    Écrire `"percentage_points"` en dur dans onze `SeriesSpec` aurait donné onze
    endroits à tenir en phase avec le module qui porte la règle.
    """
    assert SPREAD_UNIT == unit_labels.difference_unit("percent")
    assert SPREAD_UNIT == unit_labels.PERCENTAGE_POINTS


def test_exactly_the_eleven_spreads_carry_points_and_nothing_else_moved() -> None:
    """Onze, plus la règle de Sahm qui les précédait — et rien d'autre.

    `SAHM_RULE` portait `percentage_points` AVANT ce lot : c'est le mot qui
    existait déjà dans le vocabulaire du dépôt, et c'est lui qui a montré que
    les autres étaient mal étiquetées.
    """
    en_points = {k for k, s in TOUT.items() if s.unit == unit_labels.PERCENTAGE_POINTS}
    assert en_points == SPREAD_SERIES | {"SAHM_RULE"}
    assert len(SPREAD_SERIES) == 11


def test_the_set_spans_BOTH_registries_which_is_why_a_sweep_missed_two() -> None:
    """Le défaut du jour : il y a DEUX registres, pas un.

    Un balayage par mot-clé sur `EXTENDED_SERIES` seul ramène neuf séries sur
    onze. Les deux manquantes vivent dans `CORE_IN_GROUPS` — leur identifiant et
    leur libellé restent dans `FredClient`, donc leur `label` est vide ici et
    aucun mot-clé ne les attrape. Une absence constatée sur un sous-ensemble
    n'est pas une absence.

    Ce test tombe si quelqu'un range les onze dans un seul registre en croyant
    nettoyer : la leçon est la structure, pas la liste.
    """
    dans_core = SPREAD_SERIES & set(CORE_IN_GROUPS)
    assert dans_core == {"SPREAD_10Y_2Y", "HIGH_YIELD_SPREAD"}
    assert all(CORE_IN_GROUPS[k].label == "" for k in dans_core)


def test_every_ICE_BofA_option_adjusted_spread_is_in_points() -> None:
    """Un OAS EST un écart à la courbe du Trésor : les six, sans exception.

    Vérifié par l'identifiant FRED (`BAML…`) et non par le nom de la clé :
    `HIGH_YIELD_SPREAD` ne porte pas `OAS` dans son nom, et c'est exactement
    celle qu'un tri par nom laisse passer.
    """
    oas = {k for k, s in TOUT.items() if s.series_id.startswith("BAML")}
    assert len(oas) == 6
    assert oas <= SPREAD_SERIES
    assert all(TOUT[k].unit == unit_labels.PERCENTAGE_POINTS for k in oas)


def test_no_value_is_converted_only_the_label() -> None:
    """Le correctif NOMME, il ne convertit pas. Les identifiants sont intacts.

    Un écart servi en points de base vaudrait 17 là où il vaut 0,17 : si une
    conversion s'était glissée ici, c'est la valeur qui aurait bougé, pas
    l'étiquette. Les identifiants FRED sont la preuve que la série servie est
    toujours la même.
    """
    attendus = {
        "SPREAD_10Y_3M": "T10Y3M",
        "SPREAD_10Y_2Y": "T10Y2Y",
        "IG_OAS": "BAMLC0A0CM",
        "BBB_OAS": "BAMLC0A4CBBB",
        "CCC_OAS": "BAMLH0A3HYC",
        "EM_CORP_OAS": "BAMLEMCBPIOAS",
        "EURO_HY_OAS": "BAMLHE00EHYIOAS",
        "HIGH_YIELD_SPREAD": "BAMLH0A0HYM2",
        "BAA_SPREAD_10Y": "BAA10Y",
        "AAA_SPREAD_10Y": "AAA10Y",
        "TERM_PREMIUM_10Y": "THREEFYTP10",
    }
    assert set(attendus) == SPREAD_SERIES
    for cle, identifiant in attendus.items():
        assert TOUT[cle].series_id == identifiant, cle


def test_the_served_variation_of_a_spread_stays_in_points() -> None:
    """`change_*_pct` doit rester `null` sur un écart : un % d'un écart n'a pas de sens.

    C'est `rate_like` qui le garantit, et il valait déjà `True` sur les onze.
    Sans lui, un écart passant de 0,10 à 0,20 point servirait « +100 % », un
    chiffre juste arithmétiquement et illisible financièrement.
    """
    assert all(TOUT[k].rate_like is True for k in SPREAD_SERIES)


def test_the_breakevens_stay_in_percent_and_that_is_a_DECISION() -> None:
    """Ce que le correctif NE fait pas, et pourquoi — sinon quelqu'un le « finira ».

    Les points morts d'inflation se CALCULENT comme une différence (FRED publie
    T10YIE = DGS10 − DFII10) mais se LISENT comme un taux : « inflation
    anticipée à 2,3 % » est un pourcentage de hausse des prix, pas un écart
    entre deux rendements. Le 5y5y en dérive et suit.

    Ce test n'affirme pas que c'est la seule lecture possible. Il empêche que
    l'étiquette change SANS décision, dans un sens comme dans l'autre.
    """
    for cle in ("BREAKEVEN_5Y", "BREAKEVEN_10Y", "FORWARD_INFLATION_5Y5Y"):
        assert TOUT[cle].unit == "percent", cle
        assert cle not in SPREAD_SERIES


def test_the_two_SLOOS_balances_are_left_open_not_silently_settled() -> None:
    """Les soldes nets SLOOS sont une vraie question, inscrite et non tranchée.

    « Net percentage of banks tightening » est une part qui durcit MOINS une
    part qui assouplit : structurellement une différence de deux pourcentages,
    donc des points par la règle de `unit_labels`. Mais c'est aussi un indice de
    diffusion, dont la convention de publication dit « percent ».

    Changer leur étiquette change ce que le front affiche : la question est
    portée à la file plutôt que réglée au passage d'un autre lot.
    """
    for cle in ("SLOOS_CI_LARGE", "SLOOS_CI_SMALL"):
        assert TOUT[cle].unit == "percent", cle
        assert cle not in SPREAD_SERIES


def test_a_plain_yield_is_still_a_percent() -> None:
    """Le contrôle en sens inverse : on n'a pas repeint tout le catalogue.

    Un rendement du Trésor est un pourcentage et le reste. Si ce test tombe,
    c'est que la règle a été appliquée aux TERMES au lieu des DIFFÉRENCES.
    """
    for cle in ("TREASURY_10Y", "TREASURY_2Y", "MOODYS_AAA", "TIPS_10Y", "SOFR"):
        assert TOUT[cle].unit == "percent", cle
