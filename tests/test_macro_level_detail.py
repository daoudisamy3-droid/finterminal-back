"""R89-4b — un taux, un taux réel ou un écart de crédit en détail.

Gabarit tranché par `docs/phase0/detail-serie-niveau.md` (R89-4) : variations
en points, deux rangs, épisodes fusionnés à 20 séances, blocs mensuel et
« calcul » séparés. Séries synthétiques : la route ne sort jamais vers FRED.
"""

from __future__ import annotations

import asyncio
import json
import math
import typing
from datetime import date, timedelta
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import macro_level_detail as mld
from app.services.fred import FRED_MAX_LIMIT, FredClient
from app.services.macro_extended import GROUPS, spec_for
from app.services.rate_limiter import RateLimiter
from scripts import measure_detail_serie_niveau as probe
from tests.conftest import FakeCache, attach_mock


def _business_days(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _months(start: date, end: date) -> list[date]:
    out, y, m = [], start.year, start.month
    while date(y, m, 1) <= end:
        out.append(date(y, m, 1))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


END = date(2026, 12, 28)
DAYS_1962 = _business_days(date(1962, 1, 2), END)


def _wave(dates: list[date], base: float, amp: float, period: float) -> list[tuple[date, float]]:
    return [(d, round(base + amp * math.sin(i / period), 2)) for i, d in enumerate(dates)]


SYNTHETIC: dict[str, list[tuple[date, float]]] = {
    "DGS10": _wave(DAYS_1962, 6.0, 3.0, 700.0),
    "GS10": _wave(_months(date(1953, 4, 1), date(2026, 11, 1)), 5.0, 2.0, 30.0),
    "T10Y2Y": _wave(DAYS_1962[-6000:], 0.4, 1.0, 300.0),
    "USREC": [(d, 1.0 if d.year in (2001, 2008, 2020) and d.month < 7 else 0.0)
              for d in _months(date(1990, 1, 1), date(2026, 11, 1))],
    "DFII10": _wave(_business_days(date(2003, 1, 2), END), 1.5, 1.5, 400.0),
    "CPIAUCSL": [(d, round(30.0 * 1.003 ** i, 3)) for i, d in
                 enumerate(_months(date(1947, 1, 1), date(2026, 11, 1)))],
    "BAMLC0A0CM": _wave(_business_days(date(2023, 12, 31), END), 1.0, 0.2, 50.0),
    "DRTSCILM": [(d, round(10 * math.sin(i / 5), 1)) for i, d in
                 enumerate(_months(date(1990, 4, 1), date(2026, 10, 1))[::3])],
    # R89-5b — des niveaux. Emplois : une tendance qui croît, en milliers.
    "PAYEMS": [(d, 30_000.0 + 120.0 * i) for i, d in
               enumerate(_months(date(1939, 1, 1), date(2026, 11, 1)))],
    # ON RRP : des dates sans valeur (« . ») et un zéro réel.
    "RRPONTSYD": [(d, None if i % 3 == 0 else (0.0 if i == 4000 else round(1.0 + i / 10, 3)))
                  for i, d in enumerate(_business_days(date(2003, 2, 7), END))],
    # Inscriptions au chômage, hebdomadaires depuis 1967, toujours positives.
    "ICSA": [(date(1967, 1, 7) + timedelta(weeks=i), round(300_000 + 50_000 * math.sin(i / 40), -3))
             for i in range(3129)],
    # Conditions financières, centrées sur zéro : `rate_like`.
    "NFCI": [(date(1971, 1, 8) + timedelta(weeks=i), round(0.5 * math.sin(i / 60), 3))
             for i in range(2920)],
    # Confiance du Michigan : par trimestre avant 1978, des mois sans valeur.
    "UMCSENT": [(d, None if d.year < 1978 and d.month % 3 != 2 else 80.0 + (i % 17))
                for i, d in enumerate(_months(date(1952, 11, 1), date(2026, 11, 1)))],
}

#: Lignes ALFRED de la dernière valeur (2026-11-01) : publiée, puis révisée.
ALFRED: dict[str, list[dict[str, str]]] = {
    "PAYEMS": [
        {"realtime_start": "2026-12-04", "realtime_end": "2026-12-19",
         "date": "2026-11-01", "value": "156400"},
        {"realtime_start": "2026-12-20", "realtime_end": "9999-12-31",
         "date": "2026-11-01", "value": "156480"},
    ],
}


class FredReplay:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.fail = fail or set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        sid = request.url.params["series_id"]
        realtime = "realtime_start" in request.url.params
        if sid in self.fail or (realtime and f"{sid}@alfred" in self.fail):
            return httpx.Response(500, json={})
        if realtime:
            rows = ALFRED[sid]
            return httpx.Response(200, json={"count": len(rows), "observations": rows})
        obs = [
            {"realtime_start": "2026-12-30", "realtime_end": "2026-12-30",
             "date": d.isoformat(), "value": "." if v is None else str(v)}
            for d, v in SYNTHETIC[sid]
        ]
        obs.sort(key=lambda o: o["date"], reverse=True)
        return httpx.Response(200, json={"observations": obs[: int(request.url.params["limit"])]})

    def ids(self) -> list[str]:
        return sorted(r.url.params["series_id"] for r in self.requests)


class MemoryCache(FakeCache):
    enabled = True

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = json.loads(json.dumps(value))
        self.ttls[key] = ttl


def make_app(replay: FredReplay, cache=None, api_key: str | None = "test") -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cache = cache or MemoryCache()
    client = FredClient(api_key=api_key, cache=app.state.cache,
                        limiter=RateLimiter(10_000, capacity=10_000))
    attach_mock(client, replay)
    app.state.fred = client
    return TestClient(app)


def path(key: str) -> str:
    return f"/api/v1/macro/us/series/{key}/detail"


# --- le panel ----------------------------------------------------------------


def test_the_panel_is_the_37_rates_then_the_40_levels_and_the_mcp_schema_says_so():
    """R89-5b ajoute les 40 niveaux mesurés par R89-5 APRÈS les 37 taux."""
    from app.mcp_tools_data import LevelDetailKey

    assert len(mld.RATES_PANEL) == 37
    assert mld.RATES_PANEL == (*GROUPS["rates"], *GROUPS["real_rates"], *GROUPS["credit"])
    assert len(mld.LEVELS_PANEL) == 40 and "NBER_RECESSION" not in mld.LEVELS_PANEL
    assert mld.PANEL == mld.RATES_PANEL + mld.LEVELS_PANEL
    assert typing.get_args(LevelDetailKey) == mld.PANEL
    assert all(spec_for(k) is not None for k in mld.PANEL)


# --- calculs purs ------------------------------------------------------------


def test_a_change_is_served_in_points_with_its_starting_value_and_date():
    """C1 : 5 % → 5,5 % est +0,5 point, jamais +10 %."""
    rows = [(date(2025, 12, 1), 5.0), (date(2026, 11, 27), 5.25), (date(2026, 12, 28), 5.5)]
    changes = mld.changes_in_points(rows)
    assert changes["1y"] == {"from_date": "2025-12-01", "from_value": 5.0, "change": 0.5}
    # Dernière valeur au plus tard le 2026-11-28, jamais une valeur postérieure.
    assert changes["1m"]["from_date"] == "2026-11-27" and changes["1m"]["change"] == 0.25
    # L'histoire ne remonte pas à cinq ans : `null`, pas la première valeur.
    assert changes["5y"] is None and changes["10y"] is None
    assert mld.CHANGE_UNIT == "percentage_points"


def test_a_change_through_zero_stays_a_difference():
    rows = [(date(2025, 12, 26), -0.5), (date(2026, 12, 28), 0.25)]
    assert mld.changes_in_points(rows)["1y"]["change"] == 0.75


def test_the_two_ranks_each_carry_their_base():
    """C2 : le rang depuis l'origine et sur dix ans, chacun avec sa base."""
    old = [(date(1970, 1, 1) + timedelta(days=i), 10.0) for i in range(100)]
    recent = [(date(2020, 1, 1) + timedelta(days=i), float(i)) for i in range(10)]
    ranks = mld.percentiles(old + recent)
    assert ranks["full"] == {"rank": 9.09, "since": "1970-01-01", "values": 110}
    assert ranks["last_10y"] == {"rank": 100.0, "since": "2020-01-01", "values": 10}


def test_less_than_ten_years_serves_no_second_rank():
    rows = [(date(2023, 12, 31) + timedelta(days=i), float(i)) for i in range(800)]
    assert mld.percentiles(rows)["last_10y"] is None


def test_extremes_are_dated_and_ties_keep_the_first_date():
    rows = [(date(2020, 1, 1), 1.0), (date(2021, 1, 1), 3.0), (date(2022, 1, 1), 3.0),
            (date(2023, 1, 1), -1.0)]
    assert mld.extremes(rows) == {
        "max": {"date": "2021-01-01", "value": 3.0},
        "min": {"date": "2023-01-01", "value": -1.0},
    }


def test_a_hole_in_the_history_is_named_not_filled():
    """C0 : le 20 ans s'arrête du 1986-12-31 au 1993-10-01."""
    rows = [(date(1986, 12, 30), 7.0), (date(1986, 12, 31), 7.1), (date(1993, 10, 1), 6.0),
            (date(1993, 10, 4), 6.1)]
    assert mld.gaps(rows, "daily") == [{"from": "1986-12-31", "to": "1993-10-01", "days": 2466}]
    # Un pont de jours fériés n'est pas un trou.
    assert mld.gaps([(date(2026, 12, 24), 1.0), (date(2026, 12, 28), 1.0)], "daily") == []


def test_the_weekly_sampling_keeps_the_last_session_of_each_week():
    rows = [(date(2026, 12, 21) + timedelta(days=i), float(i)) for i in range(5)]
    rows += [(date(2026, 12, 28), 9.0)]
    assert mld.sample_weekly_last(rows) == [(date(2026, 12, 25), 4.0), (date(2026, 12, 28), 9.0)]


def _spread(values: list[float]) -> list[tuple[date, float]]:
    days = _business_days(date(2000, 1, 3), date(2003, 12, 31))
    return list(zip(days, values))


def test_two_runs_within_twenty_sessions_are_one_episode_and_the_next_recession_is_dated():
    """C3 : deux suites séparées par 10 séances au-dessus de zéro font un épisode."""
    values = [0.5] * 10 + [-0.2] * 30 + [0.1] * 10 + [-0.3] * 25 + [0.4] * 300
    rows = _spread(values)
    usrec = [(d, 1.0 if d.year == 2001 and 3 <= d.month <= 11 else 0.0)
             for d in _months(date(1999, 1, 1), date(2003, 12, 1))]
    block = mld.episodes_below_zero(rows, usrec)
    assert block["runs_count"] == 2 and block["merged_count"] == 1
    assert block["recessions_read"] is True and block["last_recession_month"] == "2003-12"
    [episode] = block["episodes"]
    assert episode["start"] == rows[10][0].isoformat() == "2000-01-17"
    assert episode["end"] == rows[74][0].isoformat()
    assert episode["sessions_below_zero"] == 55
    assert episode["ongoing"] is False and episode["starts_during_recession"] is False
    assert episode["next_recession_start"] == "2001-03"
    assert episode["months_to_next_recession"] == 14


def test_the_episodes_are_those_of_the_phase_0_probe():
    """Même règle que la sonde de R89-4, sur une série qui en a plusieurs."""
    values = ([0.2] * 5 + [-0.1] * 25 + [0.3] * 25 + [-0.4] * 22 + [0.1] * 15
              + [-0.2] * 3 + [0.5] * 40 + [-0.1] * 30)
    rows = _spread(values)
    expected = [e for e in probe.episodes_below_zero(rows, mld.MERGE_GAP_SESSIONS)
                if e[2] >= mld.MIN_EPISODE_SESSIONS]
    served = mld.episodes_below_zero(rows, None)["episodes"]
    assert [[e["start"], e["end"], e["sessions_below_zero"]] for e in served] == expected
    assert len(probe.episodes_below_zero(rows, 0)) == mld.episodes_below_zero(rows, None)["runs_count"]
    # La dernière séance est sous zéro : l'épisode n'a pas de fin connue.
    assert served[-1]["ongoing"] is True


def test_an_episode_born_in_a_recession_says_so():
    """1981-12 : la « suivante » est celle de 1990, 104 mois plus tard."""
    rows = _spread([-0.5] * 40 + [0.5] * 40)
    usrec = [(d, 1.0 if d.year == 2000 else 0.0) for d in _months(date(1999, 1, 1), date(2003, 12, 1))]
    usrec[-12] = (usrec[-12][0], 1.0)
    [episode] = mld.episodes_below_zero(rows, usrec)["episodes"]
    assert episode["starts_during_recession"] is True
    assert episode["next_recession_start"] == "2003-01"


def test_unread_recessions_are_not_an_absence_of_recession():
    [episode] = mld.episodes_below_zero(_spread([-0.5] * 40 + [0.5] * 40), None)["episodes"]
    assert episode["next_recession_start"] is None
    assert episode["starts_during_recession"] is None


def test_the_monthly_block_stops_before_the_first_daily_month():
    """C4 : jamais recousu au quotidien."""
    monthly = [(date(1961, 11, 1), 3.9), (date(1961, 12, 1), 4.0), (date(1962, 1, 1), 4.1)]
    block = mld.monthly_long("GS10", monthly, date(1962, 1, 2))
    assert block["points"] == [["1961-11", 3.9], ["1961-12", 4.0]]
    assert block["months"] == 2 and block["first_month"] == "1961-11"


def test_the_approximate_real_rate_is_the_ten_year_minus_a_year_of_inflation():
    """C5 : GS10 moins le glissement annuel du CPI, et rien quand un prix manque."""
    gs10 = [(date(2025, 3, 1), 4.0), (date(2026, 3, 1), 5.0), (date(2026, 4, 1), 5.0)]
    cpi = [(date(2025, 3, 1), 100.0), (date(2026, 3, 1), 103.0), (date(2026, 4, 1), 104.0)]
    block = mld.approx_real_rate(gs10, cpi)
    assert block["points"] == [["2026-03", 2.0]]
    assert block["label"] == "10 ans moins inflation sur un an, calcul"
    assert "taux réel" not in block["label"]


# --- la route ----------------------------------------------------------------


def test_an_unknown_key_is_refused_before_any_call():
    replay = FredReplay()
    response = make_app(replay).get(path("UNEMPLOYMENT"))
    assert response.status_code == 422
    assert response.json()["detail"]["valid_keys"] == list(mld.PANEL)
    assert replay.requests == []


def test_without_a_key_nothing_is_called():
    replay = FredReplay()
    body = make_app(replay, api_key=None).get(path("TREASURY_10Y")).json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "fred_key_missing"}
    assert replay.requests == []


def test_the_ten_year_reads_its_daily_history_and_its_monthly_average_whole():
    replay = FredReplay()
    body = make_app(replay).get(path("treasury_10y")).json()
    assert replay.ids() == ["DGS10", "GS10"]
    assert {r.url.params["limit"] for r in replay.requests} == {str(FRED_MAX_LIMIT)}
    data = body["data"]
    assert body["source"] == "fred" and data["key"] == "TREASURY_10Y"
    assert data["label"] == FredClient.LABELS["TREASURY_10Y"]
    assert data["first_date"] == "1962-01-02" and data["values"] == len(DAYS_1962)
    assert data["sampling"] == "weekly_last" and data["change_unit"] == "percentage_points"
    assert data["episodes_below_zero"] is None and data["approx_real_rate"] is None
    assert data["monthly_long"]["first_month"] == "1953-04"
    assert data["monthly_long"]["months"] == 105
    assert data["percentile"]["last_10y"] is not None
    # Ce que R89-5b ajoute ne change rien à un taux : points, deux rangs, pas de %.
    assert data["percentile_rule"] == "two_windows"
    assert data["change_pct_unavailable_reason"] == "rate_like"
    assert "change_pct" not in data["changes"]["1y"]
    assert data["revisions"] is None and data["missing_values"]["count"] == 0


def test_a_curve_spread_reads_the_nber_recessions_too():
    replay = FredReplay()
    data = make_app(replay).get(path("SPREAD_10Y_2Y")).json()["data"]
    assert replay.ids() == ["T10Y2Y", "USREC"]
    assert data["episodes_below_zero"]["recessions_read"] is True
    assert data["episodes_below_zero"]["episodes"]
    assert data["monthly_long"] is None


def test_the_ten_year_real_rate_carries_the_calculation_block():
    replay = FredReplay()
    data = make_app(replay).get(path("TIPS_10Y")).json()["data"]
    assert replay.ids() == ["CPIAUCSL", "DFII10", "GS10"]
    assert data["approx_real_rate"]["months"] > 800
    assert data["approx_real_rate"]["series_ids"] == ["GS10", "CPIAUCSL"]


def test_a_quarterly_series_is_served_at_its_native_frequency():
    data = make_app(FredReplay()).get(path("SLOOS_CI_LARGE")).json()["data"]
    assert data["sampling"] == "native" and len(data["points"]) == data["values"]
    assert data["gaps"] == []


def test_an_ice_series_says_its_real_start_and_has_no_ten_year_rank():
    data = make_app(FredReplay()).get(path("IG_OAS")).json()["data"]
    assert data["first_date"] == "2024-01-01"  # le 2023-12-31 est un dimanche
    assert data["percentile"]["last_10y"] is None
    assert data["changes"]["5y"] is None
    assert data["note"]


def test_a_mute_side_read_is_named_and_never_cached():
    cache = MemoryCache()
    replay = FredReplay(fail={"USREC"})
    tc = make_app(replay, cache=cache)
    body = tc.get(path("SPREAD_10Y_2Y")).json()
    block = body["data"]["episodes_below_zero"]
    assert body["source"] == "fred" and block["recessions_read"] is False
    assert block["episodes"] and block["episodes"][0]["next_recession_start"] is None
    assert not any("LEVEL_DETAIL" in k for k in cache.store)


def test_a_mute_monthly_read_is_a_named_absence():
    data = make_app(FredReplay(fail={"GS10"})).get(path("TREASURY_10Y")).json()["data"]
    assert data["monthly_long"] == {"unavailable_reason": "source_unavailable"}


def test_a_mute_main_series_is_source_none():
    body = make_app(FredReplay(fail={"DGS10"})).get(path("TREASURY_10Y")).json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "source_unavailable"}


def test_the_computed_payload_is_cached_at_the_ttl_of_its_frequency():
    cache = MemoryCache()
    replay = FredReplay()
    tc = make_app(replay, cache=cache)
    first = tc.get(path("TREASURY_10Y")).json()
    [key] = [k for k in cache.store if "LEVEL_DETAIL" in k]
    assert cache.ttls[key] == CACHE_TTL["macro"]
    replay.requests.clear()
    second = tc.get(path("TREASURY_10Y")).json()
    assert replay.requests == [] and second["cached"] is True
    assert second["data"] == first["data"]


def test_the_heaviest_view_stays_under_the_phase_0_ceiling():
    """C6 : 70 074 octets mesurés sur le vrai 10 ans, plafond 102 400."""
    body = make_app(FredReplay()).get(path("TREASURY_10Y")).json()
    assert len(json.dumps(body, separators=(",", ":"), ensure_ascii=False)) < 102_400


# --- R89-5b : les autres séries, des niveaux ----------------------------------


def test_a_level_change_is_served_in_its_unit_and_in_percent_beside():
    """C1 de R89-5 : 200 → 220 est +20 dans l'unité, et +10 %."""
    rows = [(date(2025, 11, 1), 200.0), (date(2026, 11, 1), 220.0)]
    one_year = mld.changes_in_points(rows, with_pct=True)["1y"]
    assert one_year == {"from_date": "2025-11-01", "from_value": 200.0,
                        "change": 20.0, "change_pct": 10.0}


def test_a_series_touching_zero_gets_no_percent_and_says_why():
    """ON RRP à 0,0 le 2019-11-25 : un % depuis zéro n'existe pas."""
    level = spec_for("RRP_ON")
    assert mld.pct_unavailable_reason(level, [(date(2019, 11, 25), 0.0), (date(2026, 1, 2), 5.0)]) \
        == "history_not_strictly_positive"
    assert mld.pct_unavailable_reason(level, [(date(2019, 11, 25), 0.1)]) is None
    assert mld.pct_unavailable_reason(spec_for("NFCI"), [(date(2020, 1, 3), 1.0)]) == "rate_like"


def test_the_rank_rule_follows_the_two_phase_0():
    """Deux rangs pour un taux (R89-4), un seul pour un niveau, aucun pour une tendance (R89-5)."""
    assert mld.rank_rule("TREASURY_10Y") == "two_windows"
    assert mld.rank_rule("VIX") == "full_history"
    assert mld.rank_rule("NONFARM_PAYROLLS") == "trend_series"
    assert mld.TREND_SERIES <= set(mld.LEVELS_PANEL) and len(mld.TREND_SERIES) == 7
    # Le bilan de la Fed n'en est pas : 8 fins d'année sur 10 sous le 90ᵉ.
    assert "FED_BALANCE_SHEET" not in mld.TREND_SERIES


def test_the_revised_series_are_the_seven_above_the_threshold():
    """C3 de R89-5 : rapport ≥ 0,25 ; inscriptions, commandes et Michigan en dessous."""
    assert set(mld.REVISIONS_MEASURED) == {
        "NONFARM_PAYROLLS", "CAPACITY_UTILIZATION", "JOB_OPENINGS",
        "INDUSTRIAL_PRODUCTION", "QUITS_RATE", "CORPORATE_PROFITS_ADJUSTED",
        "CORPORATE_PROFITS_AFTER_TAX",
    }
    assert all(m["ratio"] >= 0.25 for m in mld.REVISIONS_MEASURED.values())
    assert set(mld.REVISIONS_MEASURED) <= set(mld.LEVELS_PANEL)


def test_the_first_publication_is_the_earliest_vintage_of_the_last_value():
    rows = [
        {"date": "2026-10-01", "realtime_start": "2026-11-06", "value": "1"},
        {"date": "2026-11-01", "realtime_start": "2026-12-20", "value": "3"},
        {"date": "2026-11-01", "realtime_start": "2026-12-04", "value": "2"},
    ]
    assert mld.first_publication(rows, date(2026, 11, 1)) == {
        "first_published": "2026-12-04", "published_values": 2,
    }
    assert mld.first_publication(rows, date(2026, 12, 1)) == {
        "unavailable_reason": "no_vintage_for_last_value",
    }


def test_payrolls_serve_a_percent_no_rank_and_the_first_publication():
    replay = FredReplay()
    data = make_app(replay).get(path("NONFARM_PAYROLLS")).json()["data"]
    assert replay.ids() == ["PAYEMS", "PAYEMS"]
    [alfred] = [r for r in replay.requests if "realtime_start" in r.url.params]
    assert alfred.url.params["realtime_start"] == "2026-11-01"
    assert alfred.url.params["observation_start"] == "2026-11-01"
    assert data["change_unit"] == "thousands_persons"
    assert data["change_pct_unavailable_reason"] is None
    assert data["changes"]["1y"]["change"] == 1440.0
    assert data["changes"]["1y"]["change_pct"] == round((156_480 / 155_040 - 1) * 100, 2)
    assert data["percentile_rule"] == "trend_series" and data["percentile"] is None
    assert "Aucun rang" in data["percentile_note"]
    revs = data["revisions"]
    assert revs["last_value"] == {"first_published": "2026-12-04", "published_values": 2}
    assert revs["measured"]["ratio"] == 4.41
    assert revs["measured"]["vintages"] == ["2025-12-30", "2026-12-29"]
    assert data["sampling"] == "native" and data["episodes_below_zero"] is None


def test_the_on_rrp_names_its_dates_without_value_and_has_no_percent():
    data = make_app(FredReplay()).get(path("RRP_ON")).json()["data"]
    raw = SYNTHETIC["RRPONTSYD"]
    assert data["missing_values"]["count"] == sum(v is None for _, v in raw)
    assert data["values"] == sum(v is not None for _, v in raw)
    assert data["change_unit"] == "billions_usd"
    assert data["change_pct_unavailable_reason"] == "history_not_strictly_positive"
    assert all("change_pct" not in c for c in data["changes"].values() if c)
    assert data["percentile_rule"] == "full_history"
    assert set(data["percentile"]) == {"full"}
    assert data["revisions"] is None and data["sampling"] == "weekly_last"


def test_the_michigan_gaps_before_1978_are_named_not_filled():
    data = make_app(FredReplay()).get(path("CONSUMER_SENTIMENT")).json()["data"]
    assert data["missing_values"]["count"] > 0
    assert data["gaps"] and all(g["to"] < "1978-03-01" for g in data["gaps"])
    assert data["revisions"] is None  # rapport 0,00 : sous le seuil


def test_a_rate_like_level_is_served_in_its_points_with_one_rank():
    data = make_app(FredReplay()).get(path("NFCI")).json()["data"]
    assert data["change_unit"] == "index"
    assert data["change_pct_unavailable_reason"] == "rate_like"
    assert data["percentile_rule"] == "full_history" and set(data["percentile"]) == {"full"}


def test_a_mute_alfred_read_is_named_and_never_cached():
    cache = MemoryCache()
    tc = make_app(FredReplay(fail={"PAYEMS@alfred"}), cache=cache)
    body = tc.get(path("NONFARM_PAYROLLS")).json()
    assert body["source"] == "fred"
    assert body["data"]["revisions"]["last_value"] == {"unavailable_reason": "fred_unavailable"}
    assert body["data"]["revisions"]["measured"]["ratio"] == 4.41
    assert not any("LEVEL_DETAIL" in k for k in cache.store)


def test_the_nber_indicator_is_not_a_level_view():
    replay = FredReplay()
    assert make_app(replay).get(path("NBER_RECESSION")).status_code == 422
    assert replay.requests == []


def test_the_heaviest_level_stays_under_the_phase_0_ceiling():
    """C5 de R89-5 : 78 833 octets mesurés (demandeurs en cours), plafond 102 400."""
    body = make_app(FredReplay()).get(path("INITIAL_CLAIMS")).json()
    assert len(json.dumps(body, separators=(",", ":"), ensure_ascii=False)) < 102_400


def test_the_mcp_tool_relays_the_route_and_says_points_and_no_verdict(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    calls: list[str] = []

    async def fake_relay(route, params=None, **_kw):
        calls.append(route)
        return {"source": "fred", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    tool = {t.name: t for t in asyncio.run(server.list_tools())}["macro_us_series_detail"]
    text = tool.description
    assert "points" in text and "VERDICT" in text and "dix ans" in text
    asyncio.run(server.call_tool("macro_us_series_detail", {"series_key": "TREASURY_10Y"}))
    assert calls == [path("TREASURY_10Y")]
