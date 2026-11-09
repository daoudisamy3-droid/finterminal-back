"""Lot 8b-3 — l'écart estimé, sa fenêtre, et les trois `null` nommés.

Tout est hors réseau : `estimate_spread` est pure, et la simulation qui a
tranché la fenêtre vit dans `scripts/measure_edge_fenetre.py`. Ce qui se teste
ici, c'est que le service applique les décisions mesurées
(`docs/phase0/edge-fenetre.md`) et qu'il ne fabrique jamais un nombre.
"""

import math

import numpy as np

from app.services.spread_edge import (
    MEASUREMENT_FLOOR,
    MIN_SESSIONS,
    REASON_FLOOR,
    REASON_INSUFFICIENT,
    REASON_UNDEFINED,
    SIMULATION_BAND,
    WINDOW_SESSIONS,
    edge,
    estimate_spread,
)

SEED = 20261109


def _simulated_rows(spread: float, days: int, ticks: int = 390) -> list[dict]:
    """Le schéma de l'article, celui des deux Phases 0 : prix efficace en marche
    aléatoire (σ quotidien 2 %), chaque transaction au bid ou à l'ask."""
    rng = np.random.default_rng(SEED)
    steps = rng.normal(0.0, 0.02 / np.sqrt(ticks), size=days * ticks)
    p = np.cumsum(steps)
    side = rng.choice([-1.0, 1.0], size=p.size)
    obs = np.exp(p + side * spread / 2.0).reshape(days, ticks)
    return [
        {
            "date": f"2026-01-{i % 28 + 1:02d}",
            "open": float(obs[i, 0]),
            "high": float(obs[i].max()),
            "low": float(obs[i].min()),
            "close": float(obs[i, -1]),
        }
        for i in range(days)
    ]


def test_the_estimator_recovers_a_KNOWN_spread_on_the_served_window():
    """Le contrôle qui autorise à servir ce nombre : sur 252 séances simulées à
    1,00 % d'écart vrai, l'estimation doit tomber dans la bande mesurée."""
    rows = _simulated_rows(0.01, WINDOW_SESSIONS)
    out = estimate_spread(rows)
    band = next(b for b in SIMULATION_BAND if b["true_spread"] == 0.010)
    assert out["unavailable_reason"] is None
    assert band["p10"] <= out["spread_estimate"] <= band["p90"]
    assert out["sessions"] == WINDOW_SESSIONS


def test_the_window_is_the_LAST_252_sessions_and_nothing_is_dropped():
    """Décision 2 : aucune séance n'est écartée, pas même celle d'un saut —
    retirer une séance fabrique un écart de nuit. Le compte doit le prouver."""
    rows = _simulated_rows(0.01, WINDOW_SESSIONS + 40)
    out = estimate_spread(rows)
    assert out["sessions"] == WINDOW_SESSIONS
    assert out["sessions_dropped"] == 0
    assert out["first_session"] == rows[40]["date"]
    assert out["last_session"] == rows[-1]["date"]


def test_a_JUMP_is_NAMED_and_never_removed():
    """Le témoin TTAN du 2026-09-09 : −30 % en une séance. Le payload doit le
    rendre lisible, et l'estimation doit rester calculée sur la série entière."""
    rows = _simulated_rows(0.01, WINDOW_SESSIONS)
    # Une séance disloquée au milieu, comme la séance témoin.
    for key in ("open", "high", "low", "close"):
        rows[120][key] *= 0.70
    out = estimate_spread(rows)
    assert out["sessions"] == WINDOW_SESSIONS
    assert out["sessions_dropped"] == 0
    # Le saut est VU : ~30 % en valeur absolue, donc bien au-dessus du bruit.
    assert out["max_abs_daily_return"] > 0.25
    # Et l'estimation existe quand même, avec sa bande.
    assert out["spread_estimate"] is not None


def test_a_TOO_SHORT_series_is_null_with_its_reason():
    out = estimate_spread(_simulated_rows(0.01, MIN_SESSIONS - 1))
    assert out["spread_estimate"] is None
    assert out["unavailable_reason"] == REASON_INSUFFICIENT
    assert out["simulation_band"] is None


def test_an_estimate_UNDER_the_floor_is_refused_not_served():
    """À 0,10 % vrai, la médiane de l'estimateur rend 0,13 % et sa demi-bande
    fait 76 % du nombre, même sur 252 séances. On refuse de servir ce qui ne se
    distingue plus du biais — et la raison le dit."""
    rows = _simulated_rows(0.0001, WINDOW_SESSIONS)
    out = estimate_spread(rows)
    assert out["spread_estimate"] is None
    assert out["unavailable_reason"] == REASON_FLOOR
    # Le plancher est servi à côté : l'appelant sait de quoi on parle.
    assert out["measurement_floor"] == MEASUREMENT_FLOOR


def test_an_undefined_estimator_is_null_NEVER_zero():
    """Une série sans variation intra-séance : EDGE rend `nan`, et `nan` n'est
    pas `0`. Un écart nul serait une mesure ; ici c'est une absence."""
    rows = [
        {"date": f"2026-01-{i % 28 + 1:02d}", "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0}
        for i in range(WINDOW_SESSIONS)
    ]
    assert math.isnan(edge([10.0] * 5, [10.0] * 5, [10.0] * 5, [10.0] * 5))
    out = estimate_spread(rows)
    assert out["spread_estimate"] is None
    assert out["unavailable_reason"] == REASON_UNDEFINED


def test_rows_with_a_missing_or_absurd_price_are_not_counted_as_sessions():
    """Une séance sans prix n'est pas une séance : elle sort du compte, elle
    n'est pas remplacée par un zéro ni par la veille."""
    rows = _simulated_rows(0.01, WINDOW_SESSIONS)
    rows.insert(10, {"date": "2026-02-01", "open": None, "high": 1.0, "low": 1.0, "close": 1.0})
    rows.insert(11, {"date": "2026-02-02", "open": 0.0, "high": 0.0, "low": 0.0, "close": 0.0})
    out = estimate_spread(rows)
    assert out["sessions"] == WINDOW_SESSIONS


def test_the_band_served_is_the_one_CLOSEST_to_the_estimate():
    """Servir la bande d'un autre niveau donnerait une précision fausse."""
    rows = _simulated_rows(0.02, WINDOW_SESSIONS)
    out = estimate_spread(rows)
    assert out["simulation_band"]["true_spread"] == 0.020


def test_the_payload_carries_NO_liquidity_verdict():
    """Un écart estimé est une mesure avec sa bande, pas un classement. Les mots
    de verdict ne doivent apparaître nulle part — même doctrine que `/quality`,
    qui ne dit jamais « zone de détresse »."""
    out = estimate_spread(_simulated_rows(0.01, WINDOW_SESSIONS))
    blob = repr(out).lower()
    for mot in ("narrow", "wide", "liquid", "illiquid", "étroit", "large", "liquide"):
        assert mot not in blob
