"""Tests OFFLINE de la v4 de `xbrl_facts` : IFRS, devises, 16 postes ajoutés.

Deux sortes de fixtures :

- des extraits RÉDUITS de companyfacts réels, figés par
  `python -m scripts.extract_xbrl_fixtures` dans `tests/fixtures/xbrl/`
  (bulk SEC du 2026-09-16). Les nombres attendus sont ceux que la SEC sert ;
  ré-extraire peut les faire bouger, c'est voulu ;
- quelques payloads minimaux écrits à la main, quand une règle se lit mieux
  sur trois lignes que sur un dépôt entier.

Mesures et arbitrages : `docs/phase0/xbrl-ifrs-concepts.md`.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

from app.services import xbrl_facts
from app.services.xbrl_facts import (
    CONCEPTS,
    DURATION,
    IFRS,
    INSTANT,
    MONETARY,
    PER_SHARE,
    SHARES,
    USGAAP,
    extract_fundamentals,
    profile,
    series_for_tag,
    unit_for,
)

FIXTURES = Path(__file__).parent / "fixtures" / "xbrl"


@lru_cache(maxsize=None)
def _served(symbol: str) -> dict[str, Any]:
    facts = json.loads((FIXTURES / f"{symbol}.json").read_text(encoding="utf-8"))
    return extract_fundamentals(facts)


def served(symbol: str) -> dict[str, Any]:
    return _served(symbol)


def point(data: dict[str, Any], concept: str, year: int) -> dict[str, Any] | None:
    for row in data["concepts"][concept]["series"]:
        if row["year"] == year:
            return row
    return None


def _row(val, end, filed, form="20-F", start=None, accn="A1"):
    row = {"val": val, "end": end, "filed": filed, "form": form, "accn": accn}
    if start:
        row["start"] = start
    return row


# ---------------------------------------------------------------------------
# RIO — le 404 d'origine
# ---------------------------------------------------------------------------


def test_rio_is_served_in_ifrs_and_usd():
    data = served("RIO")
    assert data["taxonomy"] == IFRS
    assert data["taxonomies_used"] == [IFRS]
    assert data["currency"] == "USD"
    assert data["concepts"]["revenues"]["unit"] == "USD"
    assert data["concepts"]["eps_diluted"]["unit"] == "USD/shares"
    assert data["concepts"]["shares_outstanding_diluted"]["unit"] == "shares"
    # 26 en v4 ; la v5 ajoute bénéfices non distribués, immobilisations
    # nettes et impôt à payer (RIO ne tague ni SG&A ni actions en fin
    # d'exercice hors dimension) ; la v7 ajoute les dettes fournisseurs, que
    # RIO tague sous `TradeAndOtherCurrentPayablesToTradeSuppliers`.
    assert data["coverage"]["concepts_with_data"] == 30


def test_rio_2024_values_and_tags():
    """Chiffres du 20-F 2024, tag par tag."""
    data = served("RIO")
    expected = {
        "revenues": (53_658_000_000.0, "Revenue"),
        "net_income": (11_552_000_000.0, "ProfitLossAttributableToOwnersOfParent"),
        "stockholders_equity": (55_246_000_000.0, "EquityAttributableToOwnersOfParent"),
        "long_term_debt": (12_262_000_000.0, "LongtermBorrowings"),
        "depreciation_amortization": (
            5_918_000_000.0, "AdjustmentsForDepreciationAndAmortisationExpense"),
        "accounts_receivable": (2_344_000_000.0, "CurrentTradeReceivables"),
        "eps_diluted": (7.072, "DilutedEarningsLossPerShare"),
    }
    for concept, (value, tag) in expected.items():
        row = point(data, concept, 2024)
        assert row is not None, concept
        assert (row["value"], row["tag_used"]) == (value, tag), concept
        assert row["taxonomy"] == IFRS


def test_rio_capex_uses_the_broad_ifrs_tag_it_actually_files():
    """RIO ne tague que le capex large (corporelles + incorporelles) : c'est
    l'analogue de `PaymentsToAcquireProductiveAssets`, déjà en repli us-gaap."""
    row = point(served("RIO"), "capex", 2024)
    assert row["value"] == 9_621_000_000.0
    assert row["tag_used"] == (
        "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwill"
        "InvestmentPropertyAndOtherNoncurrentAssets"
    )


def test_rio_interest_expense_is_null_rather_than_finance_costs():
    """`FinanceCosts` est la seule ligne de RIO, et elle est plus large que
    la charge d'intérêts (SAP 2025 : 1 377 M€ contre 492 M€). Null honnête."""
    data = served("RIO")
    assert data["concepts"]["interest_expense"]["series"] == []
    assert "interest_expense" in data["coverage"]["missing_concepts"]
    assert "FinanceCosts" not in CONCEPTS["interest_expense"].ifrs


def test_ifrs_long_term_debt_never_falls_back_on_total_borrowings():
    """`Borrowings` inclut le courant : RIO 2023, 12 177 + 824 = 13 001 M$."""
    assert "Borrowings" not in CONCEPTS["long_term_debt"].ifrs


# ---------------------------------------------------------------------------
# Taxonomie principale
# ---------------------------------------------------------------------------


def test_bhp_residual_usgaap_tags_do_not_make_it_a_usgaap_issuer():
    """56 tags us-gaap (annexes pétrolières) contre 326 ifrs-full : la simple
    présence classait BHP en us-gaap et servait des séries vides."""
    data = served("BHP")
    assert data["taxonomy"] == IFRS
    assert data["taxonomies_used"] == [IFRS]
    assert point(data, "net_income", 2025)["value"] == 9_019_000_000.0


def test_toyota_keeps_its_usgaap_years_behind_the_ifrs_ones():
    """Toyota : us-gaap jusqu'à l'exercice 2019, IFRS ensuite. La principale
    (IFRS) gagne les années communes, l'autre comble le passé."""
    data = served("TM")
    assert data["taxonomy"] == IFRS
    assert data["taxonomies_used"] == [USGAAP, IFRS]
    assert data["coverage"]["years_min"] == 2007
    assert point(data, "revenues", 2020)["taxonomy"] == IFRS
    assert point(data, "revenues", 2020)["value"] == 29_866_547_000_000.0
    older = point(data, "revenues", 2019)
    assert older["taxonomy"] == USGAAP
    assert older["tag_used"] == "RevenueFromContractWithCustomerExcludingAssessedTax"


def test_primary_taxonomy_wins_a_year_declared_in_both():
    facts = {"facts": {
        USGAAP: {"Assets": {"units": {"USD": [
            _row(1, "2020-12-31", "2021-03-01", form="20-F", accn="old")]}}},
        IFRS: {"Assets": {"units": {"USD": [
            _row(2, "2020-12-31", "2022-03-01", accn="new"),
            _row(3, "2021-12-31", "2022-03-01", accn="new"),
        ]}}},
    }}
    data = extract_fundamentals(facts)
    assert data["taxonomy"] == IFRS
    assert [(r["year"], r["value"], r["taxonomy"])
            for r in data["concepts"]["assets"]["series"]] == [
        (2021, 3.0, IFRS), (2020, 2.0, IFRS)]


def test_primary_taxonomy_is_read_on_the_original_report_not_an_amendment():
    """Un 20-F/A plus récent mais maigre ne tranche pas."""
    facts = {"facts": {
        USGAAP: {"Assets": {"units": {"USD": [
            _row(1, "2024-12-31", "2025-06-01", form="20-F/A", accn="amend")]}}},
        IFRS: {
            "Assets": {"units": {"EUR": [_row(2, "2024-12-31", "2025-03-01", accn="orig")]}},
            "Equity": {"units": {"EUR": [_row(3, "2024-12-31", "2025-03-01", accn="orig")]}},
        },
    }}
    assert profile(facts) == (IFRS, "EUR")


def test_profile_without_annual_report_falls_back_on_presence():
    assert profile({"facts": {IFRS: {}}}) == (IFRS, None)
    assert profile({"facts": {"dei": {}, "ffd": {}}}) == ("ffd", None)
    assert profile(None) == (None, None)


# ---------------------------------------------------------------------------
# Devise : une par réponse, jamais deux
# ---------------------------------------------------------------------------


def test_sap_is_served_in_euros_and_its_usd_facts_are_counted():
    data = served("SAP")
    assert data["currency"] == "EUR"
    assert data["concepts"]["revenues"]["unit"] == "EUR"
    assert data["concepts"]["eps_diluted"]["unit"] == "EUR/shares"
    assert point(data, "revenues", 2025)["value"] == 36_800_000_000.0
    assert point(data, "eps_diluted", 2025)["value"] == 6.1
    # 23 en v4 ; 25 en v5, les nouvelles chaînes portant aussi des faits USD.
    assert data["coverage"]["currency_mismatched"] == 25
    assert data["coverage"]["other_currencies"] == ["USD"]
    assert data["coverage"]["unit_mismatched"] == 0


def test_toyota_convenience_translations_are_never_served():
    """Toyota déclare ses montants en JPY ET en USD de commodité : l'ancien
    filtre `USD` aurait servi la traduction."""
    data = served("TM")
    assert data["currency"] == "JPY"
    assert data["coverage"]["other_currencies"] == ["USD"]
    # 113 en v4 ; 129 en v5 ; 133 en v7 : chaque poste ajouté a aussi sa
    # traduction de commodité, écartée et comptée comme les autres.
    assert data["coverage"]["currency_mismatched"] == 133
    for block in data["concepts"].values():
        assert block["unit"] in ("JPY", "JPY/shares", "shares")


def test_a_change_of_presentation_currency_keeps_only_the_current_one():
    """Diageo publie en USD depuis 2024 ; les exercices GBP non retraités sortent."""
    data = served("DEO")
    assert data["currency"] == "USD"
    assert [r["year"] for r in data["concepts"]["revenues"]["series"]] == [
        2025, 2024, 2023, 2022]
    assert data["coverage"]["other_currencies"] == ["GBP"]


def test_usgaap_issuer_reporting_in_euros_is_no_longer_empty():
    """ASML dépose en us-gaap et en EUR : 0 série sous le filtre `USD`."""
    data = served("ASML")
    assert (data["taxonomy"], data["currency"]) == (USGAAP, "EUR")
    assert point(data, "revenues", 2025)["value"] == 32_667_300_000.0
    assert point(data, "eps_diluted", 2025)["value"] == 24.71


def test_one_series_never_mixes_two_currencies():
    for symbol in ("RIO", "SAP", "BHP", "TM", "DEO", "EQNR", "ASML"):
        data = served(symbol)
        for name, block in data["concepts"].items():
            expected = unit_for(CONCEPTS[name].kind, data["currency"])
            assert block["unit"] == expected, (symbol, name)


def test_currency_is_the_most_frequent_in_the_latest_report():
    facts = {"facts": {IFRS: {
        "Revenue": {"units": {
            "EUR": [_row(100, "2024-12-31", "2025-03-01", start="2024-01-01")],
            "USD": [_row(110, "2024-12-31", "2025-03-01", start="2024-01-01")],
        }},
        "Assets": {"units": {"EUR": [_row(500, "2024-12-31", "2025-03-01")]}},
    }}}
    data = extract_fundamentals(facts)
    assert data["currency"] == "EUR"
    assert point(data, "revenues", 2024)["value"] == 100.0
    assert data["coverage"]["currency_mismatched"] == 1
    assert data["coverage"]["other_currencies"] == ["USD"]


def test_currency_tie_is_broken_deterministically_in_favour_of_usd():
    facts = {"facts": {IFRS: {"Assets": {"units": {
        "EUR": [_row(1, "2024-12-31", "2025-03-01")],
        "USD": [_row(2, "2024-12-31", "2025-03-01")],
    }}}}}
    assert profile(facts)[1] == "USD"


def test_per_share_in_another_currency_is_a_currency_mismatch():
    node = {"units": {
        "EUR/shares": [_row(1.5, "2024-12-31", "2025-03-01", start="2024-01-01")],
        "GBP/shares": [_row(1.3, "2024-12-31", "2025-03-01", start="2024-01-01")],
        "EUR": [_row(9, "2024-12-31", "2025-03-01", start="2024-01-01")],
    }}
    series, skipped = series_for_tag(
        {"DilutedEarningsLossPerShare": node}, "DilutedEarningsLossPerShare",
        DURATION, "EUR/shares", IFRS, PER_SHARE,
    )
    assert series[2024]["value"] == 1.5
    assert skipped.currency == 1
    assert skipped.currencies == {"GBP"}
    assert skipped.unit == 1  # un montant sous un BPA : erreur d'unité


def test_only_annual_facts_are_counted_as_skipped():
    """Une traduction trouvée dans un 6-K n'aurait jamais été servie."""
    node = {"units": {"USD": [
        _row(1, "2024-12-31", "2025-03-01", form="6-K"),
        _row(2, "2024-12-31", "2025-03-01", form="20-F"),
    ]}}
    _, skipped = series_for_tag({"Assets": node}, "Assets", INSTANT, "EUR", IFRS, MONETARY)
    assert skipped.currency == 1


def test_unit_for_each_kind():
    assert unit_for(MONETARY, "JPY") == "JPY"
    assert unit_for(PER_SHARE, "JPY") == "JPY/shares"
    assert unit_for(SHARES, "JPY") == "shares"
    assert unit_for(SHARES, None) == "shares"
    assert unit_for(MONETARY, None) is None


# ---------------------------------------------------------------------------
# Règles héritées, vérifiées sur IFRS
# ---------------------------------------------------------------------------


def test_ifrs_restatement_keeps_the_latest_annual_filing():
    node = {"units": {"USD": [
        _row(100, "2023-12-31", "2024-03-01", start="2023-01-01", accn="a"),
        _row(90, "2023-12-31", "2025-03-01", start="2023-01-01", accn="b"),
        _row(999, "2023-12-31", "2025-08-01", start="2023-01-01", form="6-K", accn="c"),
    ]}}
    series, _ = series_for_tag({"ProfitLoss": node}, "ProfitLoss", DURATION, "USD", IFRS)
    assert series[2023]["value"] == 90.0
    assert series[2023]["form"] == "20-F"


def test_40f_facts_feed_the_series():
    node = {"units": {"CAD": [_row(7, "2025-12-31", "2026-03-01", form="40-F")]}}
    series, _ = series_for_tag({"Assets": node}, "Assets", INSTANT, "CAD", IFRS)
    assert series[2025]["value"] == 7.0


def test_ifrs_parent_share_wins_over_consolidated_profit_in_the_same_filing():
    """RIO 2021 : 21 115 M$ part du groupe contre 22 597 M$ consolidés."""
    row = point(served("RIO"), "net_income", 2021)
    assert row["tag_used"] == "ProfitLossAttributableToOwnersOfParent"
    assert row["value"] == 21_115_000_000.0


def test_every_concept_has_an_explicit_chain_per_taxonomy():
    for name, concept in CONCEPTS.items():
        assert concept.usgaap, name
        assert concept.ifrs, name
        assert concept.period_type in (DURATION, INSTANT), name
        assert concept.kind in (MONETARY, SHARES, PER_SHARE), name
        assert len(set(concept.usgaap)) == len(concept.usgaap), name


# ---------------------------------------------------------------------------
# Les postes ajoutés en v4 : pièges mesurés
# ---------------------------------------------------------------------------


def test_the_sixteen_dcf_concepts_are_present():
    for name in (
        "interest_expense", "income_tax", "pretax_income",
        "depreciation_amortization", "share_based_compensation",
        "debt_current", "long_term_debt_current", "short_term_borrowings",
        "shares_outstanding_diluted", "eps_diluted", "dividends_paid",
        "share_repurchases", "research_and_development", "goodwill",
        "inventory", "accounts_receivable",
    ):
        assert name in CONCEPTS, name
    assert CONCEPTS["eps_diluted"].kind == PER_SHARE
    assert CONCEPTS["shares_outstanding_diluted"].kind == SHARES


def test_jnj_research_comes_from_the_excluding_ipr_d_tag():
    """JNJ met 0 à 1,8 Md$ sous `ResearchAndDevelopmentExpense` et sa R&D
    courante (14,7 Md$) sous `…ExcludingAcquiredInProcessCost`."""
    row = point(served("JNJ"), "research_and_development", 2025)
    assert row["value"] == 14_665_000_000.0
    assert row["tag_used"] == "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"


def test_interest_expense_ignores_the_debt_component():
    """EOG 2010 : 129,6 M$ nets des intérêts capitalisés contre 205,9 M$ bruts
    sur la seule dette — la composante est plus GRANDE que le total."""
    row = point(served("EOG"), "interest_expense", 2010)
    assert (row["value"], row["tag_used"]) == (129_586_000.0, "InterestExpense")
    assert "InterestExpenseDebt" not in CONCEPTS["interest_expense"].usgaap


def test_walmart_gets_honest_nulls_where_only_broader_tags_exist():
    data = served("WMT")
    assert data["concepts"]["interest_expense"]["series"] == []
    assert data["concepts"]["accounts_receivable"]["series"] == []
    sbc = point(data, "share_based_compensation", 2025)
    assert (sbc["value"], sbc["tag_used"]) == (
        2_769_000_000.0, "AllocatedShareBasedCompensationExpense")


def test_trade_receivables_do_not_fall_back_on_broader_receivables():
    """GE 2016 : 24,1 Md$ de créances clients contre 42,3 Md$ au total."""
    row = point(served("GE"), "accounts_receivable", 2016)
    assert (row["value"], row["tag_used"]) == (
        24_076_000_000.0, "AccountsReceivableNetCurrent")
    assert "ReceivablesNetCurrent" not in CONCEPTS["accounts_receivable"].usgaap
    assert "TradeAndOtherCurrentReceivables" not in CONCEPTS["accounts_receivable"].ifrs


def test_apple_depreciation_follows_the_measured_priority():
    """DDA en tête : juste depuis 2018 chez Apple, trop bas de 18 % en 2015
    (9 200 M$ d'annexe contre 11 257 M$ au tableau de flux). Limite assumée et
    documentée — `tag_used` la rend visible."""
    data = served("AAPL")
    assert point(data, "depreciation_amortization", 2024)["value"] == 11_445_000_000.0
    assert point(data, "depreciation_amortization", 2015)["value"] == 9_200_000_000.0
    older = point(data, "depreciation_amortization", 2014)
    assert older["tag_used"] == "DepreciationAmortizationAndAccretionNet"
    assert "Depreciation" not in CONCEPTS["depreciation_amortization"].usgaap


def test_apple_commercial_paper_is_not_short_term_borrowings():
    """`CommercialPaper` est une composante : GS 2010, 1,3 Md$ contre 72,4 Md$."""
    data = served("AAPL")
    assert data["concepts"]["short_term_borrowings"]["series"] == []
    assert "CommercialPaper" not in CONCEPTS["short_term_borrowings"].usgaap


def test_equinor_dividends_use_the_total_financing_line():
    """Le tag « part du groupe » d'Equinor porte 269 M$ pour 4 791 M$ versés."""
    row = point(served("EQNR"), "dividends_paid", 2025)
    assert (row["value"], row["tag_used"]) == (
        4_791_000_000.0, "DividendsPaidClassifiedAsFinancingActivities")


def test_equinor_capex_keeps_the_ppe_tag_before_the_broad_one():
    row = point(served("EQNR"), "capex", 2019)
    assert (row["value"], row["tag_used"]) == (
        10_204_000_000.0,
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    )


def test_bhp_buyback_uses_the_total_before_treasury_shares():
    """BHP 2019 : 5 220 M$ de rachat hors marché contre 188 M$ d'actions propres."""
    row = point(served("BHP"), "share_repurchases", 2019)
    assert (row["value"], row["tag_used"]) == (
        5_220_000_000.0, "PaymentsToAcquireOrRedeemEntitysShares")


def test_current_debt_components_are_never_summed():
    """Trois concepts distincts ; aucun n'est la somme des autres."""
    assert CONCEPTS["debt_current"].usgaap == ("DebtCurrent",)
    assert CONCEPTS["debt_current"].ifrs == (
        "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",)
    chains = [CONCEPTS[n].usgaap for n in (
        "debt_current", "long_term_debt_current", "short_term_borrowings")]
    flat = [tag for chain in chains for tag in chain]
    assert len(flat) == len(set(flat))


def test_ifrs_depreciation_excludes_impairment_variants():
    """RIO 2016 : −5 466 M$ « amortissements et dépréciations » contre 4 794 M$."""
    for tag in CONCEPTS["depreciation_amortization"].ifrs:
        assert "Impairment" not in tag


@pytest.mark.parametrize("symbol", ["RIO", "SAP", "BHP", "TM", "DEO", "EQNR", "ASML"])
def test_coverage_is_consistent_on_real_payloads(symbol):
    data = served(symbol)
    coverage = data["coverage"]
    assert coverage["concepts_requested"] == len(CONCEPTS) == 37
    assert coverage["concepts_with_data"] + len(coverage["missing_concepts"]) == 37
    for name in coverage["missing_concepts"]:
        assert data["concepts"][name]["series"] == []
    for row in (r for b in data["concepts"].values() for r in b["series"]):
        assert row["form"] in xbrl_facts.ANNUAL_REPORT_FORMS
        assert row["taxonomy"] in data["taxonomies_used"]
