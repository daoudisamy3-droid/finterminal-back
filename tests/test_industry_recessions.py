"""R82-3 : douze industries pendant les récessions.

Les rendements de French ne sont pas commités (copyright) : les séries sont
fabriquées ici, et le module est comparé à la sonde de la Phase 0
(`scripts/measure_recessions_industries.py`), qui calcule sans l'importer. Le
contrôle sur les vraies archives est dans `docs/recessions-par-industrie.md`.
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from datetime import date
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import discovery
from app.services import industry_recessions as R
from scripts import measure_recessions_industries as m

CODES = [c for c, _, _ in R.INDUSTRIES]
PROBE_WINDOW = {"six_months": "six_mois", "full": "entiere"}
PROBE_VARIANT = {"market_subtracted": "marche_retranche", "market_model": "modele"}
MEASURE = json.loads(m.FROZEN.read_text(encoding="utf-8"))["measure"]


def _months(count: int, year: int = 1950) -> list[str]:
    return [f"{year + i // 12}-{i % 12 + 1:02d}" for i in range(count)]


MONTHS = _months(400)
#: (rang du mois 0, durée) : la première est trop tôt pour l'estimation.
RECESSIONS = ((30, 5), (80, 8), (140, 2), (200, 12), (260, 6), (330, 9))


def _flags(months: list[str] = MONTHS, spans=RECESSIONS) -> list[tuple[str, int]]:
    hit = {r + k for r, d in spans for k in range(d)}
    return [(month, int(i in hit)) for i, month in enumerate(months)]


@pytest.fixture(scope="module")
def series() -> tuple[dict[str, list[float]], list[float]]:
    rng = np.random.default_rng(3)
    market = rng.normal(0.8, 4, len(MONTHS))
    industries = {c: [round(float(v), 2) for v in 0.1 * i + (0.5 + 0.1 * i) * market
                      + rng.normal(0, 3, len(MONTHS))] for i, c in enumerate(CODES)}
    return industries, [round(float(v), 2) for v in market]


@pytest.fixture(scope="module")
def built(series) -> dict[str, Any]:
    return R.build(MONTHS, *series, _flags())


def test_every_gap_is_the_one_the_probe_computes(built, series) -> None:
    industries, market = series
    x = np.array(market)
    for row in built["industries"]:
        y = np.array(industries[row["code"]])
        for window, probe_window in PROBE_WINDOW.items():
            lines = row["windows"][window]["recessions"]
            assert [l["first_month"] for l in lines] == [MONTHS[r] for r, _ in RECESSIONS[1:]]
            for line, (rank, duration) in zip(lines, RECESSIONS[1:]):
                for variant, probe_variant in PROBE_VARIANT.items():
                    expected = m.car(y, x, rank, probe_window, duration,
                                     adjusted=probe_variant == "marche_retranche")
                    assert line[f"{variant}_pct"] == round(expected, 2)


def test_the_summary_counts_the_side_and_names_what_holds_the_mean() -> None:
    months = ["a", "b", "c", "d", "e"]
    steady = R.summary([4.0, 5.0, 6.0, 5.0, 4.5], months)
    assert steady["mean_pct"] == 4.9 and steady["same_sign_as_mean"] == 5
    assert steady["beyond_threshold"] is True and steady["falls_below_without"] == []
    # t = 2,98 pour un seuil de 2,78 ; sans `a`, 2,18 pour un seuil relevé à 3,18.
    fragile = R.summary([3.0, 3.0, 0.2, 3.0, 0.5], months)
    assert fragile["beyond_threshold"] is True and "a" in fragile["falls_below_without"]
    flat = R.summary([4.0, -5.0, 6.0, -5.0, 0.5], months)
    assert flat["beyond_threshold"] is False and flat["falls_below_without"] is None


def test_under_four_recessions_there_is_no_mean(series) -> None:
    data = R.build(MONTHS, *series, _flags(spans=RECESSIONS[1:4]))
    block = data["industries"][0]["windows"]["full"]["market_subtracted"]
    assert block["recessions"] == 3 and block["mean_pct"] is None
    assert block["unavailable_reason"] == "fewer_than_four_recessions"
    assert len(data["industries"][0]["windows"]["full"]["recessions"]) == 3


def test_a_recession_too_early_is_named_not_dropped(built) -> None:
    assert built["not_measured"] == [{
        "first_month": MONTHS[30], "windows": ["six_months", "full"],
        "reason": "insufficient_estimation_window"}]


def test_a_recession_under_way_has_no_full_window(series) -> None:
    data = R.build(MONTHS, *series, _flags(spans=(*RECESSIONS[1:], (392, 8))))
    last = data["recessions"][-1]
    assert last["over"] is False
    assert last["market_sum_pct"]["six_months"] is not None
    assert last["market_sum_pct"]["full"] is None
    assert {"first_month": MONTHS[392], "windows": ["full"],
            "reason": "recession_not_over"} in data["not_measured"]


def test_a_window_past_the_last_return_is_not_truncated(series) -> None:
    # USREC va plus loin que les rendements : trois mois seulement sont couverts.
    industries, market = series
    short = {c: v[:335] for c, v in industries.items()}
    data = R.build(MONTHS[:335], short, market[:335], _flags())
    assert {"first_month": MONTHS[330], "windows": ["six_months"],
            "reason": "window_not_complete"} in data["not_measured"]
    later = R.build(MONTHS[:300], {c: v[:300] for c, v in industries.items()},
                    market[:300], _flags())
    assert later["not_measured"][-1]["reason"] == "after_last_return"


def test_a_missing_return_is_null_never_zero(series) -> None:
    industries, market = series
    holed = {**industries, "Hlth": [None if i == 203 else v for i, v in enumerate(industries["Hlth"])]}
    row = R.build(MONTHS, holed, market, _flags())["industries"][CODES.index("Hlth")]
    lines = {l["first_month"]: l for l in row["windows"]["full"]["recessions"]}
    # Le trou est dans la récession de 200 ET dans l'estimation de celle de 260.
    for rank in (200, 260):
        assert lines[MONTHS[rank]]["market_subtracted_pct"] is None
        assert lines[MONTHS[rank]]["reason"] == "missing_return"
    assert row["windows"]["full"]["market_subtracted"]["unavailable_reason"] == R.REASON_TOO_FEW


def test_the_chance_block_is_the_measured_one() -> None:
    assert R.CHANCE["recessions"] == len(MEASURE["events"])
    assert R.CHANCE["draws"] == m.DRAWS
    for window, probe_window in PROBE_WINDOW.items():
        for variant, probe_variant in PROBE_VARIANT.items():
            frozen = MEASURE["windows"][probe_window][probe_variant]
            assert R.CHANCE["windows"][window][variant] == {
                "beyond_threshold": frozen["beyond_threshold"],
                "expected_by_chance": frozen["chance_mean"],
                "chance_at_least_as_many": frozen["chance_at_least_as_many"],
            }
    assert CODES == list(MEASURE["windows"]["entiere"]["modele"]["industries"])


def test_no_judgement_word_enters_the_payload(built) -> None:
    text = json.dumps(built, ensure_ascii=False).lower()
    for word in ("surperform", "attractif", "cher", "surpond", "opportunit", "défensi", "refuge"):
        assert word not in text


# --- Les archives ------------------------------------------------------------------


def _zip(text: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("f.csv", text)
    return out.getvalue()


def _industry_file(months: list[str], title: str = R.INDUSTRY_BLOCK) -> bytes:
    lines = ["Created using the TEST database.", "", f"  {title}", "," + ",".join(CODES)]
    lines += [f"{k.replace('-', '')}," + ",".join(f"  {1 + i / 10:.2f}" for i in range(12)) for k in months]
    lines += ["", "  Average Equal Weighted Returns -- Monthly", "," + ",".join(CODES),
              "195001," + ",".join(["  9.99"] * 12), "", "Copyright TEST"]
    return _zip("\n".join(lines))


def _factor_file(months: list[str]) -> bytes:
    lines = ["Created using the TEST database.", "", ",Mkt-RF,SMB,HML,RF"]
    lines += [f"{k.replace('-', '')},  0.50,  0.00,  0.00,  0.10" for k in months]
    lines += ["", " Annual Factors: January-December ", ",Mkt-RF,SMB,HML,RF", "1950, 1, 1, 1, 1"]
    return _zip("\n".join(lines))


def test_only_the_value_weighted_monthly_block_is_read() -> None:
    parsed = R.parse_archive(_industry_file(MONTHS[:5]), R.INDUSTRY_BLOCK)
    assert parsed["months"] == MONTHS[:5]
    assert parsed["columns"]["NoDur"] == [1.0] * 5
    assert parsed["copyright"] == "Copyright TEST" and "TEST" in parsed["vintage"]


@pytest.mark.parametrize("body", [
    b"<html>robot</html>",
    _industry_file(MONTHS[:5], "Average Equal Weighted Returns -- Monthly"),
    _industry_file([MONTHS[0], MONTHS[2]]),  # un mois manque
    _industry_file([]),
])
def test_an_unexpected_file_is_a_named_absence(body) -> None:
    assert R.parse_archive(body, R.INDUSTRY_BLOCK) is None


def test_the_missing_code_of_the_source_is_null() -> None:
    body = _zip(f"t\n{R.INDUSTRY_BLOCK}\n,NoDur\n195001, -99.99\n195002, 1.00\n")
    assert R.parse_archive(body, R.INDUSTRY_BLOCK)["columns"]["NoDur"] == [None, 1.0]


def test_the_two_files_are_joined_on_their_common_months() -> None:
    joined = R.join(R.parse_archive(_industry_file(MONTHS[:5]), R.INDUSTRY_BLOCK),
                    R.parse_archive(_factor_file(MONTHS[1:8])))
    assert joined["months"] == MONTHS[1:5]
    assert joined["market"] == pytest.approx([0.6] * 4)
    assert len(joined["industries"]["Other"]) == 4


class StubCache:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value


def test_the_client_reads_two_archives_then_caches(monkeypatch) -> None:
    client = R.FrenchClient(cache=StubCache())  # type: ignore[arg-type]
    calls: list[str] = []

    async def fake(url: str):
        calls.append(url)
        return 200, (_industry_file if "Industry" in url else _factor_file)(MONTHS), "Tue"

    monkeypatch.setattr(client, "_download", fake)
    first, reason = asyncio.run(client.get())
    second, _ = asyncio.run(client.get())
    assert reason is None and first is second and len(calls) == 2
    assert [s["copyright"] for s in first["sources"]] == ["Copyright TEST", None]


@pytest.mark.parametrize(("answer", "reason"), [
    (None, "network_error"),
    ((503, b"", None), "http_503"),
    ((200, b"<html>robot</html>", None), "file_unexpected_shape"),
])
def test_a_failure_is_named_and_not_cached(monkeypatch, answer, reason) -> None:
    cache = StubCache()
    client = R.FrenchClient(cache=cache)  # type: ignore[arg-type]

    async def fake(url: str):
        return answer

    monkeypatch.setattr(client, "_download", fake)
    assert asyncio.run(client.get()) == (None, reason)
    assert cache.store == {}


# --- La route -------------------------------------------------------------------------


@pytest.fixture
def client(series):
    industries, market = series

    class _French:
        answer = ({"months": MONTHS, "industries": industries, "market": market,
                   "sources": [{"copyright": "Copyright TEST"}], "source_page": "p",
                   "read_at": "2026-12-13T21:52:44+00:00"}, None)

        async def get(self):
            return self.answer

    class _Fred:
        api_key: str | None = "k"
        rows = [(date.fromisoformat(f"{k}-01"), float(v)) for k, v in _flags()]

        async def get_series_history(self, series_id: str, last_n: int):
            assert series_id == "USREC"
            return self.rows

    app = FastAPI()
    app.include_router(discovery.router)
    app.state.french, app.state.fred = _French(), _Fred()
    return TestClient(app)


URL = "/api/v1/markets/industry-recessions"


def test_the_route_serves_the_calculation_and_its_sources(client, built) -> None:
    body = client.get(URL).json()
    assert body["source"] == "french_data_library"
    sources = body["data"].pop("sources")
    assert sources["returns"][0]["copyright"] == "Copyright TEST"
    assert "USREC" in sources["recessions"]["name"]
    assert body["data"] == json.loads(json.dumps(built))


def test_the_route_names_each_silent_source(client) -> None:
    state = client.app.state
    state.fred.rows = None
    assert client.get(URL).json()["unavailable_reason"] == "fred_unreachable"
    state.french.answer = (None, "network_error")
    assert client.get(URL).json() == {
        "source": "none", "data": None, "unavailable_reason": "french_network_error"}
    state.fred.api_key = None
    assert client.get(URL).json()["unavailable_reason"] == "fred_not_configured"
