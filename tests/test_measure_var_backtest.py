"""Lot 17-0 : le portage d'arch 9 de la sonde, jugé hors réseau.

Les nombres attendus viennent de `docs/phase0/var-backtest.md` : cas R 4.6.1 /
rugarch 1.5.6 transcrits par le test d'arch 9, Table 2 de Bâle (BCBS 1996).
"""

import json
import math

import pytest

from scripts.measure_var_backtest import (
    RESULTS,
    SERIES,
    backtest,
    check_port,
    kupiec_power,
    lr_independence,
    lr_pof,
    traffic_light,
)


def test_portage_egal_a_rugarch_et_a_bale():
    port = check_port()
    assert port["worst_gap"] < 1e-12
    assert all(case["gaps"]["nexc"] == 0 for case in port["cases"].values())
    assert port["basel_table2"]["zones_match"]
    assert port["basel_table2"]["cdf_max_gap"] < 1e-12


def test_bornes_kupiec_et_christoffersen():
    # Aucune exception, puis que des exceptions : les limites de la vraisemblance.
    assert lr_pof(0, 100, 0.05) == pytest.approx(-2 * 100 * math.log1p(-0.05), rel=1e-12)
    assert lr_pof(100, 100, 0.05) == pytest.approx(-2 * 100 * math.log(0.05), rel=1e-12)
    assert lr_independence([False] * 50) == 0.0
    assert lr_independence([True] * 50) == 0.0


def test_piege_p001_sur_une_var_95():
    # 12 exceptions sur 250 : attendu à 95 % (12,5), rouge si on garde p = 0,01.
    flags = [True] * 12 + [False] * 238
    assert traffic_light(flags, 0.05, 250)["zone"] == "green"
    assert traffic_light(flags, 0.01, 250)["zone"] == "red"


def test_region_et_puissance_a_291_jours():
    power = kupiec_power(291, 0.05, (0.075, 0.10))
    assert (power["accept_exceptions_from"], power["accept_exceptions_to"]) == (8, 22)
    assert round(power["power"]["0.075"], 3) == 0.428
    assert round(power["power"]["0.1"], 3) == 0.905


def test_le_gel_redonne_les_mesures_ecrites():
    frozen = json.loads(SERIES.read_text(encoding="utf-8"))
    written = json.loads(RESULTS.read_text(encoding="utf-8"))
    for block in ("portfolio", "portfolio_eur"):
        again = backtest(frozen["blocks"][block]["returns"])
        assert again["exceptions"] == written["blocks"][block]["exceptions"]
        assert again["nobs"] == 291
