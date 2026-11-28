"""Dette D72 : un nombre d'actions redéposé en milliers sous l'unité `shares`.

Mesure : `docs/phase0/actions-echelle.md`. Sur 21 titres, cinq points d'actions
sortaient à un millième de leur valeur (`MPWR` 2010 et 2012, `KEX` 2019,
`AXGN` 2016 et 2017) : un 10-K plus récent redépose l'exercice comparatif en
milliers, et la série garde le dépôt le plus récent. Les cinq ont un dépôt
antérieur à la bonne échelle. La garde le sert, nomme le chiffre écarté, et ne
multiplie jamais rien.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.services.xbrl_facts import SHARE_SCALE_FACTOR, _unit_slip, extract_fundamentals

FIXTURES = Path(__file__).parent / "fixtures" / "xbrl"


def _served(symbol: str) -> dict[str, Any]:
    facts = json.loads((FIXTURES / f"{symbol}.json").read_text(encoding="utf-8"))
    return extract_fundamentals(facts)


def _point(data: dict[str, Any], concept: str, year: int) -> dict[str, Any] | None:
    return next(
        (r for r in data["concepts"][concept]["series"] if r["year"] == year), None
    )


# (titre, concept, exercice, valeur redéposée écartée, valeur servie, dépôt servi)
CASES = [
    ("MPWR", "shares_outstanding_diluted", 2010, 37_826, 37_826_000, "2012-03-12"),
    ("MPWR", "shares_outstanding_end", 2012, 35_673, 35_673_282, "2013-03-05"),
    ("KEX", "shares_outstanding_diluted", 2019, 59_909, 59_909_000, "2021-02-23"),
    ("AXGN", "shares_outstanding_diluted", 2016, 30_702, 30_702_164, "2018-02-28"),
    ("AXGN", "shares_outstanding_diluted", 2017, 33_323, 33_322_767, "2018-02-28"),
]


@pytest.mark.parametrize("symbol,concept,year,filed_value,served,filed", CASES)
def test_the_last_filing_at_scale_is_served(symbol, concept, year, filed_value, served, filed):
    data = _served(symbol)
    point = _point(data, concept, year)
    assert point["value"] == served
    assert point["filed"] == filed and point["form"] == "10-K"


@pytest.mark.parametrize("symbol,concept,year,filed_value,served,filed", CASES)
def test_the_discarded_figure_is_named(symbol, concept, year, filed_value, served, filed):
    check = _served(symbol)["coverage"]["share_scale_check"]
    named = {(r["concept"], r["year"]): r for r in check["replaced"]}
    r = named[(concept, year)]
    assert r["value_filed"] == filed_value
    assert r["value_served"] == served and r["filed_served"] == filed
    assert 0.0009 < r["ratio"] < 0.0011
    assert r["filed"] > r["filed_served"]  # le redépôt est plus récent


def test_exactly_the_measured_points_move():
    """Rien d'autre ne bouge sur ces trois titres, et rien n'est retiré."""
    moved = []
    for symbol in ("MPWR", "KEX", "AXGN"):
        check = _served(symbol)["coverage"]["share_scale_check"]
        assert check["removed"] == []
        moved += [(symbol, r["concept"], r["year"]) for r in check["replaced"]]
    assert sorted(moved) == sorted((s, c, y) for s, c, y, *_ in CASES)


def test_every_served_value_is_a_filed_value():
    """Jamais multiplié : chaque valeur servie est un `val` du même tag et du
    même exercice dans les faits bruts. (`MPWR` 2010 vaut exactement
    37 826 × 1 000 : seule la provenance distingue le dépôt de la multiplication.)"""
    for symbol, concept, year, _, served, filed in CASES:
        facts = json.loads((FIXTURES / f"{symbol}.json").read_text(encoding="utf-8"))
        point = _point(extract_fundamentals(facts), concept, year)
        rows = facts["facts"][point["taxonomy"]][point["tag_used"]]["units"]["shares"]
        assert any(
            r["val"] == served and r["filed"] == filed and r["end"] == point["end"]
            for r in rows
        )


@pytest.mark.parametrize(
    "symbol", ["AAPL", "ASML", "BHP", "DEO", "EOG", "EQNR", "GE", "JNJ", "SAP", "TM", "WMT", "XOM_filer"]
)
def test_no_other_fixture_moves(symbol):
    check = _served(symbol)["coverage"]["share_scale_check"]
    assert check["replaced"] == [] and check["removed"] == []


def test_rio_cents_years_have_no_witness():
    """Le BPA en cents de RIO 2015-2017 est retiré AVANT (D12) : sans lui, pas
    de témoin, et les actions de ces exercices restent servies. Dans l'ordre
    inverse, le BPA à 100 fois sa valeur ferait un témoin cent fois trop
    petit, et ces actions justes sortiraient de l'échelle."""
    data = _served("RIO")
    check = data["coverage"]["share_scale_check"]
    assert check["replaced"] == [] and check["removed"] == []
    for year in (2015, 2016, 2017):
        assert _point(data, "shares_outstanding_diluted", year) is not None
        assert year in check["unchecked_years"]["shares_outstanding_diluted"]


def _facts(shares_rows, eps=2.0, net_income=200_000_000.0):
    def row(val, filed, form="10-K"):
        return {"val": val, "start": "2019-01-01", "end": "2019-12-31",
                "filed": filed, "form": form, "accn": filed}
    return {
        "entityName": "X", "cik": 1,
        "facts": {"us-gaap": {
            "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [
                row(v, f) for v, f in shares_rows
            ]}},
            # Au dernier dépôt : c'est lui qui donne la devise (`profile`).
            "NetIncomeLoss": {"units": {"USD": [row(net_income, "2022-02-18")]}},
            "EarningsPerShareDiluted": {"units": {"USD/shares": [row(eps, "2022-02-18")]}},
        }},
    }


def test_without_any_filing_at_scale_the_point_is_removed():
    data = extract_fundamentals(_facts([(100_000, "2020-02-20"), (100_000, "2022-02-18")]))
    assert _point(data, "shares_outstanding_diluted", 2019) is None
    removed = data["coverage"]["share_scale_check"]["removed"]
    assert [(r["concept"], r["year"], r["value_filed"]) for r in removed] == [
        ("shares_outstanding_diluted", 2019, 100_000)
    ]
    assert "shares_outstanding_diluted" in data["coverage"]["missing_concepts"]


def test_a_later_filing_at_scale_is_never_replaced():
    """Seul un dépôt hors d'échelle est remplacé, et seulement par un dépôt
    ANTÉRIEUR : un témoin ne départage pas deux dépôts justes."""
    data = extract_fundamentals(_facts([(100_000_000, "2020-02-20"), (99_000_000, "2022-02-18")]))
    assert _point(data, "shares_outstanding_diluted", 2019)["value"] == 99_000_000
    assert data["coverage"]["share_scale_check"]["replaced"] == []


def test_without_witness_nothing_is_touched():
    facts = _facts([(100_000_000, "2020-02-20"), (100_000, "2022-02-18")])
    del facts["facts"]["us-gaap"]["EarningsPerShareDiluted"]
    data = extract_fundamentals(facts)
    assert _point(data, "shares_outstanding_diluted", 2019)["value"] == 100_000
    check = data["coverage"]["share_scale_check"]
    assert check["replaced"] == [] and check["removed"] == []
    assert check["unchecked_years"]["shares_outstanding_diluted"] == [2019]


def test_a_witness_that_contradicts_itself_is_no_witness():
    """Résultat net positif, BPA négatif (Dominari 2011 dans l'archive SEC) :
    rien n'est jugé sur ce désaccord."""
    data = extract_fundamentals(
        _facts([(100_000_000, "2020-02-20"), (100_000, "2022-02-18")], eps=-2.0)
    )
    assert _point(data, "shares_outstanding_diluted", 2019)["value"] == 100_000
    check = data["coverage"]["share_scale_check"]
    assert check["replaced"] == [] and check["removed"] == []
    assert check["unchecked_years"]["shares_outstanding_diluted"] == [2019]


def test_a_factor_below_100_is_not_judged():
    """Un fractionnement non retraité (facteur 5 de TM 2020) reste servi."""
    data = extract_fundamentals(_facts([(100_000_000, "2020-02-20"), (20_000_000, "2022-02-18")]))
    assert _point(data, "shares_outstanding_diluted", 2019)["value"] == 20_000_000


def test_a_penny_eps_is_no_witness():
    """BPA de 0,01 $ : l'arrondi au cent fausse le témoin d'un facteur
    arbitraire (Zion Oil 2021, 364 M d'actions justes, rapport 1 359)."""
    data = extract_fundamentals(
        _facts([(100_000, "2022-02-18")], eps=0.01, net_income=1_000_000.0)
    )
    assert _point(data, "shares_outstanding_diluted", 2019)["value"] == 100_000
    assert data["coverage"]["share_scale_check"]["unchecked_years"] == {
        "shares_outstanding_diluted": [2019]
    }


def test_a_restated_reverse_split_is_named_not_removed():
    """Regroupement 1 pour 200 : le BPA est retraité, le nombre d'actions de
    l'époque ne l'est pas (Expand Energy 2019, rapport 116 dans l'archive SEC).
    Hors d'échelle, mais pas une erreur d'unité : servi, et nommé."""
    data = extract_fundamentals(_facts([(20_000_000_000, "2022-02-18")]))
    assert _point(data, "shares_outstanding_diluted", 2019)["value"] == 20_000_000_000
    check = data["coverage"]["share_scale_check"]
    assert check["replaced"] == [] and check["removed"] == []
    assert [(r["year"], r["ratio"]) for r in check["not_judged"]] == [(2019, 200.0)]


@pytest.mark.parametrize("ratio,slip", [
    (0.001, True), (0.00069, True), (0.0011, True), (1000.0, True), (1e-6, True), (0.0, True),
    (0.0048, False), (116.0, False), (224.0, False), (0.01, False),
])
def test_only_a_power_of_1000_is_a_unit_slip(ratio, slip):
    assert _unit_slip(ratio) is slip


def test_factor():
    assert SHARE_SCALE_FACTOR == 100.0
