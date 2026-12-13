"""R82-0 : le calcul de la sonde, contre des valeurs connues d'avance."""

from __future__ import annotations

import numpy as np
import pytest

from scripts import measure_etudes_evenements as m

SESSIONS = ["2026-11-05", "2026-11-06", "2026-11-09", "2026-11-10"]
NY = ("America/New_York", (16, 0))


@pytest.mark.parametrize(
    ("instant", "rank"),
    [
        ("2026-11-05T07:30:00-05:00", 0),  # avant l'ouverture
        ("2026-11-05T16:00:00-05:00", 1),  # à la clôture : séance suivante
        ("2026-11-06T22:05:00Z", 2),       # vendredi soir, instant UTC : lundi
        ("2026-11-07", 2),                 # samedi sans heure
        ("2026-11-10T17:00:00-05:00", None),  # la séance suivante n'existe pas encore
        ("2026-10-20", None),              # la série ne couvre pas la date
    ],
)
def test_day_zero(instant, rank):
    assert m.day_zero(SESSIONS, instant, *NY) == rank


def _market(beta: float = 1.5, alpha: float = 0.001) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(1)
    x = rng.normal(0, 0.01, 200)
    return alpha + beta * x, x


def test_abnormal_recovers_a_planted_shock():
    y, x = _market()
    y = y.copy()
    y[150] += 0.08
    values, sigma = m.abnormal(y, x, 150, 120)
    assert values == pytest.approx([0, 0.08, 0], abs=1e-12)
    assert sigma == pytest.approx(0, abs=1e-12)


def test_estimation_stops_eleven_sessions_before():
    y, x = _market()
    y = y.copy()
    y[140] += 0.5  # séance -10 : hors estimation
    assert m.abnormal(y, x, 150, 120)[1] == pytest.approx(0, abs=1e-12)
    y[139] += 0.5  # séance -11 : dedans
    assert m.abnormal(y, x, 150, 120)[1] > 0.01
    assert m.abnormal(y, x, 150, 120, skip={139})[1] == pytest.approx(0, abs=1e-12)


def test_abnormal_refuses_a_short_history():
    y, x = _market()
    assert m.abnormal(y, x, 129, 120) is None
    assert m.abnormal(y, x, 130, 120) is not None
    assert m.abnormal(y, x, 199, 120) is None  # la séance +1 n'a pas eu lieu


def test_missing_frozen_file_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    monkeypatch.setattr(m.sys, "argv", ["x"])
    assert m.main() == 3
    assert not (tmp_path / "absent.json").exists()
