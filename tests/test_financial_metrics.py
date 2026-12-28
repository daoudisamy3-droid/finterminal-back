"""Tests des ratios financiers calculés depuis le bulk XBRL.

Aucun réseau. Les fixtures reproduisent des formes réellement observées dans
`companyfacts.zip` — en particulier les cas qui cassent : capitaux propres
négatifs (12,8 % du panel mesuré) et passage du bénéfice à la perte.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from app.services import financial_metrics, xbrl_facts


def series(*points: tuple[int, float | None], end: str = "12-31") -> dict[str, Any]:
    return {
        "series": [
            {
                "year": year,
                "value": value,
                "end": f"{year}-{end}",
                "filed": f"{year + 1}-03-01",
                "form": "10-K",
                "tag_used": "Tag",
            }
            for year, value in points
        ]
    }


def fundamentals(taxonomy: str = "us-gaap", **concepts: Any) -> dict[str, Any]:
    base = {name: {"series": []} for name in xbrl_facts.CONCEPTS}
    base.update(concepts)
    return {"taxonomy": taxonomy, "concepts": base}


# ---------------------------------------------------------------------------
# Garde 1 — capitaux propres <= 0
# ---------------------------------------------------------------------------


def test_negative_equity_suppresses_roe_and_leverage():
    """Le piège central : 12,8 % du panel mesuré a des capitaux propres <= 0.

    Une société qui PERD de l'argent avec des capitaux propres NÉGATIFS
    afficherait un ROE positif — deux signes négatifs qui se compensent. Le
    quotient est mathématiquement défini et économiquement faux.
    """
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2025, -50_000_000.0)),
            stockholders_equity=series((2025, -200_000_000.0)),
            long_term_debt=series((2025, 900_000_000.0)),
        )
    )
    assert row["roe"] is None
    assert row["lt_debt_to_equity"] is None
    # La ligne existe quand même, et les entrées brutes sont relayées.
    assert row["net_income"] == -50_000_000.0
    assert row["stockholders_equity"] == -200_000_000.0


def test_zero_equity_is_suppressed_too():
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2025, 10.0)),
            stockholders_equity=series((2025, 0.0)),
        )
    )
    assert row["roe"] is None


def test_positive_equity_yields_roe():
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2025, 25_000_000.0)),
            stockholders_equity=series((2025, 100_000_000.0)),
            long_term_debt=series((2025, 50_000_000.0)),
        )
    )
    assert row["roe"] == 25.0
    assert row["lt_debt_to_equity"] == 0.5


def test_negative_net_income_over_positive_equity_stays_negative():
    """Une perte réelle doit sortir NÉGATIVE, pas supprimée."""
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2025, -20_000_000.0)),
            stockholders_equity=series((2025, 100_000_000.0)),
        )
    )
    assert row["roe"] == -20.0


# ---------------------------------------------------------------------------
# Garde 2 — CAGR, les deux bornes strictement positives
# ---------------------------------------------------------------------------


def test_cagr_never_returns_a_complex_number():
    """Régression : bénéfice -> perte donnait un COMPLEXE, pas une erreur.

    `(-x) ** (1/3)` rend en Python un `complex`. Sans la garde sur la borne
    d'arrivée, cette valeur aurait traversé le calcul, la sérialisation et
    l'écriture en base sans lever quoi que ce soit.
    """
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2022, 80_000_000.0), (2025, -40_000_000.0)),
        )
    )
    value = row["net_income_cagr_3y"]
    assert value is None
    assert not isinstance(value, complex)


def test_cagr_rejects_a_negative_start():
    row = financial_metrics.compute_metrics(
        fundamentals(net_income=series((2022, -10.0), (2025, 100.0)))
    )
    assert row["net_income_cagr_3y"] is None


def test_cagr_direct_call_is_never_complex_on_any_sign_combination():
    """Balayage des quatre combinaisons de signes."""
    from decimal import Decimal as D

    for start, end in ((10, 20), (-10, 20), (10, -20), (-10, -20)):
        value = financial_metrics.cagr({2022: D(start), 2025: D(end)}, 3, 2025)
        assert value is None or isinstance(value, float)
        assert not isinstance(value, complex)


def test_cagr_computes_a_known_rate():
    """Doublement sur 3 ans = 25,99 % par an."""
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2025, 1.0)),
            revenues=series((2022, 100.0), (2025, 200.0)),
        )
    )
    assert math.isclose(row["revenue_cagr_3y"], 25.992, rel_tol=1e-3)


def test_cagr_needs_the_exact_span_year():
    """Un trou à l'année de base rend null, jamais l'année voisine."""
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2025, 1.0)),
            revenues=series((2021, 100.0), (2025, 200.0)),
        )
    )
    assert row["revenue_cagr_3y"] is None
    assert row["revenue_cagr_5y"] is None


# ---------------------------------------------------------------------------
# Marges, liquidité, exercice de référence
# ---------------------------------------------------------------------------


def test_margins_and_current_ratio():
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2025, 20.0)),
            revenues=series((2025, 100.0)),
            operating_income=series((2025, 35.0)),
            assets=series((2025, 400.0)),
            assets_current=series((2025, 300.0)),
            liabilities_current=series((2025, 150.0)),
        )
    )
    assert row["net_margin"] == 20.0
    assert row["operating_margin"] == 35.0
    assert row["roa"] == 5.0
    assert row["current_ratio"] == 2.0


def test_current_ratio_is_null_for_unclassified_balance_sheets():
    """Banques et assureurs n'ont pas de notion « courant » — 39,5 % du panel.

    L'absence est sémantique, pas accidentelle : il n'y a rien à reconstituer.
    """
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2025, 50.0)),
            revenues=series((2025, 200.0)),
            assets=series((2025, 5000.0)),
        )
    )
    assert row["current_ratio"] is None
    assert row["roa"] == 1.0  # le reste est calculé normalement


def test_reference_year_is_anchored_on_net_income():
    """Un bilan plus récent que le compte de résultat ne doit pas dater la ligne.

    Sinon les ratios proviendraient d'un exercice différent de celui affiché.
    """
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2024, 10.0)),
            assets=series((2024, 100.0), (2025, 120.0)),
        )
    )
    assert row["fiscal_year"] == 2024
    assert row["roa"] == 10.0


def test_fiscal_period_end_carries_the_real_closing_date():
    """85,4 % clôturent en décembre ; les autres doivent rester datables."""
    row = financial_metrics.compute_metrics(
        fundamentals(net_income=series((2025, 10.0), end="06-30"))
    )
    assert row["fiscal_period_end"] == "2025-06-30"


# ---------------------------------------------------------------------------
# La ligne existe toujours
# ---------------------------------------------------------------------------


def test_non_extracted_taxonomy_still_yields_a_row():
    """Un émetteur `ffd` / `cef` n'a aucun concept extrait.

    Taxonomie exposée, ratios nuls, émetteur compté — jamais exclu en silence.
    """
    row = financial_metrics.compute_metrics(fundamentals(taxonomy="ffd"))
    assert row["taxonomy"] == "ffd"
    assert row["fiscal_year"] is None
    assert all(row[c] is None for c in financial_metrics.METRIC_COLUMNS)
    assert financial_metrics.has_any_metric(row) is False


def test_empty_input_does_not_raise():
    row = financial_metrics.compute_metrics({})
    assert row["fiscal_year"] is None
    assert financial_metrics.has_any_metric(row) is False


def test_has_any_metric_detects_a_single_ratio():
    row = financial_metrics.compute_metrics(
        fundamentals(
            net_income=series((2025, 10.0)),
            assets=series((2025, 100.0)),
        )
    )
    assert financial_metrics.has_any_metric(row) is True


def test_every_metric_column_is_present_in_the_row():
    """Le schéma de la ligne ne dépend pas des données rencontrées."""
    row = financial_metrics.compute_metrics({})
    for column in financial_metrics.METRIC_COLUMNS:
        assert column in row
    for column in financial_metrics.RAW_INPUTS:
        assert column in row


# ---------------------------------------------------------------------------
# Le module partagé — les deux nouveaux concepts
# ---------------------------------------------------------------------------


def test_shared_module_now_exposes_thirty_seven_concepts():
    """`current_ratio` a porté CONCEPTS à 14, les postes du DCF à 30 (v4),
    ceux des scores de qualité à 35 (v5), le produit d'émission d'actions à
    36 (v6, rachat NET de `/shareholder-returns`), les dettes fournisseurs à
    37 (v7, la ressource du BFR en face de ses deux emplois)."""
    assert "assets_current" in xbrl_facts.CONCEPTS
    assert "liabilities_current" in xbrl_facts.CONCEPTS
    assert "share_issuance_proceeds" in xbrl_facts.CONCEPTS
    assert "accounts_payable" in xbrl_facts.CONCEPTS
    assert len(xbrl_facts.CONCEPTS) == 37


def test_ratios_are_computed_in_any_currency_but_raw_inputs_only_in_usd():
    """Un ratio est sans unité ; un montant sans colonne de devise ne l'est pas.

    Écrire le chiffre d'affaires de SAP (EUR) ou de Toyota (JPY) dans
    `revenues` le ferait lire comme des dollars.
    """
    data = fundamentals(
        net_income=series((2025, 10.0)),
        stockholders_equity=series((2025, 100.0)),
        revenues=series((2025, 50.0)),
    )
    data["currency"] = "EUR"
    row = financial_metrics.compute_metrics(data)
    assert row["roe"] == pytest.approx(10.0)
    assert row["net_margin"] == pytest.approx(20.0)
    for name in financial_metrics.RAW_INPUTS:
        assert row[name] is None, name

    data["currency"] = "USD"
    row = financial_metrics.compute_metrics(data)
    assert row["revenues"] == 50.0


def test_fundamentals_long_cache_version_was_bumped():
    """Changer CONCEPTS ou le contenu servi exige un bump : sinon 7 jours de stale.

    v2 = les deux concepts « courant ». v3 = le filtre de forme annuelle.
    v4 = IFRS, devise de présentation, 30 concepts.
    v5 = cinq postes des scores de qualité, 35 concepts.
    v6 = `share_issuance_proceeds`, 36 concepts — sans lui le rachat NET de
    `/shareholder-returns` vaudrait le rachat BRUT pendant tout le TTL.
    v7 = `accounts_payable` (37 concepts) ET le capex énergie corrigé — sans
    lui, EOG aurait servi 269 M$ de capex au lieu de 6 115 M$ pendant 7 jours,
    sur un payload que `/dcf`, `/quality` et `/valuation-bands` relisent.
    v8 = `cik_source` (le CIK servi peut ne plus être celui de la table SEC) —
    sans lui, `XOM` aurait servi son ancien refus pendant 7 jours, et les
    payloads déjà chauds n'auraient nommé aucune provenance.
    v9 = dette D12 : un BPA déposé en cents sous `USD/shares` sort de la série
    (RIO 2015-2017) — sans lui, 486,919 « $ » de BPA pendant 7 jours.
    v10 = dette D72 : un nombre d'actions redéposé en milliers cède la place au
    dépôt antérieur juste (MPWR, KEX, AXGN) — sans lui, une capitalisation
    2012 de MPWR à 794 794 $ dans `/quality` pendant 7 jours.
    v11 = dette D73 : un instant n'est retenu que daté d'une clôture — sans
    lui, le bilan 2025 de MPWR restait celui du 31/03/2025 pendant 7 jours.
    v12 = R65 : bloc `debt_maturities` — sans lui, les payloads déjà chauds
    n'auraient porté aucun échéancier pendant 7 jours.
    v13 = R66 : un échéancier éteint n'est plus servi — sans lui, TTAN le
    gardait 7 jours.
    v14 = D160 : les actions émises déposées comme actions en circulation sont
    retirées — sans lui, Boeing gardait 1 012 M d'actions pour 785 M 7 jours.
    v15 = D166 : `stopped_shares_check` — sans lui, BSX restait sans multiple
    7 jours de plus.
    v16 = D224 : la dette à long terme change de poste — sans lui, Marriott
    gardait 23 M$ de dette pour 14 995 pendant 7 jours.
    v17 = D226 : une clôture du 1er au 7 janvier change d'exercice — sans lui,
    Snap-on gardait un 2025 vide pendant 7 jours.
    v18 = D224-2 : la part courante sort de la dette à long terme — sans lui,
    Wolfspeed gardait 13 076 M$ de dette pour 6 538 pendant 7 jours.
    v19 = D228 : bloc `trailing_twelve_months` — sans lui, aucun multiple sur
    douze mois pendant 7 jours.
    v20 = D234 (`#1292`) : les douze derniers mois de PepsiCo et de Domino's
    lus jusqu'en septembre.
    v21 = D237 : `RevenuesNetOfInterestExpense` passe AVANT les deux tags de
    contrats clients — sans lui, American Express gardait 41,3 Md$ de chiffre
    d'affaires 2025 pour 72,2 Md$ publiés, et SoFi 619 M$ pour 3 613 M$,
    pendant 7 jours.
    v22 = D33 : bloc `liabilities_reconstructed` — sans lui, EOG gardait son
    Z″ vide pendant 7 jours.
    """
    from app.services.edgar import EDGARService

    assert EDGARService._FUNDAMENTALS_LONG_CACHE_VERSION == "v22"


def test_current_assets_concepts_have_no_fallback_chain():
    """Additionner des sous-postes reconstruirait un total non publié."""
    for name in ("assets_current", "liabilities_current"):
        concept = xbrl_facts.CONCEPTS[name]
        assert len(concept.usgaap) == 1
        assert len(concept.ifrs) == 1
