"""R34-0 : la sonde des états tels que présentés, hors réseau."""

from __future__ import annotations

from scripts import measure_etats_presentes as m

Y24 = "duration_2024-01-01_2024-12-31"
Y23 = "duration_2023-01-01_2023-12-31"


def _row(concept, label, values, signs=None):
    r = {"concept": concept, "label": label, "level": 1, "abstract": False, "values": values}
    if signs is not None:
        r["total"] = False
        r["preferred_signs"] = signs
    return r


def _statements(rows):
    return {st: rows for st in m.STATEMENTS}


def _raw():
    newest = {"accession_no": "a2025", "seconds": 1.0, "period_of_report": "2024-12-31",
              "statements": _statements([_row("us-gaap_Revenues", "Revenue", {Y24: 110.0, Y23: 105.0})])}
    older = {"accession_no": "a2024", "seconds": 2.0, "period_of_report": "2023-12-31",
             "statements": _statements([_row("us-gaap_Revenues", "Revenue", {Y23: 100.0})])}
    stitched = {"periods": [[Y24, "FY24"], [Y23, "FY23"]], "rows": [
        # L'assemblage garde l'ancienne valeur 100 au lieu du retraitement 105.
        _row("us-gaap_Revenues", "Revenue", {Y24: 110.0, Y23: 100.0}, {Y24: 1, Y23: 1}),
        _row("us-gaap_InterestExpenseNonoperating", "Interest expense", {Y24: 5.0}, {Y24: -1}),
        _row("us-gaap_InterestExpense", "Interest expense", {Y23: 4.0}, {Y23: 1}),
    ]}
    return {"read_at": "x", "symbols": {"T": {"form": "10-K", "filings": [newest, older],
                                              "stitched": {st: stitched for st in m.STATEMENTS}}}}


def test_fetch_without_contact_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_missing_freeze_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "RAW", tmp_path / "absent.json")
    assert m.main([]) == 3


def test_restatement_and_stale_stitch_are_detected():
    row = m.analyse(_raw())["rows"]["T"]
    assert {r["period"] for r in row["restated"] if r["statement"] == "IncomeStatement"} == {Y23}
    stale = [r for r in row["stitch_not_newest"] if r["statement"] == "IncomeStatement"]
    assert stale == [{"statement": "IncomeStatement", "concept": "us-gaap_Revenues", "period": Y23,
                      "stitched": 100.0, "newest": 105.0}]


def test_same_label_other_concept_disjoint_periods_is_a_cut_line():
    row = m.analyse(_raw())["rows"]["T"]
    cuts = [c for c in row["cut_lines"] if c["statement"] == "IncomeStatement"]
    assert cuts == [{"statement": "IncomeStatement", "label": "Interest expense",
                     "concepts": ["us-gaap_InterestExpenseNonoperating", "us-gaap_InterestExpense"]}]


def test_negated_presentation_is_counted():
    assert m.analyse(_raw())["rows"]["T"]["negated_lines"] == 3  # une ligne par état
