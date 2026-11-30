"""Lot 19-0 : la sonde de la contribution à l'écart avec ISDW, hors réseau, sur ses gels."""

import copy
from datetime import date

import pytest

from scripts import measure_contribution_ecart as m


@pytest.fixture(scope="module")
def gels():
    return m._load()


@pytest.fixture(scope="module")
def result(gels):
    return m.contribution(*gels)


def test_les_gels_redonnent_l_indice_servi(gels):
    check = m.reproduce_benchmark(*gels)
    assert check["ok"]
    assert check["carried"] == 4


def test_un_indice_ampute_est_refuse(gels):
    # Sans la clôture de référence (veille de la première séance), le premier
    # rendement d'ISDW n'existe pas : le gel ne redonne plus le servi.
    spec, frozen, bench_spec, bench_frozen = gels
    broken = copy.deepcopy(bench_frozen)
    broken["closes"] = {d: v for d, v in broken["closes"].items() if d >= "2026-03-03"}
    assert not m.reproduce_benchmark(spec, frozen, bench_spec, broken)["ok"]


def test_les_lignes_redonnent_chaque_jour(result):
    # C2 : la somme des lignes est le rendement servi du jour, les poids font 1.
    assert result["c2_worst_day_gap"] <= m.DAY_TOLERANCE
    assert result["c2_worst_weight_gap"] <= m.DAY_TOLERANCE


def test_les_liens_ferment_sur_l_ecart_servi(result, gels):
    served = gels[2]["served"]
    gap = served["twr_cumulative_pct"] - served["benchmark"]["twr_cumulative_pct"]
    assert result["active_gap_pp"] == pytest.approx(gap, abs=m.TOLERANCE_PP)
    assert result["c3_carino_sum_pp"] == pytest.approx(result["active_gap_pp"], abs=m.LINK_TOLERANCE_PP)
    assert result["menchero_sum_pp"] == pytest.approx(result["active_gap_pp"], abs=m.LINK_TOLERANCE_PP)
    # Contributions absolues : elles redonnent le TWR du portefeuille.
    assert result["absolute_carino_sum_pp"] == pytest.approx(result["portfolio_twr_pct"], abs=1e-9)
    # Non liée, la somme laisse un résidu : c'est ce que le lien corrige.
    assert abs(result["unlinked_residual_pp"]) > 0.1


def test_le_choix_du_lien_deplace_une_ligne_de_plus_de_0_10_point(result):
    # C4 tombe : 19-1 sert l'écart Carino − Menchero avec chaque ligne.
    assert not result["c4_carino_alone"]
    assert result["c4_worst_link_gap_pp"] > m.LINK_CHOICE_PP


def test_menchero_sur_un_cas_a_deux_jours():
    # Deux jours, une ligne : la contribution liée est l'écart composé entier.
    p = [(date(2026, 1, 1), 0.10), (date(2026, 1, 2), -0.05)]
    b = [(date(2026, 1, 1), 0.02), (date(2026, 1, 2), 0.01)]
    active = {d: {"X": r - dict(b)[d]} for d, r in p}
    gap = (1.10 * 0.95 - 1) - (1.02 * 1.01 - 1)
    assert m.menchero(active, p, b)["X"] == pytest.approx(gap, abs=1e-15)
    assert m.PB.carino_lines(active, p, b)["X"] == pytest.approx(gap, abs=1e-15)
