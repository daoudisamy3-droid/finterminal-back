"""D22-0 : la sonde des onze secteurs lus en même temps ou l'un après l'autre.

Hors réseau : le chemin `--fetch` se teste sur le poste ; ici, les critères
rejoués sur les deux gels commités, et la sortie 3 sans gel.
"""

from __future__ import annotations

import json

from scripts import measure_secteurs_simultanes as m


def _gel(ok_by_mode: dict[str, list[int]], seconds: float = 3.0) -> dict:
    keys = [f"k{i}" for i in range(11)]
    rounds = []
    for mode, oks in ok_by_mode.items():
        for cycle, n in enumerate(oks):
            rounds.append({
                "cycle": cycle, "mode": mode, "series_served": 11,
                "series_s": 1.0, "sectors_s": seconds - 1.0, "log_401": 11 - n,
                "sectors": {k: {"outcome": "ok" if i < n else "none"}
                            for i, k in enumerate(keys)},
            })
    return {"read_at": "x", "yfinance": "0.2.66", "sector_keys": keys, "rounds": rounds}


FULL = [11] * 5


def test_the_committed_freezes_choose_the_sequential_read():
    hot = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    cold = json.loads(m.FROZEN_COLD.read_text(encoding="utf-8"))
    res = m.measure(hot, cold)
    # À chaud seul, C3 aurait pris `borne3` : c'est ce que §2 bis corrige.
    assert res["c3"]["chosen"] == "borne3"
    assert res["c3_bis"]["chosen"] == "sequentiel"
    assert res["cold_modes"]["simultane"]["ok_per_round"] == [1, 6, 9, 11, 6]
    assert res["cold_modes"]["sequentiel"]["full_rounds"] == 5
    assert res["cold_modes"]["sequentiel"]["total_s_median"] == 4.27


def test_a_bound_that_fails_cold_is_never_chosen_even_if_it_holds_hot():
    hot = _gel({"simultane": [9, 11, 11, 11, 11], "borne3": FULL,
                "borne2": FULL, "sequentiel": FULL})
    cold = _gel({"simultane": [1, 6, 9, 11, 6], "borne3": [10, 11, 11, 11, 11],
                 "borne2": FULL, "sequentiel": FULL})
    assert m.measure(hot, cold)["c3_bis"]["chosen"] == "borne2"


def test_nothing_is_chosen_when_the_defect_does_not_reproduce():
    gel = _gel({k: FULL for k in m.MODES})
    res = m.measure(gel)
    assert res["c1"]["verdict"] == "non_reproduit"
    assert res["c3"] == {"chosen": None, "verdict": "sans_objet"}


def test_a_read_slower_than_the_front_timeout_is_not_chosen():
    slow = _gel({"simultane": [9] * 5, "borne3": FULL, "borne2": FULL,
                 "sequentiel": FULL}, seconds=20.0)
    assert m.measure(slow)["c3"]["verdict"] == "echoue"


def test_a_process_that_returned_nothing_counts_as_zero_sectors_read():
    cold = _gel({"simultane": [1] * 5, "borne3": FULL, "borne2": FULL,
                 "sequentiel": FULL})
    first_b3 = next(r for r in cold["rounds"] if r["mode"] == "borne3")
    first_b3.clear()
    first_b3.update({"cycle": 0, "mode": "borne3", "process_failed": True})
    hot = _gel({"simultane": [9] * 5, "borne3": FULL, "borne2": FULL,
                "sequentiel": FULL})
    res = m.measure(hot, cold)
    assert res["cold_modes"]["borne3"]["ok_per_round"][0] == 0
    assert res["c3_bis"]["chosen"] == "borne2"


def test_without_a_freeze_the_probe_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    out = tmp_path / "out.json"
    assert m.main(["--json", str(out)]) == 3
    assert not out.exists()
