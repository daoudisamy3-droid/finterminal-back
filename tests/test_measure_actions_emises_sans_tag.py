"""Sonde de la dette D161 : les deux règles, l'étiquette, et la sortie 3."""

from __future__ import annotations

from app.services.xbrl_facts import USGAAP
from scripts import measure_actions_emises_sans_tag as m


def _facts(tag=100, treasury=20, cover=(80,), issued=None, weighted=None, following=None):
    def node(rows):
        return {"units": {"shares": rows}}

    base = {"end": "2024-12-31", "filed": "2025-01-30", "accn": "a", "form": "10-K"}
    later = {"start": "2025-01-01", "end": "2025-12-31", "filed": "2026-01-30", "accn": "b", "form": "10-K"}
    gaap = {
        "Revenues": {"units": {"USD": [{**base, "start": "2024-01-01", "val": 1}, {**later, "val": 1}]}},
        m.TAG: node([{**base, "val": tag}]),
        m.TREASURY[0]: node([{**base, "val": treasury}]),
    }
    if issued:
        gaap[m.ISSUED] = node([{**base, "val": issued}])
    rows = [{**base, "start": "2024-01-01", "val": weighted}] if weighted else []
    if following:
        rows.append({**later, "val": following})
    if rows:
        gaap[m.WEIGHTED] = node(rows)
    dei = [{**base, "end": "2025-01-20", "val": c} for c in cover]
    return {"facts": {USGAAP: gaap, "dei": {"EntityCommonStockSharesOutstanding": node(dei)}}}


def _row(**kw):
    rows = m.read_entity(_facts(**kw))
    return rows[0] if rows else None


def test_the_cover_page_denounces_without_the_issued_tag():
    r = _row(weighted=82, following=78)
    assert r["I"] is None and m.rule1(r) and m.rule2(r)
    assert r["W"] == 82 and r["W1"] == 78 and m.closer(r, "W1")
    assert not m.rule1(_row(cover=(100,)))
    assert _row(cover=(80, 5)) is None


def test_the_average_holds_the_second_rule_back():
    """Un rachat entre la clôture et la page de garde : la moyenne reste à T."""
    r = _row(weighted=101)
    assert m.rule1(r) and not m.rule2(r)
    # En milliers : toujours « plus proche de S », donc jamais un juge.
    r = _row(weighted=0.1)
    assert m.rule1(r) and not m.usable(r, "W") and not m.rule2(r)


def test_the_issued_tag_labels_the_rule():
    assert m.right(_row(issued=100))
    assert not m.right(_row(issued=120))


def test_missing_archive_exits_3_and_writes_nothing(tmp_path):
    out = tmp_path / "out.json"
    assert m.main(["--archive", str(tmp_path / "absent.zip"), "--out", str(out)]) == 3
    assert not out.exists()
