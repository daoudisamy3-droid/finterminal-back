"""Sonde de la dette D170 : la population, le juge, le signe, et la sortie 3."""

from __future__ import annotations

from app.services.xbrl_facts import USGAAP
from scripts import measure_actions_emises_tag_absent as m

BASE = {"end": "2024-12-31", "filed": "2025-01-30", "accn": "a", "form": "10-K"}
QUARTER = {**BASE, "filed": "2025-05-01", "accn": "q", "form": "10-Q"}


def _facts(tag=None, equity=None, quarter=None, cover=80):
    def node(*rows):
        return {"units": {"shares": list(rows)}}

    gaap = {
        "Revenues": {"units": {"USD": [{**BASE, "start": "2024-01-01", "val": 1}]}},
        "CommonStockSharesIssued": node({**BASE, "val": 100}),
        "TreasuryStockCommonShares": node({**BASE, "val": 20}),
        "WeightedAverageNumberOfSharesOutstandingBasic": node({**BASE, "start": "2024-01-01", "val": 82}),
    }
    served = [{**BASE, "val": tag}] if tag else []
    if quarter:
        served.append({**QUARTER, "val": quarter})
    if served:
        gaap[m.TAG] = node(*served)
    if equity:
        gaap[m.EQUITY_TAG] = node({**BASE, "val": equity})
    dei = {"EntityCommonStockSharesOutstanding": node({**BASE, "end": "2025-01-20", "val": cover})}
    return {"facts": {USGAAP: gaap, "dei": dei}}


def _row(**kw):
    (row,) = m.read_rows(_facts(**kw))
    return row


def test_only_a_missing_tag_confirmed_by_the_cover_page_is_aimed_at():
    r = _row()
    assert r["S"] == 80 and r["W"] == 82 and m.target(r) and r["J"] is None
    assert not m.target(_row(tag=80))
    assert not m.target(_row(cover=90))


def test_the_judge_is_the_equity_statement_then_another_filing():
    r = _row(equity=80, quarter=79)
    assert (r["J"], r["J_from"]) == (80, "equity_statement") and m.same_level(r)
    r = _row(quarter=78)
    assert (r["J"], r["J_from"]) == (78, "other_filing")
    assert m.judge_usable(r) and not m.same_level(r)


def test_issued_shares_under_another_name_do_not_judge():
    assert not m.judge_usable(_row(equity=100))


def _year(end, s, t):
    return {"cik": "1", "end": end, "S": s, "T": t, "C": s, "I": s + 20}


def test_the_sign_compares_two_years_in_a_row():
    rows = [_year("2022-12-31", 1000, 1000), _year("2023-12-31", 990, 1001), _year("2025-12-31", 980, 980)]
    (pair,) = m.consecutive(rows)
    assert pair["by_s"] is True and pair["by_t"] is False


def test_missing_archive_exits_3_and_writes_nothing(tmp_path):
    out = tmp_path / "out.json"
    assert m.main(["--archive", str(tmp_path / "absent.zip"), "--out", str(out)]) == 3
    assert not out.exists()
