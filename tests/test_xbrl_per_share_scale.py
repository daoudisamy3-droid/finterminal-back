"""Dette D12 : un BPA déposé en cents sous l'unité `USD/shares`.

Mesure : `docs/phase0/bpa-echelle.md`. Rio Tinto a déposé son BPA en cents US
dans ses 20-F de 2018 à 2020 et n'a redéposé en dollars que 2018 : 2015-2017
sortaient à 100 fois leur valeur (486,919 « $ » pour 4,87 $). La garde retire
un point dont le rapport au BPA implicite (résultat net / actions diluées)
tombe à 100 ± 5 %, et le nomme — jamais divisé par 100.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.services.xbrl_facts import (
    CONCEPTS,
    PER_SHARE,
    PER_SHARE_SCALE_BAND,
    extract_fundamentals,
)

FIXTURES = Path(__file__).parent / "fixtures" / "xbrl"


def _served(symbol: str) -> dict[str, Any]:
    facts = json.loads((FIXTURES / f"{symbol}.json").read_text(encoding="utf-8"))
    return extract_fundamentals(facts)


def _years(data: dict[str, Any], concept: str) -> list[int]:
    return [row["year"] for row in data["concepts"][concept]["series"]]


def test_rio_cents_years_leave_the_series_and_are_named():
    data = _served("RIO")
    years = _years(data, "eps_diluted")
    assert {2015, 2016, 2017}.isdisjoint(years)
    assert 2018 in years  # redéposé en dollars le 2021-03-02 : il reste
    check = data["coverage"]["per_share_scale_check"]
    rejected = {r["year"]: r for r in check["rejected"]}
    assert sorted(rejected) == [2015, 2016, 2017]
    r2017 = rejected[2017]
    assert r2017["concept"] == "eps_diluted"
    assert r2017["value_filed"] == 486.919  # la valeur déposée, telle quelle
    assert r2017["implied"] == pytest.approx(4.8691, abs=1e-4)
    assert r2017["ratio"] == pytest.approx(100.0, abs=0.01)
    assert r2017["form"] == "20-F" and r2017["filed"] == "2020-02-28"
    assert rejected[2015]["form"] == "20-F/A"


def test_rio_dollar_years_are_untouched():
    data = _served("RIO")
    by_year = {r["year"]: r["value"] for r in data["concepts"]["eps_diluted"]["series"]}
    assert by_year[2018] == 7.876
    assert by_year[2024] == 7.072
    assert len(by_year) == 8


def test_no_value_is_ever_divided():
    """Le BPA implicite est une preuve servie À CÔTÉ, jamais une valeur."""
    data = _served("RIO")
    served = {r["value"] for r in data["concepts"]["eps_diluted"]["series"]}
    for r in data["coverage"]["per_share_scale_check"]["rejected"]:
        assert r["value_filed"] / 100 not in served
        assert r["implied"] not in served


@pytest.mark.parametrize("symbol", ["ASML", "BHP", "DEO", "EQNR", "SAP", "TM", "XOM_filer"])
def test_no_other_fixture_loses_a_point(symbol):
    data = _served(symbol)
    assert data["coverage"]["per_share_scale_check"]["rejected"] == []


def test_toyota_split_mismatch_is_not_a_unit_error():
    """TM 2020 sort à 0,2013 (fractionnement 1:5 de 2021) : hors de la bande,
    servi tel quel. La garde ne vise que le facteur 100 mesuré."""
    data = _served("TM")
    assert 2020 in _years(data, "eps_diluted")


def test_unverifiable_years_are_listed_not_removed():
    facts = {
        "entityName": "X", "cik": 1,
        "facts": {"ifrs-full": {
            "DilutedEarningsLossPerShare": {"units": {"USD/shares": [
                {"val": 480.0, "end": "2017-12-31", "start": "2017-01-01",
                 "filed": "2018-03-01", "form": "20-F", "accn": "A1"},
            ]}},
            "Revenue": {"units": {"USD": [
                {"val": 1e9, "end": "2017-12-31", "start": "2017-01-01",
                 "filed": "2018-03-01", "form": "20-F", "accn": "A1"},
            ]}},
        }},
    }
    data = extract_fundamentals(facts)
    assert _years(data, "eps_diluted") == [2017]
    check = data["coverage"]["per_share_scale_check"]
    assert check["rejected"] == []
    assert check["unchecked_years"] == [2017]


def test_band_and_scope():
    assert PER_SHARE_SCALE_BAND == (95.0, 105.0)
    assert [k for k, c in CONCEPTS.items() if c.kind == PER_SHARE] == ["eps_diluted"]
