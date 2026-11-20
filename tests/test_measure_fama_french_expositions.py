"""La sonde de R49-0 : sur quelle fenêtre les expositions Fama-French tiennent-elles ?

Hors réseau : relit le gel de R49-0 et retrouve les nombres de
`docs/phase0/fama-french-expositions.md` à l'identique ; vérifie l'estimateur
sur une simulation à valeur connue, graine fixe.
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from scripts import measure_fama_french_expositions as m


@pytest.fixture(scope="module")
def result():
    return m.compute(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_sources_stop_at_end_of_september_with_51_days_of_lag(result):
    for src in result["sources"].values():
        assert (src["last_date"], src["lag_days"]) == ("2026-09-30", 51)
    assert result["portfolio_sessions"] == {"returns": 474, "first": "2024-12-13", "last": "2026-11-18"}


def test_ten_cutoffs_including_the_30th_of_december(result):
    # Francfort est fermée le 31 décembre : la fin de mois de 2025 est le 30.
    for fam in result["families"].values():
        assert fam["sessions"] == 439
        assert fam["cutoffs"][0] == "2025-12-30" and len(fam["cutoffs"]) == 10


def test_factor_is_summed_over_the_same_span_as_the_portfolio_return(result):
    # Un rendement qui enjambe un jour où une seule place est ouverte reçoit le
    # facteur cumulé sur la même période, pas celui du seul dernier jour.
    assert result["families"]["us"]["sessions_spanning_several_factor_days"] == 8
    assert result["families"]["dev"]["sessions_spanning_several_factor_days"] == 22
    rows = {"2026-01-02": {"F": 0.01}, "2026-01-05": {"F": 0.02}, "2026-01-06": {"F": -0.005}}
    assert m._span(rows, sorted(rows), "2026-01-02", "2026-01-06", "F") == pytest.approx(0.015)
    assert m._span(rows, sorted(rows), "2026-01-06", "2026-01-07", "F") is None


def test_no_window_passes_both_families_so_nothing_is_served(result):
    us, dev = result["families"]["us"]["windows"], result["families"]["dev"]["windows"]
    assert all(us["TOUT"]["passe"].values())
    assert us["TOUT"]["C1_demi_largeur_moyenne"] == 0.234
    assert dev["TOUT"]["C1_demi_largeur_moyenne"] == 0.353
    assert dev["TOUT"]["passe"] == {"C1": False, "C2": True, "C3": True}
    assert dev["TOUT"]["C1_seances_requises_projection"] == 608
    assert result["decision"]["fenetre_retenue"] is None


def test_alpha_is_never_reported(result):
    for fam in result["families"].values():
        for win in fam["windows"].values():
            for point in win["series"]:
                if point is not None:
                    assert list(point["exposures"]) == m.FACTORS


def test_thresholds_are_the_ones_written_before_reading():
    assert m.SEUILS == {"C1_demi_largeur_moyenne_max": 0.30, "C2_part_ecarts_hors_ic_max": 0.10, "C3_bascules_max": 0}


def test_estimator_recovers_known_exposures():
    rng = np.random.default_rng(20261120)
    X = rng.normal(0, 0.01, size=(5000, 6))
    truth = np.array([0.9, 0.4, -0.5, 0.0, 0.2, -0.3])
    y = 0.0002 + X @ truth + rng.normal(0, 0.01, 5000)
    b, se, r2 = m._ols_hc1(y, X)
    assert np.all(np.abs(b - truth) < 3 * se)
    assert len(b) == 6 and 0 < r2 < 1


def test_missing_freeze_exits_3_without_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.measure() == 3
    assert not (tmp_path / "out.json").exists()
