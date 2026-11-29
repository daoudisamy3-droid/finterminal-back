"""R34-1a — l'assemblage des états tels que présentés, rejoué sur le gel de R34-0.

Le gel (`docs/phase0/etats-presentes-brut.json`) porte les états de 62 dépôts
annuels lus à la SEC le 2026-11-23 : les chiffres attendus ci-dessous y ont été
relus, pas recopiés d'une sortie du code testé.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pytest

from app.services.presented_statements import (
    STATEMENTS,
    assemble,
    assemble_statement,
    mark_sign_flips,
)

RAW = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "etats-presentes-brut.json"


@lru_cache(maxsize=None)
def _raw() -> dict:
    return json.loads(RAW.read_text(encoding="utf-8"))


def _filings(symbol: str) -> list[dict]:
    return [f for f in _raw()["symbols"][symbol]["filings"] if "statements" in f]


def _row(result: dict, statement: str, concept: str) -> dict:
    return next(r for r in result[statement]["rows"] if r["concept"] == concept)


def test_one_column_per_filing_the_fiscal_year_it_closes():
    """C2 : cinq 10-K donnent cinq exercices, pas sept — les comparatifs ne
    remplissent pas de colonne à eux seuls."""
    res = assemble(_filings("EOG"))
    for st in STATEMENTS:
        assert [c["fiscal_year_end"] for c in res[st]["columns"]] == [
            "2025-12-31", "2024-12-31", "2023-12-31", "2022-12-31", "2021-12-31",
        ]
        assert res[st]["fiscal_years"] == 5
    assert res["BalanceSheet"]["columns"][0]["period"] == "instant_2025-12-31"
    assert res["IncomeStatement"]["columns"][0]["period"] == "duration_2025-01-01_2025-12-31"


def test_the_NEWEST_filing_wins_and_the_first_figure_is_named():
    """C4a, le fait qui a écarté `XBRLS` : EOG, chiffre d'affaires 2021 —
    18 642 M$ dans le 10-K de 2022, 19 669 M$ dans celui de 2024. `XBRLS`
    gardait 18 642. Le gel de R34-0 ne porte pas les faits sans dimension :
    la comparaison s'y fait comme avant D78. Lu par le job, ce sont deux
    sommes et aucune n'est dite retraitée (test D78 plus bas)."""
    rev = _row(assemble(_filings("EOG")), "IncomeStatement",
               "us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax")
    assert rev["values"][4] == 19_669_000_000
    assert rev["origin"][4] == "0000821189-24-000011"
    assert rev["restated"] == [{
        "column": 4,
        "first_reported": 18_642_000_000,
        "first_reported_in": "0000821189-22-000017",
    }]
    # Le libellé est celui du dépôt le plus récent, pas « Revenues » de 2022.
    assert rev["label"] == "Revenue from contract with customer"


def test_crwd_research_restated_in_the_2026_10k():
    rd = _row(assemble(_filings("CRWD")), "IncomeStatement", "us-gaap_ResearchAndDevelopmentExpense")
    assert rd["values"][2] == 780_319_000
    assert rd["origin"][2] == "0001535527-26-000010"
    assert rd["restated"][0]["first_reported"] == 768_497_000


def test_a_recoded_line_stays_TWO_lines_each_naming_the_other():
    """C3 : jamais fusionnées, et le front peut dire « présentée sous un autre
    concept avant <date> »."""
    res = assemble(_filings("CRWD"))
    new = _row(res, "IncomeStatement", "us-gaap_InterestExpenseNonoperating")
    old = _row(res, "IncomeStatement", "us-gaap_InterestExpense")
    assert new["same_label_concepts"] == ["us-gaap_InterestExpense"]
    assert old["same_label_concepts"] == ["us-gaap_InterestExpenseNonoperating"]
    assert old["values"][4] == 25_231_000 and new["values"][4] is None


def test_homonyms_with_different_values_are_NOT_a_recoded_line():
    filings = [{
        "accession_no": "a", "period_of_report": "2025-12-31",
        "statements": {"IncomeStatement": [
            {"concept": "x_A", "label": "Other, net", "level": 3, "abstract": False,
             "values": {"duration_2025-01-01_2025-12-31": 10.0}},
            {"concept": "x_B", "label": "Other, net", "level": 3, "abstract": False,
             "values": {"duration_2025-01-01_2025-12-31": 99.0}},
        ]},
    }]
    rows = assemble_statement(filings, "IncomeStatement")["rows"]
    assert [r["same_label_concepts"] for r in rows] == [[], []]


def test_stored_value_and_presented_sign_are_served_side_by_side():
    """C9 : la valeur stockée n'est jamais retournée ; le signe de l'émetteur
    est servi à côté."""
    filings = [{
        "accession_no": "a", "period_of_report": "2025-12-31",
        "statements": {"IncomeStatement": [
            {"concept": "us-gaap_InterestCostsCapitalized", "label": "Capitalized",
             "level": 4, "abstract": False,
             "values": {"duration_2025-01-01_2025-12-31": 40.0},
             "preferred_signs": {"duration_2025-01-01_2025-12-31": -1}},
        ]},
    }]
    row = assemble_statement(filings, "IncomeStatement")["rows"][0]
    assert row["values"] == [40.0]
    assert row["presented_sign"] == -1


def test_dimensional_rows_are_left_out_and_a_missing_year_stays_null():
    filings = [
        {"accession_no": "new", "period_of_report": "2025-12-31", "statements": {"IncomeStatement": [
            {"concept": "c_Rev", "label": "Revenue", "level": 1, "abstract": False,
             "values": {"duration_2025-01-01_2025-12-31": 5.0}},
            {"concept": "c_Rev", "label": "Oil", "level": 2, "abstract": False, "dimension": True,
             "values": {"duration_2025-01-01_2025-12-31": 3.0}},
        ]}},
        {"accession_no": "old", "period_of_report": "2024-12-31", "statements": {"IncomeStatement": [
            {"concept": "c_Old", "label": "Gone", "level": 1, "abstract": False,
             "values": {"duration_2024-01-01_2024-12-31": 7.0}},
        ]}},
    ]
    res = assemble_statement(filings, "IncomeStatement")
    assert [(r["concept"], r["values"]) for r in res["rows"]] == [
        ("c_Rev", [5.0, None]),
        ("c_Old", [None, 7.0]),
    ]


def test_a_short_transition_period_is_not_a_fiscal_year():
    filings = [{"accession_no": "a", "period_of_report": "2025-12-31", "statements": {"IncomeStatement": [
        {"concept": "c", "label": "Revenue", "level": 1, "abstract": False,
         "values": {"duration_2025-04-01_2025-12-31": 5.0}},
    ]}}]
    res = assemble_statement(filings, "IncomeStatement")
    assert res["columns"] == [] and res["rows"] == [] and res["fiscal_years"] == 0


@pytest.mark.parametrize("symbol", ["EOG", "TMDX", "RS", "MPWR", "KEX", "ARDX", "CRWD",
                                    "RIO", "NVO", "VOXR", "AAPL", "XOM", "TTAM"])
def test_the_whole_panel_fits_one_call(symbol):
    """C5 : sous 100 000 octets en JSON compact, les trois états en un appel.
    Pire titre relu : CRWD, 59 629 octets (les dépôts d'origine nommés
    ajoutent ~18 Ko aux 41 Ko de la mesure)."""
    res = assemble(_filings(symbol))
    size = len(json.dumps(res, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    assert size < 100_000


def test_ten_titles_out_of_thirteen_carry_a_recoded_line():
    """Le compte de C3 en R34-0 (10 sur 13), retrouvé par l'assemblage maison."""
    with_cut = {
        s for s in _raw()["symbols"]
        if any(r.get("same_label_concepts") for st in assemble(_filings(s)).values()
               for r in st["rows"])
    }
    assert len(with_cut) == 10
    assert {"AAPL", "KEX", "TTAM"}.isdisjoint(with_cut)


@pytest.mark.parametrize(("value", "first", "flip"), [
    (6_821_000.0, -6_820_676.0, True),        # arrondi du depot
    (-9_115_000.0, 9_115_000.0, True),
    (3_693_000.0, -3_673_928.0, False),       # 0,52 % : le montant a change aussi
    (-502_000.0, 8_904_000.0, False),         # signes contraires, autre montant
    (19_669_000_000.0, 18_642_000_000.0, False),
    (0.0, 5.0, False),
])
def test_a_sign_flip_is_the_same_amount_with_the_opposite_sign(value, first, flip):
    statements = {"IncomeStatement": {"rows": [
        {"abstract": True},
        {"abstract": False, "values": [value], "restated": [{"column": 0, "first_reported": first}]},
    ]}}
    marked = mark_sign_flips(statements)
    row = marked["IncomeStatement"]["rows"][1]
    assert row["restated"][0]["sign_flip"] is flip
    assert row["values"] == [value]


# --- D78 : une somme faite par edgartools n'est ni un chiffre publié ni un retraitement


RAW_D76 = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "etats-presentes-faits-brut.json"


@lru_cache(maxsize=None)
def _raw_d76() -> dict:
    return json.loads(RAW_D76.read_text(encoding="utf-8"))


def _read_by_job(symbol: str) -> list[dict]:
    """Le gel de D76 (lignes non ventilées et faits sans dimension de chaque
    dépôt) repassé par la vraie lecture du job, `_rows` avec ses faits."""
    from scripts.refresh_presented_statements import _rows

    out = []
    for f in _raw_d76()["titles"][symbol]["filings"]:
        if "statements" not in f:
            continue
        statements = {}
        for st, rows in f["statements"].items():
            if not isinstance(rows, list):
                continue
            items = [{"concept": r.get("concept"), "label": r.get("label"), "level": r.get("level"),
                      "is_abstract": r.get("abstract"), "is_total": r.get("total"),
                      "values": r.get("values"), "preferred_signs": r.get("preferred_signs")}
                     for r in rows]
            statements[st] = _rows(items, f["plain"])
        out.append({**f, "statements": statements})
    return out


def test_eog_2021_revenue_is_a_library_sum_served_but_NOT_restated():
    """D78, mesuré (`docs/phase0/etats-presentes-somme.md`, K1 et K3) : aucun
    fait sans dimension dans les 10-K de 2021 et 2023 ; 19 669 et 18 642 M$
    sont deux sommes de membres différents, et le total publié reste 18 642."""
    res = assemble(_read_by_job("EOG"))
    rev = _row(res, "IncomeStatement", "us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax")
    assert rev["values"][4] == 19_669_000_000
    assert rev["restated"] == []
    assert rev["computed"] == [0, 1, 2, 3, 4]
    total = _row(res, "IncomeStatement", "us-gaap_Revenues")
    assert total["values"][4] == 18_642_000_000
    assert total["restated"] == [] and total["computed"] == []


def test_xom_a_sum_folding_another_line_is_not_a_restatement():
    """K4 : 24 071 M$ au 2022-12-31 (10-K 2023) = 21 733 publiés + 2 338 de
    `DueToRelatedPartiesNoncurrent`, ligne à part dans le 10-K 2022."""
    res = assemble(_read_by_job("XOM"))
    other = _row(res, "BalanceSheet", "us-gaap_OtherLiabilitiesNoncurrent")
    col = [c["fiscal_year_end"] for c in res["BalanceSheet"]["columns"]].index("2022-12-31")
    assert other["values"][col] == 24_071_000_000
    assert col in other["computed"]
    assert all(r["column"] != col for r in other["restated"])


def test_a_restatement_between_two_published_facts_is_kept():
    """193 des 195 retraitements des 21 titres relient deux faits publiés : la règle les garde."""
    rd = _row(assemble(_read_by_job("CRWD")), "IncomeStatement", "us-gaap_ResearchAndDevelopmentExpense")
    assert rd["values"][2] == 780_319_000
    assert rd["restated"][0]["first_reported"] == 768_497_000
    assert rd["computed"] == []


def _filing(acc: str, value: float, computed: bool, *, newest: bool = False) -> dict:
    """Un dépôt qui porte l'exercice 2023 ; seul le plus récent le clôt (une colonne)."""
    period = "duration_2023-01-01_2023-12-31"
    row = {"concept": "x_A", "label": "A", "level": 1, "abstract": False, "values": {period: value}}
    if computed:
        row["computed"] = [period]
    return {"accession_no": acc, "period_of_report": "2023-12-31" if newest else None,
            "statements": {"IncomeStatement": [row]}}


def test_the_first_figure_is_the_oldest_PUBLISHED_one():
    """Une somme dans le dépôt le plus ancien ne sert pas de premier chiffre :
    on remonte au plus ancien dépôt où la valeur est publiée."""
    rows = assemble_statement(
        [_filing("c", 120.0, False, newest=True), _filing("b", 100.0, False), _filing("a", 90.0, True)],
        "IncomeStatement",
    )["rows"]
    assert rows[0]["restated"] == [{"column": 0, "first_reported": 100.0, "first_reported_in": "b"}]
    assert rows[0]["computed"] == []


def test_a_served_sum_is_never_restated_even_against_a_published_figure():
    rows = assemble_statement(
        [_filing("b", 120.0, True, newest=True), _filing("a", 100.0, False)], "IncomeStatement",
    )["rows"]
    assert rows[0]["values"] == [120.0]
    assert rows[0]["restated"] == [] and rows[0]["computed"] == [0]


def _with_unit(filing: dict, unit: str | None) -> dict:
    row = filing["statements"]["IncomeStatement"][0]
    row["units"] = {period: unit for period in row["values"]}
    return filing


def test_the_unit_served_is_the_one_of_the_filing_that_carries_the_value():
    """D79 : alignée sur `values`, `null` quand la lecture n'en a pas."""
    rows = assemble_statement([_with_unit(_filing("b", 120.0, False, newest=True), "DKK")],
                              "IncomeStatement")["rows"]
    assert rows[0]["units"] == ["DKK"]
    rows = assemble_statement([_filing("b", 120.0, False, newest=True)], "IncomeStatement")["rows"]
    assert rows[0]["units"] == [None]


@pytest.mark.parametrize(("older", "restated"), [("DKK", 1), ("USD", 0), (None, 1)])
def test_two_different_units_are_never_compared(older, restated):
    """Un changement de devise de présentation n'est pas un chiffre corrigé.
    Aucun cas sur les 21 titres mesurés : la garde ne retire rien aujourd'hui.
    Une unité non lue ne bloque pas la comparaison (jeu lu avant D79)."""
    rows = assemble_statement(
        [_with_unit(_filing("b", 120.0, False, newest=True), "DKK"),
         _with_unit(_filing("a", 18.0, False), older)],
        "IncomeStatement",
    )["rows"]
    assert len(rows[0]["restated"]) == restated


def test_rows_read_before_d78_carry_no_computed_mark_and_stay_compared():
    """Le jeu écrit avant D78 ne dit pas quelles valeurs sont des sommes : il
    est comparé comme avant, et relu au passage suivant."""
    rows = assemble_statement(
        [_filing("b", 120.0, False, newest=True), _filing("a", 100.0, False)], "IncomeStatement",
    )["rows"]
    assert rows[0]["restated"][0]["first_reported"] == 100.0
