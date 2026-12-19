"""D220 : un bénéfice net balisé à la mauvaise échelle dans la circulaire n'est jamais servi.

Montants relevés à la SEC (`docs/phase0/benefice-circulaire.md`).
"""

from __future__ import annotations

import asyncio
import importlib
import json

import pytest

from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.services import governance
from app.services.edgar import EDGARService
from tests.test_governance import FakeCache, _async, _Limiter, submissions_with_proxy


def fact(val, end="2023-12-31", start="2023-01-01", form="10-K"):
    return {"start": start, "end": end, "val": val, "form": form}


@pytest.mark.parametrize("years,reports,wrong", [
    # JAKK : mille fois trop, contre le bénéfice avant part des minoritaires.
    ({"2023": 38113000000.0}, {"2023": [38406000, 38113000]}, {"2023"}),
    ({"2025": 3511.0}, {"2025": [3511400000]}, {"2025"}),  # Arista imprime des millions
    ({"2024": 10765.0}, {"2024": [-10764457]}, {"2024"}),  # Duos, perte sans signe
    ({"2024": 4980000000.0}, {"2024": [4980000000]}, set()),  # EOG
    ({"2023": -11850000.0}, {"2023": [-118513000]}, set()),  # Tvardi : un chiffre perdu, pas une échelle
    ({"2025": 1216000.0}, {"2025": [-43310000]}, set()),  # Harmonic : un autre montant
    # Interactive Strength : deux chiffres intervertis, au facteur des autres exercices.
    ({"2024": -34934000000.0, "2025": -23698000000.0},
     {"2024": [-34934000], "2025": [-23968000]}, {"2024", "2025"}),
    # Onto : un seul exercice finit à la date du rapport annuel.
    ({"2021": 142349.0, "2022": 223334.0}, {"2022": [223334000]}, {"2021", "2022"}),
    # Un exercice juste dans la circulaire : celui sans rapport reste servi.
    ({"2021": 7.0, "2022": 5000.0, "2023": 6000000.0},
     {"2022": [5000000], "2023": [6000000]}, {"2022"}),
    ({"2023": 0.0, "2024": None}, {"2023": [5000000], "2024": [5000000]}, set()),
    ({"2023": 12.0}, {}, set()),
])
def test_the_annual_report_proves_the_scale(years, reports, wrong):
    assert governance.misscaled_net_income(years, reports) == wrong


def test_only_annual_figures_of_annual_reports_are_witnesses():
    rows = [fact(38113000), fact(38113000), fact(38113000000, form="DEF 14A"), fact(5, form="10-Q"),
            fact(7, start="2023-10-01"), fact(38406000, form="10-K/A"), {"end": "2023-12-31", "val": 1, "form": "10-K"}]
    assert governance.reported_net_income(rows) == {"2023-12-31": [38113000, 38406000]}


def _service(monkeypatch, answer, years=None):
    monkeypatch.setenv("EDGAR_IDENTITY", "test test@example.invalid")
    service = EDGARService("test-agent", FakeCache(), limiter=_Limiter())
    kept, asked = [], []

    async def keep(key, value, ttl):
        kept.append(value)

    async def miss(key):
        return None

    async def parsed(fn, *args):
        rows = years or [{"fiscal_year_end": "2023-12-31", "net_income": 38113000000.0,
                          "peo_total_comp": 1.0, "scale_errors": ["total_shareholder_return"]},
                         {"fiscal_year_end": None, "net_income": None, "scale_errors": []}]
        return governance.build_payload("JAKK", proxy={}, pay_vs_performance={"years": rows})

    async def get(url, *args, **kwargs):
        asked.append(url)
        return answer(url)

    monkeypatch.setattr(service.cache, "set", keep)
    monkeypatch.setattr(service.cache, "get", miss)
    monkeypatch.setattr(service, "get_submissions_resolved", lambda s: _async((submissions_with_proxy(), None)))
    monkeypatch.setattr(service, "_meeting_votes_fields", lambda *a: _async({}))
    monkeypatch.setattr(service, "_run_metered", parsed)
    monkeypatch.setattr(service, "_get", get)
    return service, kept, asked


def test_the_service_withholds_it_and_names_it(monkeypatch):
    def answer(url):
        if "ProfitLoss" in url:
            return {"units": {"USD": [fact(38113000)]}}
        raise TickerNotFoundError()  # concept jamais balisé : un fait, pas une panne

    service, kept, asked = _service(monkeypatch, answer)
    got = asyncio.run(service.get_governance("JAKK"))
    first = got["pay_vs_performance"]["years"][0]
    assert first["net_income"] is None and first["peo_total_comp"] == 1.0
    assert first["scale_errors"] == ["total_shareholder_return", "net_income"]
    assert got["counters"]["degraded_fields"] == []
    assert kept[0]["pay_vs_performance"]["years"][0] == first
    assert all("/companyconcept/CIK0000320193/us-gaap/" in u for u in asked) and len(asked) == 2


def test_an_outage_is_named_and_never_cached(monkeypatch):
    def answer(url):
        raise SourceUnavailableError("edgar", "HTTP 503")

    service, kept, _ = _service(monkeypatch, answer)
    got = asyncio.run(service.get_governance("JAKK"))
    # Non vérifié : ni servi comme un fait, ni figé sept jours.
    assert got["pay_vs_performance"]["years"][0]["net_income"] is None
    assert got["pay_vs_performance"]["years"][0]["scale_errors"] == ["total_shareholder_return"]
    assert got["counters"]["degraded_fields"] == ["net_income"]
    assert kept == []


def test_the_frozen_population():
    probe = importlib.import_module("scripts.measure_benefice_circulaire")
    raw = json.loads(probe.FROZEN.read_text(encoding="utf-8"))
    dev, new = probe.analyse(raw, "dev"), probe.analyse(raw, "neuf")
    assert (dev["withheld_firms"], new["withheld_firms"]) == (56, 58)
    assert "FedEx Corporation" in new["withheld"]
    for half in (dev, new):
        assert all(value not in reports for rows in half["withheld"].values() for _, value, reports in rows)
