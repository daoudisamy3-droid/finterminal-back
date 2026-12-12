"""R69 — la sonde du risque géopolitique se rejoue sur son gel, hors réseau."""
from __future__ import annotations

import copy
import json

from scripts.measure_risque_geopolitique import FREEZE, judge, read_page


def _freeze() -> dict:
    return json.loads(FREEZE.read_text(encoding="utf-8"))


def test_the_committed_freeze_meets_the_six_criteria():
    assert judge(_freeze()) == {f"C{i}": True for i in range(1, 7)}


def test_a_page_without_its_reuse_sentence_fails_c4():
    freeze = copy.deepcopy(_freeze())
    freeze["page"]["license_sentence"] = None
    assert judge(freeze)["C4"] is False


def test_an_html_answer_in_place_of_a_file_fails_c2():
    freeze = copy.deepcopy(_freeze())
    freeze["files"]["data_gpr_daily_recent.dta"]["content_type"] = "text/html"
    assert judge(freeze)["C2"] is False


def test_the_data_links_are_read_from_the_page():
    page = '<a href="/gpr_files/data_gpr_export.dta">Stata</a><a href="/gpr_files/GPR_PAPER.pdf">paper</a>'
    assert read_page(page)["files"] == ["https://www.matteoiacoviello.com/gpr_files/data_gpr_export.dta"]
