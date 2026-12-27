"""Lot 3-0 : la sonde des ratios MSCI / S&P relue sur son gel (hors réseau)."""

import json

from scripts import measure_filtre_sectoriel as m


def _gel():
    with open(m.GEL, encoding="utf-8") as f:
        return json.load(f)["rows"]


def test_gel_redonne_le_payload_mcp_sur_eog():
    assert m.r0(_gel()) == []


def test_criteres_du_gel():
    res = {s: m.analyse(r) for s, r in _gel().items()}
    assert sum(not x["msci_inputs_missing"] for x in res.values()) == 11
    assert sorted(s for s, x in res.items() if x["months_with_cap"] != 36) == ["NAVN", "TTAN"]
    assert res["TTAN"]["sp"] == {"debt": None, "cash": None}
    assert res["TMDX"]["interest_share"] is None  # absent, jamais 0
    assert res["TMDX"]["msci"]["debt"] == 0.486 and res["TMDX"]["sp"]["debt"] == 0.1484


def test_pointe_rio_de_janvier_2026():
    hit, effect = m.spike_effect(_gel()["RIO"])
    assert hit == ["2026-01"] and effect == 0.00776


def test_actions_ramenees_a_l_echelle_des_cours_apres_une_division():
    row = {"shares": {"2024-01-15": 100.0, "2024-07-01": 1000.0}, "splits": {"2024-06-10": 10.0}}
    assert m.shares_at(row, "2024-01") == 1000.0
    assert m.shares_at(row, "2024-07") == 1000.0
    assert m.shares_at(row, "2023-12") is None


def test_marche_haute_de_deux_releves_est_une_pointe():
    row = {"shares": {"a1": 100.0, "a2": 130.0, "a3": 130.05, "a4": 101.0}}
    assert m.spikes(row) == ["a2", "a3"]
