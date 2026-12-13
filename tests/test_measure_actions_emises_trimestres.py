"""Sonde de la dette D162 : les trimestres lus, le compte par émetteur, la sortie 3."""

from __future__ import annotations

from app.services.xbrl_facts import USGAAP
from scripts import measure_actions_emises_trimestres as m


def _node(rows):
    return {"units": {"shares": rows}}


def _facts(end="2025-03-31", cover_date="2025-04-25", form="10-Q", issued=None):
    q = {"end": end, "filed": "2025-05-01", "accn": "q1", "form": form}
    following = {"start": "2025-04-01", "end": "2025-06-30", "filed": "2025-08-01", "accn": "q2", "form": "10-Q"}
    year = {"start": "2024-01-01", "end": "2024-12-31", "filed": "2025-02-01", "accn": "k", "form": "10-K"}
    gaap = {
        "Revenues": {"units": {"USD": [{**year, "val": 1}]}},
        m.TAG: _node([{**q, "val": 100}, {**q, "end": "2024-12-31", "val": 100}]),
        m.TREASURY[0]: _node([{**q, "val": 20}, {**q, "end": "2024-12-31", "val": 20}]),
        m.WEIGHTED: _node([{**q, "start": "2025-01-01", "val": 81}, {**following, "val": 79},
                           {**following, "start": "2025-01-01", "val": 80}]),
    }
    if issued:
        gaap[m.ISSUED] = _node([{**q, "val": issued}])
    return {"facts": {USGAAP: gaap, "dei": {m.COVER: _node([{**q, "end": cover_date, "val": 80}])}}}


def test_one_row_per_quarter_never_the_year_end_it_repeats():
    (r,) = m.read_entity(_facts())
    assert r["end"] == "2025-03-31" and r["I"] is None
    assert (r["W"], r["W1"]) == (81, 79)
    assert m.rule1(r) and m.rule2(r)
    assert m.read_entity(_facts(issued=100))[0]["I"] == 100


def test_annual_reports_and_distant_cover_pages_stay_out():
    assert m.read_entity(_facts(form="10-K")) == []
    assert m.read_entity(_facts(cover_date="2025-07-25")) == []


def test_one_prolific_issuer_does_not_carry_the_rule():
    good = [{"cik": "a", "ok": True}] * 300
    bad = [{"cik": c, "ok": c != "j"} for c in "bcdefghij"]
    share = m._share(good + bad, lambda r: r["ok"])
    assert share["share"] > 0.95 and share["issuer_share"] == 0.9 and not share["held"]
    assert m._share(good + bad[:-1] + [{"cik": "j", "ok": True}], lambda r: r["ok"])["held"]
    assert not m._share([], lambda r: True)["held"]


def test_known_issuers_never_count():
    (r,) = m.read_entity(_facts())
    for cik, expected in (("0000000001", 1), (m.EVEREST, 0)):
        assert m.judge([{"cik": cik, **r}], set(), m.rule1)["K0"]["reports"] == expected
    assert m.judge([{"cik": "0000000001", **r}], {"0000000001"}, m.rule1)["K0"]["reports"] == 0


def test_missing_archive_exits_3_and_writes_nothing(tmp_path):
    out = tmp_path / "out.json"
    assert m.main(["--archive", str(tmp_path / "absent.zip"), "--out", str(out)]) == 3
    assert not out.exists()
