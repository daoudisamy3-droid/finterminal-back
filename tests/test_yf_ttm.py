"""Agrégat glissant (TTM) hors SEC — `/fundamentals/ttm`, hors réseau.

Entrées : les cadres TTM, intermédiaires et annuels RÉELS de yfinance, figés par
`python -m scripts.extract_ttm_fixtures` le 2026-10-04 dans
`tests/fixtures/yf_ttm/`. Neuf cotations choisies pour couvrir les **six états
de fenêtre** mesurés, les **deux refus**, et trois relations de devise.

Les valeurs de référence sont RECALCULÉES À LA MAIN, depuis les montants
recopiés en clair dans chaque test — jamais relues dans le module testé.

Ce que cette suite verrouille, et qui est la raison d'être du chantier : un
agrégat glissant n'est servable que si le payload dit **sur quelle fenêtre il
porte**. Les 103 cellules prouvées sur 172 du document de mesure ne sont pas une
licence pour servir les 69 autres comme si elles étaient prouvées.
"""

from __future__ import annotations

import asyncio
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.routes.ticker import router
from app.services import yf_ttm
from app.services.xbrl_facts import CONCEPTS, DURATION, INSTANT
from app.db.database import get_db

ROOT = Path(__file__).parent / "fixtures" / "yf_ttm"
REPO_ROOT = Path(__file__).resolve().parent.parent

MEASUREMENT_DOC = "docs/phase0/ttm-non-us.md"
DECISION_DOC = "docs/ttm-non-us.md"
PROBE = "scripts/measure_ttm_non_us.py"


@lru_cache(maxsize=None)
def raw(symbol: str) -> dict[str, Any]:
    return json.loads((ROOT / f"{symbol}.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def built(symbol: str) -> dict[str, Any]:
    d = raw(symbol)
    return yf_ttm.build_ttm(
        d["ttm_income"],
        d["ttm_cashflow"],
        d["quarterly_income"],
        d["quarterly_cashflow"],
        d["annual_income"],
        d["annual_cashflow"],
        d["info"],
    )


def concept(symbol: str, name: str) -> dict[str, Any]:
    return built(symbol)["concepts"][name]


# ---------------------------------------------------------------------------
# ce que le TTM peut porter, et ce qu'il ne peut PAS porter


def test_only_the_NINETEEN_flow_concepts_exist_in_a_ttm_payload():
    """18 des 37 concepts du dépôt sont des INSTANTS : ils n'ont pas de TTM.

    `Ticker` n'expose aucun `ttm_balance_sheet` (mesuré : `hasattr` vaut
    `False`). Servir un bilan « glissant » exigerait de choisir une date
    d'arrêté, donc d'inventer. La liste est DÉRIVÉE de `CONCEPTS`, pas recopiée :
    un concept de flux ajouté au dépôt entre ici sans qu'on y pense.
    """
    attendus = {n for n, c in CONCEPTS.items() if c.period_type == DURATION}
    instants = {n for n, c in CONCEPTS.items() if c.period_type == INSTANT}
    assert len(attendus) == 19
    assert len(instants) == 18
    assert set(yf_ttm.TTM_CONCEPTS) == attendus

    servis = set(built("AAPL")["concepts"])
    assert servis == attendus
    assert not (servis & instants), "un concept de bilan n'a pas de version TTM"


def test_the_THREE_depth_counters_are_never_merged():
    """`ttm_coverage` compte des CONCEPTS. Ni des états, ni des exercices.

    Le dépôt porte déjà deux compteurs de profondeur qui divergent :
    `fundamentals_coverage.depth` compte des ÉTATS annuels, `coverage.
    years_available` compte des exercices de SCORE (RIO.L : 5 états pour 4
    scores). Celui-ci est un TROISIÈME et il ne compte ni l'un ni l'autre : une
    fenêtre glissante n'a qu'UNE période. Il ne doit donc jamais emprunter leurs
    noms de clés — un lecteur qui lirait `depth` ici croirait tenir des années.
    """
    cov = built("AAPL")["ttm_coverage"]
    assert cov["concepts_requested"] == 19
    for emprunte in ("depth", "years_available", "years_min", "years_max"):
        assert emprunte not in cov, emprunte
    assert "concepts_with_value" in cov
    assert "concepts_window_verified" in cov


def test_the_payload_never_carries_more_than_ONE_period():
    """Un seul arrêté. Mesuré : 0 symbole sur 43 ne rend plus d'une colonne."""
    for symbol in ("AAPL", "RIO.L", "TSCO.L", "AIXA.DE"):
        ends = {
            block["end"]
            for block in built(symbol)["concepts"].values()
            if block["end"] is not None
        }
        assert len(ends) <= 1, (symbol, ends)


# ---------------------------------------------------------------------------
# la devise : celle de PUBLICATION, et rien n'est converti


def test_rio_l_serves_the_PUBLICATION_currency_and_names_the_quote_one():
    """RIO.L cote en GBp et publie en USD. Les deux sont servies, aucune dérivée."""
    payload = built("RIO.L")
    assert payload["reporting_currency"] == "USD"
    assert payload["quote_currency"] == "GBp"
    assert payload["currency"] == "USD"
    assert payload["currency_basis"] == {
        "relation": "fx_needed",
        "factor": None,
        "fx_pair_needed": "GBp/USD",
    }
    # Chaque montant porte SON unité, et c'est la devise de publication.
    assert concept("RIO.L", "revenues")["unit"] == "USD"
    assert concept("RIO.L", "eps_diluted")["unit"] == "USD/shares"
    assert concept("RIO.L", "shares_outstanding_diluted")["unit"] == "shares"


def test_tsco_l_minor_unit_is_NOT_an_exchange_rate():
    """GBp face à GBP : MÊME devise, autre unité. Facteur 100, pas un change."""
    payload = built("TSCO.L")
    assert payload["reporting_currency"] == "GBP"
    assert payload["quote_currency"] == "GBp"
    assert payload["currency_basis"]["relation"] == "minor_unit"
    assert payload["currency_basis"]["factor"] == 100
    assert payload["currency_basis"]["fx_pair_needed"] is None


def test_nothing_is_ever_converted():
    """Aucun taux de change dans le payload, et le montant est celui de la source.

    RIO.L publie 61 793 M USD de chiffre d'affaires sur la fenêtre. Un montant
    converti en GBp ressemblerait trait pour trait à un montant publié.
    """
    assert concept("RIO.L", "revenues")["value"] == 61_793_000_000.0
    texte = json.dumps(built("RIO.L"))
    for interdit in ("fx_rate", "converted", "rate_used", "in_quote_currency"):
        assert interdit not in texte, interdit


# ---------------------------------------------------------------------------
# la fenêtre : prouvée, ou NOMMÉE comme invérifiable


def test_aapl_window_is_PROVEN_and_names_the_four_periods_it_sums():
    """Contrôle US : la fenêtre se recompose exactement, et le payload le dit.

    Somme recalculée à la main sur le compte de résultat trimestriel figé :
    109 417 + 111 184 + 143 756 + 102 466 = 466 823 M$, soit exactement la
    colonne TTM. Le résultat net de même : 29 789 + 29 578 + 42 097 + 27 466 =
    128 930.
    """
    rev = concept("AAPL", "revenues")
    assert rev["value"] == 466_823_000_000.0
    assert rev["end"] == "2026-06-30"
    window = rev["window"]
    assert window["status"] == yf_ttm.WINDOW_VERIFIED
    assert window["cadence_months"] == 3
    assert window["periods_expected"] == 4
    assert window["periods_used"] == [
        "2026-06-30",
        "2026-03-31",
        "2025-12-31",
        "2025-09-30",
    ]
    assert window["periods_missing"] == []
    assert window["months_covered"] == 12
    assert window["interim_aggregate"] == 109_417_000_000.0 + 111_184_000_000.0 + 143_756_000_000.0 + 102_466_000_000.0
    assert window["relative_gap"] == 0.0

    net = concept("AAPL", "net_income")
    assert net["value"] == 128_930_000_000.0
    assert net["window"]["status"] == yf_ttm.WINDOW_VERIFIED


def test_rio_l_window_is_UNVERIFIABLE_and_the_payload_says_SO():
    """LA MESURE QUI CONTREDIT LA JUSTIFICATION DE LA CASE.

    La case disait « Testé sur RIO.L : fonctionne là où la SEC ne répond pas ».
    L'attribut répond, en effet. Mais Yahoo ne sert AUCUN cadre intermédiaire
    pour RIO.L — l'émetteur publie par semestre — donc le dépôt ne peut
    recomposer la fenêtre de douze mois sur AUCUN des quatre postes. Le chiffre
    est servi parce que la source le sert ; la fenêtre est NOMMÉE invérifiable
    parce qu'elle l'est. Un `WINDOW_VERIFIED` ici serait un mensonge.
    """
    assert raw("RIO.L")["quarterly_income"] == {}
    assert raw("RIO.L")["quarterly_cashflow"] == {}

    for name in ("revenues", "net_income", "operating_cash_flow", "capex"):
        window = concept("RIO.L", name)["window"]
        assert window["status"] == yf_ttm.WINDOW_NO_INTERIM, name
        assert window["periods_used"] == [], name
        assert window["interim_aggregate"] is None, name
        assert window["months_covered"] is None, name
        # Et la valeur, elle, est bien servie : la source la sert.
        assert concept("RIO.L", name)["value"] is not None, name


def test_aixa_de_NAMES_the_missing_quarter_instead_of_summing_the_others():
    """Un trou dans la grille, et surtout pas une somme plausible à sa place.

    Les cinq colonnes trimestrielles figées sont 2025-03-31, 2025-06-30,
    2025-12-31, 2026-03-31, 2026-06-30 : **le trimestre au 2025-09-30 manque.**
    Sommer les quatre plus récentes disponibles donnerait
    115 105 + 59 378 + 187 047 + 137 415 = 498 945 k€ — un nombre plausible, à
    3,7 % de la colonne TTM (481 085), et qui ne couvre PAS douze mois : il
    saute un trimestre et en reprend un de l'année précédente.
    """
    window = concept("AIXA.DE", "revenues")["window"]
    assert window["status"] == yf_ttm.WINDOW_GAP
    assert window["periods_missing"] == ["2025-09-30"]
    assert window["interim_aggregate"] is None
    assert window["months_covered"] is None
    assert concept("AIXA.DE", "revenues")["value"] == 481_085_000.0


def test_eog_window_says_the_ttm_is_FRESHER_than_the_interims():
    """Le TTM porte un arrêté postérieur au dernier intérim servi.

    Colonnes trimestrielles figées : jusqu'au 2026-03-31. Colonne TTM :
    2026-06-30. Le trimestre qui ferait la différence n'est pas dans le cadre.
    Ce n'est pas une divergence — c'est une impossibilité de contrôler.
    """
    for name in ("revenues", "net_income", "operating_cash_flow", "capex"):
        window = concept("EOG", name)["window"]
        assert window["status"] == yf_ttm.WINDOW_STALE, name
        assert window["latest_interim_end"] == "2026-03-31", name
        assert window["interim_aggregate"] is None, name


def test_asml_net_income_is_the_cell_where_the_sum_DIVERGES():
    """La SEULE cellule du panel mesuré qui accuse la source : 1 sur 172.

    Fenêtre complète (2026-06-30, 2026-03-31, 2025-12-31, 2025-09-30) et somme
    recalculée à la main : 2 917,6 + 2 756,7 + 2 839,6 + 2 124,5 = 10 638,4 M€
    contre 9 813,9 servis en TTM. La valeur est servie telle que la source la
    sert, et l'écart est NOMMÉ plutôt que lissé ou moyenné.

    Le chiffre d'affaires du même émetteur, lui, se recompose exactement :
    9 326,5 + 8 766,9 + 9 718,1 + 7 516,0 = 35 327,5. Une divergence par poste,
    pas par émetteur.
    """
    net = concept("ASML.AS", "net_income")
    window = net["window"]
    assert window["status"] == yf_ttm.WINDOW_DIVERGENT
    assert window["periods_missing"] == []
    assert window["interim_aggregate"] == 10_638_400_000.0
    assert net["value"] == 9_813_900_000.0
    assert window["relative_gap"] > 0.07
    assert window["months_covered"] is None, (
        "une fenêtre dont la somme ne colle pas ne prouve aucune durée"
    )

    rev = concept("ASML.AS", "revenues")
    assert rev["window"]["status"] == yf_ttm.WINDOW_VERIFIED
    assert rev["window"]["interim_aggregate"] == 35_327_500_000.0


def test_a_share_count_is_recomposed_by_MEAN_and_never_by_sum():
    """LE PIÈGE QUE CETTE SUITE A ATTRAPÉ AVANT LA LIVRAISON.

    `Basic Average Shares` et `Diluted Average Shares` sont déjà des MOYENNES de
    période, pas des flux. Les sommer sur quatre trimestres rend exactement 4
    fois le bon chiffre : AAPL sortait à 59 114 514 000 actions diluées au lieu
    de 14 778 629 000, soit **75,00 %** d'écart — et ce chiffre était servi sous
    le statut « la somme diverge », c'est-à-dire en ACCUSANT la source d'une
    erreur qui était la nôtre.

    Moyenne recalculée à la main sur le compte de résultat trimestriel figé :
    (14 840 392 000 + 14 771 035 000 + 14 743 824 000 + 14 759 263 000) / 4 =
    14 778 628 500, contre 14 778 629 000 servis. L'écart tient à l'arrondi.

    Le BPA n'est NI une somme NI une moyenne : la somme des BPA trimestriels
    colle 9 fois sur 12 du panel et manque 3 fois, de 0,95 % à 3,12 % — un poste
    PAR ACTION est le quotient de deux agrégats, et le nombre d'actions bouge
    pendant la fenêtre. Les trois opérations coexistent, et
    `window.aggregation` dit toujours laquelle a été retenue.
    """
    dil = concept("AAPL", "shares_outstanding_diluted")
    window = dil["window"]
    assert window["aggregation"] == yf_ttm.AGG_MEAN
    assert window["status"] == yf_ttm.WINDOW_VERIFIED
    assert window["interim_aggregate"] == 14_778_628_500.0
    assert dil["value"] == 14_778_629_000.0
    assert window["relative_gap"] < 1e-6

    # Le BPA, lui, n'est NI une somme NI une moyenne : c'est un quotient de deux
    # agrégats. Sa fenêtre n'est pas vérifiée, et le payload le dit.
    eps = concept("AAPL", "eps_diluted")
    assert eps["window"]["aggregation"] == yf_ttm.AGG_NOT_ADDITIVE
    assert eps["window"]["status"] == yf_ttm.WINDOW_NOT_ADDITIVE
    assert eps["window"]["interim_aggregate"] is None
    assert eps["window"]["months_covered"] is None
    assert eps["value"] == 8.72, "la valeur reste servie, c'est la fenêtre qui manque"

    # Et l'opération est déclarée même quand rien n'a pu être recomposé : un
    # consommateur n'a pas à deviner comment lire un agrégat.
    assert (
        concept("RIO.L", "shares_outstanding_diluted")["window"]["aggregation"]
        == yf_ttm.AGG_MEAN
    )


def test_each_concept_declares_its_MEASURED_aggregation():
    """Trois opérations, déclarées concept par concept, et chacune mesurée."""
    par_op: dict[str, set[str]] = {}
    for name, op in yf_ttm.TTM_AGGREGATION.items():
        par_op.setdefault(op, set()).add(name)
    assert par_op[yf_ttm.AGG_MEAN] == {
        "shares_outstanding_basic",
        "shares_outstanding_diluted",
    }
    assert par_op[yf_ttm.AGG_NOT_ADDITIVE] == {"eps_diluted"}
    assert len(par_op[yf_ttm.AGG_SUM]) == 16
    assert set(yf_ttm.TTM_AGGREGATION) == set(yf_ttm.TTM_CONCEPTS)
    assert len({yf_ttm.AGG_SUM, yf_ttm.AGG_MEAN, yf_ttm.AGG_NOT_ADDITIVE}) == 3


def test_every_window_status_is_a_NAMED_constant_and_they_are_disjoint():
    """Pas de statut improvisé, et pas deux noms pour la même chose."""
    noms = (
        yf_ttm.WINDOW_VERIFIED,
        yf_ttm.WINDOW_DIVERGENT,
        yf_ttm.WINDOW_NO_INTERIM,
        yf_ttm.WINDOW_CONCEPT_ABSENT_FROM_INTERIM,
        yf_ttm.WINDOW_STALE,
        yf_ttm.WINDOW_GAP,
        yf_ttm.WINDOW_CADENCE_UNREADABLE,
        yf_ttm.WINDOW_NOT_ADDITIVE,
        yf_ttm.WINDOW_NO_VALUE,
    )
    assert len(set(noms)) == len(noms)
    assert set(yf_ttm.WINDOW_STATUSES) == set(noms)
    vus = {
        block["window"]["status"]
        for symbol in ("AAPL", "RIO.L", "AIXA.DE", "EOG", "ASML.AS", "IBE.MC")
        for block in built(symbol)["concepts"].values()
    }
    assert vus <= set(noms), vus - set(noms)


# ---------------------------------------------------------------------------
# les refus : nommés, disjoints, jamais un zéro


def test_ibe_mc_cashflow_concepts_are_NULL_with_a_named_reason():
    """Le cadre `ttm_cashflow` est VIDE alors que le compte de résultat répond.

    C'est un refus PARTIEL, et il ne se confond ni avec « ticker introuvable »
    ni avec « poste absent ». Zéro aurait été une valeur plausible : Iberdrola a
    évidemment un flux d'exploitation.
    """
    assert raw("IBE.MC")["ttm_cashflow"] == {}
    ocf = concept("IBE.MC", "operating_cash_flow")
    assert ocf["value"] is None
    assert ocf["unavailable_reason"] == yf_ttm.UNAVAILABLE_CASHFLOW_FRAME_EMPTY
    assert ocf["window"]["status"] == yf_ttm.WINDOW_NO_VALUE

    rev = concept("IBE.MC", "revenues")
    assert rev["value"] == 44_444_600_000.0
    assert rev["unavailable_reason"] is None


def test_a_full_interim_frame_missing_the_LINE_is_not_called_no_interim():
    """Deux vides, deux noms. Mesuré sur 1 cellule sur 111 des fixtures.

    `ASML.AS` / `interest_expense` : le cadre trimestriel est PLEIN, mais aucun
    libellé de la chaîne de ce concept n'y figure. Le dire
    `no_interim_statement_available` ferait croire à un émetteur semestriel —
    c'est faux, ASML publie bien par trimestre.
    """
    assert raw("ASML.AS")["quarterly_income"], "le cadre doit être plein"
    window = concept("ASML.AS", "interest_expense")["window"]
    assert window["status"] == yf_ttm.WINDOW_CONCEPT_ABSENT_FROM_INTERIM
    assert window["interim_aggregate"] is None
    assert concept("ASML.AS", "interest_expense")["value"] is not None

    # Et l'émetteur réellement semestriel garde l'autre nom.
    assert (
        concept("RIO.L", "revenues")["window"]["status"] == yf_ttm.WINDOW_NO_INTERIM
    )
    assert yf_ttm.WINDOW_CONCEPT_ABSENT_FROM_INTERIM != yf_ttm.WINDOW_NO_INTERIM


def test_a_concept_absent_from_the_frame_is_NULL_with_its_own_reason():
    """« Poste absent du cadre » et « cadre entier vide » sont deux refus."""
    payload = built("RIO.L")
    absents = {
        name: block["unavailable_reason"]
        for name, block in payload["concepts"].items()
        if block["value"] is None
    }
    assert absents, "RIO.L devrait avoir au moins un concept non servi"
    assert set(absents.values()) <= {yf_ttm.UNAVAILABLE_CONCEPT_ABSENT}
    assert yf_ttm.UNAVAILABLE_CONCEPT_ABSENT != yf_ttm.UNAVAILABLE_CASHFLOW_FRAME_EMPTY


def test_no_value_is_ever_replaced_by_a_plausible_zero():
    """Aucun concept non servi ne sort à `0.0`."""
    for symbol in ("RIO.L", "AAPL", "IBE.MC", "AIXA.DE", "VOXR.DE", "SPY"):
        for name, block in built(symbol)["concepts"].items():
            if block["unavailable_reason"] is not None:
                assert block["value"] is None, (symbol, name)


def test_voxr_de_and_spy_serve_NO_value_at_all():
    """La source ne sert rien : `has_value` est faux, et l'appelant tranchera.

    `VOXR.DE` — une ligne du portefeuille — et `SPY` — un ETF — y arrivent par
    deux chemins différents et rendent le même vide. Le module ne lève pas : il
    rend un payload vide, et c'est la route qui décide du 404, comme partout
    ailleurs dans le dépôt.
    """
    for symbol in ("VOXR.DE", "SPY"):
        payload = built(symbol)
        assert yf_ttm.has_value(payload) is False, symbol
        assert all(b["value"] is None for b in payload["concepts"].values()), symbol
        assert payload["period_end"] is None, symbol
    assert yf_ttm.has_value(built("AAPL")) is True


# ---------------------------------------------------------------------------
# le signe, et le piège du zéro — repris du chemin annuel, pas réécrit


def test_capex_sign_is_flipped_exactly_like_the_annual_path():
    """Yahoo sert les SORTIES en négatif ; la convention du dépôt est positive.

    Colonne TTM d'AAPL : `Capital Expenditure` = −10 041 M$. Le payload sert
    +10 041, comme `/fundamentals/long`. Sans ce retournement, un flux libre
    calculé par un consommateur sortirait à 156 765 au lieu de 136 683 — un
    chiffre plausible et plus grand que le vrai.
    """
    assert raw("AAPL")["ttm_cashflow"]["Capital Expenditure"]["2026-06-30"] == -10_041_000_000.0
    assert concept("AAPL", "capex")["value"] == 10_041_000_000.0


def test_the_interim_sum_is_compared_in_the_SAME_sign_convention():
    """Le capex retourné se compare à une somme d'intérims retournés.

    Sinon le signe seul ferait échouer la réconciliation sur tout poste de
    sortie de trésorerie — et la fenêtre d'AAPL sortirait `DIVERGENT` alors
    qu'elle est exacte : 2 455 + 1 971 + 2 373 + 3 242 = 10 041.
    """
    window = concept("AAPL", "capex")["window"]
    assert window["status"] == yf_ttm.WINDOW_VERIFIED
    assert window["interim_aggregate"] == 10_041_000_000.0


def test_the_mapping_is_the_annual_one_REUSED_not_a_second_one():
    """`YF_LINES` est la seule table de libellés. Un second mapping divergerait."""
    from app.services.yf_fundamentals import YF_LINES

    assert concept("AAPL", "revenues")["tag_used"] in YF_LINES["revenues"].labels
    assert concept("AAPL", "capex")["tag_used"] in YF_LINES["capex"].labels
    assert concept("AAPL", "revenues")["taxonomy"] == "yfinance-normalised"


# ---------------------------------------------------------------------------
# quand le TTM n'apporte rien de plus que le chemin annuel


def test_tsco_l_says_that_its_ttm_EQUALS_the_closed_financial_year():
    """L'exercice vient de clore : la fenêtre glissante et l'exercice coïncident.

    Tesco clôture au 2026-02-28 et la colonne TTM porte le même arrêté : 73 712
    M£ des deux côtés. Ce n'est pas une faute de la source, c'est de
    l'arithmétique — mais `/fundamentals/long` sert déjà ce chiffre, et un
    lecteur qui croit tenir une donnée plus fraîche se trompe. Le payload le dit.
    """
    rev = concept("TSCO.L", "revenues")
    assert rev["value"] == 73_712_000_000.0
    assert rev["end"] == "2026-02-28"
    assert rev["equals_last_annual"] is True
    assert rev["last_annual_end"] == "2026-02-28"

    assert concept("AAPL", "revenues")["equals_last_annual"] is False


def test_coverage_counts_what_it_claims_to_count():
    """Les compteurs sont recalculés à la main depuis les concepts servis."""
    for symbol in ("AAPL", "RIO.L", "IBE.MC", "AIXA.DE"):
        payload = built(symbol)
        cov = payload["ttm_coverage"]
        blocks = payload["concepts"]
        assert cov["concepts_requested"] == len(blocks) == 19
        assert cov["concepts_with_value"] == sum(
            1 for b in blocks.values() if b["value"] is not None
        ), symbol
        assert cov["concepts_window_verified"] == sum(
            1 for b in blocks.values() if b["window"]["status"] == yf_ttm.WINDOW_VERIFIED
        ), symbol
        assert set(cov["missing_concepts"]) == {
            n for n, b in blocks.items() if b["value"] is None
        }, symbol


def test_rio_l_coverage_says_zero_windows_verified():
    """Le compteur ne ment pas sur la cotation qui justifiait la case."""
    cov = built("RIO.L")["ttm_coverage"]
    assert cov["concepts_window_verified"] == 0
    assert cov["concepts_with_value"] > 0
    assert cov["window_status_counts"].get(yf_ttm.WINDOW_VERIFIED, 0) == 0


def test_the_notes_name_what_cannot_be_known():
    """Les notes NOMMENT les limites, elles ne les contournent pas."""
    notes = " ".join(built("RIO.L")["ttm_coverage"]["notes"])
    assert "semestre" in notes or "intermédiaire" in notes
    # La limite de devise du chemin yfinance, celle qu'on ne PEUT pas lever.
    toutes = " ".join(
        note
        for symbol in ("RIO.L", "AAPL")
        for note in built(symbol)["ttm_coverage"]["notes"]
    )
    assert "financialCurrency" in toutes


# ---------------------------------------------------------------------------
# la route


@pytest.fixture
def client() -> Any:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


class _FakeYF:
    """Sert les fixtures sous la signature du service, sans réseau."""

    def __init__(self, symbol: str | None = None) -> None:
        self.symbol = symbol

    async def get_fundamentals_ttm(self, symbol: str) -> dict[str, Any]:
        if self.symbol is not None and symbol != self.symbol:
            raise TickerNotFoundError()
        payload = built(symbol)
        if not yf_ttm.has_value(payload):
            raise TickerNotFoundError()
        return payload


def _with_yf(client: Any, fake: Any) -> None:
    from app.routes.ticker import get_services

    client.app.dependency_overrides[get_services] = lambda: (None, None, fake)


def test_route_serves_rio_l_in_the_family_ENVELOPE(client: Any):
    """Les payloads `/ticker` sont ENVELOPPÉS : `{source, data, symbol, family}`."""
    _with_yf(client, _FakeYF())
    response = client.get("/api/v1/ticker/RIO.L/fundamentals/ttm")
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "yfinance"
    assert body["symbol"] == "RIO.L"
    assert body["family"] == "fundamentals_ttm"
    data = body["data"]
    assert data["reporting_currency"] == "USD"
    assert data["quote_currency"] == "GBp"
    assert data["concepts"]["revenues"]["value"] == 61_793_000_000.0
    assert (
        data["concepts"]["revenues"]["window"]["status"] == yf_ttm.WINDOW_NO_INTERIM
    )


def test_route_404s_when_the_source_serves_no_state(client: Any):
    """Même refus que la famille voisine `/fundamentals/long` : jamais un 200 vide."""
    _with_yf(client, _FakeYF())
    for symbol in ("VOXR.DE", "SPY"):
        response = client.get(f"/api/v1/ticker/{symbol}/fundamentals/ttm")
        assert response.status_code == 404, symbol
        assert "introuvable" in response.json()["detail"].lower(), symbol


def test_a_dead_source_gets_a_503_and_not_a_404(client: Any):
    """503 et pas 404 : une source en panne est passagère, le ticker existe.

    C'est la convention de `tests/test_never_a_500.py`, et elle compte ici parce
    que le chemin TTM émet sept appels : une panne au milieu ne doit pas se lire
    « cette cotation n'a pas de TTM ».
    """

    class _Dead:
        async def get_fundamentals_ttm(self, symbol: str) -> dict[str, Any]:
            raise SourceUnavailableError("yfinance", "HTTP 503")

    _with_yf(client, _Dead())
    response = client.get("/api/v1/ticker/AAPL/fundamentals/ttm")
    assert response.status_code == 503, response.text
    # La raison brute reste côté serveur : le client reçoit un message stable.
    assert "HTTP 503" not in response.text


def test_the_route_is_not_wired_when_the_service_is_absent(client: Any):
    """Dégradation gracieuse : source non branchée plutôt que branchée et fautive."""
    from app.routes.ticker import get_services

    client.app.dependency_overrides[get_services] = lambda: (None, None, None)
    response = client.get("/api/v1/ticker/AAPL/fundamentals/ttm")
    assert response.status_code == 503


def test_route_is_declared_for_both_universes():
    """US et hors US passent par le MÊME chemin, et aucun n'est refusé.

    La case s'appelait « TTM hors US », mais aucune mesure ne justifie de
    refuser un ticker US : le contrôle américain répond 7 fois sur 7 et sa
    fenêtre est prouvée. Le TTM n'est de toute façon PAS un chemin SEC — il n'y
    a pas d'agrégat glissant dans les companyfacts.
    """
    from app.routing import get_data_sources

    assert get_data_sources("AAPL")["fundamentals_ttm"] == ["yfinance"]
    assert get_data_sources("RIO.L")["fundamentals_ttm"] == ["yfinance"]


# ---------------------------------------------------------------------------
# MCP : un PARAMÈTRE, pas un outil neuf


def test_the_mcp_tool_count_is_unchanged():
    """Le module n'enregistre aucun outil de plus : la case s'expose par un PARAMÈTRE.

    **Compté par MODULE et non sur le total global, et c'est mesuré.** La
    première version de ce test assertait `== 75` sur le total. Le 2026-10-04
    un chantier PARALLÈLE (back #149, le screener mondial) a ajouté deux
    outils dans `app/mcp_tools_data.py` et porté le total à **77** : ce test
    rougissait alors que ce lot n'ajoute aucun outil. Un compteur global
    mesure le travail des AUTRES ; le sous-compteur du module mesure le
    nôtre, et `app/mcp_tools_ticker.py` reste à 36.

    Le compte vient de `list_tools()` du serveur réellement construit, comme
    `tests/test_mcp_socle.py`. **Et la note « un grep rend 74, il est faux »
    était imprécise, mesuré le 2026-10-04 : ce n'est pas la commande qui est
    fausse, c'est son PÉRIMÈTRE** — sur `app/mcp_tools_*.py` seuls le grep
    rend 74 parce que le dernier outil est `health`, déclaré dans
    `app/mcp_server.py` ; sur les trois modules il retombe juste. Un grep
    juste reste fragile (il compte des décorateurs, pas des outils
    enregistrés, et ne verrait pas un nom en doublon), d'où `list_tools()`.
    """
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    serveur = FastMCP("test")
    register(serveur)
    noms = {t.name for t in asyncio.run(serveur.list_tools())}
    # 2026-10-10 : 37 -> 38, `ticker_volatility_cones` ajouté dans CE module
    # par le lot des cônes de volatilité réalisée (le 37e venait du lot voisin
    # de la volatilité implicite). **La limite du sous-compteur se voit ici** :
    # il protège d'une branche voisine qui touche un AUTRE module, pas d'une
    # qui touche le même. Et le dépôt porte PLUS de compteurs épinglés que les
    # quatre annoncés par `CLAUDE.md` — treize au 2026-10-10, retrouvés par
    # `grep -rn "len(noms) ==\|len(tools) ==\|len(names) ==\|len(set(names))"
    # tests/`, jamais de mémoire.
    assert len(noms) == 57  # + `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien) , puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien)
    assert "ticker_fundamentals_long" in noms
    assert not [n for n in noms if "ttm" in n.lower()]


def test_ticker_fundamentals_long_accepts_a_period_parameter():
    """`period="ttm"` relaie vers la route TTM ; `None` ne change rien."""
    from app.mcp_server import build_server

    tool = {t.name: t for t in asyncio.run(build_server().list_tools())}[
        "ticker_fundamentals_long"
    ]
    schema = tool.inputSchema
    assert "period" in schema["properties"]
    assert "period" not in schema.get("required", [])
    assert "ttm" in tool.description.lower()


# ---------------------------------------------------------------------------
# la garde : aucun chiffre servi sans sa mesure commitée


#: Un nombre servi, sous les trois formes que ces textes emploient : un rapport
#: (`103 cellules sur 172`, `30/31`), un pourcentage à la française (`7,75 %`),
#: et un entier à séparateur de milliers (`61 793`). Le rapport tolère UN mot
#: entre le nombre et son dénominateur, parce que c'est ainsi que ces textes
#: s'écrivent. Aucune LISTE à tenir à jour : ajouter un chiffre quelque part
#: sans le mesurer casse ce test.
SERVED_RATIO = re.compile(r"\d+(?:\s+\w+)?\s*(?:/|\bsur\b)\s*\d+")
SERVED_PERCENT = re.compile(r"\d+(?:\s\d{3})*,\d+\s?%")
SERVED_GROUPED = re.compile(r"\d+(?:\s\d{3})+")


def _normalise(text: str) -> str:
    """TOUT blanc ramené à l'espace simple — retours à la ligne compris.

    Sans cela, un « 37 sur<retour>172 » coupé par le formatage d'une docstring
    ne se retrouverait jamais dans le document de mesure, et le test passerait
    en croyant avoir vérifié un chiffre qu'il n'a pas lu. Les espaces fines et
    insécables du format FR y passent aussi.
    """
    return re.sub(r"\s+", " ", text)


def _mcp_fundamentals_long_description() -> str:
    """La description SERVIE par `list_tools`, pas la docstring relue à la main."""
    from app.mcp_server import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    return tools["ticker_fundamentals_long"].description


def _route_ttm_description() -> str:
    """La docstring de la route TTM, telle que l'OpenAPI RÉELLE la sert."""
    app = FastAPI()
    app.include_router(router)
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        if path.endswith("/fundamentals/ttm"):
            for operation in methods.values():
                return operation.get("description", "") + " " + operation.get(
                    "summary", ""
                )
    raise AssertionError("la route `/fundamentals/ttm` n'est plus servie")


def _paragraph(text: str, start: str, stop: str) -> str:
    assert start in text, start
    assert stop in text, stop
    return text[text.index(start): text.index(stop)]


def test_every_ttm_figure_SERVED_has_its_MEASUREMENT():
    """Tout nombre servi dans un texte du lot TTM est dans le document de mesure.

    Même FORME que `test_every_working_capital_figure_SERVED_has_its_MEASUREMENT`
    et même intention : la route `/dcf` servait 14 pourcentages dont 3
    impossibles à mesurer, sans que rien ne les distingue. Les textes surveillés
    ici sont ceux que l'appelant LIT RÉELLEMENT — la description de l'outil MCP
    telle que `list_tools` la rend, la description de la route telle que
    l'OpenAPI la sert, et les docstrings du module de normalisation. Aucune liste
    de nombres n'est maintenue : les nombres sont extraits par regex.
    """
    assert (REPO_ROOT / MEASUREMENT_DOC).exists(), MEASUREMENT_DOC
    assert (REPO_ROOT / DECISION_DOC).exists(), DECISION_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE
    measurement = _normalise(
        (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")
    )

    served = {
        "docstring du module yf_ttm": yf_ttm.__doc__,
        "docstring de build_ttm": yf_ttm.build_ttm.__doc__,
        "description de la route": _route_ttm_description(),
        "description de l'outil MCP": _paragraph(
            _mcp_fundamentals_long_description(),
            "AGRÉGAT GLISSANT",
            "FIN DU BLOC TTM",
        ),
    }

    for where, text in served.items():
        assert text, f"{where} ne sert plus aucun texte — vérifier ce test"
        plat = _normalise(text)
        figures = (
            set(SERVED_RATIO.findall(plat))
            | set(SERVED_PERCENT.findall(plat))
            | set(SERVED_GROUPED.findall(plat))
        )
        assert figures, f"{where} ne sert plus aucun chiffre — vérifier ce test"
        for figure in sorted(figures):
            assert figure in measurement, (
                f"« {figure} » est servi dans {where} mais absent de "
                f"{MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )

    # Chaque texte qui sert des chiffres NOMME le document qui les mesure.
    for where, text in served.items():
        assert MEASUREMENT_DOC in text, (
            f"{where} sert des chiffres sans nommer le document qui les mesure"
        )

    # Et la sonde est commitée, pas dans un scratchpad : une mesure qu'on ne
    # peut pas rejouer n'est pas une mesure.
    probe = (REPO_ROOT / PROBE).read_text(encoding="utf-8")
    assert "def main(" in probe
    assert '"panel"' in probe and '"reconcile"' in probe


def test_the_measurement_document_names_the_probe_and_its_positional_mode():
    """Le document dit comment le rejouer, en mode POSITIONNEL."""
    doc = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")
    assert "scripts.measure_ttm_non_us" in doc
    assert "--mesure" not in doc, "les `measure_*` du dépôt sont POSITIONNELS"
    for mode in ("panel", "reconcile", "refus"):
        assert mode in doc, mode


def test_repair_true_is_absent_from_the_lot():
    """`repair=True` est interdit : 10 échecs sur 10 sous pandas 3."""
    for path in (
        "app/services/yf_ttm.py",
        "scripts/measure_ttm_non_us.py",
        "scripts/extract_ttm_fixtures.py",
    ):
        source = (REPO_ROOT / path).read_text(encoding="utf-8")
        assert "repair=True" not in source, path
        assert "repair =" not in source, path


#: Un dénombrement de statuts annoncé en français, en mots ou en chiffres —
#: « NEUF statuts », « 9 statuts ». Sert à attraper un texte servi qui affirme
#: un compte que le code contredit.
#:
#: `un` et `une` en sont volontairement ABSENTS : « un statut de fenêtre par
#: concept » parle de GRANULARITÉ, pas du cardinal de l'ensemble, et la première
#: écriture de ce test échouait dessus sur une phrase parfaitement juste. Un
#: texte ne peut pas annoncer sérieusement que l'ensemble ne compte qu'un
#: statut, donc rien n'est perdu à ne pas le surveiller.
_NUMBER_WORDS = {
    "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
    "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11,
    "douze": 12,
}
ANNOUNCED_WORD = re.compile(
    r"\b(" + "|".join(_NUMBER_WORDS) + r")\s+statuts?\b", re.IGNORECASE
)
ANNOUNCED_DIGIT = re.compile(r"\b(\d+)\s+statuts?\b", re.IGNORECASE)


def _announced_status_counts(text: str) -> list[int]:
    """Tous les dénombrements de statuts qu'un texte ANNONCE."""
    flat = _normalise(text)
    out = [_NUMBER_WORDS[m.group(1).lower()] for m in ANNOUNCED_WORD.finditer(flat)]
    out += [int(m.group(1)) for m in ANNOUNCED_DIGIT.finditer(flat)]
    return out


def test_every_window_status_is_CITED_in_the_texts_that_ENUMERATE_them():
    """LE DÉFAUT QU'UN AGENT DU FRONT A TROUVÉ, ET QUI VALAIT UNE LIVRAISON FAUSSE.

    Mesuré le 2026-10-04 : `WINDOW_STATUSES` portait **9** entrées, la
    description de la route en annonçait « HUIT » et n'en citait que **8**, et
    la description de l'outil MCP en citait **8** sans annoncer de compte. Le
    manquant était le même des deux côtés :
    `concept_not_verifiable_by_period_aggregation`, celui du BPA.

    Ces deux textes ne sont pas de la documentation : ils sont servis par
    l'OpenAPI et par `list_tools()`, donc ils SONT le contrat. Un front qui
    construit sa table de libellés en les croyant livre huit libellés, et le
    statut du BPA tombe dans le trou du chemin heureux — précisément la faute
    que le front a payée par ailleurs.

    Ce test porte sur le FOND, pas sur le mot : il ne cherche ni « neuf » ni un
    nombre écrit en dur. Il exige que **chaque entrée de `WINDOW_STATUSES` soit
    citée** dans les deux textes de contrat, et il n'a donc **aucune liste à
    maintenir** — ajouter un statut à la constante sans le citer casse ce test.
    """
    statuses = list(yf_ttm.WINDOW_STATUSES)
    assert len(statuses) == len(set(statuses)), "les statuts doivent être distincts"

    # Les deux textes qui ÉNUMÈRENT les statuts sont les deux CONTRATS : celui
    # de l'appelant HTTP et celui de l'agent MCP. Ils sont lus tels qu'ils sont
    # SERVIS, pas relus dans le source.
    enumerating = {
        "description de la route (OpenAPI réelle)": _route_ttm_description(),
        "description de l'outil MCP (list_tools)": _mcp_fundamentals_long_description(),
    }
    for where, text in enumerating.items():
        flat = _normalise(text)
        missing = [status for status in statuses if status not in flat]
        assert not missing, (
            f"{where} ne cite pas {len(missing)} statut(s) sur {len(statuses)} : "
            f"{missing}. Un texte SERVI qui énumère les statuts doit les "
            "énumérer TOUS — un consommateur qui le croit construit une table "
            "incomplète."
        )


def test_no_served_text_announces_a_status_count_the_code_contradicts():
    """Tout dénombrement ANNONCÉ dans un texte servi doit valoir la longueur réelle.

    Second volet du même défaut, et il est distinct du premier : la route
    annonçait « HUIT statuts » en en citant huit, donc elle était cohérente avec
    elle-même et fausse quand même. C'est la classe de faute payée trois fois le
    2026-10-04 — un texte servi qui affirme un dénombrement que le code
    contredit.

    Aucun nombre n'est écrit en dur ici : le compte attendu est
    `len(WINDOW_STATUSES)`, et les comptes annoncés sont extraits par regex,
    en mots français comme en chiffres.

    LIMITE CONNUE, à lire avant de supprimer ce test. La regex ne distingue pas
    un CARDINAL de l'ensemble (« NEUF statuts, nommés et disjoints : … ») d'un
    dénombrement d'OBSERVATIONS qui emploie les mêmes mots (« Trois statuts chez
    un même émetteur », phrase juste, dans `docs/ttm-non-us.md`). Elle ne
    surveille donc que les textes SERVIS, pas la documentation — et si un jour
    un texte servi porte légitimement un dénombrement qui n'est pas le cardinal,
    la bonne réponse est de reformuler ou de restreindre la portée, **pas** de
    retirer la garde : c'est un cardinal faux qui a coûté une table de libellés
    incomplète au front. `un`/`une` sont déjà exclus pour cette raison.
    """
    attendu = len(yf_ttm.WINDOW_STATUSES)
    served = {
        "description de la route (OpenAPI réelle)": _route_ttm_description(),
        "description de l'outil MCP (list_tools)": _mcp_fundamentals_long_description(),
        "docstring du module yf_ttm": yf_ttm.__doc__ or "",
        "docstring de build_ttm": yf_ttm.build_ttm.__doc__ or "",
        "notes du payload": " ".join(
            built("AAPL")["ttm_coverage"]["notes"]
            + built("RIO.L")["ttm_coverage"]["notes"]
            + built("IBE.MC")["ttm_coverage"]["notes"]
        ),
    }
    vus = 0
    for where, text in served.items():
        for annonce in _announced_status_counts(text):
            vus += 1
            assert annonce == attendu, (
                f"{where} annonce {annonce} statuts alors que "
                f"`WINDOW_STATUSES` en porte {attendu}."
            )
    assert vus >= 1, (
        "plus aucun texte servi ne dénombre les statuts — vérifier ce test "
        "plutôt que de le supprimer"
    )
