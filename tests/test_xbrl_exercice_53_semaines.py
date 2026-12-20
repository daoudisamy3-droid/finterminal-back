"""Dette D226 : un exercice de 52 ou 53 semaines en efface un autre.

Mesure : `docs/phase0/exercice-53-semaines.md`. Rangés sous l'année civile de
leur clôture, les exercices de `JNJ` clos le 2023-01-01 et le 2023-12-31
partageaient 2023 : le second effaçait le premier, 2022 recevait l'exercice clos
le 2022-01-02, et toute croissance pluriannuelle couvrait un an de trop.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import equity_models, yf_fundamentals
from app.services.xbrl_facts import USGAAP, extract_fundamentals, fiscal_year_of

FIXTURES = Path(__file__).parent / "fixtures" / "xbrl"


@pytest.mark.parametrize(("end", "year"), [
    ("2026-01-03", 2025),   # Snap-on
    ("2023-01-01", 2022),   # Johnson & Johnson
    ("2024-01-07", 2023),
    ("2024-01-08", 2024),   # au-delà d'une semaine : année civile
    ("2025-12-28", 2025),
    ("2026-01-31", 2026),   # distributeurs, clôture fin janvier
    ("2025-02-01", 2025),
    ("2025-06-30", 2025),
    ("2025-09-27", 2025),
    (None, None),
    ("", None),
    ("inconnu", None),
])
def test_fiscal_year_of(end, year):
    assert fiscal_year_of(end) == year


def test_jnj_keeps_every_fiscal_year():
    """Fixture réelle : 2022 était l'exercice clos le 2022-01-02, celui clos le
    2023-01-01 avait disparu."""
    facts = json.loads((FIXTURES / "JNJ.json").read_text(encoding="utf-8"))
    ends = {r["year"]: r["end"] for r in extract_fundamentals(facts)["concepts"]["assets"]["series"]}
    assert ends[2023] == "2023-12-31"
    assert ends[2022] == "2023-01-01"
    assert ends[2021] == "2022-01-02"
    assert ends[2020] == "2021-01-03"
    assert sorted(ends) == list(range(min(ends), max(ends) + 1))


def test_january_first_opening_balance_does_not_replace_the_december_closing():
    """Un bilan d'ouverture au 1er janvier (adoption d'une norme) n'est pas une
    clôture : décalé sur l'année d'avant, il ne doit pas en prendre le bilan."""
    gaap = {
        "Revenues": {"units": {"USD": [
            {"val": 10, "start": "2018-01-01", "end": "2018-12-31", "filed": "2019-02-20", "form": "10-K"},
            {"val": 11, "start": "2019-01-01", "end": "2019-12-31", "filed": "2020-02-20", "form": "10-K"},
        ]}},
        "Assets": {"units": {"USD": [
            {"val": 5, "end": "2018-12-31", "filed": "2019-02-20", "form": "10-K"},
            {"val": 6, "end": "2019-01-01", "filed": "2020-02-20", "form": "10-K"},
            {"val": 7, "end": "2019-12-31", "filed": "2020-02-20", "form": "10-K"},
        ]}},
    }
    data = extract_fundamentals({"cik": 1, "facts": {USGAAP: gaap}})
    assert {r["year"]: r["value"] for r in data["concepts"]["assets"]["series"]} == {2018: 5.0, 2019: 7.0}


def test_yahoo_path_shares_the_rule():
    statements = {"income": {"Total Revenue": {"2026-01-03": 2.0, "2024-12-28": 1.0}}}
    line = yf_fundamentals.YfLine("income", ("Total Revenue",))
    series, _ = yf_fundamentals._series_for(statements, line, yf_fundamentals._Tally(), "revenues")
    assert [(r["year"], r["end"]) for r in series] == [(2025, "2026-01-03"), (2024, "2024-12-28")]


def test_residual_income_does_not_take_the_closed_year_as_the_forecast():
    """Une prévision datée du 2026-01-03 est celle de l'exercice 2025 déjà clos :
    le BPA suivant est celui du 2027-01-03."""
    def series(value):
        return {"series": [{"year": 2025, "value": value, "end": "2026-01-03",
                            "filed": "2026-02-12", "form": "10-K"}]}
    fundamentals = {"currency": "USD", "concepts": {
        "stockholders_equity": series(1000.0), "shares_outstanding_end": series(100.0)}}
    rows = [{"date": "2026-01-03", "eps_avg": 1.0, "currency": "USD"},
            {"date": "2027-01-03", "eps_avg": 2.0, "currency": "USD"}]
    block = equity_models.residual_income_block(
        fundamentals, {"rows": rows}, 0.1, 20.0, "USD", [])
    assert block["book_fiscal_year"] == 2025
    assert block["eps_next_period_end"] == "2027-01-03"
