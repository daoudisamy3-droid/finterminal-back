"""Risque géopolitique (GPR de Caldara et Iacoviello) — R69-1.

Fixtures RÉELLES : `tests/fixtures/gpr/`, les deux `.dta` des auteurs lus le
2026-12-12 (CC BY). Mesures : `docs/phase0/risque-geopolitique.md`.
"""

from __future__ import annotations

import asyncio
import gzip
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services import gpr

FIX = Path(__file__).parent / "fixtures" / "gpr"


def _read(name: str) -> bytes:
    return gzip.decompress((FIX / f"{name}.dta.gz").read_bytes())


@pytest.fixture(scope="module")
def daily() -> dict[str, Any]:
    parsed = gpr.parse(_read("data_gpr_daily_recent"), "daily")
    assert parsed is not None
    return parsed


@pytest.fixture(scope="module")
def monthly() -> dict[str, Any]:
    parsed = gpr.parse(_read("data_gpr_export"), "monthly")
    assert parsed is not None
    return parsed


def test_the_daily_file_runs_from_1985_without_a_hole(daily):
    rows = daily["rows"]
    assert (len(rows), rows[0]["date"], rows[-1]["date"]) == (15316, "1985-01-01", "2026-12-07")
    assert daily["missing_days"] == 0
    assert rows[-1] == {
        "date": "2026-12-07", "gpr": 167.1, "gpr_acts": 254.78, "gpr_threats": 114.43,
    }


def test_the_monthly_file_serves_the_historical_index_from_1900(monthly):
    rows = monthly["rows"]
    assert (len(rows), rows[0]["date"], rows[-1]["date"]) == (1523, "1900-01-01", "2026-11-01")
    assert rows[0]["gprh"] == 87.93
    # Avant 1985 l'indice récent n'existe pas : `null`, jamais 0.
    assert rows[0]["gpr"] is None and rows[0]["gpr_threats"] is None
    assert sum(1 for r in rows if r["gpr"] is None) == 1020
    assert rows[-1]["gpr"] == 119.04 and rows[-1]["gprh"] == 104.63


def test_the_monthly_value_is_the_one_published_not_the_mean_of_the_days(daily, monthly):
    days = [r["gpr"] for r in daily["rows"] if r["date"].startswith("2026-11")]
    mean = sum(days) / len(days)
    served = monthly["rows"][-1]["gpr"]
    assert abs(mean / served - 1) > 0.001


def test_a_file_that_is_not_the_expected_one_is_a_named_absence():
    assert gpr.parse(b"<html>robot</html>", "daily") is None
    # Le mensuel lu à la place du quotidien : colonnes absentes.
    assert gpr.parse(_read("data_gpr_export"), "daily") is None


def test_the_window_is_cut_and_said(daily):
    data = gpr.select(daily, "daily", 30)
    assert len(data["history"]) == 30
    assert data["history"][-1]["date"] == data["latest"]["date"] == "2026-12-07"
    assert data["window"] == {
        "points_requested": 30, "points_served": 30,
        "observations_available": 15316, "truncated": True,
    }


def test_the_authors_and_the_licence_travel_with_the_figures(daily, monthly):
    for parsed, frequency in ((daily, "daily"), (monthly, "monthly")):
        data = gpr.select(parsed, frequency, 12)
        assert "Caldara" in data["citation"] and "Iacoviello" in data["citation"]
        assert data["license"] == "CC BY"
        assert data["source_page"].endswith("/gpr.htm")


def test_the_two_monthly_bases_are_not_merged(monthly):
    bases = gpr.select(monthly, "monthly", 12)["base"]
    assert bases["gpr"] == "1985-2019 = 100" and bases["gprh"] == "1900-2019 = 100"


def test_the_largest_window_fits_the_mcp_ceiling(daily, monthly):
    for parsed, frequency in ((daily, "daily"), (monthly, "monthly")):
        data = gpr.select(parsed, frequency, gpr.MAX_POINTS)
        size = len(json.dumps(data, separators=(",", ":")).encode())
        assert size < 190_000, (frequency, size)


class StubCache:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value


def test_the_client_downloads_one_file_per_frequency_then_caches(monkeypatch):
    client = gpr.GprClient(cache=StubCache())  # type: ignore[arg-type]
    calls: list[str] = []

    async def fake(url: str):
        calls.append(url)
        return 200, _read("data_gpr_daily_recent"), "Fri, 11 Dec 2026 11:40:23 GMT"

    monkeypatch.setattr(client, "_download", fake)
    first, reason = asyncio.run(client.get("daily"))
    second, _ = asyncio.run(client.get("daily"))
    assert reason is None and first is second
    assert calls == [gpr.URLS["daily"]]
    assert first["last_modified"] == "Fri, 11 Dec 2026 11:40:23 GMT"
    assert first["read_at"]


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (None, "network_error"),
        ((503, b"", None), "http_503"),
        ((200, b"<html>robot</html>", None), "file_unexpected_shape"),
    ],
)
def test_a_failure_is_named_and_not_cached(monkeypatch, answer, reason):
    cache = StubCache()
    client = gpr.GprClient(cache=cache)  # type: ignore[arg-type]

    async def fake(url: str):
        return answer

    monkeypatch.setattr(client, "_download", fake)
    assert asyncio.run(client.get("daily")) == (None, reason)
    assert cache.store == {}


class StubGpr:
    def __init__(self, parsed, reason=None) -> None:
        self.parsed, self.reason, self.asked = parsed, reason, []

    async def get(self, frequency: str):
        self.asked.append(frequency)
        return self.parsed, self.reason

    async def close(self) -> None:
        pass


def test_the_route_serves_and_names_its_failure(daily):
    from app.main import app

    url = "/api/v1/macro/geopolitical-risk"
    with TestClient(app) as client:
        app.state.gpr = StubGpr({**daily, "last_modified": None, "read_at": "2026-12-12T18:00:00+00:00"})
        body = client.get(url).json()
        assert body["source"] == "gpr_authors"
        assert len(body["data"]["history"]) == 90  # défaut du quotidien
        assert app.state.gpr.asked == ["daily"]
        assert client.get(url, params={"points": gpr.MAX_POINTS + 1}).status_code == 422
        assert client.get(url, params={"frequency": "weekly"}).status_code == 422

        app.state.gpr = StubGpr(None, "network_error")
        assert client.get(url).json() == {
            "source": "none", "data": None, "unavailable_reason": "network_error",
        }
