"""R70 — la sonde des facteurs AQR se rejoue sur son gel, hors réseau."""
from __future__ import annotations

import copy
import json

from scripts.measure_facteurs_aqr import FREEZE, judge, read_terms


def _freeze() -> dict:
    return json.loads(FREEZE.read_text(encoding="utf-8"))


def test_the_committed_freeze_fails_on_the_right_to_reuse_alone():
    assert judge(_freeze()) == {f"C{i}": i != 4 for i in range(1, 7)}


def test_a_published_permission_without_prohibition_would_pass_c4():
    freeze = copy.deepcopy(_freeze())
    freeze["terms"] = read_terms("<p>You may copy and redistribute these series with credit.</p>")
    assert judge(freeze)["C4"] is True


def test_the_prohibition_wins_over_a_permission():
    freeze = copy.deepcopy(_freeze())
    freeze["terms"]["permission"] = "You may copy."
    assert judge(freeze)["C4"] is False


def test_silent_terms_fail_c4():
    freeze = copy.deepcopy(_freeze())
    freeze["terms"] = read_terms("<p>All rights reserved.</p>")
    assert judge(freeze)["C4"] is False
