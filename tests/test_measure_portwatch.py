"""La sonde de R60-0 : le trafic des détroits et des ports (FMI PortWatch) se sert-il à la requête ?

Hors réseau, sans aléa : relit le gel de R60-0 et retrouve les nombres de
`docs/phase0/portwatch.md` §5 à l'identique — y compris les identités de
tonnage qui tombent à l'égalité exacte, et la décision que le §3 en tire.
"""

from __future__ import annotations

import json

import pytest

from scripts import measure_portwatch as m


@pytest.fixture(scope="module")
def result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_every_chokepoint_is_deep_complete_and_fresh(result):
    assert (result["chokepoints_in_E1"], result["chokepoints_in_E2"], result["deep_by_2019"]) == (28, 28, 28)
    assert result["first_date_global"] == "2019-01-01"
    assert result["E1_rows"] == 11144 and result["present_ok"] == 28
    assert all(v["share"] == 1.0 for v in result["presence"].values())
    assert (result["last_date"], result["freshness_days"]) == ("2026-11-15", 3)
    assert result["non_numeric"]["count"] == 0


def test_zero_transit_days_are_measures_not_gaps(result):
    zeros = {v["name"]: v["zero_total_days"] for v in result["presence"].values() if v["zero_total_days"]}
    assert zeros == {"Magellan Strait": 8, "Windward Passage": 1, "Balabac Strait": 1, "Bering Strait": 227,
                     "Kerch Strait": 103, "Strait of Hormuz": 14}


def test_counts_sum_exactly_but_tonnages_only_to_rounding(result):
    cp, pt = result["identities_chokepoints"], result["identities_ports"]
    assert cp["I1"]["share"] == cp["I2"]["share"] == pt["I5"]["share"] == 1.0
    assert (cp["I3"]["share"], cp["I4"]["share"], pt["I6"]["share"], pt["I7"]["share"]) == (0.2646, 0.5529, 0.4454, 0.4037)
    # Hors protocole : l'écart ne dépasse jamais 4 tonnes, sur des totaux en millions.
    assert (cp["I3"]["max_abs_diff"], cp["I4"]["max_abs_diff"], pt["I6"]["max_abs_diff"], pt["I7"]["max_abs_diff"]) == (3, 1, 4, 4)
    assert result["criteria"]["C5_identities"] == {"chokepoints": False, "ports": False}


def test_the_panel_ports_read_alone_and_fresh(result):
    assert result["ports_ok"] == sorted(m.PANEL)
    assert all(v["rows"] == 396 and v["last_date"] == "2026-11-13" and v["present_share"] == 1.0
               for v in result["ports"].values())
    assert result["ports"]["port1091"]["zero_portcalls_days"] == 119


def test_blocks_fit_and_reads_are_fast(result):
    assert result["block_bytes_compact"] == {"chokepoints": 37309, "ports_max": 1414}
    lat = result["latency_median_s"]
    assert lat["E1"] <= m.LAT_E1_MAX_S and lat["E2"] <= m.LAT_ONE_MAX_S
    assert all(v <= m.LAT_ONE_MAX_S for v in lat["ports"].values())


def test_a_window_with_a_missing_day_is_null_never_zero():
    days = {"2026-01-07": {"n": 1}, "2026-01-06": {"n": 1}}
    assert m._sum_window(days, "2026-01-07", "n", n=2) == 2.0
    assert m._sum_window(days, "2026-01-07", "n", n=3) is None


def test_decision_follows_the_written_rule(result):
    c = result["criteria"]
    assert all(c[k] for k in ("C1_on_request", "C2_coverage", "C3_days_present", "C4_fresh", "C6_values",
                              "C7_ports", "C8_size"))
    assert result["decision"] == "R60-1_on_request_route_with_ports"


def test_missing_freeze_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()
