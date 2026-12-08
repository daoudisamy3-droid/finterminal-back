"""D144-0 — la règle jugée par la sonde, sur des lectures réelles du 2026-12-08."""

from __future__ import annotations

import json

import pytest

from scripts import measure_division_serie as sonde

SPLIT = {"at": 1796740200, "day": "2026-12-08 00:00:00-05:00", "ratio": 0.1}
NAN = float("nan")


@pytest.mark.parametrize(("series", "events", "last", "expected"), [
    # `RC` avant l'ouverture : série déjà regroupée, cours coté à l'ancienne échelle.
    ([["2026-12-07", 4.45, 0.0]], [], ("2026-12-07", 0.445), "cotation"),
    # La même série gardée en cache, relue après le premier échange.
    ([["2026-12-07", 4.45, 0.0]], [SPLIT], ("2026-12-08", 5.0086), "plan"),
    # `RC` après l'ouverture : la série porte sa division.
    ([["2026-12-07", 4.45, 0.0], ["2026-12-08", 4.99, 0.1]], [SPLIT], ("2026-12-08", 5.0086), None),
    # `0SZ.F`, sans échange : cotation ancienne, mais clôtures et plan à la même échelle.
    ([["2026-12-07", 4.834, 0.0], ["2026-12-08", NAN, 0.1]], [SPLIT], ("2026-12-07", 0.4834), None),
    # `EOG`, témoin en séance.
    ([["2026-12-07", 149.61, 0.0], ["2026-12-08", 148.54, 0.0]], [], ("2026-12-08", 148.62), None),
])
def test_the_rule(series, events, last, expected):
    assert sonde.refused(series, events, last) == expected


def test_the_first_rule_misses_a_series_divided_before_any_event():
    """S2 : `AFX.VN`, toute la série divisée par 1,3 et aucune division au plan."""
    row = json.loads(sonde.FREEZE.read_text(encoding="utf-8"))[0]["rows"]["AFX.VN"]
    assert row["events"] == []
    assert sonde.scale(row["series"], ("2026-12-07", 9660.0), 1.3) == "nouvelle"
