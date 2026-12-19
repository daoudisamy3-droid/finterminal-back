"""D220-3 : la mesure choisie par la société n'est jamais servie à une échelle prouvée fausse.

Montants relevés à la SEC (`docs/phase0/mesure-choisie.md`).
"""

from __future__ import annotations

import asyncio
import importlib
import json

import pytest

from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.services import governance
from tests.test_governance_net_income import _service, fact

SALES, REVENUES, _, OPERATING, PRETAX = governance.MEASURE_CONCEPTS


@pytest.mark.parametrize("years,reports,net_powers,wrong", [
    # Asana : en milliers, alors que son bénéfice est à la bonne échelle.
    ({"2025": 723876.0, "2026": 790806.0},
     {SALES: {"2025": [723876000], "2026": [790806000]}}, set(), {"2025", "2026"}),
    # Enovis : un exercice sur cinq sans correspondance, et une vente imprimée en négatif.
    ({"2022": 1560000.0, "2023": 1693000.0, "2024": -2107600.0, "2025": 2243800.0},
     {SALES: {"2022": [1563101000], "2023": [1807197000], "2024": [2107623000], "2025": [2248049000]}},
     set(), {"2022", "2023", "2024", "2025"}),
    # FactSet : le seul exercice à la bonne échelle reste servi.
    ({"2023": 2085508000000.0, "2024": 2203056000000.0, "2025": 2321748000.0, "2026": 2476256000000.0},
     {SALES: {"2023": [2085508000], "2024": [2203056000], "2025": [2321748000], "2026": [2476256000]}},
     set(), {"2023", "2024", "2026"}),
    # Arista : le bénéfice est faux d'un million, le chiffre d'affaires est juste.
    ({"2024": 7003000000.0, "2025": 9006000000.0},
     {SALES: {"2024": [7003146000], "2025": [9005700000]}}, {-6}, set()),
    # FedEx : un résultat ajusté, que le rapport annuel ne publie pas tel quel.
    ({"2025": 6120.0, "2026": 6611.0},
     {SALES: {"2025": [87926000000], "2026": [94720000000]}}, {-6}, {"2025", "2026"}),
    ({"2025": 6120.0, "2026": 6611.0},
     {SALES: {"2025": [87926000000], "2026": [94720000000]}}, set(), set()),
    # Interactive Strength : une perte bien plus grosse que ses ventes.
    ({"2025": -9625000000.0}, {REVENUES: {"2025": [11530000]}, PRETAX: {"2025": [-23968000]}}, {3}, {"2025"}),
    # Mercer : juste, à côté d'un bénéfice faux.
    ({"2025": 22018000.0}, {SALES: {"2025": [1868070000]}, OPERATING: {"2025": [-397749000]}}, {-3}, set()),
    # PG&E, un bénéfice par action ; Virgin Galactic, un cours de fin d'année.
    ({"2025": 1.5}, {REVENUES: {"2025": [24935000000]}}, {-6}, set()),
    ({"2021": 267.6}, {SALES: {"2021": [3292000]}}, {-3}, set()),
    # Une seule année à une puissance de dix : un hasard.
    ({"2025": 723876.0}, {SALES: {"2025": [723876000]}}, set(), set()),
    ({"2025": None, "2026": 0.0}, {SALES: {"2025": [5], "2026": [5]}}, {3}, set()),
    ({"2025": 5000.0}, {}, {3}, set()),
])
def test_only_a_proven_scale_is_withheld(years, reports, net_powers, wrong):
    assert governance.misscaled_measure(years, reports, net_powers) == wrong


def _rows():
    return [{"fiscal_year_end": f"{y}-12-31", "net_income": 1000000.0, "scale_errors": [],
             "company_selected_measure_value": v} for y, v in ((2024, 7000000000.0), (2025, 8000000000.0))]


def test_the_service_withholds_it_and_keeps_the_net_income(monkeypatch):
    def answer(url):
        if "/NetIncomeLoss." in url:
            return {"units": {"USD": [fact(1000000, f"{y}-12-31", f"{y}-01-01") for y in (2024, 2025)]}}
        if "/Revenues." in url:
            return {"units": {"USD": [fact(7000000, "2024-12-31", "2024-01-01"),
                                      fact(8000000, "2025-12-31", "2025-01-01")]}}
        raise TickerNotFoundError()

    service, kept, asked = _service(monkeypatch, answer, years=_rows())
    got = asyncio.run(service.get_governance("AMSC"))["pay_vs_performance"]["years"]
    assert [(y["net_income"], y["company_selected_measure_value"], y["scale_errors"]) for y in got] == [
        (1000000.0, None, ["company_selected_measure_value"])] * 2
    assert len(asked) == 7 and kept[0]["pay_vs_performance"]["years"] == got


def test_an_outage_serves_neither_and_is_never_cached(monkeypatch):
    def answer(url):
        if "/Revenues." in url:
            raise SourceUnavailableError("edgar", "HTTP 503")
        return {"units": {"USD": []}}

    service, kept, _ = _service(monkeypatch, answer, years=_rows())
    got = asyncio.run(service.get_governance("AMSC"))
    first = got["pay_vs_performance"]["years"][0]
    assert first["net_income"] is None and first["company_selected_measure_value"] is None
    assert first["scale_errors"] == []
    assert got["counters"]["degraded_fields"] == ["net_income", "company_selected_measure_value"]
    assert kept == []


def test_the_frozen_population():
    probe = importlib.import_module("scripts.measure_mesure_choisie")
    raw = json.loads(probe.FROZEN.read_text(encoding="utf-8"))
    dev, new = probe.analyse(raw, "dev"), probe.analyse(raw, "neuf")
    assert (dev["withheld_firms"], new["withheld_firms"]) == (14, 12)
    assert dev["equal_but_withheld"] == new["equal_but_withheld"] == 0
    assert {"Elastic N.V.", "AMERICAN SUPERCONDUCTOR CORP /DE/"} <= set(new["withheld"])
