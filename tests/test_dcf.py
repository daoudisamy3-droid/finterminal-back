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
from app.services import dcf, valuation, xbrl_facts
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


@lru_cache(maxsize=None)
def dcf_block(symbol: str, horizon: int = 10, include_wc: bool = False) -> dict[str, Any]:
    return dcf.build_dcf(
        cost_block(symbol), fundamentals(symbol), horizon_years=horizon,
        include_working_capital=include_wc,
    )


@lru_cache(maxsize=None)
def wc_fundamentals(name: str) -> dict[str, Any]:
    """Fixtures qui ne servent QUE le ΔBFR — pas de cours, donc pas de payload.

    `CAT` protège une décision de ce chantier-ci : un industriel dont le
    déplacement du flux (−20,9 %) est cinq fois celui d'Apple, sur des
    montants recopiés du 10-K. Il n'entre pas dans `PATHS` parce qu'il n'a pas
    de cotation figée, et qu'une entrée sans cours ferait échouer les tests
    paramétrés sur le panel.
    """
    facts = json.loads((ROOT / f"{name}.json").read_text(encoding="utf-8"))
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
    SAP prend la série allemande, et aucun des deux n'emprunte à l'autre."""
    assert cost_block("AAPL")["risk_free_rate"]["series_id"] == "DGS10"
    assert cost_block("SAP")["risk_free_rate"]["series_id"] == "IRLTLT01DEM156N"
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
    # formule : 9,49 % sur un cours de 337 $ et un taux 10 ans de 5,01 %.
    assert block["wacc"]["value"] == pytest.approx(0.0949, abs=5e-5)


def test_a_debt_free_issuer_gets_a_wacc_equal_to_its_cost_of_equity():
    """Dette nulle n'est pas une panne : le poids de la dette est nul et le
    WACC vaut le coût des fonds propres. C'est ce que dit le bilan."""
    out = dcf.wacc(0.09, None, None, equity_value=1000.0, debt_value=0.0)
    assert out["value"] == pytest.approx(0.09, rel=REL)
    assert out["weight_debt"] == 0.0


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
    flux de −10,6 % en médiane ne peut pas rester `null`.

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

    # La note ne décrit plus un biais hypothétique : elle dit ce qui a été
    # mesuré et pourquoi le défaut est ce qu'il est.
    note = dcf_block("AAPL")["free_cash_flow"]["note"]
    assert "49,4 %" in note and "−10,6 %" in note
    assert "include_working_capital" in note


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
            text = json.dumps(dcf_block(symbol, 10, include),
                              ensure_ascii=False, default=str)
            hits = {r for r in (dcf.REASON_WC_NOT_IN_FLOW, dcf.REASON_WC_UNAVAILABLE)
                    if r in text}
            assert len(hits) <= 1, (symbol, include, sorted(hits))
            seen |= hits
    assert seen == {dcf.REASON_WC_NOT_IN_FLOW, dcf.REASON_WC_UNAVAILABLE}
    # Et le chemin de chacune, nommé : AAPL a ses trois jambes (décision),
    # SAP n'a pas son stock (donnée).
    assert dcf_block("AAPL")["free_cash_flow"]["components"][
        "working_capital_reason"] == dcf.REASON_WC_NOT_IN_FLOW
    assert dcf_block("SAP")["free_cash_flow"]["components"][
        "working_capital_reason"] == dcf.REASON_WC_UNAVAILABLE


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
    assert "défaut `false`" in (tool.description or "")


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

    assert coverage["years_total"] == len(years)
    assert coverage["years_available"] == [y for y in years if computable(y)]
    assert coverage["years_missing"] == [y for y in years if not computable(y)]
    assert not set(coverage["years_available"]) & set(coverage["years_missing"])
    assert len(coverage["years_available"]) + len(coverage["years_missing"]) == len(years)
    # Mesuré sur la fixture : aucune des trois jambes n'est taguée en 2007,
    # donc 2007 ET 2008 sortent — un ΔBFR se prend sur DEUX exercices.
    assert coverage["years_missing"] == [2007, 2008]
    assert all(series_aapl.value(leg, 2007) is None for leg in dcf.WC_LEGS)
    assert coverage["years_available"] == list(range(2009, 2026))

    # EOG : la chaîne 5 ans tient, la chaîne 10 ans NON, et la réponse le dit
    # au lieu de servir un CAGR dont une borne change de définition.
    eog = dcf_block("EOG")["free_cash_flow"]["history"]["working_capital_coverage"]
    assert eog["chain"]["complete_3y"] is True
    assert eog["chain"]["complete_5y"] is True
    assert eog["chain"]["complete_10y"] is False
    assert eog["years_available"] == list(range(2017, 2026))
    assert set(eog["chain"]) == {f"complete_{h}y" for h in dcf.HISTORY_HORIZONS_YEARS}


REPO_ROOT = Path(__file__).resolve().parent.parent

# Les quatre pourcentages servis dans la note, la route et l'outil MCP, et le
# document que ces trois textes nomment comme leur source.
WC_SERVED_FIGURES = ("−10,6 %", "49,4 %", "24,0 %", "51,9 %")
WC_MEASUREMENT_DOCS = (
    "docs/phase0/working-capital-and-currency.md",
    "docs/working-capital-and-currency.md",
)


def test_the_working_capital_percentages_have_NO_measurement_in_the_repo_yet():
    """Ce test VERROUILLE UNE ABSENCE, et il doit casser le jour où elle est
    comblée — même forme que la 1re écriture du test d'`accounts_payable`.

    Fait mesuré le 2026-10-04 : la note, la description de la route et celle de
    l'outil MCP servent quatre pourcentages (déplacement médian du flux,
    couverture, part du panel qui change de conclusion, chaîne sur dix
    exercices) et nomment un document comme leur source. **Ce document n'existe
    pas**, et aucun script, note ou fixture du dépôt ne reproduit ces nombres.
    Quatre pourcentages dans la description d'une API publique sans mesure
    reproductible, c'est précisément la donnée inventée que le dépôt interdit.

    Ce test ne les supprime pas et n'en propose pas d'autres — il épingle
    l'écart, pour qu'il ne puisse pas être oublié. Quand la sonde décrite dans
    `docs/working-capital-mesure-absente.md` aura été passée et son résultat
    écrit, ce test tombera : il faudra alors le réécrire en l'inverse, et
    REMPLACER les quatre nombres par ceux qu'elle rend.
    """
    note = dcf.WORKING_CAPITAL_NOTE
    for figure in ("−10,6 %", "49,4 %"):
        assert figure in note, figure
    for path in WC_MEASUREMENT_DOCS:
        assert path in dcf.__doc__, path
        assert not (REPO_ROOT / path).exists(), (
            f"{path} existe maintenant : la mesure a été faite. Réécrire ce "
            "test à l'endroit et confronter les quatre pourcentages servis à "
            "ce qu'elle rend."
        )
    # Et personne d'autre dans le dépôt ne les reproduit.
    assert (REPO_ROOT / "docs" / "working-capital-mesure-absente.md").exists(), (
        "l'écart doit rester écrit quelque part de lisible"
    )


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
    # Valeur figée au 2026-09-18 : 18,5 % par an sur dix ans.
    assert growth == pytest.approx(0.1851, abs=5e-4)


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
    chiffre unique y serait trompeur."""
    values = [c["implied_growth"]
              for c in dcf_block("AAPL")["reverse_dcf"]["sensitivity"]["cells"]]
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


def test_the_session_date_needs_no_network_call():
    """La gate US garantit une cotation américaine : l'horloge de New York est
    la bonne, et le cache peut donc trancher AVANT le premier appel."""
    from datetime import date as _date

    assert isinstance(valuation.current_session(), _date)


def test_math_module_is_not_needed_for_nan_handling():
    """`_f` neutralise les NaN : un NaN qui traverserait rendrait un WACC NaN,
    sérialisé en `NaN` non valide en JSON."""
    assert dcf._f(float("nan")) is None
    assert dcf._f("12.5") == 12.5
    assert dcf._f("douze") is None
    assert not math.isnan(dcf._f(1.0))
