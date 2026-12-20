"""Familles analystes servies par yfinance — chantier du 2026-09-16.

Quatre routes touchées ou créées :

- `/analyst-estimates` : yfinance en repli de FMP, NORMALISÉ vers la forme FMP ;
- `/growth-estimates` : famille neuve, forme propre ;
- `/analyst-actions` : famille neuve, historique daté et BORNÉ des notes ;
- `/price-target` : le repli lit `analyst_price_targets` (cf. test_price_target.py).

Fixtures RÉELLES dans `tests/fixtures/analysts/`, produites par le vrai chemin
du service (`python -m scripts.extract_analyst_fixtures`, `_meta` de chaque
fichier). Mesures : `docs/phase0/analysts-yfinance.md`.

La date du jour est FIGÉE au jour de capture partout où l'ancrage des
exercices en dépend (garde des 400 jours) : sans ça, ces tests casseraient
dans un an pour une raison qui n'a rien à voir avec le code.
"""

from __future__ import annotations

import copy
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from app.config import CACHE_TTL
from app.config_routing import ROUTING_POLICY
from app.exceptions import SourceUnavailableError
from app.services import analysts, normalize
from app.services.estimates_snapshot import rows_from_yfinance

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "analysts"
CAPTURE_DAY = date(2026, 9, 16)
CAPTURE_NOW = datetime(2026, 9, 16, 13, 38, tzinfo=timezone.utc)


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _payload(name: str) -> Any:
    return _fixture(name)["payload"]


@pytest.fixture(autouse=True)
def _capture_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fige l'horloge des fixtures, l'INSTANT comme le JOUR.

    `now_utc` est ce que lit la fenêtre de `/analyst-actions` : sans lui, le
    test de la route jugeait une fixture gelée contre le temps réel.
    """
    monkeypatch.setattr(analysts, "now_utc", lambda: CAPTURE_NOW)
    monkeypatch.setattr(analysts, "today_utc", lambda: CAPTURE_DAY)


# --- /analyst-estimates : le normalizer --------------------------------------


def test_aapl_is_dated_on_its_september_fiscal_year_not_on_december():
    """Le cas que la Phase 0 n'avait pas pu mesurer : un exercice décalé.

    `nextFiscalYearEnd` = 2026-09-27, `endDate` de `0y` = 2026-09-30 (arrondi
    au mois par Yahoo), et `yearAgoEps` de `0y` = 7,46, le BPA dilué FY2025
    du compte de résultat : `0y` est bien FY2026.
    """
    rows = normalize.yfinance_estimates_to_fmp(_payload("estimates_aapl"), "AAPL", CAPTURE_DAY)

    assert [r["date"] for r in rows] == ["2027-09-27", "2026-09-27"]
    assert [r["periodLabel"] for r in rows] == ["+1y", "0y"]
    assert [r["sourcePeriodEnd"] for r in rows] == ["2027-09-30", "2026-09-30"]
    current = rows[1]
    assert current["epsAvg"] == 8.81483
    assert current["yearAgoEps"] == 7.46
    assert current["revenueAvg"] == 477657817030
    assert current["numAnalystsEps"] == 39
    assert current["numAnalystsRevenue"] == 40


def test_the_row_carries_every_fmp_key_plus_the_documented_extras_only():
    """Même contrat que FMP : le front lit `date`, `revenueAvg`, `epsAvg`…"""
    fmp_row = json.loads(
        (FIXTURES.parent / "estimates" / "fmp_bac_2026_09_06.json").read_text(encoding="utf-8")
    )[0]
    rows = normalize.yfinance_estimates_to_fmp(_payload("estimates_eog"), "EOG", CAPTURE_DAY)

    for row in rows:
        assert set(fmp_row) <= set(row)
        assert set(row) - set(fmp_row) == set(normalize.YF_ESTIMATE_EXTRA_KEYS)
    assert tuple(fmp_row) == normalize.FMP_ESTIMATE_KEYS


def test_the_concepts_yfinance_does_not_publish_are_null_never_zero():
    rows = normalize.yfinance_estimates_to_fmp(_payload("estimates_eog"), "EOG", CAPTURE_DAY)

    for row in rows:
        for prefix in ("ebitda", "ebit", "netIncome", "sgaExpense"):
            for suffix in ("Low", "Avg", "High"):
                assert row[f"{prefix}{suffix}"] is None


def test_only_the_two_annual_periods_are_served_never_the_quarters():
    for name in ("estimates_aapl", "estimates_eog", "estimates_aixa_de", "estimates_rio_l"):
        rows = normalize.yfinance_estimates_to_fmp(_payload(name), "X", CAPTURE_DAY)
        assert [r["periodLabel"] for r in rows] == ["+1y", "0y"], name


def test_rio_l_forecasts_in_dollars_while_it_trades_in_pence():
    """RIO.L 8,43 contre ADR 8,65 : des dollars, pas des pence.

    Les fixtures `estimates_rio*` datent d'avant D225 : leur payload n'a pas
    `estimate_currencies`, donc le consensus y est SANS devise (`null`) et
    jamais la `financialCurrency` des comptes. Les chiffres, eux, restent
    comparables d'une ligne à l'autre du groupe.
    """
    rio_l = normalize.yfinance_estimates_to_fmp(_payload("estimates_rio_l"), "RIO.L", CAPTURE_DAY)
    rio = normalize.yfinance_estimates_to_fmp(_payload("estimates_rio"), "RIO", CAPTURE_DAY)

    assert {r["reportedCurrency"] for r in rio_l} == {None}
    assert rio_l[1]["epsAvg"] == pytest.approx(rio[1]["epsAvg"], rel=0.05)
    # Deux panels différents sur deux lignes du même groupe : 19 contre 6.
    assert (rio_l[1]["numAnalystsEps"], rio[1]["numAnalystsEps"]) == (19, 6)
    aixa = normalize.yfinance_estimates_to_fmp(_payload("estimates_aixa_de"), "AIXA.DE", CAPTURE_DAY)
    assert {r["reportedCurrency"] for r in aixa} == {None}


# --- D225 : la devise du CONSENSUS, pas celle des comptes ---------------------

CURRENCY_DAY = date(2026, 12, 20)


@pytest.mark.parametrize(
    ("name", "symbol", "accounts", "eps", "revenue"),
    [
        ("estimates_vale3_sa", "VALE3.SA", "BRL", "USD", "USD"),
        ("estimates_infy_ns", "INFY.NS", "USD", "INR", "INR"),
        ("estimates_tsm", "TSM", "TWD", "USD", "TWD"),
    ],
)
def test_the_consensus_currency_is_yahoos_own_not_the_accounts_currency(
    name, symbol, accounts, eps, revenue
):
    """Mesuré le 2026-12-20 (D225-0) : VALE3.SA servait 40,6 Md « BRL » qui sont des USD."""
    payload = _payload(name)
    assert payload["info"]["financialCurrency"] == accounts

    rows = normalize.yfinance_estimates_to_fmp(payload, symbol, CURRENCY_DAY)

    assert rows
    for row in rows:
        assert row["earningsCurrency"] == eps
        assert row["reportedCurrency"] == eps
        assert row["earningsCurrency"] != accounts
        assert row["revenueCurrency"] == revenue


def test_a_missing_consensus_currency_is_null_never_the_accounts_currency():
    payload = copy.deepcopy(_payload("estimates_vale3_sa"))
    payload["estimate_currencies"] = {}

    rows = normalize.yfinance_estimates_to_fmp(payload, "VALE3.SA", CURRENCY_DAY)

    assert payload["info"]["financialCurrency"] == "BRL"
    for row in rows:
        assert row["earningsCurrency"] is None
        assert row["revenueCurrency"] is None
        assert row["reportedCurrency"] is None


def test_a_period_without_any_analyst_is_not_a_forecast():
    payload = copy.deepcopy(_payload("estimates_eog"))
    payload["earnings_estimate"]["+1y"]["numberOfAnalysts"] = 0
    payload["revenue_estimate"]["+1y"]["numberOfAnalysts"] = 0

    rows = normalize.yfinance_estimates_to_fmp(payload, "EOG", CAPTURE_DAY)

    assert [r["periodLabel"] for r in rows] == ["0y"]


def test_null_is_decided_by_the_count_never_by_the_value():
    """Un BPA prévu à 0 est une vraie prévision ; une valeur sans analyste n'en est pas une."""
    payload = copy.deepcopy(_payload("estimates_eog"))
    payload["earnings_estimate"]["0y"]["avg"] = 0.0
    payload["revenue_estimate"]["0y"]["numberOfAnalysts"] = 0

    row = normalize.yfinance_estimates_to_fmp(payload, "EOG", CAPTURE_DAY)[1]

    assert row["epsAvg"] == 0.0
    assert row["revenueAvg"] is None
    assert row["numAnalystsRevenue"] is None


def test_a_contradicting_source_end_date_refuses_to_date_anything():
    """Passage d'exercice mal synchronisé : ancre et `endDate` à un an d'écart."""
    payload = copy.deepcopy(_payload("estimates_aapl"))
    payload["period_end_dates"]["0y"] = "2027-09-30"

    assert normalize.yfinance_estimates_to_fmp(payload, "AAPL", CAPTURE_DAY) == []
    anchor, reason = normalize.yfinance_estimates_anchor(payload, CAPTURE_DAY)
    assert anchor is None
    assert "endDate" in reason


def test_the_tolerance_covers_the_measured_month_end_rounding_and_no_more():
    payload = copy.deepcopy(_payload("estimates_aapl"))
    payload["period_end_dates"]["0y"] = "2026-10-04"  # 7 jours
    assert normalize.yfinance_estimates_anchor(payload, CAPTURE_DAY)[0] == date(2026, 9, 27)
    payload["period_end_dates"]["0y"] = "2026-10-05"  # 8 jours
    assert normalize.yfinance_estimates_anchor(payload, CAPTURE_DAY)[0] is None


def test_without_the_private_end_date_the_snapshot_rule_alone_applies():
    payload = copy.deepcopy(_payload("estimates_aapl"))
    payload["period_end_dates"] = {}

    rows = normalize.yfinance_estimates_to_fmp(payload, "AAPL", CAPTURE_DAY)

    assert rows[1]["date"] == "2026-09-27"
    assert rows[1]["sourcePeriodEnd"] is None


@pytest.mark.parametrize("today", [date(2025, 7, 1), date(2027, 12, 1)])
def test_the_400_day_guard_of_the_snapshot_applies_here_too(today: date):
    assert normalize.yfinance_estimates_to_fmp(_payload("estimates_aapl"), "AAPL", today) == []


def test_a_missing_fiscal_year_end_serves_nothing():
    payload = copy.deepcopy(_payload("estimates_eog"))
    payload["info"]["nextFiscalYearEnd"] = None

    assert normalize.yfinance_estimates_to_fmp(payload, "EOG", CAPTURE_DAY) == []


@pytest.mark.parametrize("payload", [None, {}, {"info": {}, "earnings_estimate": {}, "revenue_estimate": {}}])
def test_an_empty_source_serves_an_empty_list(payload):
    assert normalize.yfinance_estimates_to_fmp(payload, "X", CAPTURE_DAY) == []


def test_the_api_and_the_snapshot_date_the_same_label_identically():
    """Une révision lue dans `/estimate-revisions` doit se retrouver ici, à la même date."""
    payload = _payload("estimates_aapl")
    api_rows = normalize.yfinance_estimates_to_fmp(payload, "AAPL", CAPTURE_DAY)
    snap_rows, capture = rows_from_yfinance(
        "AAPL",
        {
            "info": {**payload["info"], "numberOfAnalystOpinions": 39},
            "earnings_estimate": payload["earnings_estimate"],
            "revenue_estimate": payload["revenue_estimate"],
        },
        snapshot_date=CAPTURE_DAY,
        fetched_at=CAPTURE_NOW,
    )

    assert capture["status"] == "ok"
    api = {r["periodLabel"]: r["date"] for r in api_rows}
    snap = {r["period_label"]: r["period_end"].isoformat() for r in snap_rows}
    assert api == snap


# --- /growth-estimates -------------------------------------------------------


def test_growth_serves_the_five_periods_against_the_sp500_even_for_a_german_stock():
    data = analysts.growth_payload(_payload("growth_aixa_de"))

    assert [p["period"] for p in data["periods"]] == ["0q", "+1q", "0y", "+1y", "LTG"]
    assert data["index_symbol"] == "SP5"
    assert data["comparisons_available"] == ["index"]
    by = {p["period"]: p for p in data["periods"]}
    assert by["0y"]["stock_trend"] == -0.0322
    assert by["0y"]["index_trend"] == 0.3193
    assert by["0y"]["source_period_end"] == "2026-12-31"
    assert by["LTG"]["stock_trend"] is None
    assert by["LTG"]["source_period_end"] is None
    for period in data["periods"]:
        assert period["industry_trend"] is None and period["sector_trend"] is None


def test_a_period_nobody_covers_is_kept_as_a_trace_with_null_stock_growth():
    by = {p["period"]: p for p in analysts.growth_payload(_payload("growth_rio"))["periods"]}

    assert by["0q"]["stock_trend"] is None
    assert by["0q"]["index_trend"] == 0.4987


def test_the_published_growth_is_relayed_even_when_it_differs_from_a_recomputation():
    """AAPL `0y` : 18,31 % publié contre 18,16 % pour avg / yearAgoEps − 1."""
    growth = {p["period"]: p for p in analysts.growth_payload(_payload("growth_aapl"))["periods"]}
    eps = _payload("estimates_aapl")["earnings_estimate"]["0y"]

    assert growth["0y"]["stock_trend"] == 0.1831
    assert round(eps["avg"] / eps["yearAgoEps"] - 1, 4) == 0.1816


def test_a_growth_starting_from_a_loss_is_served_with_its_base_and_a_flag():
    """D100 : `NAVN` `0y` publie +7 812 % sur une base de −0,0034 $. La valeur
    publiée ne change pas ; la base, la prévision et le drapeau l'accompagnent."""
    year = {p["period"]: p for p in analysts.growth_payload(_payload("growth_navn"))["periods"]}["0y"]

    assert year["stock_trend"] == 78.1206
    assert year["stock_base_eps"] == -0.0034
    assert year["stock_estimate_eps"] == 0.26221
    assert year["eps_currency"] == "USD"
    assert year["base_not_positive"] is True
    assert year["base_unavailable_reason"] is None


def test_a_zero_base_is_flagged_and_a_positive_one_is_not():
    """`ARDX` `0q` : base nulle, la source publie 0,0 qui n'est pas une croissance."""
    ardx = {p["period"]: p for p in analysts.growth_payload(_payload("growth_ardx"))["periods"]}
    navn = {p["period"]: p for p in analysts.growth_payload(_payload("growth_navn"))["periods"]}

    assert ardx["0q"]["stock_base_eps"] == 0.0
    assert ardx["0q"]["base_not_positive"] is True
    assert navn["+1y"]["stock_base_eps"] > 0
    assert navn["+1y"]["base_not_positive"] is False


def test_a_period_without_an_eps_line_says_so_instead_of_a_flag():
    ltg = analysts.growth_payload(_payload("growth_navn"))["periods"][-1]

    assert ltg["period"] == "LTG"
    assert ltg["stock_base_eps"] is None and ltg["base_not_positive"] is None
    assert ltg["base_unavailable_reason"] == "period_without_eps_line"


@pytest.mark.parametrize(
    ("bases", "reason"),
    [
        (None, "eps_table_unreadable"),
        ({}, "period_without_eps_line"),
        ({"0y": {"base": None, "estimate": 1.0, "currency": "USD"}}, "base_not_published"),
    ],
)
def test_an_unread_base_is_null_with_its_reason_never_a_false_flag(bases, reason):
    raw = {"periods": {"0y": {"stockTrend": 0.5}}, "eps_bases": bases}
    row = analysts.growth_payload(raw)["periods"][0]

    assert row["stock_trend"] == 0.5
    assert row["stock_base_eps"] is None
    assert row["base_not_positive"] is None
    assert row["base_unavailable_reason"] == reason


@pytest.mark.parametrize("raw", [None, {}, {"periods": {}}, {"periods": "junk"}])
def test_an_empty_growth_payload_is_none_so_the_chain_says_none(raw):
    assert analysts.growth_payload(raw) is None


# --- /analyst-actions --------------------------------------------------------


def test_the_yahoo_action_codes_become_words_losslessly():
    items = normalize.yfinance_upgrades_downgrades_to_actions(_payload("actions_rio"))

    assert {i["action"] for i in items} == {"upgrade", "downgrade", "maintain", "initiate"}
    raw = {r["Action"] for r in _payload("actions_aapl")}
    assert raw == {"main", "reit", "up", "down", "init"}


def test_an_unknown_action_code_passes_through_untouched():
    items = normalize.yfinance_upgrades_downgrades_to_actions(
        [{"GradeDate": "2026-01-01T00:00:00+00:00", "Firm": "X", "Action": "susp"}]
    )
    assert items[0]["action"] == "susp"


def test_a_zero_price_target_is_an_absence_never_a_number():
    items = normalize.yfinance_upgrades_downgrades_to_actions(_payload("actions_rio"))
    by_firm_date = {(i["firm"], i["date"][:10]): i for i in items}

    init = by_firm_date[("Morgan Stanley", "2026-08-24")]
    assert init["action"] == "initiate"
    assert init["price_target"] == 90.0
    assert init["prior_price_target"] is None
    no_target = by_firm_date[("JP Morgan", "2026-03-09")]
    assert no_target["price_target"] is None and no_target["price_target_action"] is None
    assert all(i["price_target"] != 0 and i["prior_price_target"] != 0 for i in items)


def test_an_empty_previous_grade_is_null():
    items = normalize.yfinance_upgrades_downgrades_to_actions(_payload("actions_eog"))
    seaport = next(i for i in items if i["firm"] == "Seaport Global")

    assert seaport["from_grade"] is None
    assert seaport["to_grade"] == "Neutral"


def test_rows_are_served_newest_first_and_undatable_rows_are_dropped():
    records = [
        {"GradeDate": "2020-01-01T00:00:00+00:00", "Firm": "Old"},
        {"GradeDate": None, "Firm": "Nodate"},
        {"GradeDate": "2026-01-01T00:00:00+00:00", "Firm": ""},
        {"GradeDate": "2025-01-01T00:00:00+00:00", "Firm": "New"},
    ]
    items = normalize.yfinance_upgrades_downgrades_to_actions(records)

    assert [i["firm"] for i in items] == ["New", "Old"]
    assert set(items[0]) == set(normalize.ANALYST_ACTION_KEYS)


def test_the_window_says_how_much_it_cut():
    """AAPL : 250 notes sur 24 mois, 200 servies, et la réponse le DIT."""
    items = normalize.yfinance_upgrades_downgrades_to_actions(_payload("actions_aapl"))
    data = analysts.window_actions(items, months=24, limit=200, now=CAPTURE_NOW)

    window = data["window"]
    assert window["since"] == "2024-09-16"
    assert window["rows_in_window"] == 250
    assert window["rows_served"] == 200 == len(data["items"])
    assert window["truncated"] is True
    assert window["oldest_available"] == "2012-09-12"
    assert window["rows_available"] == len(items)
    assert data["items"][0]["date"] == "2026-09-10T13:14:37+00:00"


def test_a_window_that_fits_is_not_truncated():
    items = normalize.yfinance_upgrades_downgrades_to_actions(_payload("actions_eog"))
    window = analysts.window_actions(items, months=24, limit=200, now=CAPTURE_NOW)["window"]

    assert (window["rows_in_window"], window["rows_served"], window["truncated"]) == (131, 131, False)


def test_the_largest_allowed_answer_stays_under_the_mcp_ceiling():
    """500 lignes au plus : AAPL sur 180 mois, le pire cas mesuré, sous 200 Ko."""
    items = normalize.yfinance_upgrades_downgrades_to_actions(_payload("actions_aapl"))
    data = analysts.window_actions(
        items * 2, months=analysts.ACTIONS_MAX_MONTHS,
        limit=analysts.ACTIONS_MAX_LIMIT, now=CAPTURE_NOW,
    )
    envelope = {"source": "yfinance", "data": data, "symbol": "AAPL", "family": "analyst_actions"}

    assert data["window"]["rows_served"] == analysts.ACTIONS_MAX_LIMIT
    assert len(json.dumps(envelope).encode("utf-8")) < 200_000


@pytest.mark.parametrize(
    "moment,months,expected",
    [
        (datetime(2026, 3, 31, tzinfo=timezone.utc), 1, "2026-02-28"),
        (datetime(2024, 3, 31, tzinfo=timezone.utc), 1, "2024-02-29"),
        (datetime(2026, 1, 15, tzinfo=timezone.utc), 24, "2024-01-15"),
        (datetime(2026, 1, 15, tzinfo=timezone.utc), 13, "2024-12-15"),
    ],
)
def test_months_before_never_invents_a_day(moment, months, expected):
    assert analysts.months_before(moment, months).date().isoformat() == expected


def test_a_refused_listing_was_captured_as_a_refusal():
    """RIO.L : Yahoo répond 404 au module, le service le classe en ticker introuvable."""
    meta = _fixture("actions_rio_l")["_meta"]

    assert meta["raised"] == "TickerNotFoundError"
    assert _fixture("actions_aixa_de")["_meta"]["raised"] == "TickerNotFoundError"


# --- Les routes --------------------------------------------------------------


class _YF:
    def __init__(self, **payloads: Any) -> None:
        self.payloads = payloads
        self.calls: list[tuple[str, str]] = []

    def _serve(self, kind: str, symbol: str) -> Any:
        self.calls.append((kind, symbol))
        value = self.payloads.get(kind)
        if isinstance(value, Exception):
            raise value
        return value

    async def get_upgrades_downgrades(self, symbol: str) -> Any:
        return self._serve("actions", symbol)

    async def get_growth_estimates(self, symbol: str) -> Any:
        return self._serve("growth", symbol)


def _client(yf: _YF):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.state.fmp = None
    app.state.edgar = None
    app.state.yfinance = yf
    return TestClient(app)


def test_the_actions_route_serves_the_window_with_its_envelope():
    yf = _YF(actions=_payload("actions_rio"))
    body = _client(yf).get("/api/v1/ticker/rio/analyst-actions?months=24").json()

    assert body["source"] == "yfinance"
    assert body["family"] == "analyst_actions"
    assert body["symbol"] == "RIO"
    assert body["data"]["window"]["rows_in_window"] == 12
    assert yf.calls == [("actions", "RIO")]


def test_the_actions_route_passes_months_and_limit_through():
    yf = _YF(actions=_payload("actions_aapl"))
    body = _client(yf).get("/api/v1/ticker/AAPL/analyst-actions?months=180&limit=5").json()

    assert body["data"]["window"]["months"] == 180
    assert body["data"]["window"]["rows_served"] == 5


@pytest.mark.parametrize("query", ["limit=501", "limit=0", "months=181", "months=0"])
def test_the_actions_bounds_are_enforced(query: str):
    response = _client(_YF(actions=[])).get(f"/api/v1/ticker/AAPL/analyst-actions?{query}")
    assert response.status_code == 422


def test_a_source_failure_keeps_the_full_shape_and_says_none():
    body = _client(_YF(actions=SourceUnavailableError("yfinance", "HTTP 404"))).get(
        "/api/v1/ticker/RIO.L/analyst-actions"
    ).json()

    assert body["source"] == "none"
    assert body["data"]["items"] == []
    assert set(body["data"]["window"]) == {
        "months", "since", "limit", "rows_in_window", "rows_served",
        "truncated", "rows_available", "oldest_available",
    }
    assert body["data"]["window"]["rows_available"] is None


def test_an_empty_yahoo_history_is_a_fact_served_by_yfinance():
    body = _client(_YF(actions=[])).get("/api/v1/ticker/XYZ/analyst-actions").json()

    assert body["source"] == "yfinance"
    assert body["data"]["window"]["rows_available"] == 0


def test_the_growth_route_serves_the_payload_or_none():
    ok = _client(_YF(growth=_payload("growth_eog"))).get("/api/v1/ticker/EOG/growth-estimates").json()
    empty = _client(_YF(growth={"periods": {}})).get("/api/v1/ticker/ZZZZ/growth-estimates").json()

    assert ok["source"] == "yfinance"
    assert ok["family"] == "growth_estimates"
    assert ok["data"]["index_symbol"] == "SP5"
    assert empty["source"] == "none"
    assert empty["data"] == analysts.empty_growth_payload()


# --- Le service : frontière pandas, cache, versions --------------------------


def test_the_new_families_have_their_own_ttl_and_policy():
    assert CACHE_TTL["analyst_estimates"] == 43200
    assert CACHE_TTL["growth_estimates"] == 43200
    assert CACHE_TTL["price_target"] == 43200
    assert CACHE_TTL["analyst_actions"] == 21600
    assert ROUTING_POLICY["analyst_actions"] == ["yfinance"]
    assert ROUTING_POLICY["growth_estimates"] == ["yfinance"]
    assert ROUTING_POLICY["estimate_revisions"] == ["estimates_snapshot"]


class _RecordingCache:
    def __init__(self) -> None:
        self.keys: list[tuple[str, int]] = []

    async def get(self, key: str) -> Any:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        json.dumps(value)  # un payload caché doit se sérialiser
        self.keys.append((key, ttl))


def _service_with(monkeypatch: pytest.MonkeyPatch, ticker: Any):
    import app.services.yfinance_service as module

    cache = _RecordingCache()
    service = module.YFinanceService(cache)
    monkeypatch.setattr(module.yf, "Ticker", lambda *a, **k: ticker)
    return service, cache


class _FakeAnalysis:
    def __init__(self, trend: Any, index_symbol: Any = "SP5") -> None:
        self._earnings_trend = trend
        self.index_symbol = index_symbol

    def _fetch(self, modules: list) -> Any:
        return {"quoteSummary": {"result": [{"indexTrend": {"symbol": self.index_symbol}}]}}


def _frames():
    """DataFrames reproduisant ceux de la sonde : int64, float64, NaN (RIO)."""
    import pandas as pd

    earnings = pd.DataFrame(
        {"avg": [float("nan"), 8.6537], "low": [float("nan"), 8.39],
         "numberOfAnalysts": [float("nan"), 6.0]},
        index=pd.Index(["0q", "0y"], name="period"),
    )
    revenue = pd.DataFrame(
        {"avg": [0, 62669041990], "numberOfAnalysts": [0, 19]},
        index=pd.Index(["0q", "0y"], name="period"),
    )
    return earnings, revenue


def test_the_estimates_fetcher_crosses_the_pandas_border_cleanly(monkeypatch):
    earnings, revenue = _frames()

    class _Ticker:
        earnings_estimate = earnings
        revenue_estimate = revenue
        info = {"symbol": "RIO", "nextFiscalYearEnd": 1798675200, "financialCurrency": "USD",
                "longName": "ignored"}
        _analysis = _FakeAnalysis([
            {"period": "0q", "endDate": None},
            {"period": "0y", "endDate": "2026-12-31",
             "earningsEstimate": {"earningsCurrency": "USD"},
             "revenueEstimate": {"revenueCurrency": ""}},
        ])

    import asyncio

    service, cache = _service_with(monkeypatch, _Ticker())
    payload = asyncio.run(service.get_analyst_estimates("RIO"))

    assert payload["earnings_estimate"]["0q"]["avg"] is None
    assert type(payload["revenue_estimate"]["0y"]["avg"]) is int
    assert payload["period_end_dates"] == {"0q": None, "0y": "2026-12-31"}
    # D225 : la devise du consensus, une chaîne vide valant « Yahoo se tait ».
    assert payload["estimate_currencies"] == {
        "0q": {"earnings": None, "revenue": None},
        "0y": {"earnings": "USD", "revenue": None},
    }
    assert payload["info"] == {"symbol": "RIO", "nextFiscalYearEnd": 1798675200,
                               "financialCurrency": "USD"}
    assert cache.keys == [("yfinance:ANALYST_ESTIMATES_V2:RIO", 43200)]


def test_the_estimates_fetcher_skips_info_when_nothing_is_served(monkeypatch):
    import asyncio

    import pandas as pd

    class _Ticker:
        earnings_estimate = pd.DataFrame()
        revenue_estimate = pd.DataFrame()
        _analysis = _FakeAnalysis([])

        @property
        def info(self):  # pragma: no cover - ne doit pas être lu
            raise AssertionError(".info appelé sans estimation")

    service, _ = _service_with(monkeypatch, _Ticker())
    payload = asyncio.run(service.get_analyst_estimates("ZZZZ"))

    assert payload["info"] == {}


def test_a_vanished_private_attribute_degrades_to_no_end_dates():
    from app.services.yfinance_service import _trend_end_dates

    assert _trend_end_dates(object()) == {}
    assert _trend_end_dates(type("T", (), {"_analysis": _FakeAnalysis(None)})()) == {}


def test_the_growth_fetcher_reads_the_index_symbol(monkeypatch):
    import asyncio

    import pandas as pd

    class _Ticker:
        growth_estimates = pd.DataFrame(
            {"stockTrend": [0.1831, float("nan")], "indexTrend": [0.3193, 0.122]},
            index=pd.Index(["0y", "LTG"], name="period"),
        )
        _analysis = _FakeAnalysis([{"period": "0y", "endDate": "2026-09-30"}])

    service, cache = _service_with(monkeypatch, _Ticker())
    raw = asyncio.run(service.get_growth_estimates("AAPL"))

    assert raw["index_symbol"] == "SP5"
    assert raw["periods"]["LTG"]["stockTrend"] is None
    assert cache.keys == [("yfinance:GROWTH_ESTIMATES_V2:AAPL", 43200)]
    # Le double n'a pas d'`earnings_estimate` : la croissance sort quand même.
    assert raw["eps_bases"] is None


def test_the_growth_fetcher_reads_the_eps_base_and_its_currency(monkeypatch):
    import asyncio

    import pandas as pd

    analysis = _FakeAnalysis([
        {"period": "0y", "endDate": "2027-01-31",
         "earningsEstimate": {"earningsCurrency": "USD"}},
    ])

    class _Ticker:
        growth_estimates = pd.DataFrame(
            {"stockTrend": [78.1206]}, index=pd.Index(["0y"], name="period"),
        )
        earnings_estimate = pd.DataFrame(
            {"avg": [0.26221], "yearAgoEps": [-0.0034]},
            index=pd.Index(["0y"], name="period"),
        )
        _analysis = analysis

    service, _ = _service_with(monkeypatch, _Ticker())
    raw = asyncio.run(service.get_growth_estimates("NAVN"))

    assert raw["eps_bases"] == {
        "0y": {"base": -0.0034, "estimate": 0.26221, "currency": "USD"}
    }


def test_the_growth_tool_says_a_percentage_from_a_loss_is_flagged(tools):
    text = " ".join(tools["ticker_growth_estimates"].split())
    for needle in ("`base_not_positive`", "`stock_base_eps`", "`stock_estimate_eps`",
                   "`eps_currency`", "`base_unavailable_reason`", "NAVN"):
        assert needle in text, needle


def test_an_empty_yahoo_grade_history_is_an_empty_list_not_an_outage(monkeypatch):
    import asyncio

    from yfinance.exceptions import YFDataException

    class _Ticker:
        @property
        def upgrades_downgrades(self):
            raise YFDataException("No upgrade/downgrade history found for XYZ")

    service, cache = _service_with(monkeypatch, _Ticker())

    assert asyncio.run(service.get_upgrades_downgrades("XYZ")) == []
    assert cache.keys == [("yfinance:UPGRADES_DOWNGRADES_V1:XYZ", 21600)]


def test_the_grade_history_is_dated_in_utc(monkeypatch):
    import asyncio

    import pandas as pd

    frame = pd.DataFrame(
        {"Firm": ["UBS"], "ToGrade": ["Buy"], "FromGrade": ["Buy"], "Action": ["main"],
         "priceTargetAction": ["Raises"], "currentPriceTarget": [183.0],
         "priorPriceTarget": [158.0]},
        index=pd.to_datetime([1789396063], unit="s"),
    )

    class _Ticker:
        upgrades_downgrades = frame

    service, _ = _service_with(monkeypatch, _Ticker())
    records = asyncio.run(service.get_upgrades_downgrades("EOG"))

    assert records[0]["GradeDate"] == "2026-09-14T14:27:43+00:00"
    assert type(records[0]["currentPriceTarget"]) is float


def test_the_price_target_fetcher_drops_the_current_price(monkeypatch):
    import asyncio

    class _Ticker:
        analyst_price_targets = {"current": 34.21, "high": 74.0, "low": 40.0,
                                 "mean": 48.94, "median": 44.0}
        info = {"numberOfAnalystOpinions": 15}

    service, cache = _service_with(monkeypatch, _Ticker())
    payload = asyncio.run(service.get_price_target("AIXA.DE"))

    assert payload == {"targets": {"high": 74.0, "low": 40.0, "mean": 48.94, "median": 44.0},
                       "numberOfAnalystOpinions": 15}
    assert cache.keys == [("yfinance:PRICE_TARGET_V2:AIXA.DE", 43200)]


def test_a_failing_analyst_count_does_not_lose_the_targets(monkeypatch):
    import asyncio

    class _Ticker:
        analyst_price_targets = {"mean": 161.4}

        @property
        def info(self):
            raise RuntimeError("quoteSummary cassé")

    service, _ = _service_with(monkeypatch, _Ticker())
    payload = asyncio.run(service.get_price_target("EOG"))

    assert payload["targets"]["mean"] == 161.4
    assert payload["numberOfAnalystOpinions"] is None


# --- Les descriptions MCP, qui sont des garanties ------------------------------


@pytest.fixture(scope="module")
def tools() -> dict:
    import asyncio

    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    return {t.name: t.description for t in asyncio.run(server.list_tools())}


def test_the_estimates_tool_tells_the_truth_about_depth_and_currency(tools):
    text = tools["ticker_analyst_estimates"]
    for needle in ("MÊME FORME (FMP)", "PAS LA MÊME PROFONDEUR", "reportedCurrency",
                   "`source: \"yfinance\"`", "DEUX", "404 `data_unavailable`", "503",
                   "ticker_estimate_revisions"):
        assert needle in text, needle


def test_the_estimates_tool_warns_that_last_year_revenue_can_be_wrong(tools):
    """D71-0 : `yearAgoRevenue` contredit les comptes sur les deux valeurs
    japonaises du panel ; aucune valeur modifiée, donc l'aide le dit."""
    text = " ".join(tools["ticker_analyst_estimates"].split())
    for needle in ("`yearAgoRevenue` PEUT CONTREDIRE LES COMPTES", "6525.T", "−28 %",
                   "285A.T", "−96 %", "2026-11-28", "`growth`", "`ticker_fundamentals`"):
        assert needle in text, needle


def test_the_revisions_tool_names_its_store_its_limits_and_its_refusals(tools):
    text = tools["ticker_estimate_revisions"]
    for needle in ("JAMAIS DEUX SOURCES", "store_unreachable", "no_capture_in_window",
                   "DÉPASSE LE PLAFOND", "`captures`", "FORME COLONNAIRE", "AIXA.DE"):
        assert needle in text, needle


def test_the_growth_tool_warns_that_the_reference_is_the_sp500(tools):
    text = tools["ticker_growth_estimates"]
    assert "SP5" in text and "AIXA.DE" in text and "FRACTION" in text


def test_the_actions_tool_says_the_history_is_bounded(tools):
    text = tools["ticker_analyst_actions"]
    for needle in ("BORNÉ", "truncated", "rows_in_window", "ticker_analyst_grades", "RIO.L"):
        assert needle in text, needle


def test_the_price_target_tool_now_promises_the_median(tools):
    assert "targetMedian" in tools["ticker_price_target"]
    assert "ticker_quote" in tools["ticker_price_target"]
