"""La sonde du lot 11 : la propriété qui commande le lot, et les nombres du document.

Hors réseau : elle relit `docs/phase0/comite-note-mesures.json`.
"""

from __future__ import annotations

import json

import pytest

from scripts import measure_comite_note as m


def test_a_total_return_read_on_the_adjusted_series_never_drifts():
    # Une série brute, puis la même relue après un dividende détaché en
    # dernière période : les clôtures antérieures baissent toutes du même
    # facteur, le rapport de deux d'entre elles ne bouge pas.
    months = ["2026-01", "2026-02", "2026-03", "2026-04"]
    raw = [100.0, 110.0, 90.0, 95.0]
    before = raw[2] / raw[0] - 1
    factors = m.raw_factors(months, raw, {"2026-04-10": 5.0})
    adjusted = [p * f for p, f in zip(raw, factors)]
    assert adjusted[2] / adjusted[0] - 1 == pytest.approx(before, abs=1e-12)
    # Le NIVEAU, lui, a bougé du rendement du dividende.
    assert adjusted[0] == pytest.approx(100.0 * (1 - 5.0 / 95.0))


def test_the_raw_close_is_rebuilt_from_the_latest_candle_backwards():
    months = ["2026-01", "2026-02", "2026-03"]
    # Dividende de 2 détaché en février sur un brut de 100 : janvier est
    # servi à 98 % de son brut, février et mars intacts.
    factors = m.raw_factors(months, [49.0, 100.0, 104.0], {"2026-02-14": 2.0})
    assert factors == pytest.approx([0.98, 1.0, 1.0])


def test_the_frozen_measure_matches_the_document():
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    result = m.measure(frozen)
    titles = result["titles"]
    # La bougie en cours ne ferme aucune fenêtre.
    assert result["last_complete_month"] == "2026-10"
    assert titles["RIO"]["max_drift_pct"] == pytest.approx(10.465, abs=1e-3)
    assert titles["EOG"]["max_drift_pct"] == pytest.approx(6.206, abs=1e-3)
    flipped = {
        sym: sum(r["windows_with_a_flip"] for r in t["returns"]) for sym, t in titles.items()
    }
    assert flipped == {"RIO": 12, "EOG": 7, "AIXA.DE": 2, "MPWR": 2}
    windows = sum(r["windows"] for t in titles.values() for r in t["returns"])
    assert windows == 192
    # Le pre-mortem du baissier : RIO, juillet -> octobre 2026, -13,59 % en
    # total et -15,37 % en prix. « La ligne a touché -15 % » est vrai ou faux
    # selon la série relue.
    rio_3m = next(r for r in titles["RIO"]["returns"] if r["horizon_months"] == 3)
    case = next(f for f in rio_3m["flipped"] if f["start"] == "2026-07")
    assert case["thresholds_pct"] == [-15]
    assert case["total_pct"] == pytest.approx(-13.59, abs=0.01)
    assert case["price_pct"] == pytest.approx(-15.37, abs=0.01)
