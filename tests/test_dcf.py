"""Coût du capital et DCF — hors réseau, fixtures réelles, calculs à la main.

Trois sortes d'entrées, comme `test_quality_scores` :

- des companyfacts RÉELS réduits : `tests/fixtures/quality/{AAPL,JPM}.json`,
  `tests/fixtures/xbrl/{RIO,SAP}.json` et `tests/fixtures/dcf/EOG.json` (celui
  d'`xbrl/` est réduit au seul `interest_expense`, ce qui suffit à la décision
  qu'il protège là-bas et pas à un DCF) ;
- les cours, splits, bêtas et taux RÉELS de `tests/fixtures/dcf/inputs.json`,
  figés par `python -m scripts.extract_dcf_fixtures` le 2026-09-18 ;
- quelques séries écrites à la main, quand une garde se lit mieux sur trois
  lignes que sur un dépôt entier.

**Les valeurs de référence sont RECALCULÉES À LA MAIN**, depuis les montants
des 10-K / 20-F recopiés en clair dans les tests — un DCF se vérifie à la
calculette, et c'est tout l'intérêt de la méthode. `REL = 1e-12` partout où
l'égalité est une identité arithmétique.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.main import out_of_coverage_handler
from app.exceptions import OutOfCoverageError
from app.routes.ticker import router
from app.services import dcf, total_return, valuation, xbrl_facts
from app.services.bundesbank import BUND_10Y_FLOW, BUND_9_10Y_YIELD_KEY
from app.services import quality_scores as qs_module
from app.services.quality_scores import (
    NOT_APPLICABLE,
    TAX_RATE_CAP,
    TAX_RATE_FLOOR,
    UNCLASSIFIED,
    compute_quality,
)
from tests.conftest import FakeCache

ROOT = Path(__file__).parent / "fixtures"
REL = 1e-12

# Chaque émetteur protège une décision nommée (cf. l'en-tête de
# `scripts/extract_dcf_fixtures.py`).
PATHS = {
    "AAPL": "quality/AAPL",   # cas complet us-gaap / USD / 10-K
    "EOG": "dcf/EOG",         # capex sous-tagué : l'indicateur de cohérence
    "RIO": "xbrl/RIO",        # pas de charge d'intérêts ET base d'actions ADR
    "SAP": "xbrl/SAP",        # branche euro du taux sans risque + devise ≠
    "JPM": "quality/JPM",     # bilan non classé : `not_applicable`
}


@lru_cache(maxsize=None)
def _inputs() -> dict[str, Any]:
    return json.loads((ROOT / "dcf" / "inputs.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def fundamentals(symbol: str) -> dict[str, Any]:
    facts = json.loads((ROOT / f"{PATHS[symbol]}.json").read_text(encoding="utf-8"))
    return xbrl_facts.extract_fundamentals(facts)


def market(symbol: str) -> dict[str, Any]:
    entry = _inputs()["symbols"][symbol]
    quote = entry["quote"]
    return {
        "status": "loaded",
        "reason": None,
        "source": "yfinance",
        "price": quote["regularMarketPrice"],
        "price_date": "2026-09-17",
        "quote_currency": quote["currency"],
        "exchange_timezone": quote["exchangeTimezoneName"],
        "splits": list(entry["splits"].items()),
    }


def beta(symbol: str) -> dict[str, Any]:
    daily = (_inputs()["symbols"][symbol]["regression"] or {}).get("daily") or {}
    return dcf.term(
        (daily.get("beta_blume") or {}).get("value"),
        source=valuation.BETA_SOURCE,
        retained="blume",
        raw=(daily.get("beta") or {}).get("value"),
        r_squared=(daily.get("r_squared") or {}).get("value"),
        observations=daily.get("observations"),
    )


def rates() -> dict[str, Any]:
    return _inputs()["rates"]


@lru_cache(maxsize=None)
def cost_block(symbol: str) -> dict[str, Any]:
    return dcf.build_cost_of_capital(
        symbol, fundamentals(symbol), market(symbol), rates(), beta(symbol)
    )


# Les valeurs FIGÉES de ce fichier (WACC d'AAPL 9,49 %, croissance implicite
# 18,5 %, grille 14,3-22,0 %) ont été mesurées le 2026-09-18 à la prime de ce
# jour-là. La constante `dcf.EQUITY_RISK_PREMIUM` change chaque mois
# (`scripts.measure_equity_risk_premium`) : épingler ces témoins sur elle les
# ferait casser à chaque mise à jour (D23, 2026-11-21), et les réécrire chaque
# mois retirerait la garde contre une dérive. Ils restent donc calculés à LEUR
# prime, passée par la surcharge publique ; les recalculs à la main, eux,
# suivent la constante.
ANCHOR_PREMIUM = 0.0409


@lru_cache(maxsize=None)
def anchored_cost_block(symbol: str) -> dict[str, Any]:
    return dcf.build_cost_of_capital(
        symbol, fundamentals(symbol), market(symbol), rates(), beta(symbol),
        equity_risk_premium=ANCHOR_PREMIUM,
    )


@lru_cache(maxsize=None)
def anchored_dcf_block(symbol: str) -> dict[str, Any]:
    return dcf.build_dcf(anchored_cost_block(symbol), fundamentals(symbol))


@lru_cache(maxsize=None)
def dcf_block(symbol: str, horizon: int = 10, include_wc: bool = False) -> dict[str, Any]:
    return dcf.build_dcf(
        cost_block(symbol), fundamentals(symbol), horizon_years=horizon,
        include_working_capital=include_wc,
    )


WC_ONLY_PATHS = {"CAT": "quality/CAT"}


@lru_cache(maxsize=None)
def wc_fundamentals(name: str) -> dict[str, Any]:
    """Fixtures qui ne servent QUE le ΔBFR — pas de cours, donc pas de payload.

    `CAT` protège une décision de ce chantier-ci : un industriel dont le
    déplacement du flux est près de SIX fois celui d'Apple (×5,96 mesuré), sur
    un companyfacts réel. Il n'entre pas dans `PATHS` parce qu'il n'a pas de
    cotation figée, et qu'une entrée sans cours ferait échouer les tests
    paramétrés sur le panel.

    **Cette fonction a été morte du 2026-10-04 au jour de ce correctif** : elle
    lisait `tests/fixtures/CAT.json`, qui n'existe pas, et aucun test ne
    l'appelait. Une docstring qui affirme protéger une décision sans qu'aucune
    assertion ne la lise se lit comme une preuve et n'en est pas. Le chemin est
    corrigé sur la fixture qui existe, et
    `test_the_caterpillar_displacement_is_five_times_the_apple_one` l'appelle.
    """
    facts = json.loads((ROOT / f"{WC_ONLY_PATHS[name]}.json").read_text(encoding="utf-8"))
    return xbrl_facts.extract_fundamentals(facts)


def series(symbol: str, concept: str, year: int) -> float:
    block = fundamentals(symbol)["concepts"][concept]["series"]
    return float(next(p["value"] for p in block if p["year"] == year))


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# 1. L'actualisation elle-même, vérifiée à la calculette
# ---------------------------------------------------------------------------


def test_present_value_matches_the_closed_form_geometric_series():
    """`present_value` recalculée par une somme géométrique indépendante.

    Flux de base 100, croissance 5 %, taux 10 %, croissance perpétuelle 2 %,
    5 ans. La période explicite vaut `100 · Σ (1,05/1,10)^t` pour t de 1 à 5,
    la valeur terminale `100 · 1,05^5 · 1,02 / (0,10 − 0,02)` actualisée de
    `1,10^5`. Les deux chemins n'ont aucune ligne de code en commun.
    """
    got = dcf.present_value(100.0, 0.05, 5, 0.10, 0.02)

    ratio = 1.05 / 1.10
    explicit = 100.0 * sum(ratio**t for t in range(1, 6))
    terminal = 100.0 * 1.05**5 * 1.02 / (0.10 - 0.02) / 1.10**5

    assert explicit == pytest.approx(435.81208359463767, rel=REL)
    assert terminal == pytest.approx(1010.3998063889699, rel=REL)
    assert got == pytest.approx(explicit + terminal, rel=REL)
    assert got == pytest.approx(1446.2118899836075, rel=REL)


def test_present_value_is_undefined_when_the_perpetuity_diverges():
    """`g ≥ WACC` : la perpétuité n'a pas de valeur finie, donc `None`.

    Pas un grand nombre, pas une borne : la formule de Gordon n'est
    simplement pas définie là, et rendre un nombre ferait passer une division
    par un négatif pour un résultat.
    """
    assert dcf.present_value(100.0, 0.05, 5, 0.02, 0.02) is None
    assert dcf.present_value(100.0, 0.05, 5, 0.019, 0.02) is None


def test_the_implied_growth_is_the_exact_inverse_of_the_discounting():
    """Aller-retour : actualiser à 5 %, puis retrouver 5 % par bissection.

    C'est la propriété qui fait du DCF inversé autre chose qu'un second
    modèle : c'est le MÊME modèle, résolu dans l'autre sens.
    """
    for growth in (-0.10, 0.0, 0.05, 0.25):
        value = dcf.present_value(100.0, growth, 10, 0.09, 0.02)
        found = dcf.implied_growth(value, 100.0, 10, 0.09, 0.02)
        assert found["status"] == "computed"
        assert found["value"] == pytest.approx(growth, abs=1e-8)


def test_the_implied_growth_rises_with_the_price_and_with_the_discount_rate():
    """Deux monotonies, toutes deux nécessaires à la lecture du chiffre.

    Un cours plus haut suppose plus de croissance ; un taux d'actualisation
    plus élevé aussi, puisqu'il faut plus de flux pour justifier le même prix.
    Si l'une des deux s'inversait, la grille de sensibilité deviendrait
    illisible sans qu'aucun autre test ne le voie.
    """
    cheap = dcf.implied_growth(1000.0, 100.0, 10, 0.09, 0.02)["value"]
    dear = dcf.implied_growth(3000.0, 100.0, 10, 0.09, 0.02)["value"]
    assert cheap < dear

    low_rate = dcf.implied_growth(2000.0, 100.0, 10, 0.07, 0.02)["value"]
    high_rate = dcf.implied_growth(2000.0, 100.0, 10, 0.11, 0.02)["value"]
    assert low_rate < high_rate


def test_a_non_positive_base_flow_is_undefined_not_zero():
    """Faire croître un flux négatif n'a pas de sens : `undefined`, pas 0."""
    out = dcf.implied_growth(1000.0, -50.0, 10, 0.09, 0.02)
    assert out["value"] is None
    assert out["status"] == "undefined"
    assert out["reason"] == dcf.REASON_NEGATIVE_FCFF


def test_a_price_outside_the_search_bracket_is_null_never_a_bound():
    """Hors [−50 % ; +100 %], `null` + raison. Une borne rendue comme résultat
    serait un chiffre fabriqué, et le plus dangereux : plausible."""
    out = dcf.implied_growth(1e15, 100.0, 10, 0.09, 0.02)
    assert out["value"] is None
    assert out["reason"] == dcf.REASON_OUT_OF_BRACKET
    assert out["search_bracket"] == [dcf.IMPLIED_GROWTH_MIN, dcf.IMPLIED_GROWTH_MAX]


def test_the_cagr_refuses_a_non_positive_base_or_end():
    """`(-3 → 5)` n'a pas de taux composé réel : `None`, jamais une racine
    de nombre négatif rendue comme croissance."""
    assert dcf.cagr(100.0, 200.0, 10) == pytest.approx(2 ** 0.1 - 1, rel=REL)
    assert dcf.cagr(-3.0, 5.0, 5) is None
    assert dcf.cagr(5.0, -3.0, 5) is None
    assert dcf.cagr(100.0, 200.0, 0) is None


# ---------------------------------------------------------------------------
# 2. La prime de risque : une hypothèse, jamais servie sans sa provenance
# ---------------------------------------------------------------------------


def test_the_premium_is_never_served_without_its_provenance():
    """Règle 1 du chantier. Valeur, date, auteur, méthode, URL : les cinq."""
    block = dcf.premium_block(None)
    assert block["status"] == dcf.ASSUMPTION, "une prime n'est pas `computed`"
    assert block["value"] == dcf.EQUITY_RISK_PREMIUM["value"]
    for field in ("as_of", "author", "method", "reference_url", "update_procedure"):
        assert block[field], field
    assert "Damodaran" in block["author"]
    assert block["reference_url"].startswith("https://")
    assert isinstance(block["age_days"], int)
    assert block["stale_after_days"] == dcf.ERP_STALE_AFTER_DAYS


def test_an_overridden_premium_keeps_the_default_one_visible():
    """Une réponse doit rester relisible par qui ne connaît pas l'appel qui
    l'a produite : la constante sourcée survit à la surcharge."""
    block = dcf.premium_block(0.055)
    assert block["value"] == 0.055
    assert block["overridden"] is True
    assert block["source"] == "caller"
    assert block["default_assumption"]["value"] == dcf.EQUITY_RISK_PREMIUM["value"]
    assert block["default_assumption"]["as_of"] == dcf.EQUITY_RISK_PREMIUM["as_of"]


def test_the_premium_constant_is_a_plausible_annual_premium():
    """Garde-fou sur la constante elle-même : une prime recopiée en POINTS
    (4,09 au lieu de 0,0409) passerait toutes les autres vérifications et
    rendrait un coût des fonds propres de 470 %."""
    assert 0.005 < dcf.EQUITY_RISK_PREMIUM["value"] < 0.20
    assert len(dcf.EQUITY_RISK_PREMIUM["as_of"]) == 10


# ---------------------------------------------------------------------------
# 3. Le taux sans risque suit la devise des COMPTES
# ---------------------------------------------------------------------------


def test_the_risk_free_rate_follows_the_presentation_currency():
    """USD → Trésor US, EUR → Bund. Mesuré sur le panel : AAPL prend DGS10,
    SAP prend la série allemande, et aucun des deux n'emprunte à l'autre.

    La série EUR a changé en R11-1b : `IRLTLT01DEM156N` (moyenne mensuelle
    OCDE, 76 jours d'âge le 2026-11-16) cède la place à la série quotidienne
    dont elle EST la moyenne (441 mois, écart médian 0,00 pb). Même émetteur,
    même maturité, même nature : la règle « souverain 10 ans de la devise des
    comptes » ne bouge pas, seule la fraîcheur change."""
    assert cost_block("AAPL")["risk_free_rate"]["series_id"] == "DGS10"
    assert cost_block("SAP")["risk_free_rate"]["series_id"] == (
        f"{BUND_10Y_FLOW}/{BUND_9_10Y_YIELD_KEY}"
    )
    assert cost_block("SAP")["risk_free_rate"]["source"] == "bundesbank"
    assert cost_block("SAP")["risk_free_rate"]["frequency"] == "daily"
    assert cost_block("SAP")["risk_free_rate"]["currency"] == "EUR"
    assert cost_block("AAPL")["risk_free_rate"]["value"] == pytest.approx(
        rates()["DGS10"]["value"] / 100.0, rel=REL
    )


def test_an_unsupported_currency_gets_null_never_a_borrowed_rate():
    """Un taux emprunté à une autre devise est un chiffre faux qui ne se voit
    pas. `null`, la raison, et la liste des devises couvertes."""
    block = dcf.risk_free_block("JPY", rates())
    assert block["value"] is None
    assert block["reason"] == dcf.REASON_NO_RISK_FREE
    assert block["supported_currencies"] == ["EUR", "USD"]


def test_the_rate_is_converted_from_percent_to_fraction():
    """FRED sert des pourcents, tout le module travaille en fractions.
    Confondre les deux ferait un WACC de 500 %."""
    block = dcf.risk_free_block("USD", {"DGS10": {"value": 5.01, "date": "2026-09-16"}})
    assert block["value"] == pytest.approx(0.0501, rel=REL)
    assert block["value_percent"] == 5.01
    assert block["observation_date"] == "2026-09-16"


# ---------------------------------------------------------------------------
# 4. Le taux d'impôt : les MÊMES bornes que `/quality`
# ---------------------------------------------------------------------------


def _one_year(**values: float) -> dict[str, Any]:
    """Un payload `/fundamentals/long` minimal, un exercice."""
    concepts = {
        name: {"unit": "USD", "period_type": "duration",
               "series": [{"year": 2025, "value": value, "end": "2025-12-31",
                           "filed": "2026-02-01", "form": "10-K",
                           "tag_used": name, "taxonomy": "us-gaap"}]}
        for name, value in values.items()
    }
    return {"entity_name": "Test", "cik": "0000000001", "taxonomy": "us-gaap",
            "currency": "USD", "concepts": concepts}


def _series_of(payload: dict[str, Any]):
    from app.services import quality_scores as qs
    return qs._Series(payload)


def test_the_tax_rate_is_bounded_exactly_like_quality():
    """[0 ; 50 %], écrêtage VISIBLE. Un écrêtage muet serait un chiffre
    fabriqué : c'est la phrase de `docs/quality-scores.md`, reprise ici parce
    que les deux endpoints doivent écrêter au même endroit."""
    assert (float(TAX_RATE_FLOOR), float(TAX_RATE_CAP)) == (0.0, 0.5)

    high = dcf.effective_tax_rate(
        _series_of(_one_year(income_tax=70.0, pretax_income=100.0)), 2025)
    assert high["effective"] == pytest.approx(0.70, rel=REL)
    assert high["applied"] == 0.5
    assert high["bounded"] is True

    negative = dcf.effective_tax_rate(
        _series_of(_one_year(income_tax=-10.0, pretax_income=100.0)), 2025)
    assert negative["applied"] == 0.0
    assert negative["bounded"] is True

    plain = dcf.effective_tax_rate(
        _series_of(_one_year(income_tax=21.0, pretax_income=100.0)), 2025)
    assert plain["applied"] == pytest.approx(0.21, rel=REL)
    assert plain["bounded"] is False


def test_a_non_positive_pretax_income_leaves_the_tax_rate_undefined():
    """Aucun taux n'a de sens, et on ne substitue PAS un taux légal — c'est
    une hypothèse non arbitrée, exactement comme dans le ROIC."""
    out = dcf.effective_tax_rate(
        _series_of(_one_year(income_tax=5.0, pretax_income=-40.0)), 2025)
    assert out["value"] is None
    assert out["status"] == "undefined"
    assert out["reason"] == dcf.REASON_NO_TAX


def test_the_tax_rate_is_the_one_quality_applies_to_the_same_issuer():
    """Égalité vérifiée contre `/quality`, pas contre un nombre recopié.

    Un nombre recopié se périmerait en silence le jour où l'un des deux
    change ; l'égalité, elle, casse.
    """
    for symbol in ("AAPL", "EOG"):
        served = compute_quality(fundamentals(symbol), None, None)
        year = cost_block(symbol)["fiscal_year"]
        roic = next(r for r in served["years"] if r["fiscal_year"] == year)["roic"]
        assert roic["tax_rate_applied"] == pytest.approx(
            cost_block(symbol)["tax_rate"]["value"], rel=REL
        )


# ---------------------------------------------------------------------------
# 5. La dette : jamais une somme des trois concepts courants
# ---------------------------------------------------------------------------


def test_the_two_current_debt_components_are_never_summed():
    """Leur somme dépasse le total publié chez 22,5 % des émetteurs qui
    publient les trois : sans total, c'est `null`, pas une addition."""
    payload = _one_year(long_term_debt=1000.0, long_term_debt_current=60.0,
                        short_term_borrowings=40.0)
    total, detail = dcf.total_debt(_series_of(payload), 2025)
    assert total is None
    assert detail["current_debt_reason"] == "current_debt_components_without_total"


def test_the_published_total_wins_over_its_components():
    payload = _one_year(long_term_debt=1000.0, debt_current=80.0,
                        long_term_debt_current=60.0, short_term_borrowings=40.0)
    total, detail = dcf.total_debt(_series_of(payload), 2025)
    assert total == pytest.approx(1080.0, rel=REL)
    assert detail["current_debt_basis"] == "debt_current"


def test_a_missing_leg_is_not_a_zero_leg():
    """« Absence de tag ≠ dette nulle » : le long terme seul n'est pas la
    dette totale, et le servir sous ce nom sous-estimerait le poids de la
    dette dans le WACC sans que rien ne le dise."""
    total, detail = dcf.total_debt(_series_of(_one_year(long_term_debt=1000.0)), 2025)
    assert total is None
    assert detail["current_debt_reason"] == "current_debt_not_reported"

    total, detail = dcf.total_debt(
        _series_of(_one_year(debt_current=80.0)), 2025)
    assert total is None
    assert detail["current_debt_reason"] == "long_term_debt_not_reported"


def test_the_long_term_and_current_legs_ARE_summed_once_resolved():
    """L'interdit porte sur les trois concepts COURANTS entre eux, pas sur
    long terme + courant, qui sont deux postes distincts du bilan."""
    payload = _one_year(long_term_debt=1000.0, long_term_debt_current=60.0)
    total, detail = dcf.total_debt(_series_of(payload), 2025)
    assert total == pytest.approx(1060.0, rel=REL)
    assert detail["current_debt_basis"] == "long_term_debt_current_only"


# ---------------------------------------------------------------------------
# 6. Le coût de la dette : mesuré, recoupé, jamais remplacé
# ---------------------------------------------------------------------------


def test_the_cost_of_debt_is_interest_over_average_debt_on_apple():
    """AAPL, recalculé à la main depuis les 10-K FY2022 et FY2023.

    La charge d'intérêts de l'exercice 2023 vaut 3 933 M$, et la dette totale
    est la somme du long terme et de la part courante du long terme, aux deux
    clôtures. Le taux est le quotient par leur MOYENNE.
    """
    kd = cost_block("AAPL")["cost_of_debt"]["effective"]
    interest = series("AAPL", "interest_expense", 2023)
    debt_2023 = (series("AAPL", "long_term_debt", 2023)
                 + series("AAPL", "long_term_debt_current", 2023))
    debt_2022 = (series("AAPL", "long_term_debt", 2022)
                 + series("AAPL", "long_term_debt_current", 2022))

    assert interest == 3_933_000_000.0
    assert kd["average_debt"] == pytest.approx((debt_2022 + debt_2023) / 2.0, rel=REL)
    assert kd["debt_basis"] == "average_of_two_year_ends"
    assert kd["value"] == pytest.approx(interest / ((debt_2022 + debt_2023) / 2.0), rel=REL)
    assert kd["value"] == pytest.approx(0.03655374320368047, rel=1e-9)


def test_apple_stopped_tagging_its_interest_expense_and_the_year_used_is_served():
    """Mesuré : la chaîne `interest_expense` d'AAPL s'arrête à FY2023 alors que
    l'exercice de référence est FY2025 et la dette long terme dépasse 85 Md$.

    Servir `null` dirait « Apple n'a pas de coût de la dette », ce qui est
    faux. Le taux de 2023 est servi AVEC son âge.
    """
    kd = cost_block("AAPL")["cost_of_debt"]["effective"]
    assert cost_block("AAPL")["fiscal_year"] == 2025
    assert kd["fiscal_year_used"] == 2023
    assert kd["years_before_reference"] == 2
    assert "2023" in kd["note"]


def test_an_empty_cost_of_debt_names_the_missing_leg_when_the_other_is_published():
    """D233 — NAVN publie 124,8 M$ de dette à long terme, sans part courante :
    « aucune dette publiée » était faux. La raison nomme le poste absent, le taux
    reste `null` (on ne devine pas une jambe). Rien n'est publié du tout : la
    raison d'avant reste vraie (`docs/phase0/cout-dette-raison.md`)."""
    cases = {
        (("long_term_debt", 124.8),): "current_debt_not_reported",
        (("debt_current", 80.0),): "long_term_debt_not_reported",
        (("long_term_debt", 1000.0), ("long_term_debt_current", 60.0),
         ("short_term_borrowings", 40.0)): "current_debt_components_without_total",
        (("long_term_debt_current", 60.0), ("short_term_borrowings", 40.0)):
            "current_debt_components_without_total",
        (): "debt_not_reported",
    }
    for legs, reason in cases.items():
        payload = _one_year(interest_expense=10.0, **dict(legs))
        out = dcf.cost_of_debt_effective(_series_of(payload), 2025)
        assert out["value"] is None, legs
        assert out["reason"] == reason, legs


def test_the_lookback_is_bounded_and_says_so():
    """Au-delà de trois exercices, le taux a traversé un cycle de taux entier
    (0 → 5 % entre 2021 et 2023) : `null`, jamais un taux fossile."""
    assert dcf.COST_OF_DEBT_MAX_LOOKBACK_YEARS == 3
    payload = _one_year(long_term_debt=1000.0, long_term_debt_current=0.0)
    out = dcf.cost_of_debt_effective(_series_of(payload), 2025 + 4)
    assert out["value"] is None
    assert out["reason"] == "interest_expense_not_reported_within_lookback"
    assert out["lookback_limit_years"] == 3


def test_rio_has_no_interest_expense_in_our_concepts_and_says_it():
    """L'exemple nommé du chantier. `xbrl_facts` écarte l'IFRS `FinanceCosts`,
    plus large que la charge d'intérêts, et aucun autre tag ne la porte chez
    RIO : coût de la dette `null`, WACC `null`, et les deux le disent."""
    block = cost_block("RIO")
    assert not fundamentals("RIO")["concepts"]["interest_expense"]["series"]
    assert block["cost_of_debt"]["value"] is None
    assert block["cost_of_debt"]["reason"] == "interest_expense_not_reported_within_lookback"
    assert block["wacc"]["value"] is None


def test_the_moody_yields_are_served_beside_the_measured_rate_never_instead():
    """« Sers les deux et dis lequel tu retiens » : le taux retenu est le taux
    MESURÉ, et une référence de signature ne le remplace jamais."""
    kd = cost_block("AAPL")["cost_of_debt"]
    assert kd["retained"] == "effective_interest_rate"
    assert kd["value"] == kd["effective"]["value"]
    reference = kd["market_reference"]
    assert reference["moodys_baa"]["series_id"] == "DBAA"
    assert reference["moodys_aaa"]["series_id"] == "DAAA"
    assert reference["moodys_baa"]["value"] == pytest.approx(
        rates()["DBAA"]["value"] / 100.0, rel=REL)
    # RIO n'a pas de taux mesuré ; les références sont quand même servies, et
    # le coût de la dette reste `null`. Une référence n'est pas un repli.
    assert cost_block("RIO")["cost_of_debt"]["market_reference"]["moodys_aaa"]["value"] \
        is not None
    assert cost_block("RIO")["cost_of_debt"]["value"] is None


def test_the_position_against_the_reference_band_is_descriptive():
    """Vocabulaire descriptif, jamais un jugement — même doctrine que les
    `*_reference_threshold` de `/quality`."""
    reference = {"moodys_aaa": {"value": 0.06}, "moodys_baa": {"value": 0.065}}
    assert dcf._debt_position(0.03, reference) == "below_aaa_reference_yield"
    assert dcf._debt_position(0.062, reference) == "between_aaa_and_baa_reference_yields"
    assert dcf._debt_position(0.09, reference) == "above_baa_reference_yield"
    assert dcf._debt_position(None, reference) is None


def test_a_caller_supplied_cost_of_debt_keeps_the_measured_one_visible():
    """La porte de sortie pour RIO : l'appelant pose un coût de la dette, le
    taux mesuré (ici absent, avec sa raison) reste dans la réponse."""
    block = dcf.build_cost_of_capital(
        "RIO", fundamentals("RIO"), market("RIO"), rates(), beta("RIO"),
        cost_of_debt_override=0.05,
    )
    assert block["cost_of_debt"]["value"] == 0.05
    assert block["cost_of_debt"]["status"] == dcf.ASSUMPTION
    assert block["cost_of_debt"]["retained"] == "caller_override"
    assert block["cost_of_debt"]["effective"]["value"] is None


# ---------------------------------------------------------------------------
# 7. Le nombre d'actions : le piège des splits, troisième rencontre
# ---------------------------------------------------------------------------


def test_the_share_count_is_brought_back_into_todays_split_base():
    """Un 4:1 postérieur au dépôt multiplie par 4 le nombre d'actions déposé.

    Sans ce facteur, capitalisation et valeur par action sont fausses du
    ratio — c'est le défaut qu'AAPL 2013 illustre dans `/quality`, rencontré
    ici sur un autre chemin.
    """
    payload = _one_year(shares_outstanding_diluted=1_000.0)
    splits = [("2026-06-01", 4.0)]
    from app.services import quality_scores as qs
    out = dcf.share_count(_series_of(payload), 2025, qs._parse_splits(splits))
    assert out["value"] == pytest.approx(4_000.0, rel=REL)
    assert out["split_factor_since_filing"] == 4.0
    assert out["shares_as_filed"] == 1_000.0
    assert out["basis"] == "diluted_weighted_average"


def test_a_split_before_the_filing_does_not_move_the_count():
    """Le dépôt est déjà dans la base d'après-split : le compter une seconde
    fois diviserait la valeur par action par le ratio."""
    payload = _one_year(shares_outstanding_diluted=1_000.0)
    from app.services import quality_scores as qs
    out = dcf.share_count(_series_of(payload), 2025,
                          qs._parse_splits([("2025-06-01", 4.0)]))
    assert out["split_factor_since_filing"] == 1.0
    assert out["value"] == pytest.approx(1_000.0, rel=REL)


def test_a_foreign_private_issuer_gets_no_share_count():
    """RIO dépose en 20-F et cote en ADR, dont le ratio n'est pas dans les
    companyfacts : `null` + raison, jamais un nombre d'actions inventé.
    Même garde et même raison que l'Altman Z d'origine."""
    cap = cost_block("RIO")["capital_structure"]["market_value_of_equity"]
    assert cap["value"] is None
    assert cap["reason"] == dcf.REASON_ADR
    assert cap["shares"]["value"] is None


# ---------------------------------------------------------------------------
# 8. Le WACC lui-même
# ---------------------------------------------------------------------------


def test_the_wacc_of_apple_is_recomputed_by_hand():
    """Bout en bout, depuis les montants du 10-K FY2025 et le cours figé.

    `ke = rf + β_blume · prime`, `WACC = E/(D+E)·ke + D/(D+E)·kd·(1−t)`, avec
    E = cours × actions diluées et D = dette au bilan.
    """
    block = cost_block("AAPL")
    rf = rates()["DGS10"]["value"] / 100.0
    premium = dcf.EQUITY_RISK_PREMIUM["value"]
    beta_blume = _inputs()["symbols"]["AAPL"]["regression"]["daily"]["beta_blume"]["value"]
    price = _inputs()["symbols"]["AAPL"]["quote"]["regularMarketPrice"]

    shares = series("AAPL", "shares_outstanding_diluted", 2025)
    debt = (series("AAPL", "long_term_debt", 2025)
            + series("AAPL", "long_term_debt_current", 2025))
    tax = series("AAPL", "income_tax", 2025) / series("AAPL", "pretax_income", 2025)
    kd = block["cost_of_debt"]["value"]

    ke = rf + beta_blume * premium
    equity = price * shares
    weight_equity = equity / (equity + debt)
    expected = weight_equity * ke + (1 - weight_equity) * kd * (1 - tax)

    assert block["cost_of_equity"]["value"] == pytest.approx(ke, rel=REL)
    assert block["capital_structure"]["market_value_of_equity"]["value"] == pytest.approx(
        equity, rel=REL)
    assert block["capital_structure"]["book_value_of_debt"]["value"] == pytest.approx(
        debt, rel=REL)
    assert block["wacc"]["weight_equity"] == pytest.approx(weight_equity, rel=REL)
    assert block["wacc"]["value"] == pytest.approx(expected, rel=REL)
    # Valeur figée au 2026-09-18, pour qu'une dérive se voie sans relire la
    # formule : 9,49 % sur un cours de 337 $ et un taux 10 ans de 5,01 %, à la
    # prime de ce jour-là (`ANCHOR_PREMIUM`).
    assert anchored_cost_block("AAPL")["wacc"]["value"] == pytest.approx(0.0949, abs=5e-5)


def test_a_debt_free_issuer_gets_a_wacc_equal_to_its_cost_of_equity():
    """Dette nulle n'est pas une panne : le poids de la dette est nul et le
    WACC vaut le coût des fonds propres. C'est ce que dit le bilan."""
    out = dcf.wacc(0.09, None, None, equity_value=1000.0, debt_value=0.0)
    assert out["value"] == pytest.approx(0.09, rel=REL)
    assert out["weight_debt"] == 0.0


def test_an_UNKNOWN_debt_is_not_a_zero_debt():
    """D34 : une dette totale `null` (une jambe non étiquetée) n'est PAS une
    dette nulle. Avant D34-1, `debt_value or 0.0` servait `ke` en WACC
    `computed` avec `weight_debt: 0` — TMDX à 10,20 % malgré 13,8 M$
    d'intérêts. Mesuré par D34-0 (`docs/phase0/wacc-dette-inconnue.md`) : la
    moitié de ces émetteurs publient une dette sous un autre tag, et la règle
    « zéro sans indice » en cachait encore 20,4 %. Règle R1 : `null`."""
    out = dcf.wacc(0.09, 0.05, 0.21, equity_value=1000.0, debt_value=None)
    assert out["value"] is None
    assert out["missing_inputs"] == ["book_value_of_debt"]
    assert out["weight_debt"] is None
    assert out["weight_equity"] is None


def test_a_missing_cost_of_debt_kills_the_wacc_only_when_there_IS_debt():
    """Et il le dit dans `missing_inputs` plutôt que de compter la dette à
    coût nul, ce qui abaisserait le WACC sans que rien ne le signale."""
    out = dcf.wacc(0.09, None, 0.21, equity_value=1000.0, debt_value=500.0)
    assert out["value"] is None
    assert "cost_of_debt" in out["missing_inputs"]


def test_the_wacc_sensitivity_to_the_premium_is_served_on_the_cost_block():
    """Règle 2 : même le WACC seul est servi avec sa sensibilité."""
    sens = cost_block("AAPL")["wacc"]["sensitivity"]
    base = cost_block("AAPL")["wacc"]["value"]
    assert sens["equity_risk_premium_minus_1pp"] < base < sens["equity_risk_premium_plus_1pp"]
    # ±1 point de prime × bêta × poids des fonds propres : l'écart doit valoir
    # à peu près β·1 pt·w_E, soit ~1,10 pt sur AAPL.
    span = sens["equity_risk_premium_plus_1pp"] - sens["equity_risk_premium_minus_1pp"]
    assert span == pytest.approx(0.0220, abs=5e-4)


# ---------------------------------------------------------------------------
# 9. Le flux libre, et ce que l'absence d'`accounts_payable` empêche
# ---------------------------------------------------------------------------


def test_the_working_capital_change_is_now_MEASURED_and_served_by_default():
    """Troisième écriture de ce test, et chaque réécriture est une mesure.

    La 1re écriture verrouillait l'ABSENCE d'`accounts_payable` dans les
    concepts et devait casser le jour où il entrerait ; la 2e écriture (la v7
    d'`xbrl_facts`) verrouillait un
    poste encore `null` avec une raison d'une autre nature — « la mesure sur
    l'univers manque ». **Cette mesure est faite.** Le ΔBFR est donc SERVI et
    chiffré, même quand il n'entre pas dans le flux : un terme qui déplace le
    flux de −10,5 % en médiane ne peut pas rester `null`.

    Ce qui reste `null` pour le défaut, c'est l'ENTRÉE du terme dans le flux,
    et `working_capital_reason` dit laquelle des deux absences on regarde.
    """
    for leg in ("accounts_receivable", "inventory", "accounts_payable"):
        assert leg in xbrl_facts.CONCEPTS, leg
    components = dcf_block("AAPL")["free_cash_flow"]["components"]
    assert components["working_capital_change"] == 3_899_000_000.0
    assert components["working_capital_status"] == "computed"
    assert components["working_capital_in_flow"] is False
    assert components["working_capital_reason"] == dcf.REASON_WC_NOT_IN_FLOW
    assert "accounts_payable_not_in_concepts" not in json.dumps(dcf_block("AAPL"))


def test_the_three_legs_are_readable_by_the_caller_on_a_real_payload():
    """« L'appelant peut faire le calcul » n'est une promesse que si les trois
    séries sont réellement là, sur le même exercice et dans la même devise."""
    year = 2025
    legs = {
        leg: series("AAPL", leg, year)
        for leg in ("accounts_receivable", "inventory", "accounts_payable")
    }
    assert all(v is not None for v in legs.values()), legs
    assert legs["accounts_payable"] == 69_860_000_000.0


def _cat_working_capital() -> dict[str, Any]:
    """Le bloc ΔBFR de CAT, par les fonctions SERVIES et non par une copie.

    CAT n'a pas de cotation figée, donc pas de `cost_block`, donc pas de
    payload : le chemin passe par les mêmes appels que `build_dcf` fait —
    exercice de référence = dernier exercice avec un résultat net, taux
    effectif d'`effective_tax_rate`, puis `free_cash_flow_to_firm`.
    """
    series = qs_module._Series(wc_fundamentals("CAT"))
    years = sorted(series.values.get("net_income", {}))
    year = max(years)
    tax = dcf.effective_tax_rate(series, year)["value"]
    flow = dcf.free_cash_flow_to_firm(series, year, tax, include_working_capital=False)
    return flow["working_capital"]


def test_the_caterpillar_displacement_is_five_times_the_apple_one():
    """La fixture `wc_fundamentals` PROTÈGE enfin quelque chose.

    Du 2026-10-04 au jour de ce correctif, elle lisait `tests/fixtures/CAT.json`
    — un fichier qui n'existe pas — et **aucun test ne l'appelait**. Sa
    docstring affirmait protéger une décision de ce chantier. Un commentaire
    qui affirme protéger quelque chose et ne protège rien est pire qu'un vide :
    il se lit comme une preuve.

    Le chiffre qu'elle annonçait, lui, était JUSTE : −20,9 %. Vérifié le
    2026-10-04 sur le companyfacts réel du bulk SEC du 2026-10-03 (CIK 18230)
    ET sur la fixture réduite — les deux rendent la même valeur à la décimale,
    donc la fixture n'a pas dérivé de la source.

    C'est l'argument de fond du chantier, sur un seul émetteur : 1 653 M$ de
    besoin en fonds de roulement consommés en 2025 retirent un cinquième du
    flux libre. Un terme de cette taille passé sous silence serait un chiffre
    voisin servi sous le nom d'une mesure.
    """
    block = _cat_working_capital()
    assert block["value"] == 1_653_000_000.0
    assert block["direction"] == dcf.WC_CONSUMED
    assert block["bias_when_excluded"] == dcf.WC_BIAS_OVERSTATES
    assert block["flow_excluding_working_capital_change"] == pytest.approx(
        7_917_537_821.67923, rel=REL
    )
    assert block["flow_including_working_capital_change"] == pytest.approx(
        6_264_537_821.67923, rel=REL
    )
    assert block["displacement_pct"] == pytest.approx(-20.87770260438636, rel=REL)
    # Le flux reste largement positif : un déplacement d'un cinquième ne change
    # pas le signe, et la réponse le dit au lieu de le laisser deviner.
    assert block["flow_sign_changes"] is False

    # Six fois Apple, pas cinq : l'ancienne docstring arrondissait vers le bas.
    apple = dcf_block("AAPL")["free_cash_flow"]["working_capital"]
    ratio = abs(block["displacement_pct"]) / abs(apple["displacement_pct"])
    assert ratio == pytest.approx(5.957769801329239, rel=1e-9)


def test_the_bias_direction_is_no_longer_a_SENTENCE_but_a_MEASURE():
    """La phrase qui décrivait deux cas de figure (« pour une société en
    croissance… ; pour une société financée par ses fournisseurs… ») n'a plus
    de raison d'être : on sait maintenant lequel des deux cas on regarde.

    Le sens du biais est donc SERVI PAR ÉMETTEUR — le signe du ΔBFR — et
    chiffré par `displacement_pct`. Le test vérifie les deux sens sur deux
    émetteurs réels, parce qu'un seul sens vérifié laisserait passer une
    inversion de signe.
    """
    apple = dcf_block("AAPL")["free_cash_flow"]["working_capital"]
    assert apple["direction"] == dcf.WC_CONSUMED
    assert apple["bias_when_excluded"] == dcf.WC_BIAS_OVERSTATES
    assert apple["displacement_pct"] == pytest.approx(-3.5042815181829168, rel=REL)

    eog = dcf_block("EOG")["free_cash_flow"]["working_capital"]
    assert eog["value"] == -380_000_000.0
    assert eog["direction"] == dcf.WC_RELEASED
    assert eog["bias_when_excluded"] == dcf.WC_BIAS_UNDERSTATES
    assert eog["displacement_pct"] == pytest.approx(11.363623544223156, rel=REL)

    # CAT, l'industriel : même sens que AAPL, amplitude six fois plus grande.
    cat = _cat_working_capital()
    assert cat["bias_when_excluded"] == dcf.WC_BIAS_OVERSTATES
    assert abs(cat["displacement_pct"]) > 5 * abs(apple["displacement_pct"])

    # La note ne décrit plus un biais hypothétique : elle dit ce qui a été
    # mesuré et pourquoi le défaut est ce qu'il est.
    note = dcf_block("AAPL")["free_cash_flow"]["note"]
    assert "49,8 %" in note and "−10,5 %" in note
    assert "include_working_capital" in note
    # Et ces deux chiffres sont ceux de la mesure commitée, pas deux nombres
    # recopiés : `test_every_working_capital_figure_SERVED_has_its_MEASUREMENT`
    # vérifie qu'ils sont dans `docs/phase0/working-capital-univers.md`.
    assert WC_MEASUREMENT_DOC in note


# ---------------------------------------------------------------------------
# 9 bis. Les DEUX définitions de flux : nommées, disjointes, jamais échangées
#
# Relecture du lot « fonds de roulement ». Chaque test d'ici garde une exigence
# qui, cassée, rendrait une réponse PLAUSIBLE et FAUSSE : deux définitions du
# flux libre sous un seul nom de champ, c'est le nom servi qui tient tout.
# ---------------------------------------------------------------------------


def test_the_flow_definition_is_NAMED_on_every_payload_INCLUDING_the_refusals():
    """Un flux libre qui change de définition sans se nommer est invisible.

    Le champ `value` de `free_cash_flow` porte deux grandeurs différentes selon
    `include_working_capital`. Ce qui rend deux réponses comparables n'est donc
    pas le champ mais `params.flow_definition` — et il doit être servi PARTOUT,
    y compris quand aucun flux ne l'est : un appelant qui a demandé le ΔBFR et
    reçoit `not_applicable` doit pouvoir ranger la réponse sous la définition
    qu'il a demandée, sinon il la rangera sous l'autre.
    """
    assert dcf.FLOW_EXCLUDING_WC != dcf.FLOW_INCLUDING_WC
    for symbol in sorted(PATHS):
        for include, expected in ((False, dcf.FLOW_EXCLUDING_WC),
                                  (True, dcf.FLOW_INCLUDING_WC)):
            params = dcf_block(symbol, 10, include).get("params") or {}
            assert params.get("flow_definition") == expected, (symbol, include)
            assert params.get("include_working_capital") is include, (symbol, include)
    # JPM sort en `not_applicable` et n'a AUCUN flux : c'est exactement le cas
    # où la définition demandée doit survivre au refus.
    jpm = dcf_block("JPM", 10, True)
    assert jpm["status"] == NOT_APPLICABLE
    assert jpm["free_cash_flow"] is None


def test_no_payload_ever_serves_one_definition_under_the_OTHER_s_name():
    """La faute qu'on empêche : le flux ΔBFR inclus servi sous le nom de la
    définition qui l'exclut, ou l'inverse.

    Le test ne relit pas une étiquette, il confronte la VALEUR servie à celle
    des deux flux que le bloc `working_capital` expose côte à côte. Si un
    chemin de code servait l'un sous le nom de l'autre, l'égalité tomberait.
    """
    for symbol in sorted(PATHS):
        for include in (False, True):
            fcff = dcf_block(symbol, 10, include)["free_cash_flow"]
            if fcff is None:
                continue
            wc = fcff["working_capital"]
            if fcff["flow_definition"] == dcf.FLOW_EXCLUDING_WC:
                assert fcff["value"] == wc["flow_excluding_working_capital_change"]
                assert wc["in_flow"] is False, symbol
                assert fcff["components"]["working_capital_in_flow"] is False, symbol
            else:
                assert fcff["value"] == wc["flow_including_working_capital_change"]
                if fcff["value"] is not None:
                    assert wc["in_flow"] is True, symbol
                    assert fcff["components"]["working_capital_in_flow"] is True, symbol
            # La série historique suit la MÊME définition que le flux de base :
            # un CAGR d'une définition comparé à une croissance implicite de
            # l'autre serait un écart entre deux grandeurs.
            assert fcff["history"]["flow_definition"] == fcff["flow_definition"], symbol


def test_the_two_working_capital_refusals_are_DISJOINT_and_both_REACHABLE():
    """Deux absences de nature différente, et les confondre enverrait chercher
    la panne au mauvais endroit — la leçon du `reason` de FINRA.

    `..._not_in_flow` : la donnée EST là, c'est une décision de défaut.
    `..._unavailable_for_fiscal_year` : la donnée MANQUE.

    Le test exige les deux moitiés : qu'aucune réponse ne porte les deux
    raisons à la fois, et que chacune soit réellement atteignable sur le
    panel — une raison inatteignable est du code mort qui se lit comme une
    garantie.
    """
    assert dcf.REASON_WC_NOT_IN_FLOW != dcf.REASON_WC_UNAVAILABLE
    seen: set[str] = set()
    for symbol in sorted(PATHS):
        for include in (False, True):
            # Les CHAMPS de raison, et non le payload sérialisé : la note sert
            # désormais les deux noms de raison en clair pour énoncer leur
            # précédence, donc un `in json.dumps(...)` les trouverait tous les
            # deux partout et ne vérifierait plus rien.
            flow = dcf_block(symbol, 10, include)["free_cash_flow"] or {}
            hits = {
                r
                for r in (
                    (flow.get("components") or {}).get("working_capital_reason"),
                    ((flow.get("working_capital") or {}).get("reason")),
                    flow.get("reason"),
                )
                if r in (dcf.REASON_WC_NOT_IN_FLOW, dcf.REASON_WC_UNAVAILABLE)
            }
            assert len(hits) <= 1, (symbol, include, sorted(hits))
            seen |= hits
    assert seen == {dcf.REASON_WC_NOT_IN_FLOW, dcf.REASON_WC_UNAVAILABLE}
    # Et le chemin de chacune, nommé : AAPL a ses trois jambes (décision),
    # SAP n'a pas son stock (donnée).
    assert dcf_block("AAPL")["free_cash_flow"]["components"][
        "working_capital_reason"] == dcf.REASON_WC_NOT_IN_FLOW
    assert dcf_block("SAP")["free_cash_flow"]["components"][
        "working_capital_reason"] == dcf.REASON_WC_UNAVAILABLE


def test_the_data_absence_OUTRANKS_the_flow_decision_in_the_reason():
    """La PRÉCÉDENCE des deux refus, qui n'était écrite nulle part.

    En `include_working_capital=false`, un émetteur SANS ΔBFR calculable porte
    `..._unavailable_for_fiscal_year` et **non** `..._not_in_flow` : la donnée
    absente gagne sur la décision. C'est le bon comportement — la donnée manque
    réellement, et servir « le défaut l'a exclu » laisserait croire qu'un
    `include=true` la ferait apparaître.

    Mais la conséquence doit être lisible : un appelant qui teste
    `reason == ..._not_in_flow` pour détecter « le défaut l'a exclu »
    n'obtiendra RIEN chez ces émetteurs. SAP est exactement ce cas.
    """
    # Le même émetteur, les deux modes, la MÊME raison : c'est la précédence.
    for include in (False, True):
        components = dcf_block("SAP", 10, include)["free_cash_flow"]["components"]
        assert components["working_capital_reason"] == dcf.REASON_WC_UNAVAILABLE
        assert components["working_capital_in_flow"] is False
    # Là où la donnée EST présente, le mode décide bien de la raison.
    assert dcf_block("AAPL", 10, False)["free_cash_flow"]["components"][
        "working_capital_reason"] == dcf.REASON_WC_NOT_IN_FLOW
    assert dcf_block("AAPL", 10, True)["free_cash_flow"]["components"][
        "working_capital_reason"] is None
    # Et la règle est NOMMÉE dans le texte servi, pas seulement dans ce test.
    assert dcf.WC_REASON_PRECEDENCE == "data_absence_outranks_flow_decision"
    note = dcf.WORKING_CAPITAL_NOTE
    assert dcf.REASON_WC_UNAVAILABLE in note and dcf.REASON_WC_NOT_IN_FLOW in note
    # Elle est aussi SERVIE comme un champ, pas seulement en prose : un agent
    # n'a pas à déduire la précédence d'un paragraphe pour la respecter. Et
    # elle est là dans les deux modes et chez les deux profils d'émetteur.
    for symbol in ("AAPL", "SAP"):
        for include in (False, True):
            block = dcf_block(symbol, 10, include)["free_cash_flow"]["working_capital"]
            assert block["reason_precedence"] == dcf.WC_REASON_PRECEDENCE


def test_the_working_capital_flag_defaults_to_FALSE_at_the_THREE_levels():
    """Un défaut qui ne serait faux qu'à deux niveaux sur trois laisserait un
    appelant recevoir une AUTRE définition du flux sans l'avoir demandée.

    Les trois niveaux sont lus là où ils sont déclarés — signature de service,
    `Query` de la route, schéma de l'outil MCP — puis le défaut EFFECTIF est
    vérifié de bout en bout sur la route.
    """
    import inspect

    from app.routes import ticker as ticker_routes

    assert inspect.signature(dcf.build_dcf).parameters[
        "include_working_capital"].default is False
    assert inspect.signature(valuation.get_dcf).parameters[
        "include_working_capital"].default is False
    query = inspect.signature(
        ticker_routes.get_discounted_cash_flow
    ).parameters["include_working_capital"].default
    assert query.default is False

    # Défaut EFFECTIF de la route : sans le paramètre, la définition servie est
    # celle qui EXCLUT le ΔBFR.
    with _client() as client:
        body = client.get("/api/v1/ticker/AAPL/dcf").json()["data"]
        assert body["params"]["include_working_capital"] is False
        assert body["params"]["flow_definition"] == dcf.FLOW_EXCLUDING_WC
        asked = client.get(
            "/api/v1/ticker/AAPL/dcf?include_working_capital=true"
        ).json()["data"]
        assert asked["params"]["flow_definition"] == dcf.FLOW_INCLUDING_WC
        assert asked["free_cash_flow"]["value"] != body["free_cash_flow"]["value"]


def test_the_mcp_tool_cannot_include_the_working_capital_without_being_asked():
    """L'outil MCP suit la convention du module : chaque paramètre absent vaut
    `None` et n'est PAS relayé, donc le défaut servi est celui de la route.

    Ce qui est épinglé ici est l'effet, pas la lettre : le schéma ne déclare
    aucun défaut vrai, et le paramètre n'est pas obligatoire. Un jour où
    quelqu'un écrirait `include_working_capital: bool = True`, ce test tombe.
    """
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    tool = next(t for t in run(server.list_tools()) if t.name == "ticker_dcf")
    prop = tool.inputSchema["properties"]["include_working_capital"]
    assert prop.get("default") in (None, False), prop
    assert "include_working_capital" not in (tool.inputSchema.get("required") or [])
    # La FORMULATION comptait : la description annonçait « défaut `false` »
    # alors que le défaut DÉCLARÉ par l'outil est « non précisé ». La signature
    # reste `bool | None = None` — c'est la convention `if v is not None` des
    # sept autres paramètres du même outil, et la changer pour `bool = False`
    # relaierait un `false` explicite là où l'outil n'en relaie aucun. C'est
    # donc le texte qui a été corrigé, pas la signature.
    description = tool.description or ""
    assert "défaut `false`" not in description
    assert "non précisé" in description
    assert "le service applique SON défaut, qui est `false`" in description


def test_the_working_capital_flag_and_its_assumption_are_IN_THE_CACHE_KEY():
    """Le point le plus dangereux du lot.

    Deux appels qui ne diffèrent que par `include_working_capital` servent deux
    grandeurs DIFFÉRENTES sous le même nom de champ. Hors clé de cache, le
    second serait resservi au premier pendant les 15 minutes du TTL. Même
    faute pour `working_capital_pct_of_revenue` : une hypothèse hors clé est
    une réponse qui ne correspond pas à ce qu'on a demandé.
    """
    from datetime import date

    day = date(2026, 9, 17)
    base = valuation.build_cache_key(
        "dcf", "AAPL", day, {"h": 10, "iwc": None, "wc": None})
    flagged = valuation.build_cache_key(
        "dcf", "AAPL", day, {"h": 10, "iwc": True, "wc": None})
    assumed = valuation.build_cache_key(
        "dcf", "AAPL", day, {"h": 10, "iwc": None, "wc": 0.01})
    assert len({base, flagged, assumed}) == 3

    # Et de bout en bout : un cache qui MÉMORISE, deux appels qui ne diffèrent
    # que par le drapeau. `FakeCache` ne sert jamais rien — il ne pourrait pas
    # attraper un resservi.
    class _RecordingCache:
        enabled = True

        def __init__(self) -> None:
            self.store: dict[str, Any] = {}

        async def get(self, key: str) -> Any:
            return self.store.get(key)

        async def set(self, key: str, value: Any, ttl: int) -> None:
            self.store[key] = value

        async def delete(self, key: str) -> None:
            self.store.pop(key, None)

        build_key = staticmethod(FakeCache.build_key)

    edgar = _FakeEdgar(fundamentals("AAPL"))
    edgar.cache = _RecordingCache()
    kwargs = dict(edgar=edgar, yfsvc=_FakeYFinance(), risk=_FakeRisk(), fred=_FakeFred())
    excluded = run(valuation.get_dcf("AAPL", **kwargs))
    included = run(valuation.get_dcf("AAPL", include_working_capital=True, **kwargs))
    assert excluded["params"]["flow_definition"] == dcf.FLOW_EXCLUDING_WC
    assert included["params"]["flow_definition"] == dcf.FLOW_INCLUDING_WC
    assert included["free_cash_flow"]["value"] != excluded["free_cash_flow"]["value"]
    assert len(edgar.cache.store) == 2, sorted(edgar.cache.store)
    # Le cache sert bien quelque chose : le même appel repasse par lui.
    again = run(valuation.get_dcf("AAPL", include_working_capital=True, **kwargs))
    assert again is included or again == included
    assert len(edgar.cache.store) == 2
    # Et l'hypothèse de ΔBFR aussi, sinon deux scénarios se serviraient l'un
    # pour l'autre.
    run(valuation.get_dcf("AAPL", include_working_capital=True,
                          working_capital_pct_of_revenue=0.01, **kwargs))
    assert len(edgar.cache.store) == 3, sorted(edgar.cache.store)


def test_a_year_without_a_working_capital_change_gets_a_NULL_flow_never_the_other_definition():
    """La garde anti-faux-vert du lot.

    Le ΔBFR demandé et introuvable sur l'exercice : le flux reste `null` et la
    raison le dit. Retomber en silence sur la définition qui l'exclut servirait
    un chiffre juste sous le nom d'une définition qu'il n'a pas — exactement le
    chiffre plausible que ce module refuse. La preuve que le retour silencieux
    était POSSIBLE : l'autre valeur est servie à côté, non nulle.
    """
    sap = dcf_block("SAP", 10, True)["free_cash_flow"]
    assert sap["flow_definition"] == dcf.FLOW_INCLUDING_WC
    assert sap["value"] is None
    assert sap["status"] == valuation.MISSING_INPUTS
    assert sap["reason"] == dcf.REASON_WC_UNAVAILABLE
    assert sap["working_capital"]["missing_inputs"] == ["inventory[2025]", "inventory[2024]"]
    fallback = sap["working_capital"]["flow_excluding_working_capital_change"]
    assert fallback == pytest.approx(7_432_189_094.449854, rel=REL)
    assert dcf_block("SAP", 10, False)["free_cash_flow"]["value"] == \
        pytest.approx(fallback, rel=REL)
    # Le DCF inversé en aval lit `base_free_cash_flow` : il doit être `null`
    # lui aussi, pas la valeur de l'autre définition.
    reverse = dcf_block("SAP", 10, True)["reverse_dcf"]
    assert reverse["base_free_cash_flow"] is None
    assert reverse["base_flow_definition"] == dcf.FLOW_INCLUDING_WC

    # Même garde SUR LA SÉRIE : AAPL ne tague aucune des trois jambes en 2007,
    # donc 2008 n'a pas de ΔBFR. Son flux ΔBFR inclus est `null`, alors que le
    # flux de l'autre définition existe et vaut 6,43 Md$.
    excluding = dcf_block("AAPL", 10, False)["free_cash_flow"]["history"]["free_cash_flow"]
    including = dcf_block("AAPL", 10, True)["free_cash_flow"]["history"]["free_cash_flow"]
    assert excluding["2008"] == pytest.approx(6_432_155_105.51575, rel=REL)
    assert including["2008"] is None
    assert including["2009"] == pytest.approx(8_693_385_725.802198, rel=REL)


def test_the_working_capital_coverage_matches_the_DATA_and_not_an_assumption():
    """`working_capital_coverage` dit quels exercices ont un ΔBFR.

    Le test ne relit pas la liste servie, il la RECALCULE depuis les trois
    jambes de la fixture : une couverture servie par hypothèse (« les dix
    derniers exercices », « tous ceux qui ont un chiffre d'affaires ») se lirait
    exactement pareil et serait fausse.
    """
    from app.services import quality_scores as qs

    history = dcf_block("AAPL")["free_cash_flow"]["history"]
    coverage = history["working_capital_coverage"]
    series_aapl = qs._Series(fundamentals("AAPL"))
    years = sorted(int(y) for y in history["revenues"])

    def computable(year: int) -> bool:
        return all(
            series_aapl.value(leg, y) is not None
            for leg in dcf.WC_LEGS
            for y in (year, year - 1)
        )

    available, missing = dcf.WC_YEARS_KEY, dcf.WC_YEARS_MISSING_KEY
    assert coverage["years_total"] == len(years)
    assert coverage[available] == [y for y in years if computable(y)]
    assert coverage[missing] == [y for y in years if not computable(y)]
    assert not set(coverage[available]) & set(coverage[missing])
    assert len(coverage[available]) + len(coverage[missing]) == len(years)
    # Mesuré sur la fixture : aucune des trois jambes n'est taguée en 2007,
    # donc 2007 ET 2008 sortent — un ΔBFR se prend sur DEUX exercices.
    assert coverage[missing] == [2007, 2008]
    assert all(series_aapl.value(leg, 2007) is None for leg in dcf.WC_LEGS)
    assert coverage[available] == list(range(2009, 2026))

    # EOG : la chaîne 5 ans tient, la chaîne 10 ans NON, et la réponse le dit
    # au lieu de servir un CAGR dont une borne change de définition.
    eog = dcf_block("EOG")["free_cash_flow"]["history"]["working_capital_coverage"]
    assert eog["chain"]["complete_3y"] is True
    assert eog["chain"]["complete_5y"] is True
    assert eog["chain"]["complete_10y"] is False
    assert eog[available] == list(range(2017, 2026))
    assert set(eog["chain"]) == {f"complete_{h}y" for h in dcf.HISTORY_HORIZONS_YEARS}


def test_the_two_years_available_counters_no_longer_share_a_NAME():
    """Collision de nom corrigée avant la mise en production du bloc neuf.

    `free_cash_flow.history.years_available` compte les exercices avec un
    chiffre d'affaires. Le bloc `working_capital_coverage`, deux niveaux plus
    bas, comptait les exercices avec un ΔBFR — sous le MÊME nom. Deux noms
    identiques pour deux grandeurs différentes à deux niveaux voisins est un
    contrat qu'on ne peut plus corriger une fois servi ; celui-ci n'était pas
    encore en production, donc il est renommé maintenant.

    Le test épingle les deux faits qui comptent : le nouveau nom DIT ce qu'il
    compte, et l'ancien n'est plus dans le bloc du ΔBFR.
    """
    history = dcf_block("AAPL")["free_cash_flow"]["history"]
    coverage = history["working_capital_coverage"]

    assert dcf.WC_YEARS_KEY == "fiscal_years_with_working_capital_change"
    assert dcf.WC_YEARS_MISSING_KEY == "fiscal_years_without_working_capital_change"
    assert dcf.WC_YEARS_KEY in coverage and dcf.WC_YEARS_MISSING_KEY in coverage
    # L'ancien nom a DISPARU du bloc du ΔBFR…
    assert "years_available" not in coverage
    assert "years_missing" not in coverage
    # … et reste celui du niveau du dessus, qui compte autre chose.
    assert history["years_available"] == len(history["revenues"])
    assert history["years_available"] != len(coverage[dcf.WC_YEARS_KEY])
    # La note du bloc dit elle-même pourquoi les deux noms diffèrent.
    assert "years_available" in coverage["note"]


REPO_ROOT = Path(__file__).resolve().parent.parent

# Le document de mesure, et la sonde qui le produit. Les textes servis
# citaient auparavant deux noms qui n'ont JAMAIS existé dans le dépôt.
WC_MEASUREMENT_DOC = "docs/phase0/working-capital-univers.md"
WC_PROBE = "scripts/measure_working_capital_universe.py"
WC_PHANTOM_DOCS = (
    "docs/phase0/working-capital-and-currency.md",
    "docs/working-capital-and-currency.md",
)

# Les chiffres qui étaient servis SANS mesure et qui ont été RETIRÉS le
# 2026-10-04 plutôt que remplacés par une approximation. Chacun exigeait un
# cours, donc le payload complet des deux DCF, donc un bêta par émetteur :
# hors budget sur l'univers, et un panel choisi ne mesure pas un univers.
WC_RETIRED_FIGURES = ("24,0 %", "10,3 %", "13,4 %")

# Un pourcentage à la française : « 49,8 % », « 1 234,5 % ». C'est la forme
# exacte de ce que ces textes servent, et donc la forme à surveiller. Le signe
# n'est pas capturé : « −10,5 % » rend « 10,5 % », qui se retrouve tel quel
# dans le document de mesure.
FR_PERCENT = re.compile(r"\d+(?:[   ]\d{3})*,\d+[   ]?%")


def _mcp_dcf_description() -> str:
    """La description de l'outil MCP `ticker_dcf`, telle qu'elle est SERVIE.

    Pas la docstring relue à la main : l'objet que `list_tools` rend, parce que
    c'est lui que l'agent lit.
    """
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    return tools["ticker_dcf"].description


def _route_working_capital_description() -> str:
    """La description du `Query` d'`include_working_capital`, via l'OpenAPI.

    C'est le texte que l'appelant HTTP reçoit, et non une relecture du source.
    """
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        if not path.endswith("/dcf"):
            continue
        for operation in methods.values():
            for parameter in operation.get("parameters", []):
                if parameter["name"] == "include_working_capital":
                    return parameter.get("description", "")
    raise AssertionError("le paramètre `include_working_capital` n'est plus servi")


def _wc_paragraph(text: str, start: str, stop: str) -> str:
    """Le paragraphe ΔBFR d'un texte qui parle aussi d'autre chose.

    La description de l'outil MCP sert d'autres chiffres, MESURÉS ailleurs (la
    fourchette de croissance implicite d'AAPL, le capex d'EOG). Les passer dans
    ce test les ferait exiger une entrée dans le document du ΔBFR, où ils n'ont
    rien à faire.
    """
    assert start in text, start
    assert stop in text, stop
    return text[text.index(start): text.index(stop)]


def test_every_working_capital_figure_SERVED_has_its_MEASUREMENT():
    """Ce test VERROUILLAIT UNE ABSENCE ; il verrouille désormais la PRÉSENCE.

    Dans sa première écriture (2026-10-04) il épinglait le fait que la note, la
    docstring du module, la description de la route et celle de l'outil MCP
    servaient quatre pourcentages qu'aucune mesure du dépôt ne reproduisait, et
    renvoyaient vers deux documents inexistants. Il devait casser le jour où la
    mesure serait faite. Elle l'est : `scripts/measure_working_capital_universe.py`
    la produit et `docs/phase0/working-capital-univers.md` l'écrit.

    L'INTENTION est inchangée — empêcher le retour d'un chiffre sans source — et
    le test l'applique maintenant dans l'autre sens, sans liste de nombres à
    tenir à jour : **tout pourcentage à la française servi dans un texte du lot
    ΔBFR doit se retrouver littéralement dans le document de mesure.** Ajouter
    un chiffre quelque part sans le mesurer casse ce test.
    """
    assert (REPO_ROOT / WC_MEASUREMENT_DOC).exists(), WC_MEASUREMENT_DOC
    assert (REPO_ROOT / WC_PROBE).exists(), WC_PROBE
    measurement = (REPO_ROOT / WC_MEASUREMENT_DOC).read_text(encoding="utf-8")

    note = dcf.WORKING_CAPITAL_NOTE
    module = dcf.__doc__
    route = _route_working_capital_description()
    mcp = _wc_paragraph(
        _mcp_dcf_description(), "LE BESOIN EN FONDS DE ROULEMENT", "VÉRIFIER"
    )
    served = {
        "dcf.WORKING_CAPITAL_NOTE": note,
        "docstring du module dcf": _wc_paragraph(
            module, "Aucune variation de besoin en fonds de roulement", "Aucun chiffre"
        ),
        "Query de la route": route,
        "description de l'outil MCP": mcp,
        # Les deux docstrings qui portaient leurs propres chiffres non mesurés.
        "docstring de working_capital_change": dcf.working_capital_change.__doc__,
        "docstring de scenario_assumptions": dcf.scenario_assumptions.__doc__,
    }

    # 1. Chaque pourcentage servi est dans le document de mesure.
    for where, text in served.items():
        figures = set(FR_PERCENT.findall(text))
        assert figures, f"{where} ne sert plus aucun chiffre — vérifier ce test"
        for figure in sorted(figures):
            assert figure in measurement, (
                f"{figure} est servi dans {where} mais absent de "
                f"{WC_MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )

    # 2. Les SIX emplacements citent le document qui EXISTE, et aucun ne cite
    #    plus les deux noms fantômes. Un chiffre corrigé à cinq endroits sur
    #    six est pire qu'avant : on ne sait plus lequel croire.
    for where, text in served.items():
        assert WC_MEASUREMENT_DOC in text, (
            f"{where} sert des chiffres sans nommer le document qui les mesure"
        )
    assert WC_MEASUREMENT_DOC in module
    for where, text in served.items():
        for phantom in WC_PHANTOM_DOCS:
            assert phantom not in text, (where, phantom)

    # 3. Les chiffres RETIRÉS ne sont revenus nulle part — ni dans les quatre
    #    textes, ni dans les docstrings des deux fonctions qui en portaient.
    everywhere = "\n".join(
        [
            *served.values(),
            module,
            dcf.working_capital_change.__doc__,
            dcf.scenario_assumptions.__doc__,
            dcf.working_capital_coverage.__doc__,
            dcf.free_cash_flow_to_firm.__doc__,
        ]
    )
    for retired in WC_RETIRED_FIGURES:
        assert retired not in everywhere, (
            f"{retired} a été RETIRÉ parce qu'il n'est pas mesurable depuis ce "
            "chemin (il exige un cours et un bêta par émetteur). Le remettre "
            "exige de le mesurer d'abord."
        )

    # 4. Le constat d'origine reste lisible : c'est lui qui explique pourquoi
    #    ce test existe et pourquoi il a changé de sens.
    assert (REPO_ROOT / "docs" / "working-capital-mesure-absente.md").exists()


def test_the_free_cash_flow_of_apple_is_recomputed_by_hand():
    """FCFF = EBIT×(1−t) + D&A − capex, sur le 10-K FY2025."""
    ebit = series("AAPL", "operating_income", 2025)
    da = series("AAPL", "depreciation_amortization", 2025)
    capex = series("AAPL", "capex", 2025)
    tax = series("AAPL", "income_tax", 2025) / series("AAPL", "pretax_income", 2025)

    assert (ebit, da, capex) == (133_050_000_000.0, 11_698_000_000.0, 12_715_000_000.0)
    expected = ebit * (1 - tax) + da - capex
    assert dcf_block("AAPL")["free_cash_flow"]["value"] == pytest.approx(expected, rel=REL)
    assert expected == pytest.approx(111_263_891_892.5, abs=1.0)


def test_the_eog_capex_defect_is_fixed_at_the_source_and_the_indicator_stays():
    """Le cas qui a fait naître `capex_coherence` est corrigé en v7.

    Avant : la chaîne retenait `PaymentsToAcquireOilAndGasProperty` (269 M$,
    les seules acquisitions de gisements) pour 4 461 M$ d'amortissements, soit
    un ratio de 0,06 et un flux libre 2,7 fois trop haut. Après : le tag
    englobant `…OilAndGasPropertyAndEquipment` (6 115 M$) passe devant.

    L'indicateur, lui, RESTE servi : le sous-tagage n'est propre à aucun
    secteur, et une chaîne ne peut pas prétendre couvrir 7 007 émetteurs.
    """
    coherence = dcf_block("EOG")["free_cash_flow"]["capex_coherence"]
    assert coherence["capex"] == 6_115_000_000.0
    assert coherence["depreciation_amortization"] == 4_461_000_000.0
    assert coherence["ratio"] == pytest.approx(6115 / 4461, rel=1e-6)
    assert coherence["position"] == dcf.CAPEX_AT_OR_ABOVE_DA
    # Recopié dans le bloc du DCF direct : c'est là que la valeur par action
    # se lit, et un avertissement deux blocs plus haut ne serait pas vu.
    assert dcf_block("EOG")["dcf_fcff"]["capex_coherence"] == coherence
    # AAPL, lui, investit au-dessus de ses amortissements.
    assert dcf_block("AAPL")["free_cash_flow"]["capex_coherence"]["position"] == (
        dcf.CAPEX_AT_OR_ABOVE_DA
    )


# ---------------------------------------------------------------------------
# 10. Le DCF inversé, servi EN PREMIER
# ---------------------------------------------------------------------------


def test_the_reverse_dcf_comes_before_the_direct_one_in_the_payload():
    """Règle 3, et l'ordre des clés n'est pas cosmétique : c'est la lecture
    par défaut du chantier."""
    keys = list(dcf_block("AAPL"))
    assert keys.index("reverse_dcf") < keys.index("dcf_fcff")


def test_the_implied_growth_of_apple_is_recomputed_by_hand():
    """La valeur d'entreprise impliquée par le cours, puis la croissance qui
    la reproduit. Vérifiée en réactualisant le résultat trouvé."""
    block = dcf_block("AAPL")
    structure = cost_block("AAPL")["capital_structure"]
    cap = structure["market_value_of_equity"]["value"]
    debt = structure["book_value_of_debt"]["value"]
    cash = structure["cash_and_equivalents"]["value"]

    market_ev = block["reverse_dcf"]["market_enterprise_value"]["value"]
    assert market_ev == pytest.approx(cap + debt - cash, rel=REL)

    growth = block["reverse_dcf"]["implied_growth"]["value"]
    replayed = dcf.present_value(
        block["free_cash_flow"]["value"], growth, 10,
        cost_block("AAPL")["wacc"]["value"],
        block["params"]["terminal_growth"]["value"],
    )
    assert replayed == pytest.approx(market_ev, rel=1e-9)
    # Valeur figée au 2026-09-18 : 18,5 % par an sur dix ans, à `ANCHOR_PREMIUM`.
    anchored = anchored_dcf_block("AAPL")["reverse_dcf"]["implied_growth"]["value"]
    assert anchored == pytest.approx(0.1851, abs=5e-4)


def test_the_implied_growth_is_served_against_the_real_history():
    """Une croissance implicite seule ne dit rien ; contre l'histoire, si.
    Les écarts sont servis en points, et les CAGR viennent des mêmes séries."""
    comparison = dcf_block("AAPL")["reverse_dcf"]["history_comparison"]
    growth = dcf_block("AAPL")["reverse_dcf"]["implied_growth"]["value"]

    revenue_5y = dcf.cagr(series("AAPL", "revenues", 2020),
                          series("AAPL", "revenues", 2025), 5)
    assert comparison["revenue_cagr"]["5y"] == pytest.approx(revenue_5y, abs=1e-6)
    assert comparison["gaps_in_points"]["implied_minus_revenue_cagr_5y"] == pytest.approx(
        growth - revenue_5y, abs=1e-5)
    assert comparison["revenue_cagr"]["10y"] is not None


def test_a_negative_historical_flow_leaves_its_cagr_null():
    """EOG a eu un résultat opérationnel négatif en 2020 : le CAGR 5 et 10 ans
    du flux libre n'est pas défini, et c'est `null` — pas zéro, pas un chiffre
    calculé sur une valeur absolue."""
    history = dcf_block("EOG")["reverse_dcf"]["history_comparison"]
    assert series("EOG", "operating_income", 2020) < 0
    assert history["free_cash_flow_cagr"]["5y"] is None
    assert history["free_cash_flow_cagr"]["10y"] is None
    assert history["free_cash_flow_cagr"]["3y"] is not None


def test_the_horizon_is_served_and_changes_the_implied_growth():
    """Le choix 5 / 10 ans est servi. Sur une croissance implicite au-dessus
    de la perpétuité, une période explicite plus courte exige plus de
    croissance par an pour justifier le même prix."""
    short = dcf_block("AAPL", 5)
    long = dcf_block("AAPL", 10)
    assert short["params"]["horizon_years"] == 5
    assert long["params"]["horizon_years"] == 10
    assert short["reverse_dcf"]["implied_growth"]["value"] > \
        long["reverse_dcf"]["implied_growth"]["value"]


# ---------------------------------------------------------------------------
# 11. Le DCF direct : trois scénarios, hypothèses servies et modifiables
# ---------------------------------------------------------------------------


def test_the_three_scenarios_serve_their_assumptions_and_the_rule_that_built_them():
    """Un scénario dont on ne sait pas comment il a été fabriqué n'est pas un
    scénario, c'est un chiffre."""
    block = dcf_block("AAPL")["dcf_fcff"]
    assert set(block["scenarios"]) == {"low", "central", "high"}
    rules = block["assumption_rules"]
    for key in ("revenue_growth", "operating_margin", "capex_pct_of_revenue",
                "da_pct_of_revenue", "working_capital_change", "overridable"):
        assert rules[key]

    low = block["scenarios"]["low"]["assumptions"]
    central = block["scenarios"]["central"]["assumptions"]
    high = block["scenarios"]["high"]["assumptions"]
    assert central["revenue_growth"] - low["revenue_growth"] == pytest.approx(0.03, rel=1e-9)
    assert high["revenue_growth"] - central["revenue_growth"] == pytest.approx(0.03, rel=1e-9)
    assert low["capex_pct_of_revenue"] > central["capex_pct_of_revenue"]
    assert low["value" if False else "operating_margin"] < central["operating_margin"]


def test_the_scenarios_are_ordered_by_value_per_share():
    """Bas < central < haut. Si l'ordre s'inversait, un signe se serait
    perdu quelque part entre la marge et le capex."""
    scenarios = dcf_block("AAPL")["dcf_fcff"]["scenarios"]
    values = [scenarios[name]["value_per_share"] for name in ("low", "central", "high")]
    assert values == sorted(values)


def test_the_value_per_share_of_apple_is_recomputed_by_hand():
    """Scénario central, dix ans, depuis ses seules hypothèses servies."""
    scenario = dcf_block("AAPL")["dcf_fcff"]["scenarios"]["central"]
    assumptions = scenario["assumptions"]
    wacc_value = cost_block("AAPL")["wacc"]["value"]
    structure = cost_block("AAPL")["capital_structure"]

    unit = (assumptions["margin_after_tax"]
            + assumptions["da_pct_of_revenue"]
            - assumptions["capex_pct_of_revenue"])
    base_flow = assumptions["base_revenue"] * unit
    enterprise = dcf.present_value(
        base_flow, assumptions["revenue_growth"], 10, wacc_value,
        assumptions["terminal_growth"])
    equity = enterprise - structure["net_debt"]["value"]
    per_share = equity / structure["market_value_of_equity"]["shares"]["value"]

    assert scenario["base_free_cash_flow"] == pytest.approx(base_flow, rel=REL)
    assert scenario["enterprise_value"] == pytest.approx(enterprise, rel=REL)
    assert scenario["value_per_share"] == pytest.approx(per_share, rel=REL)
    assert scenario["margin_of_safety_pct"] == pytest.approx(
        (per_share / scenario["price"] - 1.0) * 100.0, rel=REL)


def test_the_caller_can_move_the_central_assumptions():
    """« Les hypothèses sont servies ET modifiables ». La surcharge est
    nommée dans `overridden_by_caller`, et les scénarios bas et haut restent
    à leur écart du central."""
    moved = dcf.build_dcf(
        cost_block("AAPL"), fundamentals("AAPL"), horizon_years=10,
        scenario_overrides={"revenue_growth": 0.04, "operating_margin": 0.25,
                            "capex_pct_of_revenue": 0.05},
    )
    central = moved["dcf_fcff"]["scenarios"]["central"]["assumptions"]
    assert central["revenue_growth"] == pytest.approx(0.04, rel=REL)
    assert central["operating_margin"] == pytest.approx(0.25, rel=REL)
    assert central["capex_pct_of_revenue"] == pytest.approx(0.05, rel=REL)
    assert central["overridden_by_caller"] == [
        "capex_pct_of_revenue", "operating_margin", "revenue_growth"]
    low = moved["dcf_fcff"]["scenarios"]["low"]["assumptions"]
    assert low["revenue_growth"] == pytest.approx(0.01, rel=1e-9)
    # Une hypothèse plus pauvre donne une valeur plus basse : le paramètre agit.
    assert moved["dcf_fcff"]["scenarios"]["central"]["value_per_share"] < \
        dcf_block("AAPL")["dcf_fcff"]["scenarios"]["central"]["value_per_share"]


def test_a_negative_capex_is_floored_at_zero():
    """Un capex négatif n'est pas un capex faible, c'est un encaissement, et
    la formule le compterait comme une ressource.

    EOG servait ce cas AVANT la v7, par accident : son ratio capex / CA tenait
    sous un point parce que la chaîne ne retenait que ses acquisitions de
    gisements. Le tag corrigé le porte à 21,9 %, donc le plancher se teste
    maintenant sur la fonction elle-même, où il vit — et le scénario haut
    d'EOG, qui ne descend plus à zéro, vérifie l'autre moitié de la règle.
    """
    floored = dcf.build_dcf(
        cost_block("EOG"), fundamentals("EOG"), horizon_years=10,
        scenario_overrides={"capex_pct_of_revenue": 0.005},
    )["dcf_fcff"]["scenarios"]["high"]["assumptions"]
    assert floored["capex_pct_of_revenue"] == 0.0
    high = dcf_block("EOG")["dcf_fcff"]["scenarios"]["high"]["assumptions"]
    central = dcf_block("EOG")["dcf_fcff"]["scenarios"]["central"]["assumptions"]
    assert central["capex_pct_of_revenue"] == pytest.approx(0.2187, abs=1e-4)
    assert high["capex_pct_of_revenue"] == pytest.approx(central[
        "capex_pct_of_revenue"] - 0.01, abs=1e-9)


# ---------------------------------------------------------------------------
# 12. La croissance perpétuelle, plafonnée et VISIBLE
# ---------------------------------------------------------------------------


def test_the_terminal_growth_is_capped_by_the_risk_free_rate_and_says_so():
    """Au-delà du souverain long, la perpétuité fait croître l'entreprise plus
    vite que l'économie qui la porte, indéfiniment. Le plafonnement est servi,
    jamais silencieux."""
    capped = dcf.terminal_growth_block(0.08, 0.05)
    assert capped["value"] == 0.05
    assert capped["requested"] == 0.08
    assert capped["capped_by_risk_free"] is True

    free = dcf.terminal_growth_block(0.02, 0.05)
    assert free["value"] == 0.02
    assert free["capped_by_risk_free"] is False

    default = dcf.terminal_growth_block(None, 0.05)
    assert default["value"] == dcf.TERMINAL_GROWTH_DEFAULT
    assert default["source"] == "default"
    assert default["status"] == dcf.ASSUMPTION


def test_the_terminal_growth_is_an_assumption_not_a_measure():
    assert dcf_block("AAPL")["params"]["terminal_growth"]["status"] == dcf.ASSUMPTION


# ---------------------------------------------------------------------------
# 13. La sensibilité — règle 2, sur les deux payloads
# ---------------------------------------------------------------------------


def test_the_sensitivity_grid_has_nine_cells_on_both_axes():
    grid = dcf_block("AAPL")["reverse_dcf"]["sensitivity"]
    assert grid["step_pp"] == 1.0
    assert grid["axes"] == ["equity_risk_premium", "terminal_growth"]
    assert len(grid["cells"]) == 9
    deltas = {(c["equity_risk_premium_delta_pp"], c["terminal_growth_delta_pp"])
              for c in grid["cells"]}
    assert deltas == {(a, b) for a in (-1.0, 0.0, 1.0) for b in (-1.0, 0.0, 1.0)}
    assert dcf_block("AAPL")["dcf_fcff"]["sensitivity"] == grid


def test_the_centre_cell_reproduces_the_served_values():
    """La cellule (0, 0) n'est pas un recalcul approché : c'est exactement le
    chiffre servi. Si elle divergeait, la grille parlerait d'un autre modèle."""
    block = dcf_block("AAPL")
    centre = next(c for c in block["reverse_dcf"]["sensitivity"]["cells"]
                  if c["equity_risk_premium_delta_pp"] == 0.0
                  and c["terminal_growth_delta_pp"] == 0.0)
    assert centre["wacc"] == pytest.approx(cost_block("AAPL")["wacc"]["value"], abs=5e-7)
    assert centre["implied_growth"] == pytest.approx(
        block["reverse_dcf"]["implied_growth"]["value"], abs=5e-7)
    assert centre["value_per_share"] == pytest.approx(
        block["dcf_fcff"]["scenarios"]["central"]["value_per_share"], abs=5e-4)


def test_the_grid_moves_in_the_directions_a_reader_expects():
    """Prime plus haute → WACC plus haut → plus de croissance supposée par le
    même cours, et une valeur par action plus basse. Une monotonie inversée
    rendrait la grille trompeuse."""
    cells = {(c["equity_risk_premium_delta_pp"], c["terminal_growth_delta_pp"]): c
             for c in dcf_block("AAPL")["reverse_dcf"]["sensitivity"]["cells"]}
    for g in (-1.0, 0.0, 1.0):
        assert cells[(-1.0, g)]["wacc"] < cells[(0.0, g)]["wacc"] < cells[(1.0, g)]["wacc"]
        assert cells[(-1.0, g)]["implied_growth"] < cells[(1.0, g)]["implied_growth"]
        assert cells[(-1.0, g)]["value_per_share"] > cells[(1.0, g)]["value_per_share"]
    for erp in (-1.0, 0.0, 1.0):
        # Une perpétuité plus généreuse vaut plus cher, donc le cours actuel
        # suppose MOINS de croissance explicite.
        assert cells[(erp, -1.0)]["implied_growth"] > cells[(erp, 1.0)]["implied_growth"]
        assert cells[(erp, -1.0)]["value_per_share"] < cells[(erp, 1.0)]["value_per_share"]


def test_the_grid_spread_is_wide_enough_to_be_worth_reading():
    """La mesure qui justifie la règle 2 : sur AAPL au 2026-09-18, la
    croissance implicite va de 14,3 % à 22,0 % d'une cellule à l'autre. Un
    chiffre unique y serait trompeur. Grille centrée sur `ANCHOR_PREMIUM`."""
    values = [c["implied_growth"]
              for c in anchored_dcf_block("AAPL")["reverse_dcf"]["sensitivity"]["cells"]]
    assert min(values) == pytest.approx(0.1425, abs=1e-3)
    assert max(values) == pytest.approx(0.2199, abs=1e-3)


# ---------------------------------------------------------------------------
# 14. Banques et assureurs : `not_applicable`, jamais un chiffre
# ---------------------------------------------------------------------------


def test_an_unclassified_balance_sheet_gets_no_wacc_and_no_dcf():
    """JPM : ni résultat opérationnel au sens GAAP, ni distinction courant /
    non courant. Même constante et même raison que `/quality`."""
    block = cost_block("JPM")
    assert block["balance_sheet"] == "unclassified"
    assert block["status"] == NOT_APPLICABLE
    assert block["reason"] == UNCLASSIFIED
    for term_name in ("risk_free_rate", "equity_risk_premium", "beta",
                      "cost_of_equity", "cost_of_debt", "tax_rate",
                      "capital_structure", "wacc"):
        assert block[term_name] is None, term_name
    assert block["applicability_note"]

    model = dcf_block("JPM")
    assert model["status"] == NOT_APPLICABLE
    assert model["reverse_dcf"] is None
    assert model["dcf_fcff"] is None
    assert model["free_cash_flow"] is None


def test_the_bank_refusal_uses_the_same_constant_as_quality():
    """Une seconde constante, même égale en valeur, divergerait un jour."""
    served = compute_quality(fundamentals("JPM"), None, None)
    roic = served["years"][0]["roic"]
    assert roic["reason"] == cost_block("JPM")["reason"] == UNCLASSIFIED


# ---------------------------------------------------------------------------
# 15. Aucun mot de recommandation dans le payload
# ---------------------------------------------------------------------------

# Le vocabulaire qui transformerait un modèle en conseil. Il est cherché dans
# le payload SÉRIALISÉ, clés comprises : un statut nommé `undervalued` serait
# aussi grave qu'une phrase.
FORBIDDEN_WORDS = (
    "acheter", "achetez", "vendre", "vendez", "achat", "vente",
    "sous-évalu", "sous-evalu", "surévalu", "surevalu",
    "cible", "objectif de cours", "recommand", "conseil",
    "buy", "sell", "undervalued", "overvalued", "price target",
)


def _payload_text(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str).lower()


def _forbidden_hit(text: str, word: str) -> bool:
    """Recherche par DÉBUT DE MOT, pas par sous-chaîne.

    La méthode de Damodaran est décrite dans le payload et parle de « rachats »
    d'actions, qui contient « achat ». Un test par sous-chaîne l'interdirait et
    pousserait à réécrire une description exacte pour contenter un test —
    exactement l'inverse de ce qu'on veut. La frontière de mot suffit :
    « rachats » passe, « achat de titres » non.
    """
    import re

    return re.search(rf"\b{re.escape(word)}", text) is not None


@pytest.mark.parametrize("symbol", sorted(PATHS))
def test_no_recommendation_word_appears_in_any_payload(symbol: str):
    """Le verrou du chantier. `/quality` interdit « zone de détresse » et
    « manipulateur » ; ici on interdit le vocabulaire de la recommandation,
    et sur les DEUX payloads de tous les émetteurs du panel — y compris ceux
    qui sortent en `not_applicable`, dont les notices sont du texte libre.

    Le payload ΔBFR INCLUS est balayé lui aussi : il apporte ses propres textes
    (`working_capital_rule`, les raisons, le sens du biais), et un verrou qui ne
    couvrirait que le défaut laisserait le vocabulaire dériver dans la branche
    optionnelle sans qu'aucun test ne casse.
    """
    for payload in (cost_block(symbol), dcf_block(symbol),
                    dcf_block(symbol, 10, True)):
        text = _payload_text(payload)
        for word in FORBIDDEN_WORDS:
            assert not _forbidden_hit(text, word), (
                f"{symbol} : « {word} » dans le payload"
            )


def test_the_notice_says_what_the_payload_is_and_is_not():
    for payload in (cost_block("AAPL"), dcf_block("AAPL")):
        assert payload["notice"] == dcf.NOTICE
    assert "hypothèses SERVIES" in dcf.NOTICE
    assert "sensitivity" in dcf.NOTICE


def test_the_margin_of_safety_is_named_as_an_arithmetic_gap():
    """Le concept est demandé par le produit ; ce qui est interdit, c'est de
    le présenter comme un jugement. Le nom de la clé est neutre et la valeur
    est un pourcentage, rien d'autre."""
    scenario = dcf_block("AAPL")["dcf_fcff"]["scenarios"]["central"]
    assert isinstance(scenario["margin_of_safety_pct"], float)
    assert "margin_of_safety_pct" in scenario


# ---------------------------------------------------------------------------
# 16. Statuts et lecture
# ---------------------------------------------------------------------------


def test_status_is_readable_before_value_on_every_term():
    """Contrat de lecture repris de `/quality` : `status` d'abord, et `null`
    n'est jamais zéro."""
    block = cost_block("SAP")
    for name in ("risk_free_rate", "equity_risk_premium", "beta",
                 "cost_of_equity", "cost_of_debt", "tax_rate", "wacc"):
        served = block[name]
        assert "status" in served and "value" in served, name
        if served["value"] is None:
            assert served["status"] != "computed", name


def test_a_quote_currency_different_from_the_books_blocks_the_market_cap():
    """SAP publie en euros et cote en dollars sur sa ligne US : aucune
    conversion, donc aucune capitalisation — mais le coût des fonds propres et
    le coût de la dette, eux, sont servis."""
    block = cost_block("SAP")
    cap = block["capital_structure"]["market_value_of_equity"]
    assert block["currency"] == "EUR"
    assert cap["quote_currency"] == "USD"
    assert cap["value"] is None
    assert cap["reason"] == dcf.REASON_CURRENCY
    assert block["cost_of_equity"]["value"] is not None
    assert block["cost_of_debt"]["value"] is not None
    assert block["wacc"]["value"] is None


def test_a_missing_wacc_names_itself_in_the_reverse_dcf():
    """Le DCF inversé ne peut pas exister sans taux d'actualisation, et il dit
    LEQUEL des trois ingrédients manque plutôt qu'un `null` muet."""
    out = dcf_block("RIO")["reverse_dcf"]["implied_growth"]
    assert out["value"] is None
    assert out["reason"] == dcf.REASON_NO_WACC


# ---------------------------------------------------------------------------
# 17. Cache : la date de séance et les paramètres sont dans la clé
# ---------------------------------------------------------------------------


def test_the_cache_key_carries_the_session_date_and_every_parameter():
    """Le payload dépend du cours : sans la date de séance il traverserait la
    nuit, sans les paramètres deux réponses différentes se serviraient l'une
    pour l'autre."""
    from datetime import date

    key = valuation.build_cache_key(
        "dcf", "aapl", date(2026, 9, 17), {"h": 10, "g": None, "erp": 0.05})
    assert key.startswith("valuation:DCF:")
    assert dcf.DCF_SHAPE_VERSION.upper() in key
    assert "AAPL" in key
    assert "2026-09-17" in key
    assert "ERP=0.05" in key, "build_key met les parts string en majuscules"
    assert "G=" not in key, "un paramètre absent ne doit pas entrer dans la clé"

    other_day = valuation.build_cache_key(
        "dcf", "aapl", date(2026, 9, 18), {"h": 10})
    other_horizon = valuation.build_cache_key(
        "dcf", "aapl", date(2026, 9, 17), {"h": 5})
    same = valuation.build_cache_key("dcf", "aapl", date(2026, 9, 17), {"h": 10})
    assert len({key, other_day, other_horizon, same}) == 4


def test_the_two_families_never_share_a_key():
    from datetime import date
    assert valuation.build_cache_key("dcf", "AAPL", date(2026, 9, 17), {}) != \
        valuation.build_cache_key("cost_of_capital", "AAPL", date(2026, 9, 17), {})


def test_the_ttl_is_short_because_the_payload_depends_on_the_price():
    """15 minutes : la date de séance dans la clé empêche de traverser la
    nuit, le TTL empêche de traverser la séance."""
    assert CACHE_TTL["valuation"] == 900
    assert CACHE_TTL["valuation"] < CACHE_TTL["quality"]


# ---------------------------------------------------------------------------
# 18. Les routes
# ---------------------------------------------------------------------------


class _FakeEdgar:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.cache = FakeCache()
        self._payload = payload

    async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
        return self._payload


class _FakeYFinance:
    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        quote = _inputs()["symbols"]["AAPL"]["quote"]
        return dict(quote)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        return dict(_inputs()["symbols"]["AAPL"]["splits"])


class _FakeRisk:
    async def compute_ticker_risk_metrics(self, symbol: str, benchmark=None):
        entry = _inputs()["symbols"]["AAPL"]
        return {"regression": {"daily": entry["regression"]["daily"],
                               "weekly": None, "unavailable_reason": None},
                "benchmark": entry["benchmark"]}


class _FakeFred:
    api_key = "test"

    async def get_series_latest(self, series_id: str):
        return rates().get(series_id)


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.edgar = _FakeEdgar(fundamentals("AAPL"))
    app.state.yfinance = _FakeYFinance()
    app.state.risk = _FakeRisk()
    app.state.fred = _FakeFred()
    return TestClient(app)


def test_the_routes_serve_the_standard_envelope():
    with _client() as client:
        for path, family in (("cost-of-capital", "cost_of_capital"), ("dcf", "dcf")):
            response = client.get(f"/api/v1/ticker/AAPL/{path}")
            assert response.status_code == 200, response.text
            body = response.json()
            assert set(body) >= {"source", "data", "symbol", "family"}
            assert body["symbol"] == "AAPL"
            assert body["family"] == family
            assert body["source"] == "edgar"
            assert body["data"]["computed_at"]
            assert body["data"]["as_of_session"]
        # Le WACC est servi par les deux : seul, et embarqué dans le DCF.
        alone = client.get("/api/v1/ticker/AAPL/cost-of-capital").json()["data"]
        inside = client.get("/api/v1/ticker/AAPL/dcf").json()["data"]["cost_of_capital"]
        assert alone["wacc"]["value"] == inside["wacc"]["value"] is not None


def test_a_non_us_ticker_is_404_out_of_coverage_before_any_call():
    """AIXA.DE ne passe pas la regex `^[A-Z]{1,5}$` : la gate tombe AVANT tout
    réseau, exactement comme sur `/fundamentals/long` et `/quality`."""
    with _client() as client:
        for path in ("cost-of-capital", "dcf"):
            response = client.get(f"/api/v1/ticker/AIXA.DE/{path}")
            assert response.status_code == 404, path
            body = response.json()
            assert body["error"] == "out_of_coverage"
            assert body["symbol"] == "AIXA.DE"


def test_an_horizon_outside_the_two_conventions_is_422_before_any_call():
    with _client() as client:
        assert client.get("/api/v1/ticker/AAPL/dcf?horizon_years=7").status_code == 422
        assert client.get("/api/v1/ticker/AAPL/dcf?horizon_years=5").status_code == 200
        assert client.get("/api/v1/ticker/AAPL/dcf?horizon_years=10").status_code == 200


def test_an_out_of_bounds_premium_is_refused_by_the_schema():
    with _client() as client:
        assert client.get(
            "/api/v1/ticker/AAPL/cost-of-capital?equity_risk_premium=4.09"
        ).status_code == 422
        assert client.get(
            "/api/v1/ticker/AAPL/cost-of-capital?equity_risk_premium=0.0409"
        ).status_code == 200


def test_the_premium_override_reaches_the_payload_through_the_route():
    with _client() as client:
        body = client.get(
            "/api/v1/ticker/AAPL/cost-of-capital?equity_risk_premium=0.06"
        ).json()["data"]
        assert body["equity_risk_premium"]["value"] == 0.06
        assert body["equity_risk_premium"]["overridden"] is True
        assert body["equity_risk_premium"]["default_assumption"]["value"] == \
            dcf.EQUITY_RISK_PREMIUM["value"]


def test_the_beta_block_is_read_from_risk_metrics_never_recomputed():
    """Deux régressions du même titre divergeraient un jour sans qu'aucun test
    ne casse : le bêta vient de `/risk-metrics` et le payload le dit."""
    block = run(valuation.load_beta("AAPL", _FakeRisk()))
    daily = _inputs()["symbols"]["AAPL"]["regression"]["daily"]
    assert block["source"] == valuation.BETA_SOURCE
    assert block["retained"] == "blume"
    assert block["value"] == daily["beta_blume"]["value"]
    assert block["raw"] == daily["beta"]["value"]
    assert block["r_squared"] == daily["r_squared"]["value"]
    assert block["observations_required"] == 378


def test_a_risk_service_failure_nulls_the_beta_and_not_the_payload():
    class _Broken:
        async def compute_ticker_risk_metrics(self, symbol, benchmark=None):
            raise RuntimeError("source en panne")

    block = run(valuation.load_beta("AAPL", _Broken()))
    assert block["value"] is None
    assert block["reason"] == "risk_metrics_unavailable"


def test_fred_without_a_key_yields_no_rate_rather_than_a_wrong_one():
    class _NoKey:
        api_key = None

    assert run(valuation.load_rates("USD", _NoKey())) == {}
    assert run(valuation.load_rates("USD", None)) == {}


# --- R11-1b : le taux EUR, quotidien, à la Bundesbank -----------------------

_EUR_ID = f"{BUND_10Y_FLOW}/{BUND_9_10Y_YIELD_KEY}"


class _Bund:
    """Faux client Bundesbank : rend `history`, retient les bornes demandées."""

    def __init__(self, history=None, error: Exception | None = None):
        self.history = history
        self.error = error
        self.calls: list[tuple[date, date]] = []

    async def get_bund_9_10y_yield_history(self, start, end):
        self.calls.append((start, end))
        if self.error is not None:
            raise self.error
        return self.history


def test_the_eur_rate_is_the_last_session_of_a_seven_day_window():
    """La dernière séance de la fenêtre, avec SA date ; bornes par dates
    (piège 3 du client), J − 7 → J. Mesuré : 6 jours au plus entre deux
    séances depuis 2000, toujours à Noël (Phase 0 §9)."""
    bund = _Bund([(date(2026, 11, 13), 3.36), (date(2026, 11, 16), 3.38)])
    out = run(valuation.load_rates("EUR", None, bund, today=date(2026, 11, 16)))
    assert bund.calls == [(date(2026, 11, 9), date(2026, 11, 16))]
    assert out == {_EUR_ID: {"date": "2026-11-16", "value": 3.38}}
    served = dcf.risk_free_block("EUR", out)
    assert served["value"] == pytest.approx(0.0338)
    assert served["observation_date"] == "2026-11-16"
    assert served["frequency"] == "daily"


def test_the_eur_rate_does_not_need_a_fred_key():
    """La Bundesbank ne demande pas de clé : FRED absent n'éteint que les
    séries FRED (Moody's), pas le taux sans risque euro."""

    class _NoKey:
        api_key = None

    bund = _Bund([(date(2026, 11, 16), 3.38)])
    out = run(valuation.load_rates("EUR", _NoKey(), bund, today=date(2026, 11, 16)))
    assert list(out) == [_EUR_ID]


@pytest.mark.parametrize(
    "bund",
    [_Bund([]), _Bund(None), _Bund(error=RuntimeError("hôte muet")), None],
    ids=["fenetre_vide", "source_muette", "exception", "non_cablee"],
)
def test_a_silent_bundesbank_gives_null_never_the_monthly_average(bund):
    """Repli tranché en Phase 0 §8.1 : la moyenne mensuelle s'écarte de la
    séance du jour de 53 pb au p95, donc elle n'est PAS un repli. `null` et
    `rate_source_unavailable`, la règle du dollar quand FRED ne répond pas."""
    out = run(valuation.load_rates("EUR", None, bund, today=date(2026, 11, 16)))
    assert out == {}
    served = dcf.risk_free_block("EUR", out)
    assert served["value"] is None
    assert served["reason"] == "rate_source_unavailable"
    assert served["series_id"] == _EUR_ID


def test_a_usd_issuer_never_reads_the_bundesbank():
    bund = _Bund([(date(2026, 11, 16), 3.38)])
    run(valuation.load_rates("USD", None, bund, today=date(2026, 11, 16)))
    assert bund.calls == []


def test_the_session_date_needs_no_network_call():
    """La gate US garantit une cotation américaine : l'horloge de New York est
    la bonne, et le cache peut donc trancher AVANT le premier appel."""
    from datetime import date as _date

    assert isinstance(valuation.current_session(), _date)


@pytest.mark.parametrize(
    "instant, attendu",
    [
        # Thanksgiving, après 16:00 ET : le mesuré du 2026-11-27 (D50).
        ("2026-11-26T17:00:00-05:00", "2026-11-25"),
        # Le lendemain, demi-séance close à 13:00 ET.
        ("2026-11-27T12:59:00-05:00", "2026-11-25"),
        ("2026-11-27T13:00:00-05:00", "2026-11-27"),
        # Samedi, que l'horloge seule datait du samedi.
        ("2026-11-28T17:00:00-05:00", "2026-11-27"),
        # Séance ordinaire, de part et d'autre de la clôture.
        ("2026-11-24T15:59:00-05:00", "2026-11-23"),
        ("2026-11-24T16:00:00-05:00", "2026-11-24"),
        # Instant donné en UTC : la date se lit à New York, pas à Greenwich.
        ("2026-11-25T02:00:00+00:00", "2026-11-24"),
    ],
)
def test_the_reference_session_is_a_day_the_exchange_traded(instant, attendu):
    """D50 : la valeur est SERVIE (`as_of_session`) et affichée « séance de
    référence » ; un férié ou un samedi n'est pas une séance."""
    from datetime import datetime as _dt

    assert valuation.current_session(_dt.fromisoformat(instant)).isoformat() == attendu


def test_outside_the_calendar_bounds_the_clock_answers_and_says_so(caplog):
    from datetime import datetime as _dt

    instant = _dt.fromisoformat("2100-03-06T17:00:00-05:00")
    with caplog.at_level("WARNING", logger="app.services.valuation"):
        assert valuation.current_session(instant).isoformat() == "2100-03-06"
    assert "XNYS" in caplog.text


def test_math_module_is_not_needed_for_nan_handling():
    """`_f` neutralise les NaN : un NaN qui traverserait rendrait un WACC NaN,
    sérialisé en `NaN` non valide en JSON."""
    assert dcf._f(float("nan")) is None
    assert dcf._f("12.5") == 12.5
    assert dcf._f("douze") is None
    assert not math.isnan(dcf._f(1.0))


# ---------------------------------------------------------------------------
# 19. La devise de la CONCLUSION — la garde, et les DEUX refus qui la portent
#
# Mesure : `docs/phase0/devise-dcf.md` (M6). Décision : `docs/devise-dcf.md`
# (D1, D3, D5). Ce lot livre la GARDE, pas la conversion : aucun taux n'est lu,
# aucune division par cent n'est faite, les refus sont NOMMÉS.
# ---------------------------------------------------------------------------


def _cost_block_with_the_coverage_locks_lifted(symbol: str) -> dict[str, Any]:
    """Le cost block de `symbol` AVEC les deux verrous de couverture levés.

    C'est tout l'objet de la section. Aujourd'hui SAP est refusé deux fois —
    ratio ADR inconnu sur les actions, devise divergente sur la
    capitalisation — et le DCF s'arrête donc faute de WACC. Le jour où le
    dépôt lèvera le verrou ADR (c'est son but, cf. `non-us-coverage.md` §6),
    la capitalisation redeviendra disponible et `run_scenario` recevra un
    `value_per_share` en EUR, un `price` en USD et les divisera.

    Ce helper simule EXACTEMENT cette levée, et rien d'autre : le nombre
    d'actions est celui DÉPOSÉ dans la fixture (20-F SAP 2025,
    `AdjustedWeightedAverageShares` = 1 175 000 000, aucun split postérieur au
    dépôt), la capitalisation est `price × shares`, et le WACC est recalculé
    par `dcf.wacc` depuis les termes déjà servis. Aucun chiffre inventé.
    """
    block = json.loads(json.dumps(cost_block(symbol)))
    structure = block["capital_structure"]
    cap = structure["market_value_of_equity"]
    # Les deux verrous SONT là avant la levée — sinon ce test ne mesure rien.
    assert cap["reason"] == dcf.REASON_CURRENCY
    assert cap["shares"]["reason"] == dcf.REASON_ADR
    assert block["wacc"]["value"] is None

    series = qs_module._Series(fundamentals(symbol))
    point = series.point("shares_outstanding_diluted", block["fiscal_year"])
    filed_shares = float(point["value"])
    cap["shares"] = dcf.term(filed_shares, basis="diluted_weighted_average",
                             shares_as_filed=filed_shares, filed=point["filed"],
                             form=point["form"], split_factor_since_filing=1.0)
    cap["value"] = cap["price"] * filed_shares
    cap["status"] = "computed"
    cap["reason"] = None
    block["wacc"] = {
        **dcf.wacc(block["cost_of_equity"]["value"], block["cost_of_debt"]["value"],
                   block["tax_rate"]["value"], cap["value"],
                   structure["book_value_of_debt"]["value"]),
        "sensitivity": block["wacc"]["sensitivity"],
    }
    return block


def test_lifting_the_coverage_lock_does_not_turn_a_refusal_into_a_wrong_number():
    """LE test du lot. Il doit ROUGIR si quelqu'un retire la garde.

    Chemin RÉEL et complet : devise de cotation (USD) ≠ devise de publication
    (EUR), WACC **présent**, `price` et `shares` **présents**. Sans garde
    explicite, `margin_of_safety_pct` serait un `float` — un chiffre faux
    jusqu'à 15,81 % (écart maximal mesuré entre taux candidats sur un exercice,
    `docs/phase0/devise-dcf.md` M5.2) — et aucun autre test du dépôt ne
    casserait.

    `value_per_share` reste SERVI : il est juste, dans la devise de
    publication. Seule la comparaison au cours est refusée, et elle dit
    pourquoi.
    """
    out = dcf.build_dcf(_cost_block_with_the_coverage_locks_lifted("SAP"),
                        fundamentals("SAP"))

    # Le verrou est bien levé : le calcul n'est PAS arrêté par un `null` de WACC.
    assert out["cost_of_capital"]["wacc"]["value"] is not None
    assert out["reverse_dcf"]["implied_growth"]["value"] is not None

    assert out["currency"] == "EUR"
    assert out["value_per_share_currency"] == "EUR"

    for name, scenario in out["dcf_fcff"]["scenarios"].items():
        assert scenario["value_per_share"] is not None, name
        assert scenario["price"] == 213.66, name
        assert scenario["value_per_share_currency"] == "EUR", name
        assert scenario["price_currency"] == "USD", name
        # La garde : refus NOMMÉ, et pas un `null` obtenu par effet de bord.
        assert scenario["margin_of_safety_pct"] is None, name
        assert scenario["margin_of_safety_reason"] == dcf.REASON_CURRENCY, name


def test_the_margin_of_safety_is_served_when_the_two_currencies_agree():
    """Le témoin positif : la garde ne refuse QUE la divergence.

    AAPL cote et publie en USD, et la marge de sécurité est servie sans
    raison. Sans ce témoin, une garde qui refuserait tout passerait le test
    précédent.
    """
    out = dcf_block("AAPL")
    assert out["value_per_share_currency"] == "USD"
    for name, scenario in out["dcf_fcff"]["scenarios"].items():
        assert scenario["value_per_share_currency"] == "USD", name
        assert scenario["price_currency"] == "USD", name
        assert isinstance(scenario["margin_of_safety_pct"], float), name
        assert scenario["margin_of_safety_reason"] is None, name


def test_a_minor_unit_and_a_real_exchange_rate_are_TWO_distinct_refusals():
    """La distinction qui porte ce lot, et elle est MESURÉE.

    Sur le panel de 91 symboles de `docs/phase0/devise-dcf.md` (M1),
    **13 divergences sont des sous-unités** (`GBp`/`GBX` → `GBP`, `ZAc` →
    `ZAR`, `ILA` → `ILS` : un facteur **100**, constant et connu) et **34 sont
    de vrais écarts de change** (un taux daté et sourcé est requis). Les deux
    ne se réparent pas pareil, donc ils ne se nomment pas pareil : confondre
    un facteur de sous-unité avec un change est exactement la faute chiffrée
    par `docs/pence-total-return.md` (+50,8 % de rendement servi au lieu de
    +112,2 %).
    """
    assert dcf.REASON_MINOR_UNIT != dcf.REASON_CURRENCY

    # Même devise : aucune garde.
    assert dcf.currency_refusal("USD", "USD") is None
    assert dcf.currency_refusal("EUR", "EUR") is None

    # Sous-unité de LA devise de publication : un facteur 100, pas un taux.
    for minor, parent in total_return.MINOR_UNIT_PARENT.items():
        assert dcf.currency_refusal(minor, parent) == dcf.REASON_MINOR_UNIT, minor

    # Vrai écart de change : un taux daté est requis.
    assert dcf.currency_refusal("USD", "EUR") == dcf.REASON_CURRENCY
    assert dcf.currency_refusal("EUR", "USD") == dcf.REASON_CURRENCY
    # Une sous-unité d'une AUTRE devise est un change (plus une division par
    # cent) : le refus qui compte est celui du taux manquant.
    assert dcf.currency_refusal("GBp", "USD") == dcf.REASON_CURRENCY
    # Devise inconnue d'un côté : la comparaison n'est pas démontrée licite.
    assert dcf.currency_refusal(None, "EUR") == dcf.REASON_CURRENCY
    assert dcf.currency_refusal("USD", None) == dcf.REASON_CURRENCY
    # La casse est signifiante, comme dans `total_return` : `GBP` est la livre.
    assert dcf.currency_refusal("GBP", "GBP") is None


def test_the_absence_of_a_PRICE_outranks_the_currency_check():
    """Précédence, et c'est celle de `capital_structure`, pas une autre.

    Sans cours, il n'y a pas de devise de cotation à comparer : `market` non
    chargé rend `price` ET `quote_currency` à `None`. Servir là un refus de
    DEVISE nommerait un défaut d'unité là où il n'y a qu'une donnée
    manquante — et `capital_structure` tranche déjà dans ce sens (la branche
    `REASON_NO_PRICE` passe AVANT la comparaison des devises).
    """
    assumptions = {
        "base_revenue": 1_000.0,
        "revenue_growth": 0.05,
        "margin_after_tax": 0.20,
        "da_pct_of_revenue": 0.05,
        "capex_pct_of_revenue": 0.04,
        "terminal_growth": 0.02,
        "flow_definition": dcf.FLOW_EXCLUDING_WC,
    }
    served = dcf.run_scenario(assumptions, 10, 0.09, 0.0, 100.0, None,
                              value_currency="EUR", price_currency=None)
    assert served["value_per_share"] is not None
    assert served["margin_of_safety_pct"] is None
    assert served["margin_of_safety_reason"] == dcf.REASON_NO_PRICE
    # La devise de la conclusion reste dite, même sans cours à comparer.
    assert served["value_per_share_currency"] == "EUR"
    assert served["price_currency"] is None


def test_the_minor_unit_table_is_IMPORTED_and_never_recopied():
    """Une seule table pour un seul fait.

    `MINOR_UNIT_PARENT` vit dans `total_return.py`, à côté de l'ensemble des
    sous-unités, et son commentaire le dit : deux tables du même fait
    divergeraient au premier ajout. `dcf` l'importe donc — identité d'objet,
    pas égalité de contenu, parce qu'une copie égale aujourd'hui serait
    inégale demain.
    """
    assert dcf.MINOR_UNIT_PARENT is total_return.MINOR_UNIT_PARENT


def test_a_minor_unit_quote_names_its_own_refusal_through_run_scenario():
    """La raison de sous-unité traverse réellement `run_scenario`.

    Aucune fixture du dépôt ne publie en `GBP` — le périmètre DCF est
    américain (`_require_us_coverage`) — donc la garde est épinglée sur la
    fonction elle-même, avec des hypothèses complètes et un cours positif.
    """
    assumptions = {
        "base_revenue": 1_000.0,
        "revenue_growth": 0.05,
        "margin_after_tax": 0.20,
        "da_pct_of_revenue": 0.05,
        "capex_pct_of_revenue": 0.04,
        "terminal_growth": 0.02,
        "flow_definition": dcf.FLOW_EXCLUDING_WC,
    }
    served = dcf.run_scenario(assumptions, 10, 0.09, 0.0, 100.0, 50.0,
                              value_currency="GBP", price_currency="GBp")
    assert served["value_per_share"] is not None
    assert served["value"] == served["value_per_share"]
    assert served["margin_of_safety_pct"] is None
    assert served["margin_of_safety_reason"] == dcf.REASON_MINOR_UNIT
    assert served["value_per_share_currency"] == "GBP"
    assert served["price_currency"] == "GBp"

    # Et AUCUNE conversion n'est faite : la valeur par action est inchangée,
    # ni divisée ni multipliée par cent (D3 — ce lot livre la garde).
    same = dcf.run_scenario(assumptions, 10, 0.09, 0.0, 100.0, 50.0,
                            value_currency="GBP", price_currency="GBP")
    assert same["value_per_share"] == served["value_per_share"]
    assert same["margin_of_safety_reason"] is None
    assert same["margin_of_safety_pct"] is not None


def test_both_callers_of_run_scenario_pass_the_two_currencies():
    """Un seul des deux appelants corrigé serait pire que rien.

    `run_scenario` est appelé à DEUX endroits — la grille de sensibilité et le
    DCF direct. Les deux devises sont donc des paramètres **nommés et
    obligatoires** : un appelant qui les oublierait lèverait `TypeError` au
    lieu de retomber en silence sur « les devises concordent ».
    """
    import inspect

    for fn in (dcf.run_scenario, dcf.sensitivity_grid):
        params = inspect.signature(fn).parameters
        for name in ("value_currency", "price_currency"):
            assert name in params, (fn.__name__, name)
            assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, name
            assert params[name].default is inspect.Parameter.empty, name

    with pytest.raises(TypeError):
        dcf.run_scenario({}, 10, 0.09, 0.0, 100.0, 50.0)

    # La grille hérite de la même garde : ses cellules refusent aussi.
    out = dcf.build_dcf(_cost_block_with_the_coverage_locks_lifted("SAP"),
                        fundamentals("SAP"))
    cells = out["reverse_dcf"]["sensitivity"]["cells"]
    assert any(cell["value_per_share"] is not None for cell in cells)


def test_the_conclusion_currency_survives_the_base_filter_of_build_dcf():
    """Le piège de ce champ : le filtre `base` ne recopie que des clés NOMMÉES.

    Un champ de devise absent de cette liste ne serait jamais servi par
    `/dcf`, en silence — et une valeur par action sans sa devise est
    inutilisable, exactement la classe de défaut de « la capitalisation servie
    sans unité », déjà payée deux fois dans ce dépôt.
    """
    block = cost_block("SAP")
    assert block["value_per_share_currency"] == "EUR"
    # Servi sur le payload COMPLET…
    assert dcf_block("AAPL")["value_per_share_currency"] == "USD"
    # … et sur chacun des chemins de refus précoce de `build_dcf`.
    assert dcf_block("JPM")["value_per_share_currency"] is not None
    no_year = dcf.build_dcf({**block, "fiscal_year": None}, fundamentals("SAP"))
    assert no_year["reason"] == "no_fiscal_year_with_net_income"
    assert no_year["value_per_share_currency"] == "EUR"


# ---------------------------------------------------------------------------
# 19. L'ÉCART ROIC − WACC — la case « Qualité › ROIC contre WACC »
#
# Ce bloc sert la soustraction la plus tentante à commenter du terminal, et
# chaque test d'ici garde une exigence qui, cassée, rendrait le chiffre
# PLAUSIBLE ET FAUX :
#
#   - la soustraction de deux grandeurs qui n'écrêtent pas le même taux
#     d'impôt (le NOPAT du ROIC et le bouclier fiscal du WACC) ;
#   - la soustraction de deux exercices différents ;
#   - un écart servi en « pourcentage » alors que c'est une différence de deux
#     taux, donc des POINTS ;
#   - un refus qui ne dit pas LAQUELLE des deux jambes manque ;
#   - un mot de verdict sur le signe.
# ---------------------------------------------------------------------------

VC_MEASUREMENT_DOC = "docs/phase0/roic-wacc-spread.md"
VC_DECISION_DOC = "docs/roic-wacc-spread.md"
VC_PROBE = "scripts/measure_roic_wacc_spread.py"


def _route_description(suffix: str) -> str:
    """La description d'une route telle que l'OpenAPI RÉELLE la sert.

    Même motif que `_route_working_capital_description` : le texte que
    l'appelant HTTP reçoit, et non une relecture du source.
    """
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        if not path.endswith(suffix):
            continue
        for operation in methods.values():
            return operation.get("description", "")
    raise AssertionError(f"aucune route ne termine par {suffix}")


def spread(symbol: str) -> dict[str, Any]:
    """Le bloc tel qu'il est SERVI par `/cost-of-capital`, pas recalculé."""
    return cost_block(symbol)["value_creation_spread"]


def test_the_spread_is_SERVED_by_cost_of_capital_and_IS_the_difference():
    """L'écart existe, et c'est LITTÉRALEMENT `roic − wacc`.

    Le test ne relit pas une étiquette : il refait la soustraction depuis les
    deux valeurs que le MÊME payload sert à côté. Si un chemin de code servait
    un écart calculé sur d'autres jambes que celles affichées, l'égalité
    tomberait.
    """
    for symbol in ("AAPL", "EOG"):
        s = spread(symbol)
        assert s["status"] == "computed", (symbol, s["reason"])
        assert s["value"] == pytest.approx(s["roic"]["value"] - s["wacc"], rel=REL)
        # Et la jambe WACC est bien celle du payload, pas une autre.
        assert s["wacc"] == cost_block(symbol)["wacc"]["value"]


def test_the_served_ROIC_is_the_ONE_of_the_quality_endpoint_to_the_LAST_DIGIT():
    """**La seule chose qui autorise cette case.**

    L'écart est servi par `/cost-of-capital` et le ROIC est affiché par
    `/quality`. Si les deux chiffres divergeaient d'un bit, l'écran servirait
    une soustraction que le lecteur ne pourrait pas refaire sur les deux
    nombres qu'il voit — la pire des deux fautes possibles, parce qu'elle est
    invisible.
    """
    for symbol in ("AAPL", "EOG", "SAP"):
        served = compute_quality(fundamentals(symbol))["years"][0]
        block = cost_block(symbol)
        assert served["fiscal_year"] == block["fiscal_year"], symbol
        assert block["value_creation_spread"]["roic"]["value"] == served["roic"]["value"], symbol


def test_the_tax_rate_is_IDENTICAL_on_BOTH_LEGS_to_the_last_digit():
    """La commensurabilité est STRUCTURELLE, et ce test la verrouille.

    Le NOPAT du ROIC et le bouclier fiscal du WACC écrêtent le même taux
    effectif aux mêmes bornes, parce que `effective_tax_rate` refait le calcul
    de la ligne `roic` — mêmes constantes IMPORTÉES, même refus sur un résultat
    avant impôt négatif. Le jour où l'un des deux prendrait un taux légal ou
    une autre borne, l'écart deviendrait la différence de deux NOPAT
    différents, et rien ne le dirait. Ce test casserait d'abord.
    """
    seen = 0
    for symbol in sorted(PATHS):
        series = qs_module._Series(fundamentals(symbol))
        year = cost_block(symbol)["fiscal_year"]
        if year is None:
            continue
        classified = (series.has_any("assets_current")
                      or series.has_any("liabilities_current"))
        leg_roic = qs_module.roic(series, year, classified)["tax_rate_applied"]
        leg_wacc = dcf.effective_tax_rate(series, year)["applied"]
        if leg_roic is None or leg_wacc is None:
            continue
        assert leg_roic == leg_wacc, symbol
        assert TAX_RATE_FLOOR <= leg_roic <= TAX_RATE_CAP, symbol
        seen += 1
    assert seen >= 3, "la commensurabilité n'est plus mesurée sur rien"


def test_the_spread_carries_its_UNIT_and_it_is_POINTS_not_PERCENT():
    """Un écart de deux taux est en POINTS DE POURCENTAGE, jamais en pourcentage.

    C'est exactement la classe de défaut du taux de rotation (#146) et de la
    capitalisation en sous-unité. La valeur reste une FRACTION — même base que
    `roic` et `wacc`, pour que la soustraction se refasse à l'œil — et c'est
    `unit` qui dit que cette fraction exprime des points, comme
    `gaps_in_points` du DCF inversé.
    """
    s = spread("AAPL")
    assert s["unit"] == dcf.VALUE_CREATION_UNIT == "percentage_points"
    assert "point" in s["unit_basis"].lower()
    # La fraction, pas le pourcentage : un écart de 77 points sort à ~0,77.
    assert abs(s["value"]) < 10.0
    # Et l'unité est servie MÊME SUR LES REFUS : un appelant qui range un
    # `null` doit savoir dans quelle unité le trou se trouve.
    assert spread("RIO")["unit"] == "percentage_points"
    assert spread("JPM")["unit"] == "percentage_points"


def test_the_THREE_refusals_are_DISJOINT_and_each_one_is_REACHABLE():
    """Trois absences de nature différente ; les confondre enverrait chercher
    la panne au mauvais endroit.

    `roic_unavailable` : la jambe mesurée manque. `wacc_unavailable` : la jambe
    modélisée manque. `fiscal_year_mismatch` : les deux existent mais ne
    portent pas sur le même exercice. Une raison inatteignable est du code mort
    qui se lit comme une garantie — le test exige donc les trois chemins.
    """
    assert len({dcf.REASON_NO_ROIC, dcf.REASON_NO_WACC,
                dcf.REASON_FISCAL_YEAR_MISMATCH}) == 3

    # 1. La jambe WACC manque : RIO n'a pas de capitalisation (ratio ADR).
    rio = spread("RIO")
    assert rio["value"] is None
    assert rio["reason"] == dcf.REASON_NO_WACC
    assert rio["missing_legs"] == ["wacc"]
    assert rio["roic"]["value"] is not None

    # 2. La jambe ROIC manque, le WACC est là.
    series = qs_module._Series(fundamentals("AAPL"))
    year = cost_block("AAPL")["fiscal_year"]
    no_roic = dcf.value_creation_spread(
        series, year, True, 0.09,
        roic_block={"value": None, "status": "missing_inputs",
                    "reason": "current_debt_not_reported"},
    )
    assert no_roic["reason"] == dcf.REASON_NO_ROIC
    assert no_roic["missing_legs"] == ["roic"]

    # 3. Les deux exercices divergent : le refus de comparabilité.
    mismatch = dcf.value_creation_spread(series, year, True, 0.09, roic_year=year - 1)
    assert mismatch["value"] is None
    assert mismatch["reason"] == dcf.REASON_FISCAL_YEAR_MISMATCH
    assert mismatch["missing_legs"] == []
    assert mismatch["fiscal_year"] == year
    assert mismatch["roic_fiscal_year"] == year - 1

    # Et jamais deux raisons à la fois sur un même bloc.
    for block in (rio, no_roic, mismatch, spread("AAPL"), spread("JPM")):
        named = {block["reason"]} & {dcf.REASON_NO_ROIC, dcf.REASON_NO_WACC,
                                     dcf.REASON_FISCAL_YEAR_MISMATCH}
        assert len(named) <= 1


def test_the_DATA_ABSENCE_outranks_the_mismatch_and_the_PRECEDENCE_is_SERVED():
    """La précédence des refus, SERVIE comme un champ — la leçon de #147.

    Quand une jambe manque ET que les exercices divergent, c'est l'absence qui
    est servie : dire « mismatch » laisserait croire qu'aligner les exercices
    ferait apparaître l'écart, alors qu'il n'y a rien à aligner. Et la règle
    elle-même est dans le payload, parce que rien ne la disait.
    """
    series = qs_module._Series(fundamentals("AAPL"))
    year = cost_block("AAPL")["fiscal_year"]
    both = dcf.value_creation_spread(
        series, year, True, None, roic_year=year - 1,
        roic_block={"value": None, "status": "missing_inputs", "reason": "x"},
    )
    assert both["reason"] in (dcf.REASON_NO_ROIC, dcf.REASON_NO_WACC)
    assert both["reason"] != dcf.REASON_FISCAL_YEAR_MISMATCH
    # Les DEUX jambes manquantes sont nommées : rien n'est perdu quand la
    # précédence n'en sert qu'une seule comme `reason`.
    assert both["missing_legs"] == ["roic", "wacc"]
    assert both["reason_precedence"] == dcf.VALUE_CREATION_REASON_PRECEDENCE
    # Servie même au chemin heureux : la règle ne dépend pas du résultat.
    assert spread("AAPL")["reason_precedence"] == dcf.VALUE_CREATION_REASON_PRECEDENCE


def test_an_unclassified_balance_sheet_refuses_the_spread_on_BOTH_SIDES():
    """JPM : `not_applicable` de part et d'autre, même constante, même raison.

    C'est la garde qui fait que les deux endpoints refusent AUX MÊMES
    ENDROITS. Si `/quality` servait un ROIC là où `/cost-of-capital` sort
    `not_applicable`, l'écart serait un nombre moins un trou.
    """
    jpm = spread("JPM")
    assert jpm["status"] == NOT_APPLICABLE
    assert jpm["reason"] == UNCLASSIFIED == dcf.REASON_UNCLASSIFIED
    assert jpm["value"] is None
    served = compute_quality(fundamentals("JPM"))["years"][0]["roic"]
    assert served["status"] == NOT_APPLICABLE
    assert served["reason"] == jpm["reason"]
    # Et le refus voyage jusqu'au payload `/dcf`, que le front est seul à lire.
    assert dcf_block("JPM")["cost_of_capital"]["value_creation_spread"]["reason"] == (
        jpm["reason"]
    )


def test_the_sensitivity_moves_the_WACC_LEG_ONLY_and_the_ROIC_STAYS_PUT():
    """Toute valeur dérivée de la prime sort avec sa sensibilité à ±1 point.

    Et le fait qui compte pour le lecteur : **la totalité de cette sensibilité
    vit dans la jambe WACC.** Le ROIC est un rendement lu dans des comptes
    clos, il ne bouge pas d'un bit quand la prime bouge — donc l'écart se
    déplace exactement de l'opposé du WACC.
    """
    s = spread("AAPL")
    sens = s["sensitivity"]
    assert sens["step_pp"] == dcf.SENSITIVITY_STEP_PP == 1.0
    assert sens["axis"] == "equity_risk_premium"
    assert sens["roic_invariant_to_premium"] is True
    served = cost_block("AAPL")["wacc"]["sensitivity"]
    for sign in ("minus", "plus"):
        cell = sens[f"equity_risk_premium_{sign}_1pp"]
        assert cell["wacc"] == served[f"equity_risk_premium_{sign}_1pp"]
        assert cell["value"] == pytest.approx(s["roic"]["value"] - cell["wacc"], rel=REL)
        assert cell["roic"] == s["roic"]["value"]
    # Une prime PLUS élevée fait un WACC plus élevé, donc un écart plus BAS.
    assert (sens["equity_risk_premium_plus_1pp"]["value"]
            < s["value"]
            < sens["equity_risk_premium_minus_1pp"]["value"])
    # Sans sensibilité servie, les cellules sont `null` — jamais inventées.
    blind = dcf.value_creation_spread(
        qs_module._Series(fundamentals("AAPL")),
        cost_block("AAPL")["fiscal_year"], True, 0.09, wacc_sensitivity=None,
    )
    assert blind["sensitivity"]["equity_risk_premium_plus_1pp"]["wacc"] is None
    assert blind["sensitivity"]["equity_risk_premium_plus_1pp"]["value"] is None


def test_the_TWO_BASES_are_NAMED_IN_THE_PAYLOAD_not_in_a_footnote():
    """L'asymétrie résiduelle est ÉTIQUETÉE, pas corrigée — arbitrage A1.

    Le ROIC rapporte un NOPAT à un capital investi COMPTABLE de clôture, le
    WACC pondère des fonds propres à la VALEUR DE MARCHÉ ; le ROIC est un
    rendement d'exercice ÉCOULÉ, le WACC un coût SPOT. C'est la convention
    praticienne et elle doit être dans le payload : un lecteur qui ne la
    connaît pas ne peut pas la déduire du nombre.
    """
    bases = spread("AAPL")["bases"]
    assert bases["roic"]["capital_base"] == "book_value_closing_balances"
    assert bases["wacc"]["equity_weight_base"] == "market_value"
    assert bases["wacc"]["debt_weight_base"] == "book_value"
    assert bases["roic"]["time_basis"] == "trailing_fiscal_year"
    assert bases["wacc"]["time_basis"] == "spot"
    assert bases["asymmetry_handling"] == "labeled_not_corrected"
    assert bases["shared"]["fiscal_year"] == cost_block("AAPL")["fiscal_year"]
    assert bases["shared"]["currency"] == cost_block("AAPL")["currency"]
    # Les bases sont nommées MÊME QUAND L'ÉCART EST REFUSÉ : c'est ce qui dit
    # au lecteur ce qu'il aurait comparé.
    assert spread("RIO")["bases"]["wacc"]["time_basis"] == "spot"


def test_the_spread_payload_carries_NO_VERDICT_WORD():
    """Un écart positif est le chiffre le plus tentant à commenter du terminal.

    Interdiction absolue : la position par rapport à zéro porte le signe, le
    vocabulaire ne porte rien. Recherche par FRONTIÈRE DE MOT, comme
    `check-valuation.mjs`.
    """
    forbidden = (
        "crée de la valeur", "création de valeur", "détruit", "destruction",
        "avantage durable", "rentable", "rentabilité",
        "verdict", "recommand", "conseill", "acheter", "vendre", "attractif",
        "opportunité", "surperform", "sous-perform", "bon", "mauvais",
        "excellent", "sain", "risqué", "idéal", "devrait", "severity",
    )
    texts = [json.dumps(spread(s), ensure_ascii=False) for s in sorted(PATHS)]
    texts += [dcf.VALUE_CREATION_NOTE, dcf.value_creation_spread.__doc__]
    body = "\n".join(texts)
    for word in forbidden:
        assert not re.search(rf"(^|[^\w]){re.escape(word)}", body, re.IGNORECASE), word


def test_the_shape_version_is_BUMPED_because_the_payload_shape_CHANGED():
    """`value_creation_spread` apparaît dans `/cost-of-capital` et `/dcf`.

    Sans bump, un payload déjà chaud servirait pendant les 15 minutes du TTL
    une réponse SANS le bloc, indistinguable d'un émetteur sans écart. Et le
    numéro n'est pas un compteur local à une branche : `v4` était la valeur de
    `main` ET des quatre autres branches ouvertes le 2026-10-04.

    `v6` (D34-1) : la forme ne change pas, le CONTENU si — un WACC servi
    `computed` à poids de dette nul sur une dette inconnue devient `null`.
    Sans bump, l'ancien chiffre resterait servi 15 minutes après le
    déploiement, indistinguable du nouveau.

    `v7` (D224) : la dette change de poste et un coût de la dette au-dessus de
    50 % devient `null` avec sa raison.

    `v8` (D226) : l'exercice d'une clôture du 1er au 7 janvier change.
    `v9` (D224-2) : la part courante sort de la dette à long terme.
    """
    assert dcf.DCF_SHAPE_VERSION == "v9"
    assert cost_block("AAPL")["shape_version"] == "v9"
    assert dcf_block("AAPL")["shape_version"] == "v9"


def test_every_roic_wacc_spread_figure_SERVED_has_its_MEASUREMENT():
    """Règle 2, dans la FORME de son prédécesseur et sans liste à maintenir.

    Tout pourcentage à la française servi dans un texte du lot « écart ROIC −
    WACC » doit se retrouver LITTÉRALEMENT dans le document de mesure. La route
    `/dcf` est précisément celle qui servait 14 pourcentages dont 3 sans aucune
    mesure : ajouter un chiffre ici sans le mesurer casse ce test.
    """
    assert (REPO_ROOT / VC_MEASUREMENT_DOC).exists(), VC_MEASUREMENT_DOC
    assert (REPO_ROOT / VC_DECISION_DOC).exists(), VC_DECISION_DOC
    assert (REPO_ROOT / VC_PROBE).exists(), VC_PROBE
    measurement = (REPO_ROOT / VC_MEASUREMENT_DOC).read_text(encoding="utf-8")

    served = {
        "dcf.VALUE_CREATION_NOTE": dcf.VALUE_CREATION_NOTE,
        "note servie dans le payload": spread("AAPL")["note"],
        "paragraphe du module dcf": _wc_paragraph(
            dcf.__doc__, "L'ÉCART ROIC MOINS WACC", "Précision numérique"
        ),
        "description de la route /cost-of-capital": _route_description("/cost-of-capital"),
        "docstring de value_creation_spread": dcf.value_creation_spread.__doc__,
    }
    for where, text in served.items():
        figures = set(FR_PERCENT.findall(text))
        assert figures, f"{where} ne sert plus aucun chiffre — vérifier ce test"
        for figure in sorted(figures):
            assert figure in measurement, (
                f"{figure} est servi dans {where} mais absent de "
                f"{VC_MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )
        assert VC_MEASUREMENT_DOC in text, (
            f"{where} sert des chiffres sans nommer le document qui les mesure"
        )


def test_the_spread_travels_to_the_TWO_routes_the_front_and_the_agent_read():
    """Le front n'appelle QUE `/dcf` (la famille `COST_OF_CAPITAL` est déclarée
    dans `front/src/lib/api.js` et jamais appelée seule).

    Un champ ajouté au bloc du coût du capital et perdu en route par `/dcf`
    serait donc invisible à l'écran tout en passant tous les tests de service.
    """
    with _client() as client:
        alone = client.get("/api/v1/ticker/AAPL/cost-of-capital").json()["data"]
        inside = client.get("/api/v1/ticker/AAPL/dcf").json()["data"]["cost_of_capital"]
        for payload in (alone, inside):
            s = payload["value_creation_spread"]
            assert s["status"] == "computed", s["reason"]
            assert s["value"] == pytest.approx(
                s["roic"]["value"] - payload["wacc"]["value"], rel=REL
            )
            assert s["unit"] == "percentage_points"
        assert alone["value_creation_spread"]["value"] == (
            inside["value_creation_spread"]["value"]
        )
