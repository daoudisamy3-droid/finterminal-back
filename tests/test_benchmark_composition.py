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
    """
    total = sum(ISDW_SECTOR_WEIGHTINGS.values())
    assert total != 1.0
    assert total == pytest.approx(1.000000004, abs=1e-12)
    # La tolérance retenue est 250 fois l'écart mesuré, et reste très en
    # dessous du moindre poids réel (`communication_services`, 0,0022).
    assert abs(total - 1.0) < BC.WEIGHT_SUM_TOLERANCE
    assert BC.WEIGHT_SUM_TOLERANCE == 1e-6
    assert BC.WEIGHT_SUM_TOLERANCE < min(
        w for w in ISDW_SECTOR_WEIGHTINGS.values() if w > 0
    )


def test_the_composition_serves_the_sum_it_measured_never_a_rounded_one():
    out = _composition()["sector_weightings"]
    assert out["count"] == 11
    assert out["sum"] == pytest.approx(1.000000004, abs=1e-12)
    assert out["sums_to_one"] is True
    assert out["sum_tolerance"] == 1e-6
    assert out["taxonomy"] == BC.BENCHMARK_SECTOR_TAXONOMY == "yahoo_fund_sector"


def test_financial_services_at_zero_is_a_MEASURED_zero_and_is_served():
    """`0.0` n'est pas un trou : le filtre AAOIFI exclut l'intermédiation.

    Omettre la clé laisserait lire « pas mesuré » là où la mesure dit « zéro ».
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
    assert t["tolerance"] == 1e-6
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
    assert body["shape_version"] == BC.COMPOSITION_SHAPE_VERSION == "v1"
    assert body["source"] == "yfinance"

    gaps = client.get(SECTOR_GAPS_PATH).json()
    assert "data" not in gaps
    assert gaps["shape_version"] == BC.SECTOR_GAPS_SHAPE_VERSION == "v1"


def test_the_gaps_route_reads_the_portfolio_so_it_DOES_take_a_session(client):
    import inspect as _inspect

    from app.routes.portfolio import get_benchmark_sector_gaps

    assert "db" in _inspect.signature(get_benchmark_sector_gaps).parameters
