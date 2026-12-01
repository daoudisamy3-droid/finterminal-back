"""La sonde du lot 14-0 : la covariance factorielle B·F·Bᵀ + D contre la VaR du lot 5.

Hors réseau : relit le gel du 2026-12-01 et retrouve les nombres de
`docs/phase0/covariance-factorielle.md` à l'identique ; vérifie la construction
de Σ_F sur une simulation à valeur connue, graine fixe.
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from scripts import measure_covariance_factorielle as m


@pytest.fixture(scope="module")
def result():
    return m.compute(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_us_factors_stop_in_september_developed_in_october(result):
    assert result["sources"]["us_ff5"]["last_date"] == "2026-09-30"
    assert result["sources"]["dev_ff5"]["last_date"] == "2026-10-30"
    assert result["families"]["us"]["derniere_date"]["sessions"] == 439
    assert result["families"]["dev"]["derniere_date"]["sessions"] == 461


def test_factor_covariance_gives_back_the_empirical_one(result):
    # K3 : à 1 % près, la « seconde covariance » est celle que le lot 5 sert déjà.
    assert result["families"]["us"]["derniere_date"]["ratio_factoriel_sur_empirique"] == 0.998
    assert result["families"]["dev"]["derniere_date"]["ratio_factoriel_sur_empirique"] == 0.99
    assert result["criteres"]["K3"] is False


def test_backtest_same_exceptions_as_the_normal_empirical_var(result):
    for fam in result["families"].values():
        exc = fam["controle"]["exceptions"]
        assert exc["factorielle"] == exc["empirique_normale"] == 7
        assert exc["historique"] == 12
    assert result["families"]["dev"]["controle"]["kupiec_p"]["factorielle"] == 0.0437
    assert result["criteres"]["K1"] is False and result["criteres"]["K2"] is True
    assert result["decision"] == "BLOQUE (K1 ou K2)"


def test_thresholds_are_the_ones_written_before_reading():
    assert m.SEUILS == {"K1_kupiec_p_min": 0.05, "K2_ecart_familles_max": 0.10, "K3_ecart_empirique_min": 0.10}
    assert m.WINDOW == 189


def test_factor_covariance_recovers_a_known_structure():
    rng = np.random.default_rng(20261201)
    n = 20000
    X = rng.normal(0, 0.01, size=(n, 6))
    B = rng.normal(0, 0.8, size=(5, 6))
    Y = X @ B.T + rng.normal(0, 0.015, size=(n, 5))  # résidus indépendants : Σ_F doit égaler Σ
    SF, S, r2, _ = m._factor_cov(Y, X)
    truth = B @ (0.0001 * np.eye(6)) @ B.T + 0.015 ** 2 * np.eye(5)
    assert np.allclose(SF, truth, rtol=0.05, atol=2e-6)
    assert np.allclose(SF, S, rtol=0.05, atol=2e-6)
    assert np.all((0 < r2) & (r2 < 1))


def test_historical_var_is_the_order_statistic_of_lot_5():
    losses = np.arange(1, 101, dtype=float)  # 100 pertes : rang ⌈0,05·100⌉ = 5 → 96
    assert m._hist_var(losses) == 96.0


def test_missing_freeze_exits_3_without_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.measure() == 3
    assert not (tmp_path / "out.json").exists()
