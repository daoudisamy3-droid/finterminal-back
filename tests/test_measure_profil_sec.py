"""Phase 0 de R7 : la mesure se rejoue au bit près depuis les points figés."""

import json

from scripts import measure_profil_sec as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_replay_matches_committed_result():
    assert _result() == json.loads(m.OUT.read_text(encoding="utf-8"))


def test_verdicts_that_decide_r7_1():
    r = _result()
    assert r["out_of_coverage"] == ["6525.T", "AIXA.DE"]
    assert r["C1"]["pass"] is True
    # Le seul champ de la feuille qui diverge entre les deux CIK : les places,
    # VIDES côté CIK qui publie les comptes. Le relais lit donc le CIK de la table.
    assert r["C2"]["leaf_fields_diverging"] == ["exchanges"]
    assert {s: v["served_entity_is"] for s, v in r["C2"]["by_issuer"].items()} == {
        "XOM": "table", "CLBK": "table", "DMRC": "table",
    }
    assert r["C3"]["category_with_separator"] == ["DMRC"]
    assert r["C3"]["fiscal_year_end_not_december"] == {"TTAN": "0131"}
    assert r["C4"]["pass"] is True
