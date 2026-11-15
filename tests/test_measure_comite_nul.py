"""La sonde du lot 11c-3c-1a : les trois manières de compter le nul.

Hors réseau, hors base : des parties construites à la main, dont la
vraisemblance a une solution connue.
"""

from __future__ import annotations

import math
import random

import pytest

from scripts import measure_comite_nul as m


def _rows(counts: dict[tuple[int, float], int]) -> list[tuple[int, float]]:
    return [k for k, n in counts.items() for _ in range(n)]


def test_the_decisive_fit_ignores_draws_entirely():
    decisive = {(1, 1.0): 30, (1, 0.0): 10, (-1, 1.0): 20, (-1, 0.0): 20}
    with_draws = dict(decisive)
    with_draws[(1, 0.5)] = 40
    with_draws[(-1, 0.5)] = 7
    assert m._fit_decisive(_rows(with_draws)) == pytest.approx(m._fit_decisive(_rows(decisive)))


def test_the_decisive_fit_recovers_the_closed_form():
    # Deux cellules (x = ±1), deux paramètres : la vraisemblance est saturée,
    # s + δ = logit(30/40), s − δ = logit(20/40), donc δ = logit(0,75) / 2.
    rows = _rows({(1, 1.0): 30, (1, 0.0): 10, (-1, 1.0): 20, (-1, 0.0): 20})
    assert m._fit_decisive(rows) == pytest.approx(math.log(3.0) / 2.0, abs=1e-9)


def test_counting_a_draw_as_half_flattens_the_gap():
    # Mêmes décisives, plus un tiers de nuls : la part du haussier quand A
    # l'est passe de 0,75 à 0,667, l'écart estimé RÉTRÉCIT — le défaut trouvé
    # en 11c-3d-0, reproduit sur un cas fermé.
    rows = _rows({(1, 1.0): 30, (1, 0.0): 10, (-1, 1.0): 20, (-1, 0.0): 20,
                  (1, 0.5): 20, (-1, 0.5): 20})
    assert m._fit_half(rows) < 0.8 * m._fit_decisive(rows)


def test_davidson_needs_at_least_one_draw():
    rows = _rows({(1, 1.0): 30, (1, 0.0): 10, (-1, 1.0): 20, (-1, 0.0): 20})
    assert m._fit_davidson(rows) is None


def test_davidson_recovers_its_own_parameters_on_a_large_sample():
    side, delta = 0.944, 0.4
    nu = m._davidson_nu(side, 0.375)
    rng = random.Random(7)
    rows = []
    for _ in range(40_000):
        x = 1 if rng.random() < 0.5 else -1
        rows.append((x, m._game(rng, "davidson", side + delta * x, 0.375, nu)))
    assert m._fit_davidson(rows) == pytest.approx(delta, abs=0.04)


def test_nu_is_calibrated_on_the_measured_draw_share():
    side = 0.944
    nu = m._davidson_nu(side, 0.375)
    ew, et = math.exp(side), nu * math.exp(side / 2.0)
    assert et / (ew + 1.0 + et) == pytest.approx(0.375)


def test_the_frozen_measure_matches_the_document():
    import json

    frozen = json.loads(m.OUT.read_text(encoding="utf-8"))
    assert frozen["chosen"] == "decisive"
    assert frozen["unbiased"] == ["decisive", "davidson"]
    ind, dav = frozen["worlds"]["independent"], frozen["worlds"]["davidson"]
    assert ind["half_d0.4_n200"]["bias"] == pytest.approx(-0.182)
    assert ind["decisive_d0.4_n200"]["bias"] == pytest.approx(0.009)
    assert ind["davidson_d0.4_n400"]["bias"] == pytest.approx(-0.033)
    assert ind["decisive_d0.4_n50"]["sign_correct"] == pytest.approx(0.79)
    assert frozen["draws_for_sign_floor"]["by_world"]["independent"]["decisive"] == 100
    assert dav["decisive_d0.4_n50"]["rmse"] == pytest.approx(0.43)


def test_a_fixed_role_design_is_not_identified():
    # A toujours haussier : x constant, s et δ confondus — aucune des trois
    # manières ne doit rendre un nombre.
    rows = _rows({(1, 1.0): 30, (1, 0.0): 10, (1, 0.5): 10})
    assert m._fit_half(rows) is None
    assert m._fit_decisive(rows) is None
    assert m._fit_davidson(rows) is None
