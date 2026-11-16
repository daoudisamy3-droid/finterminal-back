"""Phase 0 de R8 : la mesure se rejoue au bit près depuis les relevés figés."""

import json

from scripts import measure_equivalent_euro as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_replay_matches_committed_result():
    assert _result() == json.loads(m.OUT.read_text(encoding="utf-8"))


def test_decision_that_drives_r8_1():
    r = _result()
    assert r["currencies_panel_a"] == ["DKK", "JPY", "USD"]
    d = r["decision"]
    assert d["D1_yahoo_spot_principal"] is True
    assert d["unavailable"] == [] and d["ecb_fallback"] == []
    assert d["ecb_not_covering"] == ["SAR", "TWD"]
    # Le sens `EUR<C>=X` gagne partout : `<C>EUR=X` n'a que quatre chiffres.
    assert {v["yahoo_direction"] for v in r["per_currency"].values()} == {"Y2"}
    worst = max(abs(v["spot_vs_fixing"]) for v in r["per_currency"].values()
                if v["spot_vs_fixing"] is not None)
    assert worst <= m.SPOT_VS_FIXING_GAP


def test_sar_reverse_pair_is_the_wrong_one():
    """Riyal arrimé à 3,75 USD : EURSAR=X tient l'arrimage, SAREUR=X non."""
    raw = json.loads(m.FROZEN.read_text(encoding="utf-8"))["rates"]
    peg = raw["USD"]["Y2"]["price"] * 3.75
    assert abs(raw["SAR"]["Y2"]["price"] / peg - 1) < 0.002
    assert abs((1 / raw["SAR"]["Y1"]["price"]) / peg - 1) > 0.01


def test_relative_step_reads_the_last_decimal():
    assert abs(m.relative_step(0.613) - 0.001 / 0.613) < 1e-12
    assert abs(m.relative_step(1469.1) - 0.1 / 1469.1) < 1e-12


def test_subunits_are_brought_back():
    assert m.unit("GBp") == "GBP" and m.unit("ZAc") == "ZAR" and m.unit("ILA") == "ILS"
    assert m.unit(None) is None and m.unit("JPY") == "JPY"
