"""R23-1 — courbe des futures VIX, indices Cboe et SKEW, rejoués sur les gels de Phase 0.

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
# D53 : les clôtures quotidiennes lues le 2026-11-27 à 18:25 UTC, quand les
# cotations différées se sont mises à refuser (403).
CLOSES = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "vix-clotures-brut.json")
    .read_text(encoding="utf-8")
)
CLOSES_READ_AT = datetime(2026, 11, 27, 18, 25, 31, tzinfo=timezone.utc)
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


def closes_text(symbol: str) -> str:
    f = CLOSES["files"][symbol]
    return "\r\n".join([f["header"], *f["tail"]]) + "\r\n"


class Replay:
    """Rejoue les fichiers du gel ; `down` : adresses qui ne répondent pas."""

    def __init__(self, by_date: dict[str, str] | None = None, down: tuple[str, ...] = (),
                 files: dict[str, str] | None = None):
        self.urls: list[str] = []
        self.down = down
        self.by_date = by_date or {
            RAW["settlement"][k]["date"]: settlement_text(k) for k in RAW["settlement"]
        }
        # SKEW : le gel de R23 porte l'année entière que l'historique demande.
        self.files = {s: closes_text(s) for s in CLOSES["files"]}
        self.files["SKEW"] = skew_text()
        self.files.update(files or {})

    async def __call__(self, url: str):
        self.urls.append(url)
        if any(d in url for d in self.down):
            return None
        if "settlement/csv" in url:
            day = url.rsplit("=", 1)[-1]
            return (200, self.by_date.get(day, HEADER + "\r\n"))
        if "daily_prices/" in url:
            symbol = url.rsplit("/", 1)[-1].removesuffix("_History.csv")
            return (200, self.files[symbol])
        return (403, "Sorry, you have been blocked")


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


# --- Les indices : des clôtures quotidiennes (D53) ----------------------------


def by_symbol(body: dict) -> dict:
    return {i["symbol"]: i for i in body["indices"]}


def test_the_seven_indices_are_dated_daily_closes():
    """Au 16/11, VIX 22,91 : le témoin MCP `^VIX` de la Phase 0 de R23."""
    indices = by_symbol(volatility(Replay()))

    assert list(indices) == ["VIX", "VIX9D", "VIX3M", "VIX6M", "VVIX", "SKEW", "VIX1D"]
    assert all(i["status"] == "ok" for i in indices.values())
    assert all(i["value_kind"] == "daily_close" for i in indices.values())
    vix = indices["VIX"]
    assert vix["value"] == RAW["temoin"]["value"] == 22.91
    assert (vix["session_date"], vix["prev_session_date"]) == ("2026-11-16", "2026-11-13")
    assert (vix["prev_close"], vix["change"], vix["change_pct"]) == (19.3, 3.61, 18.7)
    assert (indices["SKEW"]["value"], indices["SKEW"]["session_date"]) == (147.14, "2026-11-13")


def test_a_row_dated_on_a_day_without_session_is_never_served():
    """Le fichier VIX porte une ligne au 26/11 (Thanksgiving) : C4 l'écarte."""
    assert any(ln.startswith("11/26/2026") for ln in CLOSES["files"]["VIX"]["tail"])
    vix = by_symbol(volatility(Replay(), now=CLOSES_READ_AT))["VIX"]

    assert (vix["session_date"], vix["value"]) == ("2026-11-25", 28.29)
    assert (vix["prev_session_date"], vix["prev_close"]) == ("2026-11-24", 26.36)


def test_a_session_not_yet_closed_is_not_a_close():
    """21:00 UTC le 16/11 : la clôture XCBF est à 21:15."""
    vix = by_symbol(volatility(Replay(), now=datetime(2026, 11, 16, 21, 0, tzinfo=timezone.utc)))["VIX"]
    assert vix["session_date"] == "2026-11-13"


def test_no_quote_time_is_ever_invented():
    text = json.dumps(volatility(Replay())["indices"])
    assert "last_trade_time" not in text and "T16:15" not in text


def test_a_silent_file_is_unavailable_and_others_stay():
    indices = by_symbol(volatility(Replay(down=("VVIX_History",))))

    assert indices["VVIX"]["status"] == "unavailable"
    assert indices["VVIX"]["unavailable_reason"] == "source_unavailable"
    assert indices["VVIX"]["value"] is None and indices["VVIX"]["session_date"] is None
    assert indices["VIX"]["status"] == "ok"


def test_a_refusal_page_is_not_a_file():
    replay = Replay(files={"VIX9D": "<html>Sorry, you have been blocked</html>"})
    assert by_symbol(volatility(replay))["VIX9D"]["unavailable_reason"] == "source_unavailable"


def test_a_non_numeric_close_is_never_zero():
    replay = Replay(files={"VVIX": "DATE,VVIX\r\n11/13/2026,n/a\r\n"})
    vvix = by_symbol(volatility(replay))["VVIX"]

    assert vvix["status"] == "unavailable" and vvix["unavailable_reason"] == "no_rows"
    assert vvix["value"] is None and vvix["change"] is None


def test_a_single_close_has_no_change():
    replay = Replay(files={"VVIX": "DATE,VVIX\r\n11/13/2026,100.5\r\n"})
    vvix = by_symbol(volatility(replay))["VVIX"]

    assert vvix["value"] == 100.5
    assert (vvix["prev_close"], vvix["prev_session_date"], vvix["change"], vvix["change_pct"]) == (
        None, None, None, None)


def test_the_indices_block_stays_small():
    block = json.dumps(volatility(Replay())["indices"], separators=(",", ":"), ensure_ascii=False)
    assert len(block.encode()) < 5 * 1024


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

    assert first == 9  # 2 règlements, 7 fichiers (celui du SKEW sert deux blocs)
    assert len(replay.urls) == first
    assert set(cache.ttls.values()) == {CACHE_TTL["cboe_settlement"], CACHE_TTL["cboe_closes"]}


def test_a_failure_is_never_cached():
    cache = MemoryCache()
    volatility(Replay(down=("SKEW_History",)), cache=cache)
    assert not any("SKEW" in k for k in cache.store)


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
    assert body["data"]["shape_version"] == "v2"
    assert set(body["data"]) == {"shape_version", "as_of", "curve", "indices", "skew_history"}


def test_the_route_says_none_when_every_block_is_down():
    client = make_client(Replay(down=("cboe.com",)))
    body = _app(client).get("/api/v1/markets/volatility").json()

    assert body["source"] == "none"
    assert body["data"]["curve"]["status"] == "unavailable"


def test_the_route_without_client_is_a_named_none():
    body = _app(None).get("/api/v1/markets/volatility").json()
    assert body == {"source": "none", "data": None, "unavailable_reason": "client_missing"}
