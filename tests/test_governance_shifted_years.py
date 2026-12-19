"""D220-2 : une circulaire qui date ses exercices un an à côté retrouve les vraies dates.

Montants relevés à la SEC (`docs/phase0/exercice-voisin.md`).
"""

from __future__ import annotations

import asyncio
import importlib
import json

import pytest

from app.services import governance
from tests.test_governance_net_income import _service, fact

AMSC = {"2023-03-31": -11111000000.0, "2024-03-31": 6033000000.0, "2025-03-31": -133809000000.0}
AMSC_REPORTS = {"2023-03-31": [-35041000], "2024-03-31": [-11111000],
                "2025-03-31": [6033000], "2026-03-31": [133809000]}


@pytest.mark.parametrize("years,reports,moved", [
    (AMSC, AMSC_REPORTS,
     {"2023-03-31": "2024-03-31", "2024-03-31": "2025-03-31", "2025-03-31": "2026-03-31"}),
    # Harte Hanks : à la bonne échelle, seule la date est fausse.
    ({"2022-12-31": -1570000.0, "2023-12-31": -30298000.0},
     {"2022-12-31": [36776000], "2023-12-31": [-1570000], "2024-12-31": [-30298000]},
     {"2022-12-31": "2023-12-31", "2023-12-31": "2024-12-31"}),
    # Un exercice sans bénéfice suit les autres ; sans rapport voisin, sa date est inconnue.
    ({"2021-12-31": None, "2022-12-31": -1570000.0, "2023-12-31": -30298000.0, "2024-12-31": None},
     {"2022-12-31": [36776000], "2023-12-31": [-1570000], "2024-12-31": [-30298000]},
     {"2021-12-31": "2022-12-31", "2022-12-31": "2023-12-31", "2023-12-31": "2024-12-31", "2024-12-31": None}),
    # Un seul exercice comparé : une coïncidence ne prouve rien.
    ({"2022-12-31": -1570000.0}, {"2022-12-31": [36776000], "2023-12-31": [-1570000]}, {}),
    # Table Trac répète un bénéfice ; ses autres exercices sont à leur date.
    ({"2023-12-31": 1613005.0, "2024-12-31": 1576428.0, "2025-12-31": 1576428.0},
     {"2022-12-31": [1624453], "2023-12-31": [1613005], "2024-12-31": [1576428], "2025-12-31": [1626620]}, {}),
    # Deux échelles différentes ne sont pas une preuve.
    ({"2022-12-31": -1570.0, "2023-12-31": -30298000.0},
     {"2022-12-31": [36776000], "2023-12-31": [-1570000], "2024-12-31": [-30298000]}, {}),
    ({"2022-12-31": 5.0}, {}, {}),
    ({"": 5.0, "2023-12-31": 6.0}, {"2023-12-31": [9]}, {}),
])
def test_the_annual_reports_prove_the_shift(years, reports, moved):
    assert governance.shifted_year_ends(years, reports) == moved


def test_the_whole_row_moves_and_the_scale_is_then_checked():
    rows = [{"fiscal_year_end": e, "fiscal_year_end_tagged": None, "net_income": v,
             "peo_total_comp": 7529025.0, "scale_errors": []} for e, v in AMSC.items()]
    got = governance.withhold_against_reports(rows, {"NetIncomeLoss": AMSC_REPORTS})
    assert got[-1] == {"fiscal_year_end": "2026-03-31", "fiscal_year_end_tagged": "2025-03-31",
                       "net_income": None, "peo_total_comp": 7529025.0, "scale_errors": ["net_income"]}


def test_a_circular_on_its_own_dates_is_untouched():
    rows = [{"fiscal_year_end": "2025-12-31", "fiscal_year_end_tagged": None,
             "net_income": 4980000000.0, "scale_errors": []}]
    assert governance.withhold_against_reports(rows, {"NetIncomeLoss": {"2025-12-31": [4980000000]}}) == rows


def test_every_year_carries_the_tagged_date_field():
    year, = governance.build_pvp_years([{"fiscal_year_end": "2025-12-31", "net_income": 1}])
    assert year["fiscal_year_end_tagged"] is None


def test_the_service_serves_the_true_date(monkeypatch):
    def answer(url):
        return {"units": {"USD": [fact(1000000), fact(38113000, "2024-12-31", "2024-01-01"),
                                  fact(5000000, "2025-12-31", "2025-01-01")]}}

    service, kept, _ = _service(monkeypatch, answer, years=[
        {"fiscal_year_end": "2023-12-31", "net_income": 38113000.0, "scale_errors": []},
        {"fiscal_year_end": "2024-12-31", "net_income": 5000000.0, "scale_errors": []},
    ])
    got = asyncio.run(service.get_governance("HHS"))["pay_vs_performance"]["years"]
    assert [(y["fiscal_year_end"], y["fiscal_year_end_tagged"], y["net_income"]) for y in got] == [
        ("2024-12-31", "2023-12-31", 38113000.0), ("2025-12-31", "2024-12-31", 5000000.0)]
    assert kept[0]["pay_vs_performance"]["years"] == got


def test_the_frozen_population():
    probe = importlib.import_module("scripts.measure_exercice_voisin")
    raw = json.loads(probe.FROZEN.read_text(encoding="utf-8"))
    assert probe.analyse(raw, "dev")["shifted"] == {}
    assert {f["cik"] for f in probe.analyse(raw, "neuf")["shifted"].values()} == {"45919", "880807", "1707753"}
