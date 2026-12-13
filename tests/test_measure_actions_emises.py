"""Sonde de la dette D160 : le classement d'un exercice, et la sortie 3."""

from __future__ import annotations

from app.services.xbrl_facts import USGAAP
from scripts import measure_actions_emises as m

END = "2025-12-31"


def _facts(tag, issued, treasury, cover, weighted=None, cover_end="2026-01-23"):
    def instant(value, end=END):
        return {"val": value, "end": end, "filed": "2026-01-30", "accn": "a", "form": "10-K"}

    def node(rows):
        return {"units": {"shares": rows}}

    gaap = {
        "Revenues": {"units": {"USD": [{**instant(1), "start": "2025-01-01"}]}},
        m.TAG: node([instant(tag)]),
        m.ISSUED: node([instant(issued)]),
        m.TREASURY[0]: node([instant(treasury)]),
    }
    if weighted:
        gaap[m.WEIGHTED] = node([{**instant(weighted), "start": "2025-01-01"}])
    return {"facts": {USGAAP: gaap, "dei": {m.COVER: node([instant(c, cover_end) for c in cover])}}}


def _class(*args, **kw):
    return [m.classify(r) for r in m.read_entity(_facts(*args, **kw))]


def test_boeing_is_contradicted_and_diodes_confirmed():
    assert _class(1_012_261_159, 1_012_261_159, 227_600_000, [785_347_096]) == ["contradicted"]
    assert _class(45_900_000, 45_900_000, 10_000_000, [45_900_000]) == ["confirmed"]


def test_several_classes_a_split_or_a_comparative_are_not_judged():
    assert _class(100, 100, 30, [70, 5]) == ["no_cover"]
    assert _class(100, 100, 30, [140]) == ["undecided"]
    assert _class(100, 100, 30, [70], cover_end="2027-01-23") == []


def test_the_judge_is_the_weighted_average_not_the_cover():
    row = m.read_entity(_facts(100, 100, 30, [70], weighted=72))[0]
    assert m.closer_to_subtraction(row)
    row = m.read_entity(_facts(100, 100, 30, [70], weighted=99))[0]
    assert not m.closer_to_subtraction(row)


def test_missing_archive_exits_3_and_writes_nothing(tmp_path):
    out = tmp_path / "out.json"
    assert m.main(["--archive", str(tmp_path / "absent.zip"), "--out", str(out)]) == 3
    assert not out.exists()
