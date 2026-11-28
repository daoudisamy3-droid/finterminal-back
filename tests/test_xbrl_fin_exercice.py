"""Dette D73 : un point de bilan servi à une date qui n'est pas une clôture.

Mesure : `docs/phase0/fin-exercice.md`. Le 10-K 2025 de `MPWR` (déposé le
2026-02-27) porte ses bilans trimestriels retraités : quatre instants datés de
2025 sous le même dépôt (31/03, 30/06, 30/09, 31/12). L'année d'un instant se
lit sur `end`, la déduplication garde le dépôt le plus récent, et à dépôt égal
le PREMIER rencontré gagnait : le 31/03. Tout le bilan 2025 de `MPWR` (actif,
capitaux propres, actions à la clôture) était celui du premier trimestre, et
la capitalisation de l'exercice prise au cours du 31/03/2025.

Un instant n'est retenu que s'il est daté d'une clôture de l'émetteur : la fin
d'un de ses faits de durée annuelle déposés dans un rapport annuel.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.services import xbrl_facts
from app.services.xbrl_facts import (
    CONCEPTS,
    USGAAP,
    extract_fundamentals,
)

FIXTURES = Path(__file__).parent / "fixtures" / "xbrl"


def _fact(val, end, filed, start=None, form="10-K"):
    row = {"val": val, "end": end, "filed": filed, "form": form}
    if start:
        row["start"] = start
    return row


def _facts(gaap):
    return {"entityName": "Test Corp.", "cik": 1, "facts": {"dei": {}, USGAAP: gaap}}


def _point(data, concept, year):
    return next((r for r in data["concepts"][concept]["series"] if r["year"] == year), None)


def test_mpwr_2025_balance_is_the_fiscal_year_end_not_the_first_quarter():
    """Fixture réelle (companyfacts) : 47 877 000 au 31/03, 48 709 000 au 31/12."""
    facts = json.loads((FIXTURES / "MPWR.json").read_text(encoding="utf-8"))
    point = _point(extract_fundamentals(facts), "shares_outstanding_end", 2025)
    assert point["end"] == "2025-12-31"
    assert point["value"] == 48_709_000
    assert point["filed"] == "2026-02-27"


def test_toyota_2019_opening_balance_no_longer_replaces_the_closing():
    """Fixture réelle : le 20-F déposé après l'exercice clos le 2019-03-31 porte
    un bilan d'ouverture au 2019-04-01, plus récent, qui devenait le bilan 2019.
    Un poste sans instant au 31/03 sort de la série au lieu d'emprunter
    l'ouverture de l'exercice suivant."""
    facts = json.loads((FIXTURES / "TM.json").read_text(encoding="utf-8"))
    data = extract_fundamentals(facts)
    assert _point(data, "assets", 2019)["end"] == "2019-03-31"
    assert _point(data, "assets", 2019)["value"] == 51_936_949_000_000
    assert _point(data, "accounts_receivable", 2019) is None
    assert data["coverage"]["instants_off_fiscal_year_end"] > 0


def test_quarterly_instants_of_the_same_10k_lose_to_the_closing_one():
    """Même dépôt, quatre instants de 2025 : seul celui de la clôture est servi,
    quel que soit l'ordre des lignes."""
    filed = "2026-02-27"
    gaap = {
        "Revenues": {"units": {"USD": [_fact(10, "2025-12-31", filed, start="2025-01-01")]}},
        "Assets": {"units": {"USD": [
            _fact(1, "2025-03-31", filed),
            _fact(2, "2025-06-30", filed),
            _fact(4, "2025-12-31", filed),
            _fact(3, "2025-09-30", filed),
        ]}},
    }
    point = _point(extract_fundamentals(_facts(gaap)), "assets", 2025)
    assert (point["end"], point["value"]) == ("2025-12-31", 4.0)


def test_a_later_10k_quarter_does_not_replace_an_offset_fiscal_year_end():
    """Exercice clos fin septembre : un instant du premier trimestre suivant
    (décembre, même année civile) déposé plus tard ne remplace pas la clôture."""
    gaap = {
        "Revenues": {"units": {"USD": [
            _fact(10, "2025-09-27", "2025-11-01", start="2024-09-29"),
            _fact(11, "2026-09-26", "2026-11-01", start="2025-09-28"),
        ]}},
        "Assets": {"units": {"USD": [
            _fact(5, "2025-09-27", "2025-11-01"),
            _fact(6, "2025-12-27", "2026-11-01"),
            _fact(7, "2026-09-26", "2026-11-01"),
        ]}},
    }
    data = extract_fundamentals(_facts(gaap))
    assert _point(data, "assets", 2025)["end"] == "2025-09-27"
    assert _point(data, "assets", 2026)["end"] == "2026-09-26"


def test_series_for_tag_without_closing_dates_is_unchanged():
    """Appelée sans clôtures connues, la fonction garde son comportement."""
    node = {"units": {"USD": [_fact(1, "2025-12-31", "2026-02-27")]}}
    series, _ = xbrl_facts.series_for_tag({"Assets": node}, "Assets", "instant", "USD")
    assert series[2025]["value"] == 1.0
    assert CONCEPTS["assets"].period_type == "instant"
