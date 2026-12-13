"""Dette D166 : un nombre d'actions de clôture arrêté avant le dernier exercice.

Mesure : `docs/phase0/actions-cloture-arretees-passe.md`. `BSX` n'en dépose plus
depuis 2019 sous un tag lisible ; sa moyenne diluée 2025 est à 0,7 % de la page
de garde du même 10-K. La page de garde confirme, elle n'est jamais servie.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.services import quality_scores, relative_value
from app.services import relative_valuation as rv
from app.services.xbrl_facts import extract_fundamentals

FIXTURES = Path(__file__).parent / "fixtures" / "xbrl"
REASON = "period_end_share_count_stopped_and_diluted_count_confirmed"


def _facts(last_closing: int = 2021, cover: tuple[float, ...] = (990,), diluted: float = 1010,
           form: str = "10-K", far_years: int = 0, first: int = 2016) -> dict[str, Any]:
    def rows(years, value, duration):
        return [{"end": f"{y}-12-31", "filed": f"{y + 1}-02-15", "accn": str(y), "form": form,
                 "val": value(y), **({"start": f"{y}-01-01"} if duration else {})} for y in years]
    years = range(first, 2026)
    return {"entityName": "X", "cik": 1, "facts": {
        "us-gaap": {
            "NetIncomeLoss": {"units": {"USD": rows(years, lambda y: 5, True)}},
            "CommonStockSharesOutstanding": {"units": {"shares": rows(
                range(first, last_closing + 1), lambda y: 500 if y < first + far_years else 1000, False)}},
            "WeightedAverageNumberOfDilutedSharesOutstanding": {
                "units": {"shares": rows(years, lambda y: diluted, True)}}},
        "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
            {"end": "2026-01-31", "filed": "2026-02-15", "accn": "2025", "form": form, "val": c}
            for c in cover]}}}}}


def _confirmed(facts: dict[str, Any]) -> dict[str, Any] | None:
    return extract_fundamentals(facts)["coverage"]["stopped_shares_check"]["confirmed"]


def _concept(facts: dict[str, Any]) -> tuple[str, str | None]:
    return rv.share_count_concept(quality_scores._Series(extract_fundamentals(facts)))


def _market(close: str) -> dict[str, Any]:
    return {"status": "loaded", "quote_currency": "USD", "closes": [(date(2026, 12, 11), Decimal(close))],
            "splits": [], "source": "yfinance"}


def test_bsx_falls_back_on_the_diluted_count_and_the_cover_page_is_only_named():
    data = extract_fundamentals(json.loads((FIXTURES / "BSX.json").read_text(encoding="utf-8")))
    proof = data["coverage"]["stopped_shares_check"]["confirmed"]
    assert (proof["year"], proof["last_period_end_year"]) == (2025, 2019)
    assert proof["cover_page"] == 1_483_885_456 and proof["diluted"] == 1_494_500_000
    assert (proof["common_years"], proof["common_years_near"]) == (10, 10)
    # La série de clôture n'est ni complétée ni remplacée.
    assert max(r["year"] for r in data["concepts"]["shares_outstanding_end"]["series"]) == 2019
    bands = rv.compute_valuation_bands(data, _market("100"), until=date(2026, 12, 11))
    assert bands["market_value_share_basis"] == rv.SHARES_DILUTED
    assert bands["market_value_share_basis_reason"] == REASON
    spot = bands["current"]["market_value_of_equity"]
    assert (spot["shares"], spot["value"]) == (1_494_500_000.0, 149_450_000_000.0)
    assert rv.current_multiples(data, _market("100"), until=date(2026, 12, 11))["pe"] is not None


def test_a_stopped_count_confirmed_twice_falls_back():
    assert _concept(_facts()) == (rv.SHARES_DILUTED, REASON)


@pytest.mark.parametrize("change", [
    {"cover": (1200,)},             # la page de garde contredit la moyenne diluée
    {"cover": (990, 40)},           # deux classes : pas de témoin
    {"cover": ()},                  # pas de page de garde
    {"far_years": 1},               # 5 exercices communs sur 6 : 83 %
    {"last_closing": 2021, "first": 2020},  # deux exercices communs seulement
    {"form": "20-F"},               # déposant étranger : rapport ADR inconnu
])
def test_without_both_proofs_the_basis_does_not_change(change):
    facts = _facts(**change)
    assert _confirmed(facts) is None
    assert _concept(facts)[1] != REASON


def test_a_current_count_is_never_replaced():
    assert _confirmed(_facts(last_closing=2025)) is None
    assert _concept(_facts(last_closing=2025)) == (rv.SHARES_END, None)


def test_the_other_fallbacks_keep_their_own_reason():
    short = _facts(last_closing=2019)  # 4 exercices sur 10
    assert _concept(short) == (rv.SHARES_DILUTED, "period_end_share_count_covers_fewer_than_half_the_years")


def test_a_warm_entry_without_the_check_changes_nothing():
    data = extract_fundamentals(_facts())
    del data["coverage"]["stopped_shares_check"]
    assert rv.share_count_concept(quality_scores._Series(data)) == (rv.SHARES_END, None)


def test_the_cache_versions_moved():
    assert int(relative_value.RELATIVE_VALUATION_CACHE_VERSION[1:]) >= 10
    assert int(relative_value.PEERS_CACHE_VERSION[1:]) >= 9
