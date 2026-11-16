"""Phase 0 de R9 : la mesure se rejoue au bit près depuis les clés figées."""

import json

from scripts import measure_info_normalisees as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_replay_matches_committed_result():
    assert _result() == json.loads(m.OUT.read_text(encoding="utf-8"))


def test_verdicts_that_decide_r9_1():
    d = _result()["decision"]
    assert all(v["passes"] for v in d["c1"].values())
    assert d["c1"]["floatShares"]["served"] == 9
    # Les quatre montants comptables : devise des COMPTES sur les deux paires.
    for k in ("ebitda", "freeCashflow", "totalDebt", "totalCash"):
        assert d["c2"][k]["financial_currency_on_both_pairs"] is True
    # L'EV mêle capitalisation (cotation) et dette (comptes) : il échoue.
    assert d["c2"]["enterpriseValue"]["financial_currency_on_both_pairs"] is False
    assert d["c3"]["over_5pct"] == ["6525.T"]
    assert d["c3"]["ev_not_sum_of_components"] is False
    assert d["c4"]["float_exceeds_shares"] == ["RIO", "RIO.L"]


def test_the_mixed_currency_ev_that_opened_d13():
    rows = json.loads(m.FROZEN.read_text(encoding="utf-8"))["symbols"]
    nvo = rows["NVO"]
    mixed = nvo["marketCap"] + nvo["totalDebt"] - nvo["totalCash"]
    assert abs(nvo["enterpriseValue"] / mixed - 1) < 0.001
    assert nvo["enterpriseToEbitda"] == 1.496
    assert rows["NOVO-B.CO"]["enterpriseToEbitda"] == 7.248
