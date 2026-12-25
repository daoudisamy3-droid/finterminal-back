"""Composition d'ISDW, et les écarts sectoriels du portefeuille contre elle.

Toutes les valeurs de ce fichier sont MESURÉES le 2026-10-04 et écrites dans
`docs/phase0/benchmark-isdw-composition.md`. Les décisions qu'elles fondent
vivent dans `docs/benchmark-isdw-composition.md`. Aucune valeur synthétique :
les poids du fonds viennent de `yf.Ticker("ISDW.L").funds_data`, l'exposition
sectorielle du portefeuille du bloc `totals.sector_exposure` que
`/portfolio/summary` sert réellement.

Ce fichier verrouille cinq choses, dans l'ordre de ce qui casserait le plus
silencieusement :

1. **La correspondance des DEUX nomenclatures sectorielles** — table explicite
   11↔11, jamais un rapprochement de chaînes. Une heuristique « minuscules,
   souligné → espace » réussit 7 paires sur 11 et échoue sur les 4 faux amis
   (`consumer_cyclical`, `consumer_defensive`, `basic_materials`,
   `financial_services`). Sept sur onze fabriquerait un écart qui somme presque
   à zéro, donc qui a l'air juste.
2. **L'UNITÉ des frais** — `0.006` (fraction) chez `fund_operations` contre
   `0.6` (pourcentage) chez `.info`. Deux témoins qui concordent, qui ne
   s'additionnent jamais, et dont la confusion vaut un facteur 100. C'est la
   classe de défaut déjà payée sur `GBp` ×100.
3. **La garde « ce n'est pas un fonds »** — et le faux vert qui s'y cache :
   `funds_data.description` RÉPOND sur MSFT, avec le résumé d'activité de
   Microsoft. Une sonde écrite sur ce champ déclarerait une action ordinaire
   « fonds valide avec description ».
4. **Qu'un écart sectoriel SOMME** — les onze secteurs sont énumérés, les sept
   que le portefeuille ne détient pas compris, et la part sans secteur connu
   n'est jamais jetée en silence.
5. **Que rien ne ressemble à un conseil.** Un écart se mesure ; aucun
   « sous-exposé », aucun « à renforcer », aucun seuil.
"""

from __future__ import annotations

import inspect
from datetime import datetime, timezone

import pytest

from app.config import CACHE_TTL
from app.config_portfolio import PORTFOLIO_BENCHMARK
from app.models.universe import SECTOR_TAXONOMY
from app.services import benchmark_composition as BC
from app.services.portfolio_service import compute_sector_exposure

# --- LES MESURES, telles quelles -------------------------------------------
#
# `yf.Ticker("ISDW.L").funds_data.sector_weightings` au 2026-10-04. Recopié à
# la virgule près, `healthcare` compris : il vaut `0.122600004` et NON
# `0.1226`, ce qui fait que la somme vaut `1.000000004` et pas `1.0`. Arrondir
# ici ferait passer un test que la vraie donnée fait échouer.
ISDW_SECTOR_WEIGHTINGS = {
    "realestate": 0.0029,
    "consumer_cyclical": 0.0588,
    "basic_materials": 0.0950,
    "consumer_defensive": 0.0325,
    "technology": 0.4351,
    "communication_services": 0.0022,
    "financial_services": 0.0,
    "utilities": 0.0082,
    "industrials": 0.1302,
    "energy": 0.1125,
    "healthcare": 0.122600004,
}

#: La MÊME composition relue le 2026-12-25 (D284). Elle est là parce que la
#: fixture ci-dessus est un TIRAGE CHANCEUX : sa somme tombe à zéro quantum de
#: 1,0000, et la tolérance de 1e-6 avait été calibrée là-dessus. Celle-ci
#: s'écarte d'UN quantum de 1e-4 — le cas ordinaire, mesuré sur 6 fonds sur 8.
ISDW_POIDS_2026_12_25 = {
    "realestate": 0.0087,
    "consumer_cyclical": 0.0779,
    "basic_materials": 0.0858,
    "consumer_defensive": 0.035,
    "technology": 0.4179,
    "communication_services": 0.00090000004,
    "financial_services": 0.0022,
    "utilities": 0.0081,
    "industrials": 0.1229,
    "energy": 0.12100001,
    "healthcare": 0.1195,
}

ISDW_TOP_HOLDINGS = [
    {"symbol": "MSFT", "name": "Microsoft Corp", "weight": 0.1376309},
    {"symbol": "MU", "name": "Micron Technology Inc", "weight": 0.0399684},
    {"symbol": "TSLA", "name": "Tesla Inc", "weight": 0.0372889},
    {"symbol": "AMD", "name": "Advanced Micro Devices Inc", "weight": 0.0288628},
    {"symbol": "ASML.AS", "name": "ASML Holding NV", "weight": 0.025572801},
    {"symbol": "XOM", "name": "ExxonMobil Holdings Corp", "weight": 0.024723101},
    {"symbol": "JNJ", "name": "Johnson & Johnson", "weight": 0.0245087},
    {"symbol": "CSCO", "name": "Cisco Systems Inc", "weight": 0.0164967},
    {"symbol": "INTC", "name": "Intel Corp", "weight": 0.014928499},
    {"symbol": "LRCX", "name": "Lam Research Corp", "weight": 0.014339},
]

ISDW_ASSET_CLASSES = {
    "cashPosition": 0.0032,
    "stockPosition": 0.9968,
    "bondPosition": 0.0,
    "preferredPosition": 0.0,
    "convertiblePosition": 0.0,
    "otherPosition": 0.0,
}

ISDW_FUND_OVERVIEW = {
    "categoryName": None,
    "family": "BlackRock Asset Management Ireland - ETF",
    "legalType": "Exchange Traded Fund",
}

# Le relevé brut de `funds_data`, sous la forme que `YFinanceService` rend.
RAW_ISDW = {
    "sector_weightings": ISDW_SECTOR_WEIGHTINGS,
    "top_holdings": ISDW_TOP_HOLDINGS,
    "asset_classes": ISDW_ASSET_CLASSES,
    "fund_overview": ISDW_FUND_OVERVIEW,
    # `description` est la chaîne VIDE côté amont, pas `None`.
    "description": "",
    "expense_ratio": 0.006,
    "holdings_turnover": 0.32950002,
}

# `totals.sector_exposure` RÉELLEMENT servi par `/portfolio/summary` le
# 2026-10-04 (prix du 2026-10-02). Quatre secteurs sur onze, inconnu à zéro.
PORTFOLIO_SECTOR_EXPOSURE = {
    "basis": "current_value_eur",
    "taxonomy": "gics_sector_level_1",
    "total_eur": 311.80401646735544,
    "unpriced_lines": 0,
    "by_sector": {
        "Energy": {
            "value_eur": 47.59993947372489,
            "pct": 0.15265980218285097,
            "lines": 1,
        },
        "Health Care": {
            "value_eur": 70.70950704901585,
            "pct": 0.226775484966913,
            "lines": 1,
        },
        "Information Technology": {
            "value_eur": 148.16271043894304,
            "pct": 0.47517896696002004,
            "lines": 3,
        },
        "Materials": {
            "value_eur": 45.3318595056717,
            "pct": 0.14538574589021613,
            "lines": 1,
        },
    },
    "unknown": {"value_eur": 0.0, "pct": 0.0, "lines": 0, "tickers": []},
}

AS_OF = datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc)


def _composition(**over):
    raw = dict(RAW_ISDW)
    raw.update(over)
    return BC.build_composition(
        raw,
        symbol=PORTFOLIO_BENCHMARK["symbol"],
        currency=PORTFOLIO_BENCHMARK["currency"],
        name=PORTFOLIO_BENCHMARK["name"],
        as_of=AS_OF,
    )


def _gaps(exposure=None, weights=None):
    return BC.build_sector_gaps(
        ISDW_SECTOR_WEIGHTINGS if weights is None else weights,
        PORTFOLIO_SECTOR_EXPOSURE if exposure is None else exposure,
        symbol=PORTFOLIO_BENCHMARK["symbol"],
        valuation_date="2026-10-02",
        as_of=AS_OF,
    )


# ===========================================================================
# 1. LA CORRESPONDANCE DES DEUX NOMENCLATURES — l'arbitrage central
# ===========================================================================


def test_the_mapping_is_a_bijection_between_the_eleven_measured_keys_and_GICS():
    """11 clés Yahoo mesurées ↔ 11 valeurs GICS, sans reste d'aucun côté.

    Un secteur de plus d'un côté ferait silencieusement tomber une part de
    l'écart hors du total, et l'écart continuerait de sommer presque à zéro.
    """
    assert set(BC.YAHOO_TO_GICS) == set(ISDW_SECTOR_WEIGHTINGS)
    assert len(BC.YAHOO_TO_GICS) == 11
    # Bijection : autant de valeurs distinctes que de clés.
    assert len(set(BC.YAHOO_TO_GICS.values())) == 11
    # Et les valeurs sont EXACTEMENT la taxonomie du portefeuille, telle que
    # `universe.sector` la porte — pas un libellé voisin.
    assert set(BC.YAHOO_TO_GICS.values()) == set(BC.GICS_SECTORS)
    assert BC.GICS_TAXONOMY == SECTOR_TAXONOMY == "gics_sector_level_1"


def test_every_sector_the_portfolio_actually_holds_is_in_the_mapping():
    """Les 4 secteurs réellement détenus se rapprochent tous. Mesuré, pas supposé."""
    held = set(PORTFOLIO_SECTOR_EXPOSURE["by_sector"])
    assert held == {"Energy", "Health Care", "Information Technology", "Materials"}
    assert held <= set(BC.GICS_TO_YAHOO)


def test_string_matching_would_get_SEVEN_of_eleven_pairs_WRONG():
    """La mesure qui interdit l'heuristique, et qui dit lesquelles elle rate.

    « minuscules, souligné → espace » ne rapproche correctement que **4 paires
    sur 11**. Les 7 autres se ratent de trois façons :

    - un libellé GICS qui porte un mot de PLUS (`technology` ->
      Information Technology) ou de MOINS (`basic_materials` -> Materials,
      `financial_services` -> Financials) ;
    - un synonyme sans aucun mot commun (`consumer_cyclical` ->
      Consumer Discretionary, `consumer_defensive` -> Consumer Staples) ;
    - une césure que Yahoo ne met pas (`realestate` -> Real Estate,
      `healthcare` -> Health Care).

    4 bonnes sur 11 est pire qu'aucune correspondance : les 7 poids ratés
    tombent hors du total, et l'écart sectoriel somme quand même presque à
    zéro — donc il se lit comme juste.
    """

    def naive(key: str) -> str:
        return key.replace("_", " ")

    wrong = {
        key
        for key, gics in BC.YAHOO_TO_GICS.items()
        if naive(key) != gics.lower()
    }
    assert wrong == {
        "basic_materials",  # -> Materials
        "consumer_cyclical",  # -> Consumer Discretionary
        "consumer_defensive",  # -> Consumer Staples
        "financial_services",  # -> Financials
        "healthcare",  # -> Health Care
        "realestate",  # -> Real Estate
        "technology",  # -> Information Technology
    }
    assert len(wrong) == 7
    assert len(BC.YAHOO_TO_GICS) - len(wrong) == 4
    # Et la table, elle, les rapproche correctement.
    assert BC.YAHOO_TO_GICS["realestate"] == "Real Estate"
    assert BC.YAHOO_TO_GICS["basic_materials"] == "Materials"
    assert BC.YAHOO_TO_GICS["consumer_cyclical"] == "Consumer Discretionary"
    assert BC.YAHOO_TO_GICS["consumer_defensive"] == "Consumer Staples"
    assert BC.YAHOO_TO_GICS["technology"] == "Information Technology"
    assert BC.YAHOO_TO_GICS["financial_services"] == "Financials"
    assert BC.YAHOO_TO_GICS["healthcare"] == "Health Care"


def test_an_unknown_benchmark_sector_key_is_NAMED_never_dropped_nor_guessed():
    """Une clé amont inconnue ne s'additionne pas : elle se nomme.

    Le jour où Yahoo ajoute ou renomme un secteur, son poids ne doit NI
    disparaître du total NI être rapproché par ressemblance.
    """
    weights = dict(ISDW_SECTOR_WEIGHTINGS)
    weights["crypto_assets"] = 0.01
    out = _gaps(weights=weights)
    assert out["unmapped"]["benchmark_sector_keys"] == ["crypto_assets"]
    assert out["unmapped"]["benchmark_weight_unmapped"] == pytest.approx(0.01)
    # Non rapprochée, donc absente des lignes d'écart…
    assert "crypto_assets" not in {g["benchmark_sector_key"] for g in out["gaps"]}
    # …et le total le DIT, au lieu de boucler sur un faux zéro.
    assert out["totals"]["gap_sum_closes"] is False


# ===========================================================================
# 2. LES POIDS SECTORIELS — et la somme qui n'est PAS 1,0000
# ===========================================================================


def test_the_measured_sector_weights_do_NOT_sum_to_exactly_one():
    """La mesure qui contredit l'intuition, et que le code doit encaisser.

    `healthcare` vaut `0.122600004` : signature d'un `float32` élargi en
    amont. La somme vaut `1.000000004`. Un test écrit sur l'égalité exacte
    aurait échoué sur la vraie donnée.

    **Et cette fixture était un TIRAGE CHANCEUX** (D284) : sa somme tombe à
    zéro quantum de 1,0000, ce que la source ne promet pas. Huit fonds mesurés
    le 2026-12-25 s'en écartent de `-1`, `0` ou `+1` quantum de `1e-4`.
    """
    total = sum(ISDW_SECTOR_WEIGHTINGS.values())
    assert total != 1.0
    assert total == pytest.approx(1.000000004, abs=1e-12)
    assert abs(total - 1.0) < BC.WEIGHT_SUM_TOLERANCE
    # La tolérance est DÉRIVÉE du pas de la source, pas choisie : c'est la
    # dérivation qui est le contrat, et non le nombre qu'elle produit.
    assert BC.SECTOR_WEIGHT_QUANTUM == 1e-4
    assert BC.WEIGHT_SUM_TOLERANCE == 3 * BC.SECTOR_WEIGHT_QUANTUM


def test_la_tolerance_est_ENCADREE_par_les_deux_inegalites_qui_la_justifient():
    """D284. Les deux bornes, vérifiées ici plutôt qu'affirmées en commentaire.

    Un facteur 3 sans ses bornes serait le plus petit nombre qui fait passer le
    test. Les deux inégalités disent pourquoi 3 et pas 1, et pourquoi pas 6.
    """
    # (1) au-dessus de l'écart OBSERVÉ le plus grand — un quantum, et non la
    #     borne théorique de onze arrondis (5,5e-04), écartée exprès.
    ecart_observe_max = 1.00008e-4
    assert BC.WEIGHT_SUM_TOLERANCE > ecart_observe_max
    assert BC.WEIGHT_SUM_TOLERANCE / ecart_observe_max == pytest.approx(3.0, abs=0.01)
    assert BC.WEIGHT_SUM_TOLERANCE < 5.5e-4, (
        "la borne théorique est écartée : elle ne laisse que 1,6 fois de marge"
    )
    # (2) sous le moindre poids RÉELLEMENT servi, sinon la garantie disparaît
    #     au lieu d'être corrigée. ISDW.L sert 0,09 % sur un secteur.
    moindre_poids_servi = 0.00090000004
    assert BC.WEIGHT_SUM_TOLERANCE < moindre_poids_servi
    assert moindre_poids_servi / BC.WEIGHT_SUM_TOLERANCE == pytest.approx(3.0, abs=0.01)


def test_un_secteur_MANQUANT_fait_toujours_tomber_la_garantie():
    """D284, troisième point : la tolérance ne doit pas supprimer le contrôle.

    Le cas que la garantie existe pour attraper est une composition incomplète.
    On le rejoue aux deux échelles : un secteur ordinaire (~1 %) et le PLUS
    PETIT secteur réellement servi (0,09 %), qui est le cas limite.
    """
    for secteur in ("energy", "utilities"):
        ampute = {k: v for k, v in ISDW_SECTOR_WEIGHTINGS.items() if k != secteur}
        manquant = ISDW_SECTOR_WEIGHTINGS[secteur]
        if manquant == 0.0:
            continue  # un zéro mesuré retiré ne change pas la somme
        assert abs(sum(ampute.values()) - 1.0) > BC.WEIGHT_SUM_TOLERANCE, (
            f"un {secteur} manquant ({manquant}) doit faire tomber la garantie"
        )
    # Le cas limite : le plus petit poids NON NUL de la fixture.
    petit = min(
        (k for k, v in ISDW_SECTOR_WEIGHTINGS.items() if v > 0),
        key=lambda k: ISDW_SECTOR_WEIGHTINGS[k],
    )
    sans_petit = {k: v for k, v in ISDW_SECTOR_WEIGHTINGS.items() if k != petit}
    assert abs(sum(sans_petit.values()) - 1.0) > BC.WEIGHT_SUM_TOLERANCE


def test_la_tolerance_de_la_SOURCE_et_celle_de_NOTRE_arithmetique_sont_SEPAREES():
    """D284. Une seule constante faisait TROIS métiers.

    Elle jugeait la somme servie par Yahoo (quantifiée au centième de point),
    une identité arithmétique que ce module calcule lui-même, et le fait qu'une
    part non classée du portefeuille soit nulle. La desserrer pour la première
    aurait laissé lire **0,03 % de portefeuille non classé** comme « rien n'est
    non classé ». Même leçon qu'en D278 : une constante lue des deux côtés rend
    un test vert des deux côtés.
    """
    assert BC.EXACTNESS_TOLERANCE == 1e-6
    assert BC.EXACTNESS_TOLERANCE < BC.WEIGHT_SUM_TOLERANCE
    assert BC.WEIGHT_SUM_TOLERANCE / BC.EXACTNESS_TOLERANCE == pytest.approx(300.0)


def test_the_composition_serves_the_sum_it_measured_never_a_rounded_one():
    out = _composition()["sector_weightings"]
    assert out["count"] == 11
    assert out["sum"] == pytest.approx(1.000000004, abs=1e-12)
    assert out["sums_to_one"] is True
    assert out["sum_tolerance"] == 3 * BC.SECTOR_WEIGHT_QUANTUM
    assert out["taxonomy"] == BC.BENCHMARK_SECTOR_TAXONOMY == "yahoo_fund_sector"


def test_une_somme_ECARTEE_D_UN_QUANTUM_est_bien_ACCEPTEE():
    """D284, le test de COMPORTEMENT — et il manquait.

    Trois défis sont tombés à ZÉRO sur la première version de ce lot : remettre
    les deux tolérances en une, desserrer l'identité arithmétique, et ARRONDIR la
    somme avant de la juger ne faisaient tomber aucun test. La raison est la même
    pour les trois — les tests épinglaient les CONSTANTES et leur rapport, jamais
    la CONSÉQUENCE. Même défaut que celui que ce lot corrige, commis en le
    corrigeant.

    Celui-ci rejoue la composition RÉELLE du 2026-12-25, écartée d'un quantum :
    `sums_to_one` doit valoir `True`, et `sum` doit porter la somme MESURÉE.
    """
    out = _composition(sector_weightings=dict(ISDW_POIDS_2026_12_25))
    bloc_poids = out["sector_weightings"]
    assert bloc_poids["count"] == 11
    assert bloc_poids["sum"] == pytest.approx(0.99990001004, abs=1e-12)
    assert bloc_poids["sum"] != 1.0
    assert bloc_poids["sums_to_one"] is True, (
        "un écart d'UN quantum est le cas ordinaire, pas une composition fausse"
    )
    # Et la somme servie n'est JAMAIS arrondie : c'est elle qui rend l'écart
    # lisible, et un `round(total, 4)` la ramènerait exactement à 0,9999.
    assert round(bloc_poids["sum"], 4) != 1.0


def test_une_part_NON_CLASSEE_minuscule_ne_FERME_PAS_l_ecart():
    """D284 : ce que la fusion des deux tolérances laissait passer.

    0,03 % du portefeuille non classé — sous les trois quanta de la tolérance de
    SOURCE, très au-dessus de celle de notre arithmétique. Avec une tolérance
    unique desserrée, ce portefeuille se lisait « rien n'est non classé ».
    """
    expose = {
        **PORTFOLIO_SECTOR_EXPOSURE,
        "unknown": {"value_eur": 0.1, "pct": 0.0003, "lines": 1, "tickers": ["ZZZZ"]},
    }
    totaux = _gaps(exposure=expose)["totals"]
    assert totaux["portfolio_unknown_pct"] == pytest.approx(0.0003)
    assert totaux["portfolio_unknown_pct"] < BC.WEIGHT_SUM_TOLERANCE
    assert totaux["portfolio_unknown_pct"] > BC.EXACTNESS_TOLERANCE
    assert totaux["gap_sum_closes"] is False, (
        "0,03 % de portefeuille non classé n'est pas « rien n'est non classé »"
    )


def test_l_identite_de_somme_tient_PAR_CONSTRUCTION_et_ne_se_defie_pas():
    """D284, la limite de la vérification — dite plutôt que masquée.

    `EXACTNESS_TOLERANCE` a deux emplois. Celui de la part non classée se teste
    (ci-dessus). L'autre — l'identité `gap_sum == mapped_pct - benchmark_pct` —
    tient PAR CONSTRUCTION, ce module la calculant lui-même : aucune entrée ne
    peut la faire dévier dans la bande où un desserrement se verrait. Un défi qui
    l'élargit ne fait donc tomber aucun test, **et c'est une propriété du
    garde-fou**, qui n'attrape qu'un défaut futur de cette arithmétique.

    Ce test dit ce qui EST vérifiable : l'identité ferme exactement, bien plus
    serré que la tolérance de source. Épingler la constante lue à cette ligne-là
    serait épingler l'implémentation, donc refaire le défaut que ce lot corrige.
    """
    t = _gaps()["totals"]
    ecart = abs(t["gap_sum_pct"] - (t["portfolio_mapped_pct"] - t["benchmark_pct"]))
    assert ecart < 1e-15, "l'identité ferme au bit près, pas à la tolérance près"
    assert ecart < BC.EXACTNESS_TOLERANCE < BC.WEIGHT_SUM_TOLERANCE


def test_l_ecart_FERME_quand_rien_n_est_non_classe():
    """Le contrôle de l'autre côté : la garde n'est pas devenue un refus constant."""
    assert _gaps()["totals"]["gap_sum_closes"] is True


def test_financial_services_at_zero_is_a_MEASURED_zero_and_is_served():
    """`0.0` n'est pas un trou : la clé se sert, sinon « pas mesuré » se lirait.

    Ce zéro n'est PAS la signature du filtre AAOIFI (D286) : la même ligne
    valait 0,0022 le 2026-12-25 (`ISDW_POIDS_2026_12_25`), classement Yahoo.
    """
    out = _composition()["sector_weightings"]
    assert out["weights"]["financial_services"] == 0.0
    assert "financial_services" in out["weights"]
    assert out["zero_weight_sectors"] == ["financial_services"]


# ===========================================================================
# 3. LES PRINCIPALES POSITIONS — jamais « la composition »
# ===========================================================================


def test_the_top_holdings_cover_36_percent_and_the_payload_SAYS_so():
    """36,43 % du fonds. Le reste n'est pas servi, et ça doit être lisible.

    Sans ces trois champs, un consommateur normaliserait dix poids à 100 % en
    croyant tenir le fonds.
    """
    out = _composition()["top_holdings"]
    assert out["count"] == 10
    assert out["weight_covered"] == pytest.approx(0.364319801, abs=1e-9)
    assert out["weight_not_covered"] == pytest.approx(0.635680199, abs=1e-9)
    assert out["is_complete_portfolio"] is False
    assert out["weight_covered"] + out["weight_not_covered"] == pytest.approx(1.0)


def test_the_ten_lines_are_never_CLAIMED_to_be_the_composition():
    """Le mot est réservé, et quand il apparaît c'est pour être NIÉ.

    Aucun champ ne s'appelle `composition`, aucun libellé n'affirme que ces
    dix lignes en sont une, et la note le dit explicitement — « pas sa
    composition ». Nier est précisément le travail de ce champ : un test qui
    bannirait le mot interdirait de démentir.
    """
    out = _composition()["top_holdings"]
    assert "composition" not in out  # aucun CHAMP de ce nom
    note = out["note"].lower()
    assert "pas sa composition" in note
    assert "weight_covered" in out["note"]
    assert out["is_complete_portfolio"] is False


def test_holdings_keep_their_yahoo_symbol_suffix_and_serve_both_units():
    out = _composition()["top_holdings"]["holdings"]
    assert out[0] == {
        "symbol": "MSFT",
        "name": "Microsoft Corp",
        "weight": 0.1376309,
        "weight_pct": pytest.approx(13.76309),
    }
    # `ASML.AS` : des symboles Yahoo avec suffixe de place, pas des émetteurs.
    assert "ASML.AS" in {h["symbol"] for h in out}
    # L'ordre amont (décroissant) est conservé, jamais retrié sur le nom.
    assert [h["weight"] for h in out] == sorted(
        (h["weight"] for h in out), reverse=True
    )


# ===========================================================================
# 4. LES FRAIS — une source nommée, une unité ÉPINGLÉE
# ===========================================================================


def test_the_expense_ratio_is_served_as_a_FRACTION_and_the_unit_is_pinned():
    """`0.006`, et `0.6` à côté — jamais l'un pris pour l'autre.

    Les deux témoins mesurés disent 0,60 % : `fund_operations` en fraction,
    `.info.netExpenseRatio` en pourcentage. `0.006 * 100 == 0.6` exactement.
    Confondre les unités vaut un facteur 100 — la classe de défaut de `GBp`.
    """
    fees = _composition()["fees"]
    assert fees["expense_ratio"] == 0.006
    assert fees["unit"] == "fraction"
    assert fees["expense_ratio_pct"] == pytest.approx(0.6)
    assert 0.006 * 100 == 0.6
    # La source est NOMMÉE, pas devinée : c'est elle qui fixe l'unité.
    assert fees["source"] == (
        "yfinance.funds_data.fund_operations:Annual Report Expense Ratio"
    )


def test_fund_overview_is_NOT_where_the_fees_live():
    """`feesExpensesInvestment` est ABSENTE du `fund_overview` mesuré.

    Trois clés seulement. Chercher les frais là rendrait `null` sur un fonds
    qui les publie.
    """
    assert set(ISDW_FUND_OVERVIEW) == {"categoryName", "family", "legalType"}
    assert "feesExpensesInvestment" not in ISDW_FUND_OVERVIEW
    assert _composition()["fund_overview"]["family"] == (
        "BlackRock Asset Management Ireland - ETF"
    )


def test_an_absent_expense_ratio_is_null_never_zero():
    """Un fonds sans ratio publié n'a pas des frais nuls : il a un inconnu."""
    fees = _composition(expense_ratio=None)["fees"]
    assert fees["expense_ratio"] is None
    assert fees["expense_ratio_pct"] is None
    # L'unité reste déclarée : elle décrit le champ, pas la valeur.
    assert fees["unit"] == "fraction"


# ===========================================================================
# 4 bis. L'UNITÉ DU TAUX DE ROTATION — mesurée sur 24 fonds, pas supposée
#
# Mesures : `docs/phase0/benchmark-turnover-unit.md` (2026-10-04).
#
# Le champ était servi en NOMBRE NU : rien ne disait si `0.32950002` valait
# 32,95 % ou 0,33 %. Un facteur 100, exactement la classe de défaut déjà payée
# sur `GBp` et déjà traitée sur les frais.
#
# Ce qui tranche n'est PAS un second témoin dans une autre unité — il n'en
# existe pas pour cette ligne (cf. le test dédié). C'est la comparaison
# INTER-FONDS sur la MÊME ligne de `fund_operations`.
# ===========================================================================

# `funds_data.fund_operations` relevé le 2026-10-04, ligne `Annual Holdings
# Turnover`, colonne DU FONDS puis colonne `Category Average`. Recopié tel
# quel. Ces valeurs ne sont PAS des fixtures de calcul : elles sont la preuve
# de l'unité, et un test les relit.
TURNOVER_BY_FUND = {
    # symbole: (colonne du fonds, colonne Category Average)
    "ISDW.L": (0.32950002, None),  # non catégorisé chez Yahoo -> pas de moyenne
    "VOO": (0.02, 0.9461),
    "VTI": (0.03, 0.9461),
    "SPY": (0.03, 0.9461),
    "QQQ": (0.0, 0.6156),
    "TQQQ": (0.25, None),
    "UVXY": (0.0, None),
    "ARKK": (0.43, 0.9136),
    "HYG": (0.22, 0.7432),
    "JNK": (0.78, 0.7432),
    "AGG": (0.62, 1.2448),
    "DBMF": (0.0, 1.0842),
    "KMLM": (2.51, 1.0842),
    "BOND": (4.35, 1.6444),
    "BIL": (6.35, 0.6276),
}

# `Ticker.info["annualHoldingsTurnover"]`, même date, sur les 15 ETF ci-dessus
# PLUS 9 fonds communs. ABSENT sur les 15 ETF sans exception ; présent sur les
# 9 fonds communs, qui rendent en échange `<NA>` sur la ligne
# `fund_operations`. `_ABSENT` distingue « la clé n'existe pas » de « la clé
# vaut null » — ici c'est bien la clé qui manque.
_ABSENT = object()
INFO_TURNOVER_BY_FUND = {
    # Les 15 ETF : pas un seul ne porte la clé.
    "ISDW.L": _ABSENT,
    "VOO": _ABSENT,
    "VTI": _ABSENT,
    "SPY": _ABSENT,
    "QQQ": _ABSENT,
    "TQQQ": _ABSENT,
    "UVXY": _ABSENT,
    "ARKK": _ABSENT,
    "HYG": _ABSENT,
    "JNK": _ABSENT,
    "AGG": _ABSENT,
    "DBMF": _ABSENT,
    "KMLM": _ABSENT,
    "BOND": _ABSENT,
    "BIL": _ABSENT,
    # Fonds communs : la clé existe, et sur la MÊME échelle que ci-dessus.
    "VFINX": 0.02,
    "VTSAX": 0.03,
    "FXAIX": 0.03,
    "SWPPX": 0.03,
    "TRBCX": 0.183,
    "DODGX": 0.2,
    "FCNTX": 0.29,
    "AGTHX": 0.32,
    "PTTRX": 4.97,
}

# Et la réciproque, MESURÉE : sur ces 9 fonds communs, la ligne
# `fund_operations:Annual Holdings Turnover` rend `<NA>`. C'est ce qui fait
# des deux lectures des COMPLÉMENTAIRES et non des concurrentes — sans cette
# mesure, « aucun symbole ne porte les deux » ne serait qu'une tautologie du
# relevé.
MUTUAL_FUNDS_WITH_NO_FUND_OPERATIONS_TURNOVER = frozenset(
    {
        "VFINX",
        "VTSAX",
        "FXAIX",
        "SWPPX",
        "TRBCX",
        "DODGX",
        "FCNTX",
        "AGTHX",
        "PTTRX",
    }
)


def test_the_holdings_turnover_is_served_as_a_FRACTION_and_the_unit_is_pinned():
    """`0.32950002` vaut 32,95 % — et le payload le DIT, sur le modèle de `fees`.

    Même forme que le bloc `fees` : la valeur, la valeur en pourcentage à
    côté, l'unité, et la LIGNE source nommée. Le front n'a pas à multiplier
    par 100 en espérant avoir deviné la bonne unité.
    """
    turnover = _composition()["holdings_turnover"]
    assert turnover["turnover"] == 0.32950002
    assert turnover["unit"] == "fraction"
    assert turnover["turnover_pct"] == pytest.approx(32.950002)
    # La source est NOMMÉE, exactement comme pour les frais : c'est la ligne
    # lue qui fixe l'unité, et deux lignes du même DataFrame pourraient ne pas
    # partager la leur.
    assert turnover["source"] == (
        "yfinance.funds_data.fund_operations:Annual Holdings Turnover"
    )
    # La convention est celle des frais, pas une seconde convention.
    assert turnover["unit"] == _composition()["fees"]["unit"]


def test_a_holdings_turnover_WITHOUT_a_unit_can_never_come_back():
    """L'anti-retour. Un nombre nu ne peut plus sortir de ce payload.

    C'est le défaut corrigé : le champ était un `float`, et le front l'a rendu
    en nombre nu avec la mention « servie sans unité déclarée ». Un
    refactor qui le reconvertirait en scalaire fait tomber ce test.
    """
    for payload in (
        _composition(),
        _composition(holdings_turnover=None),
        BC.unavailable(
            BC.REASON_SOURCE_UNAVAILABLE,
            symbol="ISDW.L",
            currency="USD",
            name="x",
            as_of=AS_OF,
        ),
    ):
        turnover = payload["holdings_turnover"]
        assert isinstance(turnover, dict), "jamais un scalaire"
        assert not isinstance(turnover, (int, float))
        # Les quatre champs qui décrivent le CHAMP, toujours là.
        assert set(turnover) == {
            "turnover",
            "turnover_pct",
            "unit",
            "source",
            "note",
        }
        assert turnover["unit"] == "fraction"
        assert turnover["source"].endswith(":Annual Holdings Turnover")


def test_an_absent_holdings_turnover_is_null_but_KEEPS_its_unit():
    """Un fonds qui ne publie pas sa rotation n'a pas une rotation nulle.

    Même règle que les frais : `unit` et `source` décrivent le champ, pas la
    valeur, et restent remplis quand la valeur manque. Mesuré : les neuf
    fonds communs du relevé rendent `null` sur cette ligne de
    `fund_operations`.
    """
    turnover = _composition(holdings_turnover=None)["holdings_turnover"]
    assert turnover["turnover"] is None
    assert turnover["turnover_pct"] is None
    assert turnover["unit"] == "fraction"


def test_the_unit_is_settled_by_funds_that_serve_MORE_than_one():
    """La preuve directe : la MÊME ligne rend des valeurs > 1.

    Une grandeur qui atteint `6.35` n'est pas « une part de 1 ». Et elle n'est
    pas un POURCENTAGE : `BIL` est un fonds de bons du Trésor à 1-3 mois, dont
    les échéances imposent mécaniquement de renouveler tout le portefeuille
    plusieurs fois par an — 635 % se tient, 6,35 % est impossible. La colonne
    `Category Average` le confirme sans passer par un seul fonds :
    `Intermediate Core-Plus Bond` vaut `1.6444`, et une moyenne de catégorie
    ne dépasse pas 1 si l'échelle est bornée par 1.
    """
    fund_values = {s: v for s, (v, _) in TURNOVER_BY_FUND.items()}
    above_one = {s: v for s, v in fund_values.items() if v > 1.0}
    assert above_one == {"KMLM": 2.51, "BOND": 4.35, "BIL": 6.35}

    cat_values = [c for _, c in TURNOVER_BY_FUND.values() if c is not None]
    assert max(cat_values) == 1.6444

    # L'autre bout de l'échelle, et il exclut la lecture en pourcentage : un
    # fonds indiciel large à 0,02 renouvelle 2 % de son portefeuille par an,
    # ce que Vanguard publie. À 0,02 % il le garderait 5 000 ans.
    assert fund_values["VOO"] == 0.02
    assert fund_values["VTI"] == fund_values["SPY"] == 0.03
    # L'écart indiciel large / obligataire actif est d'un facteur ~300, et il
    # ne tient que dans la lecture en fraction.
    assert fund_values["BIL"] / fund_values["VOO"] == pytest.approx(317.5)

    # La même ligne sert donc une grandeur NON bornée par 1, et le payload le
    # dit plutôt que de laisser écrire un invariant `<= 1`.
    note = _composition()["holdings_turnover"]["note"].lower()
    assert "6,35" in note or "6.35" in note


def test_the_percentage_TWIN_of_the_fees_does_NOT_exist_for_the_turnover():
    """Le piège d'unité des frais ne se reproduit PAS ici, et c'est mesuré.

    Pour les frais, le même fait existe en DEUX unités sur le même symbole :
    `fund_operations` rend `0.006` et `.info.netExpenseRatio` rend `0.6`. Pour
    la rotation, `.info` n'a qu'UNE clé, `annualHoldingsTurnover`, et elle est
    ABSENTE des QUINZE ETF mesurés, sans exception. Les deux lectures sont
    donc COMPLÉMENTAIRES, jamais concurrentes : aucun des 24 symboles du
    relevé ne les porte toutes les deux, et aucune confrontation à facteur 100
    n'est possible sur un même fonds.
    """
    etfs = set(TURNOVER_BY_FUND)
    assert len(etfs) == 15
    for symbol in etfs:
        assert INFO_TURNOVER_BY_FUND[symbol] is _ABSENT, symbol
        # ... alors que la ligne `fund_operations` du même symbole, elle, répond.
        assert TURNOVER_BY_FUND[symbol][0] is not None, symbol

    mutual_funds = set(INFO_TURNOVER_BY_FUND) - etfs
    assert len(mutual_funds) == 9
    # 24 fonds relevés en tout, et la partition est nette.
    assert len(etfs | mutual_funds) == 24

    # La réciproque est MESURÉE, pas déduite du relevé : ces 9 fonds rendent
    # bien `<NA>` sur la ligne `fund_operations`, donc la complémentarité est
    # un fait sur la source et non un trou dans l'échantillon.
    assert mutual_funds == MUTUAL_FUNDS_WITH_NO_FUND_OPERATIONS_TURNOVER
    for symbol in mutual_funds:
        assert INFO_TURNOVER_BY_FUND[symbol] is not _ABSENT, symbol
    for symbol in mutual_funds:
        value = INFO_TURNOVER_BY_FUND[symbol]
        assert value is not _ABSENT
        assert symbol not in TURNOVER_BY_FUND

    # Et la lecture `.info` est sur la MÊME échelle, pas sur celle d'un
    # pourcentage : `PTTRX` y vaut 4.97 — 497 %, ce que PIMCO publie pour ce
    # fonds obligataire. Un pourcentage y mettrait 497.
    assert INFO_TURNOVER_BY_FUND["PTTRX"] == 4.97
    assert max(
        v for v in INFO_TURNOVER_BY_FUND.values() if v is not _ABSENT
    ) == 4.97
    # Les deux indiciels larges concordent d'une lecture à l'autre, à
    # l'identique : `.info` 0.02 sur VFINX contre `fund_operations` 0.02 sur
    # VOO, même indice, même échelle.
    assert INFO_TURNOVER_BY_FUND["VFINX"] == TURNOVER_BY_FUND["VOO"][0]


def test_the_category_average_is_null_on_ISDW_but_NOT_on_the_turnover_LINE():
    """Nuance mesurée, et elle corrige une généralisation du dépôt.

    `docs/benchmark-isdw-composition.md` disait la colonne `Category Average`
    « `null` sur 2 des 3 lignes ». Vrai sur ISDW.L — faux en général : elle
    est RENSEIGNÉE sur la ligne de rotation de 12 des 15 ETF relevés. Ce qui
    la vide sur ISDW.L n'est pas la ligne, c'est que le fonds n'a AUCUNE
    catégorie chez Yahoo (`categoryName` et `.info.category` tous deux nuls,
    déjà mesuré). La colonne reste non lue — mais pour la bonne raison.
    """
    assert TURNOVER_BY_FUND["ISDW.L"][1] is None
    served = {s: c for s, (_, c) in TURNOVER_BY_FUND.items() if c is not None}
    assert len(served) == 12
    assert len(TURNOVER_BY_FUND) == 15
    assert served["SPY"] == served["VOO"] == served["VTI"] == 0.9461

    # Le refus de LIRE cette colonne est inchangé — mais son motif servi dit
    # désormais ce qui la vide, au lieu de l'imputer à la colonne.
    motive = _composition()["refused_fields"]["category_average"]
    assert "SUR CE FONDS" in motive
    assert "12 des 15" in motive
    # Et aucune moyenne de catégorie n'entre dans le payload comme DONNÉE :
    # le seul endroit où ce chiffre apparaît est le motif du refus.
    payload = _composition()
    assert 0.9461 not in payload["sector_weightings"]["weights"].values()
    assert payload["holdings_turnover"]["turnover"] == 0.32950002
    assert "category" not in payload["holdings_turnover"]


# ===========================================================================
# 5. CE QUE LE PAYLOAD REFUSE DE SERVIR — nommé, avec sa mesure
# ===========================================================================


def test_no_net_assets_is_served_from_EITHER_witness():
    """220 805,7 contre 1 621 580 930 : aucun facteur simple ne les réconcilie.

    Et la colonne `Category Average` RÉPÈTE la valeur du fonds sur cette seule
    ligne — un « average de catégorie » exactement égal au fonds n'est pas une
    moyenne. `.info` se contredit en prime (`netAssets` 1 621 580 930,0 contre
    `totalAssets` 1 621 580 928).
    """
    payload = _composition()
    for forbidden in ("net_assets", "total_net_assets", "netAssets", "aum"):
        assert forbidden not in payload
    # Les chiffres n'apparaissent QUE dans le refus qui les cite. Un refus
    # sans sa mesure serait indiscernable d'un oubli ; une valeur servie
    # ailleurs serait le défaut qu'on refuse.
    served = {k: v for k, v in payload.items() if k != "refused_fields"}
    assert "220805" not in repr(served)
    assert "1621580" not in repr(served)
    assert "220805.7" in payload["refused_fields"]["net_assets"]
    assert "1621580930" in payload["refused_fields"]["net_assets"]
    assert "1621580928" in payload["refused_fields"]["net_assets"]


def test_no_valuation_multiple_is_served_under_its_own_name():
    """Un P/E de 0,03911 n'existe pas pour un fonds actions.

    `1/0.03911 = 25,6` serait plausible, donc la valeur est vraisemblablement
    inversée en amont — *vraisemblablement*, et c'est pourquoi on ne la sert
    pas. La servir inversée serait inventer ; la servir sous son nom serait
    servir un faux.
    """
    payload = _composition()
    for forbidden in (
        "price_earnings",
        "price_book",
        "price_sales",
        "price_cashflow",
        "pe_ratio",
        "equity_holdings",
    ):
        assert forbidden not in payload
    served = {k: v for k, v in payload.items() if k != "refused_fields"}
    assert "0.03911" not in repr(served)
    for refused in ("price_earnings", "price_book", "price_sales", "price_cashflow"):
        assert refused in payload["refused_fields"]
    # Le refus du P/E CITE la valeur et l'inverse plausible : c'est la mesure
    # qui le justifie, et c'est pourquoi la valeur n'est pas servie ailleurs.
    assert "0.03911" in payload["refused_fields"]["price_earnings"]
    assert "25.6" in payload["refused_fields"]["price_earnings"]


def test_every_refusal_carries_its_MEASURE_not_just_a_flag():
    """Un refus sans mesure est indiscernable d'un oubli."""
    refused = _composition()["refused_fields"]
    assert refused
    for field, reason in refused.items():
        assert isinstance(reason, str) and len(reason) > 40, field
        # Chaque raison cite un nombre : c'est ce qui en fait une mesure.
        assert any(char.isdigit() for char in reason), field


def test_the_empty_description_and_the_null_category_stay_null():
    """`""` → `null`, `null` → `null`. Aucun libellé fabriqué.

    Une chaîne vide servie telle quelle s'afficherait comme un libellé blanc,
    indiscernable d'un champ manquant, et se concaténerait sans bruit. La règle
    existe déjà dans le dépôt (`clean_sector`).
    """
    overview = _composition()["fund_overview"]
    assert overview["description"] is None
    assert overview["category_name"] is None
    # Et un vrai libellé, lui, passe : la normalisation ne mange pas la donnée.
    filled = _composition(description="Un vrai libellé amont.")
    assert filled["fund_overview"]["description"] == "Un vrai libellé amont."


def test_bond_blocks_are_absent_and_NOT_counted_as_a_hole():
    """`bondPosition 0.0` : un fonds 99,68 % actions n'a pas de duration."""
    payload = _composition()
    assert "bond_holdings" not in payload
    assert "bond_ratings" not in payload
    assert payload["asset_classes"]["weights"]["bond_position"] == 0.0
    assert payload["asset_classes"]["weights"]["stock_position"] == 0.9968
    assert payload["asset_classes"]["sum"] == pytest.approx(1.0)
    # Pas dans `refused_fields` : ce n'est pas un refus, c'est sans objet.
    assert "bond_holdings" not in payload["refused_fields"]


# ===========================================================================
# 6. LA GARDE — et le faux vert de `description`
# ===========================================================================


def test_the_probe_attribute_is_NEVER_description():
    """Le faux vert mesuré : `funds_data.description` RÉPOND sur MSFT.

    Elle y rend le résumé d'activité de Microsoft, 1 977 caractères. Une sonde
    écrite sur ce champ — le plus naturel, puisqu'il est scalaire et non vide —
    déclarerait une action ordinaire « fonds valide avec description ». Les 8
    autres attributs lèvent ; `description` est le seul qui trompe.
    """
    assert BC.FUND_PROBE_ATTRIBUTE == "sector_weightings"
    assert BC.FUND_PROBE_ATTRIBUTE != "description"
    assert "description" in BC.PROBE_REJECTED_ATTRIBUTES


def test_a_non_fund_is_not_a_fund_and_NOT_a_source_outage():
    """`not_a_fund` et PAS `source_unavailable`.

    Mesuré : `YFDataException("No Fund data found.")` ← `KeyError('topHoldings')`,
    sans aucune `HTTPError` dans la chaîne. Déléguée telle quelle à
    `_classify_error`, cette chaîne sort en `SourceUnavailableError` → 503,
    parce que « no fund data found » ne contient ni « not found » ni « no data
    found ». Un 503 pousserait le front à retenter trois fois une réponse qui
    ne changera jamais.
    """
    assert BC.REASON_NOT_A_FUND == "not_a_fund"
    assert BC.REASON_NOT_A_FUND != BC.REASON_SOURCE_UNAVAILABLE
    msg = "No Fund data found."
    assert "not found" not in msg.lower()
    assert "no data found" not in msg.lower()


def test_the_four_unavailable_reasons_are_distinct_and_all_render_200():
    """Quatre causes, quatre étiquettes, un seul statut.

    200 dans les quatre cas, comme `/portfolio/benchmark` : un symbole de
    référence muet est un défaut de source, pas une ressource absente. Deux
    panneaux du même sous-onglet ne peuvent pas avoir deux sémantiques.
    """
    reasons = {
        BC.REASON_NOT_A_FUND,
        BC.REASON_SYMBOL_NOT_FOUND,
        BC.REASON_SOURCE_UNAVAILABLE,
        BC.REASON_NO_SECTOR_WEIGHTINGS,
    }
    assert len(reasons) == 4
    for reason in reasons:
        out = BC.unavailable(
            reason, symbol="ISDW.L", currency="USD", name="x", as_of=AS_OF
        )
        assert out["unavailable_reason"] == reason
        # Les champs de structure restent PRÉSENTS : un champ qui apparaît et
        # disparaît force à tester sa présence avant sa valeur, et c'est là que
        # naissent les `?? 0`.
        assert out["top_holdings"]["holdings"] == []
        assert out["sector_weightings"]["weights"] == {}
        assert out["fees"]["expense_ratio"] is None
        # Le bloc de rotation aussi : il porte son unité même sans valeur.
        assert out["holdings_turnover"]["turnover"] is None
        assert out["holdings_turnover"]["unit"] == "fraction"
        assert out["benchmark_symbol"] == "ISDW.L"


def test_repair_true_is_never_passed_anywhere_in_the_new_code():
    """`history(repair=True)` plante sur cette pile : 10 échecs sur 10.

    `ValueError: output array is read-only`. Aucun chemin de ce chantier n'en
    a besoin — `funds_data` n'est pas une série de prix — et le vérifier coûte
    une ligne.
    """
    import app.services.yfinance_service as YS

    assert "repair" not in inspect.getsource(BC)
    assert "repair=True" not in inspect.getsource(YS)


# Le plafond `yfinance<0.3` était vérifié ici par un
# `test_the_yfinance_ceiling_in_requirements_is_untouched` qui lisait la seule
# chaîne de `requirements.txt`. Retiré au rebase : `tests/test_yfinance_pin.py`
# (PR #142) tient la même garde EN PLUS FORT — il exige non seulement le
# plafond, mais que le fichier d'épingles CITE la mesure qui l'impose
# (`docs/yfinance-1x-arbitrage.md`), parce qu'une contrainte posée sans sa
# raison est levée par la première personne qui ne connaît pas la mesure. Deux
# tests sur la même chaîne auraient surtout rendu plus probable qu'on en
# supprime un en croyant supprimer un doublon inoffensif.


def test_the_funds_data_cache_ttl_exists_and_is_bounded():
    """Un TTL nommé, calé sur la fréquence de CHANGEMENT (publication mensuelle)."""
    assert CACHE_TTL["fund_composition"] == 86400


# ===========================================================================
# 7. L'ÉCART SECTORIEL — il SOMME, ou il dit pourquoi non
# ===========================================================================


def test_the_gap_enumerates_ALL_ELEVEN_sectors_not_just_the_four_held():
    """Les 7 secteurs non détenus ne disparaissent pas : ils valent 0 € mesuré.

    Le dénominateur est connu (311,80 €) et aucun euro ne s'y trouve. C'est
    une mesure, et c'est la seule lecture qui fait fermer l'écart.

    **À ne pas confondre avec `by_sector` de `/summary`**, qui n'énumère QUE
    les secteurs présents : là-bas « un secteur absent n'est jamais un secteur
    vide » parce qu'on décrit une répartition ; ici on compare deux
    répartitions, et un secteur du benchmark que le portefeuille ne détient pas
    a un écart parfaitement défini.
    """
    out = _gaps()
    assert len(out["gaps"]) == 11
    assert {g["sector"] for g in out["gaps"]} == set(BC.GICS_SECTORS)
    not_held = [g for g in out["gaps"] if g["portfolio_lines"] == 0]
    assert len(not_held) == 7
    for row in not_held:
        assert row["portfolio_pct"] == 0.0
        assert row["portfolio_value_eur"] == 0.0
        assert row["gap_pct"] == pytest.approx(-row["benchmark_pct"])


def test_the_gap_closes_and_the_payload_lets_the_reader_CHECK_it():
    """`somme des écarts = portefeuille rapproché − benchmark`, et les trois sont servis.

    Un écart qui ne somme pas à zéro parce qu'on a jeté des lignes en silence
    est un faux. Ici il ne somme pas tout à fait à zéro pour une raison DITE :
    le benchmark somme à `1.000000004`, pas à 1.
    """
    out = _gaps()
    t = out["totals"]
    assert t["portfolio_mapped_pct"] == pytest.approx(1.0, abs=1e-12)
    assert t["portfolio_unknown_pct"] == 0.0
    assert t["benchmark_pct"] == pytest.approx(1.000000004, abs=1e-12)
    assert t["gap_sum_pct"] == pytest.approx(-4.000000108916879e-09, abs=1e-15)
    assert t["gap_sum_pct"] == pytest.approx(
        t["portfolio_mapped_pct"] - t["benchmark_pct"], abs=1e-15
    )
    assert t["gap_sum_closes"] is True
    assert t["tolerance"] == 3 * BC.SECTOR_WEIGHT_QUANTUM
    # D284 : les deux sont servies côte à côte, parce que `gap_sum_closes`
    # emploie les deux et qu'un lecteur doit pouvoir refaire le calcul.
    assert t["exactness_tolerance"] == BC.EXACTNESS_TOLERANCE == 1e-6
    # Et les lignes somment bien à ce total : rien n'est jeté en route.
    assert sum(g["gap_pct"] for g in out["gaps"]) == pytest.approx(
        t["gap_sum_pct"], abs=1e-12
    )


def test_the_four_held_sectors_carry_their_MEASURED_gap():
    out = {g["sector"]: g for g in _gaps()["gaps"]}
    it = out["Information Technology"]
    assert it["benchmark_sector_key"] == "technology"
    assert it["portfolio_pct"] == pytest.approx(0.47517896696002004)
    assert it["benchmark_pct"] == 0.4351
    assert it["gap_pct"] == pytest.approx(0.040078966960020035, abs=1e-12)
    assert it["portfolio_value_eur"] == pytest.approx(148.16271043894304)
    assert it["portfolio_lines"] == 3

    # Le plus gros écart NÉGATIF du portefeuille réel : il ne détient aucune
    # ligne industrielle, quand le fonds en porte 13,02 %.
    assert out["Industrials"]["gap_pct"] == pytest.approx(-0.1302)
    # Et le plus gros écart positif en valeur absolue côté santé.
    assert out["Health Care"]["gap_pct"] == pytest.approx(
        0.226775484966913 - 0.122600004, abs=1e-12
    )
    # `Financials` : les DEUX côtés à zéro. Un écart nul MESURÉ des deux
    # côtés, qui se sert — et qui n'est pas la même chose qu'un trou.
    assert out["Financials"]["benchmark_pct"] == 0.0
    assert out["Financials"]["portfolio_pct"] == 0.0
    assert out["Financials"]["gap_pct"] == 0.0


def test_a_portfolio_line_without_a_known_sector_does_NOT_vanish():
    """Elle est comptée dans un poste NOMMÉ, hors des onze, jamais répartie.

    Répartir l'inconnu au prorata inventerait une exposition que personne n'a
    mesurée ; le retirer du total gonflerait toutes les autres parts. Même
    règle qu'au §4 de `docs/sector-exposure.md`, et c'est pourquoi l'écart ne
    peut pas fermer à zéro quand l'inconnu n'est pas nul.
    """
    exposure = {
        **PORTFOLIO_SECTOR_EXPOSURE,
        "by_sector": {
            "Energy": {"value_eur": 50.0, "pct": 0.5, "lines": 1},
        },
        "total_eur": 100.0,
        "unknown": {
            "value_eur": 50.0,
            "pct": 0.5,
            "lines": 1,
            "tickers": ["6525.T"],
        },
    }
    out = _gaps(exposure=exposure)
    unknown = out["portfolio_unknown_sector"]
    assert unknown["pct"] == 0.5
    assert unknown["value_eur"] == 50.0
    assert unknown["tickers"] == ["6525.T"]
    assert unknown["benchmark_counterpart"] is None
    # Hors des onze lignes, jamais un douzième secteur.
    assert len(out["gaps"]) == 11
    assert "unknown" not in {g["sector"] for g in out["gaps"]}
    # Et l'écart NE FERME PAS, parce qu'une moitié du portefeuille n'est pas
    # classée — ce qui est dit, pas masqué.
    assert out["totals"]["portfolio_mapped_pct"] == pytest.approx(0.5)
    assert out["totals"]["portfolio_unknown_pct"] == 0.5
    assert out["totals"]["gap_sum_closes"] is False
    # L'identité de clôture reste vérifiable à la main.
    assert out["totals"]["gap_sum_pct"] + out["totals"][
        "portfolio_unknown_pct"
    ] == pytest.approx(1.0 - out["totals"]["benchmark_pct"], abs=1e-9)


def test_a_portfolio_with_no_priced_line_refuses_instead_of_serving_zeros():
    """Aucun dénominateur → une raison, jamais onze écarts égaux au benchmark."""
    exposure = {
        **PORTFOLIO_SECTOR_EXPOSURE,
        "by_sector": {},
        "total_eur": None,
        "unpriced_lines": 6,
        "unknown": {"value_eur": 0.0, "pct": None, "lines": 0, "tickers": []},
    }
    out = _gaps(exposure=exposure)
    assert out["unavailable_reason"] == BC.REASON_NO_PORTFOLIO_EXPOSURE
    assert out["gaps"] == []
    assert out["totals"]["gap_sum_pct"] is None


def test_an_absent_benchmark_weighting_refuses_the_whole_gap():
    """Pas de poids benchmark → pas d'écart. Jamais un écart contre zéro."""
    out = _gaps(weights={})
    assert out["unavailable_reason"] == BC.REASON_NO_SECTOR_WEIGHTINGS
    assert out["gaps"] == []


def test_both_taxonomies_and_the_mapping_RULE_are_named_in_the_payload():
    """Le front ne doit pas deviner quelles nomenclatures il compare."""
    out = _gaps()
    assert out["portfolio_taxonomy"] == "gics_sector_level_1"
    assert out["benchmark_taxonomy"] == "yahoo_fund_sector"
    assert out["sector_mapping_rule"] == BC.SECTOR_MAPPING_RULE
    assert "explicit" in out["sector_mapping_rule"]
    assert out["basis"] == "current_value_eur"
    assert out["valuation_date"] == "2026-10-02"


def test_the_gap_is_computed_from_the_EXISTING_exposure_block_untouched():
    """Il LIT `compute_sector_exposure`, il ne le refait pas.

    Deux calculs de la même règle finissent par diverger, et c'est la leçon des
    chaînes de sources d'`earnings_routes`. Ce test construit l'exposition par
    la fonction du dépôt et vérifie que l'écart s'en nourrit sans retouche.
    """
    lines = [
        {"ticker": "EOG", "current_value_eur": 47.59993947372489},
        {"ticker": "TMDX", "current_value_eur": 70.70950704901585},
        {"ticker": "RIO", "current_value_eur": 45.3318595056717},
        {"ticker": "AIXA", "current_value_eur": 39.7239714317},
        {"ticker": "AIXA.DE", "current_value_eur": 39.67},
        {"ticker": "TTAN", "current_value_eur": 68.76873900724303},
    ]
    sectors = {
        "EOG": "Energy",
        "TMDX": "Health Care",
        "RIO": "Materials",
        "AIXA": "Information Technology",
        "AIXA.DE": "Information Technology",
        "TTAN": "Information Technology",
    }
    built = compute_sector_exposure(lines, sectors)
    assert built["total_eur"] == pytest.approx(311.80401646735544)
    out = _gaps(exposure=built)
    rows = {g["sector"]: g for g in out["gaps"]}
    assert rows["Information Technology"]["portfolio_lines"] == 3
    assert rows["Information Technology"]["portfolio_pct"] == pytest.approx(
        0.47517896696002004
    )
    assert out["totals"]["gap_sum_closes"] is True


# ===========================================================================
# 8. AUCUN CONSEIL — un écart se mesure
# ===========================================================================

_ADVICE = (
    "sous-expos",
    "surexpos",
    "renforcer",
    "alléger",
    "alleger",
    "acheter",
    "vendre",
    "recommand",
    "conseil",
    "devrait",
    "trop expos",
    "opportunit",
    "attractif",
    "à éviter",
    "overweight",
    "underweight",
    "buy",
    "sell",
)


@pytest.mark.parametrize("word", _ADVICE)
def test_neither_payload_carries_any_advice_vocabulary(word: str):
    blob = (repr(_composition()) + repr(_gaps())).lower()
    assert word not in blob


def test_no_threshold_and_no_verdict_field_exists():
    """Un écart n'a ni seuil, ni couleur d'alerte, ni direction qualifiée."""
    out = _gaps()
    for forbidden in ("verdict", "status", "severity", "alert", "threshold", "rating"):
        assert forbidden not in out
        assert all(forbidden not in g for g in out["gaps"])
    # Le signe suffit, et il est DOCUMENTÉ dans la note plutôt que requalifié
    # par un libellé que le front afficherait tel quel.
    assert "positif" in out["note"].lower()


def test_the_caveats_say_the_mapping_is_LABEL_level_not_constituent_level():
    """La limite honnête : deux classifications rapprochées, pas réconciliées.

    Yahoo et GICS ne classent pas chaque société identiquement, et aucune
    mesure du dépôt ne quantifie ce désaccord — `top_holdings` n'expose que 10
    lignes sur ~36 % du fonds.
    """
    caveats = " ".join(_gaps()["caveats"]).lower()
    assert "libell" in caveats
    assert "constituant" in caveats
    assert "36" in caveats or "top_holdings" in caveats


def test_the_composition_caveats_say_the_ten_lines_are_not_the_fund():
    caveats = " ".join(_composition()["caveats"]).lower()
    assert "36,43" in caveats or "36.43" in caveats
    assert "0,60" in caveats or "0.60" in caveats


# ===========================================================================
# 9. LE CONTRAT D'API — les chemins exacts que le front consommera
# ===========================================================================

COMPOSITION_PATH = "/api/v1/portfolio/benchmark/composition"
SECTOR_GAPS_PATH = "/api/v1/portfolio/benchmark/sector-gaps"


@pytest.fixture()
def client():
    """La vraie application, sans cycle de vie. Même patron que `test_never_a_500`."""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.routes.portfolio import get_db, get_portfolio_service

    class _Service:
        async def get_benchmark_composition(self):
            return BC.build_composition(
                RAW_ISDW,
                symbol="ISDW.L",
                currency="USD",
                name="x",
                as_of=AS_OF,
            )

        async def get_benchmark_sector_gaps(self, _db):
            return _gaps()

    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_portfolio_service] = lambda: _Service()
    try:
        yield TestClient(app, raise_server_exceptions=False)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_portfolio_service, None)


def test_the_two_paths_the_front_will_consume_exist_and_serve_200(client):
    """Les chemins EXACTS, sous `/benchmark/`, et pas une route parallèle.

    ISDW est déjà le benchmark du dépôt : les deux panneaux se branchent sous
    le préfixe existant plutôt que d'ouvrir un second chemin, qui finirait par
    déclarer un second benchmark.
    """
    for path in (COMPOSITION_PATH, SECTOR_GAPS_PATH):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.json()["benchmark_symbol"] == "ISDW.L"


def test_the_ROUTE_serves_the_unit_on_200_and_on_every_refusal(client):
    """Le contrat vu du front : 200 toujours, et l'unité toujours là.

    Sur le chemin nominal comme sur les quatre refus, `holdings_turnover`
    porte son `unit` et sa ligne source. Le front n'a donc jamais à tester la
    présence du bloc avant sa valeur — c'est la discipline qui évite les
    `?? 0`, et elle couvre maintenant ce champ comme `fees`.
    """
    body = client.get(COMPOSITION_PATH).json()
    turnover = body["holdings_turnover"]
    assert turnover["turnover"] == 0.32950002
    assert turnover["turnover_pct"] == pytest.approx(32.950002)
    assert turnover["unit"] == "fraction"
    assert turnover["source"].endswith(":Annual Holdings Turnover")

    from app.routes.portfolio import get_portfolio_service

    for reason in (
        BC.REASON_NOT_A_FUND,
        BC.REASON_SYMBOL_NOT_FOUND,
        BC.REASON_SOURCE_UNAVAILABLE,
        BC.REASON_NO_SECTOR_WEIGHTINGS,
    ):

        class _Refusing:
            _reason = reason

            async def get_benchmark_composition(self):
                return BC.unavailable(
                    self._reason,
                    symbol=PORTFOLIO_BENCHMARK["symbol"],
                    currency=PORTFOLIO_BENCHMARK["currency"],
                    name=PORTFOLIO_BENCHMARK["name"],
                    as_of=AS_OF,
                )

        client.app.dependency_overrides[get_portfolio_service] = _Refusing
        response = client.get(COMPOSITION_PATH)
        # Jamais 404, jamais 503 : un benchmark muet est un défaut de source.
        assert response.status_code == 200, reason
        refused = response.json()["holdings_turnover"]
        assert response.json()["unavailable_reason"] == reason
        assert refused["turnover"] is None
        # Et surtout : pas de valeur, mais l'unité EST là.
        assert refused["unit"] == "fraction"
        assert refused["source"].endswith(":Annual Holdings Turnover")


def test_the_composition_route_needs_NO_database(client):
    """Elle ne décrit que le fonds : elle répond base absente.

    C'est la dégradation gracieuse du dépôt — et c'est aussi ce qui distingue
    les deux panneaux : seul l'écart sectoriel a besoin du portefeuille.
    """
    import inspect as _inspect

    from app.routes.portfolio import get_benchmark_composition

    params = _inspect.signature(get_benchmark_composition).parameters
    assert "db" not in params
    assert client.get(COMPOSITION_PATH).status_code == 200


def test_the_payload_is_FLAT_json_with_no_source_envelope(client):
    """Objet métier nu, comme tous les endpoints `/portfolio/*`.

    L'enveloppe `{source, data, symbol, family}` est celle des endpoints
    TICKER ; le portefeuille sert ses objets à plat, et mélanger les deux
    obligerait le front à savoir lequel est lequel.
    """
    body = client.get(COMPOSITION_PATH).json()
    assert "data" not in body
    assert "family" not in body
    # `v2` : `holdings_turnover` est passé du NOMBRE NU au bloc qui porte son
    # unité. Le scalaire v1 et le bloc v2 ne se lisent pas de la même façon,
    # et c'est exactement ce que `shape_version` existe pour signaler.
    assert body["shape_version"] == BC.COMPOSITION_SHAPE_VERSION == "v2"
    assert body["source"] == "yfinance"

    gaps = client.get(SECTOR_GAPS_PATH).json()
    assert "data" not in gaps
    assert gaps["shape_version"] == BC.SECTOR_GAPS_SHAPE_VERSION == "v2"


def test_the_gaps_route_reads_the_portfolio_so_it_DOES_take_a_session(client):
    import inspect as _inspect

    from app.routes.portfolio import get_benchmark_sector_gaps

    assert "db" in _inspect.signature(get_benchmark_sector_gaps).parameters
