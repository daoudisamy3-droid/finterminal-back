"""Tests OFFLINE de l'extraction XBRL — aucun réseau.

Les fixtures reproduisent les cas RÉELS relevés en étude de faisabilité sur un
panel de 12 émetteurs. Chacune protège une décision précise de l'algorithme :

- Apple FY2009 : retraitement 5 704 → 8 235 M$ (+44 %) → dédup par `filed`
- Apple 2024 : `LongTermDebtNoncurrent` 85,75 Md$ vs `LongTermDebt` 96,66 Md$
- Prologis 2012 : capex `CapitalImprovements` 80,6 M$ vs `RealEstate` 254,4 M$
- JPMorgan 2008 : `Revenues` 67,3 Md$ vs `InterestAndDividendIncome` 73,0 Md$
- Apple : chaîne revenus `SalesRevenueNet` → `Revenues` → `RevenueFromContract…`
"""

from __future__ import annotations

import pytest

from app.services import xbrl_facts
from app.services.xbrl_facts import (
    CONCEPTS,
    DURATION,
    IFRS,
    INSTANT,
    MONETARY,
    SHARES,
    USGAAP,
    Concept,
    detect_taxonomy,
    extract_fundamentals,
    series_for_tag,
)


def build_concept(gaap, spec, currency="USD"):
    """Série d'un concept sur un bloc us-gaap seul, devise USD par défaut."""
    if isinstance(spec, tuple):
        unit, period, chain = spec
        spec = Concept(SHARES if unit == "shares" else MONETARY, period, chain)
    return xbrl_facts.build_concept({"facts": {USGAAP: gaap}}, spec, currency)


def _fact(val, end, filed, start=None, form="10-K"):
    row = {"val": val, "end": end, "filed": filed, "form": form}
    if start:
        row["start"] = start
    return row


def _node(unit, rows):
    return {"units": {unit: rows}}


def _facts(gaap, entity="Test Corp.", cik=320193, extra_taxonomies=None):
    payload = {"entityName": entity, "cik": cik, "facts": {"dei": {}}}
    if gaap is not None:
        payload["facts"][USGAAP] = gaap
    payload["facts"].update(extra_taxonomies or {})
    return payload


# ---------------------------------------------------------------------------
# Filtre de période
# ---------------------------------------------------------------------------


def test_quarterly_rows_inside_a_10k_are_rejected():
    """Un 10-K contient aussi des faits trimestriels : 208 lignes chez Apple.

    Filtrer sur form == "10-K" ne suffit donc pas — c'est la DURÉE qui tranche.
    """
    gaap = {"Revenues": _node("USD", [
        _fact(100, "2024-09-28", "2024-11-01", start="2023-10-01"),   # ~364 j
        _fact(25, "2024-09-28", "2024-11-01", start="2024-06-29"),    # ~91 j
        _fact(50, "2024-09-28", "2024-11-01", start="2024-03-30"),    # ~182 j
    ])}
    series, _ = build_concept(gaap, ("USD", DURATION, ("Revenues",)))
    assert [row["value"] for row in series] == [100.0]


def test_fiscal_year_of_52_53_weeks_is_kept():
    """Les exercices décalés (Apple) font 363-371 jours, pas 365."""
    gaap = {"Revenues": _node("USD", [
        _fact(1, "2023-09-30", "2023-11-01", start="2022-09-25"),  # 370 j
    ])}
    series, _ = build_concept(gaap, ("USD", DURATION, ("Revenues",)))
    assert len(series) == 1


def test_instant_uses_absence_of_start_not_form_alone():
    gaap = {"Assets": _node("USD", [
        _fact(500, "2024-09-28", "2024-11-01"),                      # instantané
        _fact(400, "2024-06-29", "2024-08-01", form="10-Q"),         # trimestriel
        _fact(300, "2024-09-28", "2024-11-01", start="2023-10-01"),  # flux parasite
    ])}
    series, _ = build_concept(gaap, ("USD", INSTANT, ("Assets",)))
    assert [row["value"] for row in series] == [500.0]


def test_fy_field_is_never_used_for_the_year():
    """`fy` porte l'exercice du DÉPÔT : la première ligne d'Apple couvre
    2006-2007 mais porte fy=2009, en comparatif du 10-K FY2009."""
    gaap = {"Revenues": _node("USD", [
        dict(_fact(3496, "2007-09-29", "2009-10-27", start="2006-10-01"), fy=2009, fp="FY"),
    ])}
    series, _ = build_concept(gaap, ("USD", DURATION, ("Revenues",)))
    assert series[0]["year"] == 2007


# ---------------------------------------------------------------------------
# Dédup intra-tag — le retraitement Apple FY2009
# ---------------------------------------------------------------------------


def test_restatement_keeps_the_latest_filing():
    """Apple FY2009 : 5 704 M$ au dépôt initial, 8 235 M$ après retraitement.

    +44 % d'écart. Prendre la première valeur, ou un max, sert un chiffre faux.
    """
    gaap = {"NetIncomeLoss": _node("USD", [
        _fact(5_704_000_000, "2009-09-26", "2009-10-27", start="2008-09-28"),
        _fact(8_235_000_000, "2009-09-26", "2010-01-25", start="2008-09-28"),
        _fact(8_235_000_000, "2009-09-26", "2010-10-27", start="2008-09-28"),
    ])}
    series, _ = build_concept(gaap, CONCEPTS["net_income"])
    assert len(series) == 1
    assert series[0]["value"] == 8_235_000_000.0
    assert series[0]["filed"] == "2010-10-27"


def test_dedup_is_not_a_max():
    """Un retraitement peut aussi revoir un chiffre à la BAISSE."""
    gaap = {"NetIncomeLoss": _node("USD", [
        _fact(9_000, "2020-12-31", "2021-02-01", start="2020-01-01"),
        _fact(7_000, "2020-12-31", "2022-02-01", start="2020-01-01"),
    ])}
    series, _ = build_concept(gaap, CONCEPTS["net_income"])
    assert series[0]["value"] == 7_000.0


# ---------------------------------------------------------------------------
# Coalesce inter-tags — priorité sémantique, pas récence
# ---------------------------------------------------------------------------


def test_long_term_debt_prefers_noncurrent_over_total():
    """Apple 2024 : 85,75 Md$ (hors part courante) vs 96,66 Md$ (total).

    +12,7 %. Les deux sont dans le MÊME dépôt : trancher par `filed` ferait
    dépendre le chiffre servi de l'ordre d'itération d'un dict.
    """
    gaap = {
        "LongTermDebtNoncurrent": _node("USD", [
            _fact(85_750_000_000, "2024-09-28", "2024-11-01")]),
        "LongTermDebt": _node("USD", [
            _fact(96_662_000_000, "2024-09-28", "2024-11-01")]),
    }
    series, _ = build_concept(gaap, CONCEPTS["long_term_debt"])
    assert series[0]["value"] == 85_750_000_000.0
    assert series[0]["tag_used"] == "LongTermDebtNoncurrent"


def test_capex_prefers_ppe_over_other_tags():
    """Prologis 2012 : 80,6 M$ d'améliorations vs 254,4 M$ d'acquisitions.

    Facteur 3,2. Les tags REIT sont exclus de la chaîne, mais la priorité doit
    tenir même si deux tags de la chaîne se recouvrent.
    """
    gaap = {
        "PaymentsToAcquirePropertyPlantAndEquipment": _node("USD", [
            _fact(80_612_000, "2012-12-31", "2013-02-28", start="2012-01-01")]),
        "PaymentsToAcquireProductiveAssets": _node("USD", [
            _fact(254_414_000, "2012-12-31", "2013-02-28", start="2012-01-01")]),
    }
    series, _ = build_concept(gaap, CONCEPTS["capex"])
    assert series[0]["value"] == 80_612_000.0
    assert series[0]["tag_used"] == "PaymentsToAcquirePropertyPlantAndEquipment"


def test_bank_revenue_prefers_total_over_component():
    """JPMorgan 2008 : `Revenues` 67,3 Md$ est le total,
    `InterestAndDividendIncomeOperating` 73,0 Md$ une composante."""
    gaap = {
        "Revenues": _node("USD", [
            _fact(67_252_000_000, "2008-12-31", "2010-02-24", start="2008-01-01")]),
        "RevenuesNetOfInterestExpense": _node("USD", [
            _fact(73_018_000_000, "2008-12-31", "2010-02-24", start="2008-01-01")]),
    }
    series, _ = build_concept(gaap, CONCEPTS["revenues"])
    assert series[0]["value"] == 67_252_000_000.0
    assert series[0]["tag_used"] == "Revenues"


def test_priority_wins_even_against_a_more_recent_filing():
    """Un tag moins prioritaire ne remplace JAMAIS un tag plus prioritaire,
    même déposé plus tard. C'est ce qui rend la série déterministe."""
    gaap = {
        "StockholdersEquity": _node("USD", [
            _fact(8_728_000_000, "2009-12-31", "2010-02-17")]),
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest": _node("USD", [
            _fact(8_757_000_000, "2009-12-31", "2024-02-17")]),  # bien plus récent
    }
    series, _ = build_concept(gaap, CONCEPTS["stockholders_equity"])
    assert series[0]["value"] == 8_728_000_000.0
    assert series[0]["tag_used"] == "StockholdersEquity"


def test_tag_handover_across_years_is_continuous():
    """Chaîne réelle d'Apple : SalesRevenueNet → Revenues → RevenueFromContract.

    Les plages ne se chevauchent pas et la série n'a aucun trou.
    """
    gaap = {
        "SalesRevenueNet": _node("USD", [
            _fact(233_715_000_000, "2015-09-26", "2015-10-28", start="2014-09-28")]),
        "Revenues": _node("USD", [
            _fact(265_595_000_000, "2018-09-29", "2018-11-05", start="2017-10-01")]),
        "RevenueFromContractWithCustomerExcludingAssessedTax": _node("USD", [
            _fact(274_515_000_000, "2020-09-26", "2020-10-30", start="2019-09-29"),
            _fact(391_035_000_000, "2024-09-28", "2024-11-01", start="2023-10-01")]),
    }
    series, _ = build_concept(gaap, CONCEPTS["revenues"])
    assert [row["year"] for row in series] == [2024, 2020, 2018, 2015]
    assert [row["tag_used"] for row in series] == [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ]
    assert series[0]["value"] == 391_035_000_000.0


def test_series_is_newest_first():
    gaap = {"Assets": _node("USD", [
        _fact(1, "2020-12-31", "2021-02-01"),
        _fact(3, "2022-12-31", "2023-02-01"),
        _fact(2, "2021-12-31", "2022-02-01"),
    ])}
    series, _ = build_concept(gaap, CONCEPTS["assets"])
    assert [row["year"] for row in series] == [2022, 2021, 2020]


# ---------------------------------------------------------------------------
# Garde-fou d'unités
# ---------------------------------------------------------------------------


def test_wrong_unit_is_dropped_and_counted():
    """Un écart silencieux serait une omission silencieuse."""
    node = {"units": {
        "USD": [_fact(100, "2024-12-31", "2025-02-01", start="2024-01-01")],
        "USD/shares": [_fact(2.5, "2024-12-31", "2025-02-01", start="2024-01-01")],
    }}
    series, skipped = series_for_tag({"Revenues": node}, "Revenues", DURATION, "USD")
    assert [row["value"] for row in series.values()] == [100.0]
    assert skipped.unit == 1
    assert skipped.currency == 0


def test_shares_concept_only_accepts_shares_unit():
    gaap = {"WeightedAverageNumberOfSharesOutstandingBasic": {"units": {
        "shares": [_fact(15_000_000, "2024-12-31", "2025-02-01", start="2024-01-01")],
        "USD": [_fact(999, "2024-12-31", "2025-02-01", start="2024-01-01")],
    }}}
    series, skipped = build_concept(gaap, CONCEPTS["shares_outstanding_basic"])
    assert series[0]["value"] == 15_000_000.0
    assert skipped.unit == 1


# ---------------------------------------------------------------------------
# Payload complet
# ---------------------------------------------------------------------------


def test_missing_concept_is_empty_series_and_listed():
    """EOG ne tague pas Liabilities : série vide ET dans missing_concepts.

    Jamais un total reconstitué, jamais une omission.
    """
    gaap = {"Assets": _node("USD", [_fact(50, "2024-12-31", "2025-02-01")])}
    data = extract_fundamentals(_facts(gaap))
    assert data["concepts"]["liabilities"]["series"] == []
    assert "liabilities" in data["coverage"]["missing_concepts"]
    assert "assets" not in data["coverage"]["missing_concepts"]


def test_coverage_counts_are_consistent():
    gaap = {"Assets": _node("USD", [_fact(50, "2024-12-31", "2025-02-01")])}
    coverage = extract_fundamentals(_facts(gaap))["coverage"]
    assert coverage["concepts_requested"] == len(CONCEPTS)
    assert coverage["concepts_with_data"] == 1
    assert len(coverage["missing_concepts"]) == len(CONCEPTS) - 1
    assert coverage["years_min"] == coverage["years_max"] == 2024
    assert coverage["unit_mismatched"] == 0
    assert coverage["currency_mismatched"] == 0
    assert coverage["other_currencies"] == []


def test_every_concept_exposes_unit_and_period_type():
    """Sans rapport annuel, la devise est inconnue : `unit` monétaire à None,
    jamais un « USD » supposé."""
    data = extract_fundamentals(_facts({}))
    assert data["currency"] is None
    for name, block in data["concepts"].items():
        assert block["unit"] in (None, "shares"), name
        assert block["period_type"] in (DURATION, INSTANT), name
        assert block["series"] == []


def test_payload_does_not_rebuild_the_envelope():
    data = extract_fundamentals(_facts({}))
    for key in ("source", "data", "symbol", "family"):
        assert key not in data


def test_entity_metadata_is_carried():
    data = extract_fundamentals(_facts({}, entity="Apple Inc.", cik=320193))
    assert data["entity_name"] == "Apple Inc."
    assert data["cik"] == "0000320193"
    assert data["taxonomy"] == USGAAP


# ---------------------------------------------------------------------------
# Taxonomie
# ---------------------------------------------------------------------------


def test_detect_taxonomy_prefers_usgaap():
    assert detect_taxonomy(_facts({"Assets": _node("USD", [])})) == USGAAP


def test_detect_taxonomy_flags_ifrs_only_issuers():
    """RIO ne dépose qu'en ifrs-full : aucun concept us-gaap."""
    payload = {"entityName": "RIO TINTO PLC", "cik": 863064,
               "facts": {"dei": {}, IFRS: {"Revenue": {"units": {}}}}}
    assert detect_taxonomy(payload) == IFRS


def test_ifrs_payload_without_facts_yields_no_series():
    payload = {"entityName": "RIO TINTO PLC", "cik": 863064,
               "facts": {"dei": {}, IFRS: {"Revenue": {"units": {}}}}}
    data = extract_fundamentals(payload)
    assert data["taxonomy"] == IFRS
    assert len(data["coverage"]["missing_concepts"]) == len(CONCEPTS)


def test_empty_or_malformed_payload_never_raises():
    for payload in (None, {}, {"facts": None}, {"facts": {}}):
        data = extract_fundamentals(payload)
        assert data["coverage"]["concepts_with_data"] == 0
        assert data["coverage"]["years_min"] is None


def test_malformed_rows_are_skipped_not_fatal():
    gaap = {"Assets": _node("USD", [
        {"val": None, "end": "2024-12-31", "filed": "2025-02-01"},
        {"val": 10, "end": None, "filed": "2025-02-01"},
        {"val": 20, "end": "2024-12-31"},
        _fact(30, "2024-12-31", "2025-02-01"),
    ])}
    series, _ = build_concept(gaap, CONCEPTS["assets"])
    assert [row["value"] for row in series] == [30.0]


def test_operating_income_has_no_pretax_fallback():
    """Le repli avant-impôt donnait 12/12 de couverture au prix d'un chiffre
    faux (Apple 2012 : 55 241 M$ d'opérationnel vs 55 763 M$ d'avant-impôt)."""
    assert CONCEPTS["operating_income"].usgaap == ("OperatingIncomeLoss",)
    assert CONCEPTS["operating_income"].ifrs == ("ProfitLossFromOperatingActivities",)


def test_capex_chain_excludes_reit_tags():
    """Entretien et acquisitions sont deux notions différentes."""
    chain = CONCEPTS["capex"].usgaap
    assert "PaymentsForCapitalImprovements" not in chain
    assert "PaymentsToAcquireRealEstate" not in chain


# ---------------------------------------------------------------------------
# Seuls les rapports ANNUELS alimentent la série
# ---------------------------------------------------------------------------


def _usd_rows(rows):
    return {"units": {"USD": rows}}


def test_a_proxy_never_overrides_the_annual_report():
    """Régression Black Diamond Therapeutics (CIK 1701541), exercice 2025.

    Le 10-K déposé le 2026-03-16 déclare 22 367 000 ; le DEF 14A déposé le
    2026-04-29 déclare 22 367 000 000 dans sa table pay-vs-performance — mille
    fois plus. La dédup « `filed` le plus récent » faisait gagner le proxy, et
    le ROE sortait à 19 933 % au lieu de 19,93 %.

    Mesuré sur 400 émetteurs : 1,04 % des points venaient d'un DEF 14A, chez
    100 émetteurs sur 400.
    """
    gaap = {
        "NetIncomeLoss": _usd_rows(
            [
                {
                    "start": "2025-01-01", "end": "2025-12-31",
                    "val": 22_367_000, "filed": "2026-03-16", "form": "10-K",
                },
                {
                    "start": "2025-01-01", "end": "2025-12-31",
                    "val": 22_367_000_000, "filed": "2026-04-29", "form": "DEF 14A",
                },
            ]
        )
    }
    series, _ = xbrl_facts.series_for_tag(
        gaap, "NetIncomeLoss", xbrl_facts.DURATION, "USD"
    )
    assert series[2025]["value"] == 22_367_000.0
    assert series[2025]["form"] == "10-K"


def test_restatement_still_wins_between_two_annual_reports():
    """Le filtre de forme ne doit PAS neutraliser la dédup par `filed`.

    Entre deux 10-K, le plus récent gagne toujours — c'est le cas Apple FY2009
    (5 704 M$ puis 8 235 M$, +44 %).
    """
    gaap = {
        "NetIncomeLoss": _usd_rows(
            [
                {
                    "start": "2008-09-28", "end": "2009-09-26",
                    "val": 5_704_000_000, "filed": "2009-10-27", "form": "10-K",
                },
                {
                    "start": "2008-09-28", "end": "2009-09-26",
                    "val": 8_235_000_000, "filed": "2010-01-25", "form": "10-K",
                },
            ]
        )
    }
    series, _ = xbrl_facts.series_for_tag(
        gaap, "NetIncomeLoss", xbrl_facts.DURATION, "USD"
    )
    assert series[2009]["value"] == 8_235_000_000.0


def test_non_annual_forms_are_all_rejected():
    """8-K, S-1, 10-Q, DEFM14A : aucun n'est un rapport financier annuel."""
    for form in ("8-K", "S-1", "10-Q", "DEFM14A", "DEF 14A", "425"):
        gaap = {
            "Assets": {
                "units": {
                    "USD": [
                        {"end": "2025-12-31", "val": 100.0,
                         "filed": "2026-03-01", "form": form}
                    ]
                }
            }
        }
        series, _ = xbrl_facts.series_for_tag(
            gaap, "Assets", xbrl_facts.INSTANT, "USD"
        )
        assert series == {}, f"{form} ne doit pas alimenter une série annuelle"


def test_every_accepted_annual_form_is_kept():
    for form in sorted(xbrl_facts.ANNUAL_REPORT_FORMS):
        gaap = {
            "Assets": {
                "units": {
                    "USD": [
                        {"end": "2025-12-31", "val": 100.0,
                         "filed": "2026-03-01", "form": form}
                    ]
                }
            }
        }
        series, _ = xbrl_facts.series_for_tag(
            gaap, "Assets", xbrl_facts.INSTANT, "USD"
        )
        assert series[2025]["value"] == 100.0, f"{form} doit être accepté"


def test_foreign_annual_reports_are_accepted():
    """20-F et 40-F sont les rapports annuels des émetteurs non domestiques."""
    assert "20-F" in xbrl_facts.ANNUAL_REPORT_FORMS
    assert "40-F" in xbrl_facts.ANNUAL_REPORT_FORMS
    assert "DEF 14A" not in xbrl_facts.ANNUAL_REPORT_FORMS


def test_net_income_falls_back_to_common_stockholders_after_the_primary_tags():
    """D226-2 : Booking dépose NetIncomeLoss jusqu'en 2015 puis seulement
    `...AvailableToCommonStockholdersBasic` (5 404 M$ en 2025). Le repli comble
    les années que les deux tags de tête ne couvrent pas, et ne remplace
    JAMAIS une année qu'ils couvrent (la balise de repli est nette des
    dividendes préférentiels)."""
    fallback = "NetIncomeLossAvailableToCommonStockholdersBasic"
    gaap = {
        "NetIncomeLoss": _node("USD", [
            _fact(1_000, "2015-12-31", "2016-02-20", start="2015-01-01"),
        ]),
        fallback: _node("USD", [
            _fact(900, "2015-12-31", "2016-02-20", start="2015-01-01"),
            _fact(5_404, "2025-12-31", "2026-02-20", start="2025-01-01"),
        ]),
    }
    series, _ = build_concept(gaap, CONCEPTS["net_income"])
    by_year = {row["year"]: row for row in series}
    assert by_year[2015]["value"] == 1_000.0
    assert by_year[2015]["tag_used"] == "NetIncomeLoss"
    assert by_year[2025]["value"] == 5_404.0
    assert by_year[2025]["tag_used"] == fallback


# ---------------------------------------------------------------------------
# D237 : le chiffre d'affaires des emetteurs a interets
# ---------------------------------------------------------------------------


def test_revenues_net_of_interest_expense_beats_the_contract_tags():
    """Chez un emetteur a interets, le tag des contrats clients ne couvre pas
    les interets : il est un SOUS-ENSEMBLE du haut de compte publie.

    Mesure (`docs/phase0/revenus-interets.md`) : American Express sortait a
    41,3 Md$ en 2025 pour 72,2 Md$ publies, SoFi a 619 M$ pour 3 613 M$, parce
    que `RevenuesNetOfInterestExpense` etait en QUEUE de chaine. Sur les 21
    exercices du panel ou les deux tags coexistent, NIR >= contrats 21 fois
    sur 21, sans une seule exception.
    """
    gaap = {
        "RevenueFromContractWithCustomerExcludingAssessedTax": _node("USD", [
            _fact(41_304, "2025-12-31", "2026-02-06", start="2025-01-01"),
        ]),
        "RevenuesNetOfInterestExpense": _node("USD", [
            _fact(72_229, "2025-12-31", "2026-02-06", start="2025-01-01"),
        ]),
    }
    series, _ = build_concept(gaap, xbrl_facts.CONCEPTS["revenues"])
    assert len(series) == 1
    assert series[0]["tag_used"] == "RevenuesNetOfInterestExpense"
    assert series[0]["value"] == 72_229.0


def test_a_plain_revenues_total_still_comes_first():
    """Le reordonnancement ne demonte pas la tete de chaine.

    `Revenues` reste prioritaire : chez JPM les deux tags portent la meme
    valeur (182 447 M$ en 2025), et chez les 8 autres banques du panel le
    point servi est IDENTIQUE avant et apres le correctif.
    """
    gaap = {
        "Revenues": _node("USD", [
            _fact(182_447, "2025-12-31", "2026-02-13", start="2025-01-01"),
        ]),
        "RevenuesNetOfInterestExpense": _node("USD", [
            _fact(182_447, "2025-12-31", "2026-02-13", start="2025-01-01"),
        ]),
    }
    series, _ = build_concept(gaap, xbrl_facts.CONCEPTS["revenues"])
    assert series[0]["tag_used"] == "Revenues"


def test_an_issuer_without_any_interest_tag_is_untouched():
    """Un non-financier ne porte aucun NIR : sa valeur ne peut pas bouger.

    Mesure : sur 260 points du panel, 17 changent, **tous AXP et SOFI** ;
    AAPL, KO, MSFT, CAT et XOM sortent identiques au point pres.
    """
    gaap = {
        "RevenueFromContractWithCustomerExcludingAssessedTax": _node("USD", [
            _fact(478_834, "2026-09-26", "2026-10-30", start="2025-09-28"),
        ]),
    }
    series, _ = build_concept(gaap, xbrl_facts.CONCEPTS["revenues"])
    assert series[0]["tag_used"] == (
        "RevenueFromContractWithCustomerExcludingAssessedTax")
    assert series[0]["value"] == 478_834.0
