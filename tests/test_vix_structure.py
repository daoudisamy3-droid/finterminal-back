"""R23-1 — courbe des futures VIX, indices Cboe et SKEW, rejoués sur le gel de Phase 0.

Le gel `docs/phase0/vix-structure-brut.json` est la lecture du 2026-11-16 à
22:56 UTC (`python -m scripts.measure_vix_structure --fetch`). Ces tests
rejouent la vraie transcription dessus, sans réseau : le cloud ne joint pas
Cboe, et c'est la seule lecture mesurée.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL, CBOE_SETTLEMENT_URL
from app.routes.markets import router
from app.services import vix_structure as vx
from app.services.cboe import CBOE_LIMITER, CboeClient
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache

RAW = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "vix-structure-brut.json")
    .read_text(encoding="utf-8")
)
HEADER = vx.SETTLEMENT_HEADER
# 22:56 UTC le 2026-11-16 : la séance du jour est close (21:15 UTC) et réglée.
READ_AT = datetime(2026, 11, 16, 22, 56, 47, tzinfo=timezone.utc)


def settlement_text(label: str) -> str:
    """Le fichier tel que Cboe le rend, reconstruit du gel (VX + une ligne VXM)."""
    block = RAW["settlement"][label]
    lines = [HEADER] + [f"VX,{r['symbol']},{r['expiry']},{r['price']}" for r in block["vx_rows"]]
    if block["vx_rows"]:
        lines.append("VXM,VXM/X6,2026-11-18,22.53")
    return "\r\n".join(lines) + "\r\n"


def skew_text() -> str:
    return "\r\n".join(["DATE,SKEW", *RAW["history"]["SKEW"]["tail"]]) + "\r\n"


class Replay:
    """Rejoue les fichiers du gel ; `down` : adresses qui ne répondent pas."""

    def __init__(self, by_date: dict[str, str] | None = None, down: tuple[str, ...] = ()):
        self.urls: list[str] = []
        self.down = down
        self.by_date = by_date or {
            RAW["settlement"][k]["date"]: settlement_text(k) for k in RAW["settlement"]
        }

    async def __call__(self, url: str):
        self.urls.append(url)
        if any(d in url for d in self.down):
            return None
        if "settlement/csv" in url:
            day = url.rsplit("=", 1)[-1]
            return (200, self.by_date.get(day, HEADER + "\r\n"))
        if "SKEW_History" in url:
            return (200, skew_text())
        symbol = "_" + url.rsplit("/_", 1)[-1].removesuffix(".json")
        quote = RAW["quotes"].get(symbol)
        if quote is None:
            return (403, "<Error><Code>AccessDenied</Code></Error>")
        return (200, json.dumps(quote["body"]))


class MemoryCache(FakeCache):
    enabled = True

    def __init__(self) -> None:
        self.store: dict = {}
        self.ttls: dict = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = json.loads(json.dumps(value))
        self.ttls[key] = ttl


def make_client(replay: Replay, cache=None) -> CboeClient:
    client = CboeClient(cache=cache or FakeCache(), limiter=RateLimiter(10_000, capacity=10_000))
    client._get = replay  # type: ignore[method-assign]
    return client


def volatility(replay: Replay, now: datetime = READ_AT, cache=None) -> dict:
    return asyncio.run(make_client(replay, cache).get_volatility(now))


# --- Séance XCBF --------------------------------------------------------------


def test_the_session_is_the_last_xcbf_close_already_past():
    """§5.4 : la date vient du calendrier, jamais du contenu du fichier."""
    after = vx.last_closed_session(READ_AT)
    assert after["session"] == date(2026, 11, 16)
    assert after["previous"] == date(2026, 11, 13)
    assert after["close_utc"] == "2026-11-16T21:15:00+00:00"

    # 21:00 UTC : la séance du lundi n'est pas close, on sert le vendredi.
    before = vx.last_closed_session(datetime(2026, 11, 16, 21, 0, tzinfo=timezone.utc))
    assert before["session"] == date(2026, 11, 13)


def test_a_sunday_or_a_holiday_falls_back_to_the_previous_session():
    sunday = vx.last_closed_session(datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc))
    assert sunday["session"] == date(2026, 11, 13)
    # Labor Day 2026-09-07 : Cboe Futures fermé, mesuré en-tête seul.
    labor = vx.last_closed_session(datetime(2026, 9, 7, 23, 0, tzinfo=timezone.utc))
    assert labor["session"] == date(2026, 9, 4)


def test_outside_the_calendar_bounds_is_a_named_null():
    far = vx.last_closed_session(datetime(2040, 1, 2, tzinfo=timezone.utc))
    assert far["session"] is None
    assert far["unavailable_reason"] == "outside_calendar_bounds"


# --- La courbe ---------------------------------------------------------------


def test_the_curve_serves_the_nine_monthlies_measured_in_phase0():
    curve = volatility(Replay())["curve"]

    assert curve["status"] == "ok"
    assert curve["session_date"] == "2026-11-16"
    assert curve["settlement_pending"] is False
    assert [c["symbol"] for c in curve["contracts"]] == [
        "VX/X6", "VX/Z6", "VX/F7", "VX/G7", "VX/H7", "VX/J7", "VX/K7", "VX/M7", "VX/N7",
    ]
    first, last = curve["contracts"][0], curve["contracts"][-1]
    assert (first["settlement"], first["expiry"], first["days_to_expiry"]) == (22.5309, "2026-11-18", 2)
    assert (last["settlement"], last["expiry"]) == (21.875, "2027-07-21")


def test_weeklies_are_excluded_and_the_reason_is_written():
    """§5.3, C6 tombe : 5 hebdomadaires sur 5 recopient une mensuelle."""
    curve = volatility(Replay())["curve"]

    assert curve["weekly_excluded"] == 5
    assert curve["weekly_excluded_reason"] == vx.WEEKLY_EXCLUDED_REASON
    assert not any("VX4" in c["symbol"] or "VX5" in c["symbol"] for c in curve["contracts"])


def test_other_products_never_enter_the_curve():
    rows = vx.parse_settlement(settlement_text("last"))
    assert rows is not None and all(r["symbol"].startswith("VX") for r in rows)
    assert len(rows) == 14


def test_an_unsettled_session_serves_the_previous_one_and_says_so():
    """§5.4 : le fichier du jour non réglé rend la veille, identique et sans date."""
    stale = settlement_text("prev")
    replay = Replay(by_date={"2026-11-16": stale, "2026-11-13": stale})
    curve = volatility(replay)["curve"]

    assert curve["settlement_pending"] is True
    assert curve["requested_session_date"] == "2026-11-16"
    assert curve["session_date"] == "2026-11-13"
    assert curve["contracts"][0]["days_to_expiry"] == 5


def test_an_unreadable_previous_file_leaves_the_delay_unknown_not_false():
    replay = Replay(down=("dt=2026-11-13",))
    curve = volatility(replay)["curve"]

    assert curve["status"] == "ok"
    assert curve["settlement_pending"] is None
    assert curve["session_date"] == "2026-11-16"


def test_a_silent_settlement_file_is_a_named_unavailable_curve():
    curve = volatility(Replay(down=("dt=2026-11-16",)))["curve"]

    assert curve["status"] == "unavailable"
    assert curve["unavailable_reason"] == "source_unavailable"
    assert curve["contracts"] == []
    assert curve["session_date"] is None


def test_a_header_only_file_is_an_empty_day_not_a_breakdown():
    assert vx.parse_settlement(HEADER + "\r\n") == []
    assert vx.parse_settlement("<html>Access denied</html>") is None


def test_the_settlement_url_asks_the_xcbf_session_never_today():
    replay = Replay()
    volatility(replay, now=datetime(2026, 11, 17, 3, 0, tzinfo=timezone.utc))
    asked = [u for u in replay.urls if "settlement" in u]
    assert sorted(asked) == sorted(
        [CBOE_SETTLEMENT_URL.format(d="2026-11-16"), CBOE_SETTLEMENT_URL.format(d="2026-11-13")]
    )


# --- Les indices --------------------------------------------------------------


def test_the_seven_indices_match_phase0():
    """§5.6 : VIX 22,91, témoin MCP `^VIX` à 0,00."""
    indices = {i["symbol"]: i for i in volatility(Replay())["indices"]}

    assert list(indices) == ["VIX", "VIX9D", "VIX3M", "VIX6M", "VVIX", "SKEW", "VIX1D"]
    assert all(i["status"] == "ok" for i in indices.values())
    assert indices["VIX"]["value"] == RAW["temoin"]["value"] == 22.91
    assert indices["VIX"]["prev_close"] == 19.3
    assert indices["SKEW"]["value"] == 146.33


def test_last_trade_time_is_converted_from_new_york():
    """§5.5 : 16:15:01 à New York, sans fuseau = 21:15:01 UTC en novembre."""
    vix = volatility(Replay())["indices"][0]
    assert vix["last_trade_time_new_york"] == "2026-11-16T16:15:01"
    assert vix["last_trade_time_utc"] == "2026-11-16T21:15:01+00:00"
    # Heure d'été : New York = UTC-4.
    assert vx.new_york_to_utc("2026-07-01T16:15:00") == "2026-07-01T20:15:00+00:00"
    assert vx.new_york_to_utc("") is None and vx.new_york_to_utc(None) is None


def test_the_response_timestamp_is_never_served_as_the_data_time():
    vix = volatility(Replay())["indices"][0]
    assert "2026-11-16 22:56:43" not in json.dumps(vix)


def test_a_403_quote_is_unavailable_and_others_stay():
    replay = Replay(down=("_VVIX",))
    indices = {i["symbol"]: i for i in volatility(replay)["indices"]}

    assert indices["VVIX"]["status"] == "unavailable"
    assert indices["VVIX"]["unavailable_reason"] == "source_unavailable"
    assert indices["VVIX"]["value"] is None
    assert indices["VIX"]["status"] == "ok"


def test_a_non_numeric_price_is_null_never_zero():
    body = {"data": {"current_price": True, "price_change": "n/a", "prev_day_close": 0}}
    index = vx.build_index("VIX", "x", body)
    assert index["value"] is None and index["status"] == "unavailable"
    assert index["change"] is None
    assert index["prev_close"] == 0.0  # 0 est une mesure, pas une absence


# --- Le SKEW ------------------------------------------------------------------


def test_one_year_of_skew_ends_at_the_file_last_date():
    skew = volatility(Replay())["skew_history"]

    assert skew["status"] == "ok"
    assert skew["history_last_date"] == "2026-11-13"
    assert skew["points"][-1] == {"date": "2026-11-13", "value": 147.14}
    assert all(p["date"] > "2025-11-13" for p in skew["points"])
    assert 245 <= len(skew["points"]) <= 260


def test_a_silent_skew_file_is_a_named_unavailable():
    skew = volatility(Replay(down=("SKEW_History",)))["skew_history"]
    assert skew["status"] == "unavailable"
    assert skew["unavailable_reason"] == "source_unavailable"
    assert skew["points"] == []


# --- Taille, cache, budget, route -------------------------------------------


def test_the_whole_answer_stays_far_under_the_mcp_cap():
    """§5.7 : 1 251 o (courbe + indices) et 9 295 o (un an de SKEW) mesurés."""
    payload = {"source": "cboe", "data": volatility(Replay())}
    size = len(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode())
    assert size < 20 * 1024


def test_a_second_read_is_served_from_the_cache():
    cache, replay = MemoryCache(), Replay()
    volatility(replay, cache=cache)
    first = len(replay.urls)
    volatility(replay, cache=cache)

    assert first == 10  # 2 règlements, 7 cotations, 1 historique
    assert len(replay.urls) == first
    assert set(cache.ttls.values()) == {
        CACHE_TTL["cboe_settlement"], CACHE_TTL["cboe_quotes"], CACHE_TTL["cboe_skew_history"],
    }


def test_a_failure_is_never_cached():
    cache = MemoryCache()
    volatility(Replay(down=("SKEW_History", "_VIX.json")), cache=cache)
    assert not any("SKEW_HISTORY" in k for k in cache.store)


def test_the_cboe_budget_is_its_own():
    from app.services.cftc import CFTC_LIMITER
    from app.services.multpl import MULTPL_LIMITER

    assert CBOE_LIMITER is not CFTC_LIMITER and CBOE_LIMITER is not MULTPL_LIMITER


def test_no_slope_verdict_is_ever_served():
    text = json.dumps(volatility(Replay())).lower()
    for word in ("contango", "backwardation", "signal", "bullish", "bearish"):
        assert word not in text


def _app(client) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.cboe = client
    return TestClient(app)


def test_the_route_serves_cboe_with_its_three_blocks(monkeypatch):
    client = make_client(Replay())
    real = client.get_volatility
    monkeypatch.setattr(client, "get_volatility", lambda: real(READ_AT))
    body = _app(client).get("/api/v1/markets/volatility").json()

    assert body["source"] == "cboe"
    assert body["data"]["shape_version"] == "v1"
    assert set(body["data"]) == {"shape_version", "as_of", "curve", "indices", "skew_history"}


def test_the_route_says_none_when_every_block_is_down():
    client = make_client(Replay(down=("cboe.com",)))
    body = _app(client).get("/api/v1/markets/volatility").json()

    assert body["source"] == "none"
    assert body["data"]["curve"]["status"] == "unavailable"


def test_the_route_without_client_is_a_named_none():
    body = _app(None).get("/api/v1/markets/volatility").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "client_missing"}
