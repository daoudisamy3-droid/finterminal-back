"""D143-1 : la veille restée à l'ancienne échelle après une division sort `null`.

Le premier test rejoue le gel RÉEL de D143-0 (`docs/phase0/division-veille.json`)
par la fonction de l'application, et compare à la vérité de la sonde, lue sans
la règle (cours d'avant la division) : 6 lectures « non divisée » sur 6
reconnues, aucune des « divisée » ni des témoins.
"""

import json
from datetime import datetime, timezone

from app.services import split_previous_close as spc
from scripts import measure_division_veille as sonde

AT = int(datetime(2026, 12, 10, 3, 45, tzinfo=timezone.utc).timestamp())
DAY = 86400
ZONE = "Asia/Kolkata"
COMPLETE = ("regularMarketPrice", "regularMarketPreviousClose", "regularMarketTime", "exchangeTimezoneName")


def _events(row, *, witness_at=None):
    if witness_at is not None:
        return [{"at": witness_at, "day": "2026-12-10", "ratio": sonde.FICTIVE}]
    return [{"at": at, "day": "2026-12-10", "ratio": n / d} for at, n, d in row.get("events") or []]


def _status(row, *, witness=False):
    q = row["quote"]
    events = _events(row, witness_at=q["regularMarketTime"] if witness else None)
    out = {"previousClose": q["previousClose"], "change": 1.0, "changePercentage": 1.0}
    daily = row.get("daily") if "daily" in row else RuntimeError("daily_error")
    return spc.check(out, q, events, daily)["status"], out


def test_the_rule_replays_the_phase0_freeze_without_a_false_alert():
    frozen = json.loads(sonde.FREEZE.read_text(encoding="utf-8"))
    counts: dict[str, list[int]] = {}
    for symbol, (role, _, _) in sonde.PANEL.items():
        rows = [r["rows"][symbol] for r in frozen if symbol in r["rows"]]
        witness = role == sonde.WITNESS
        truths = sonde.judge(rows, witness=witness)
        readable = [r for r in rows if all((r.get("quote") or {}).get(k) for k in COMPLETE)]
        assert len(truths) == len(readable)
        for truth, row in zip(truths, readable):
            status, out = _status(row, witness=witness)
            flagged = status == "previous_close_not_split_adjusted"
            box = counts.setdefault(truth["truth"], [0, 0])
            box[0] += 1
            box[1] += flagged
            if flagged:
                assert out == {"previousClose": None, "change": None, "changePercentage": None}
    assert counts[sonde.UNDIVIDED] == [6, 6]
    assert counts[sonde.DIVIDED] == [15, 0]
    assert counts[sonde.WITNESS] == [30, 0]
    assert counts[sonde.BEFORE][1] == 0


def _quote(previous, traded=AT + 3600):
    return {"regularMarketTime": traded, "exchangeTimezoneName": ZONE, "previousClose": previous}


SPLIT = [{"at": AT, "day": "2026-12-10 00:00:00+05:30", "ratio": 5.0}]
DAILY = [[AT - 2 * DAY, 199.24], [AT - DAY, 196.8], [AT, None]]


def _check(previous, *, events=SPLIT, daily=DAILY, traded=AT + 3600):
    row = {"previousClose": previous, "change": -770.0, "changePercentage": -78.2}
    return spc.check(row, _quote(previous, traded), events, daily), row


def test_an_undivided_previous_close_and_its_change_are_withdrawn_not_corrected():
    block, row = _check(984.0)
    assert block["status"] == "previous_close_not_split_adjusted"
    assert (block["split_day"], block["split_ratio"]) == ("2026-12-10", 5.0)
    assert row == {"previousClose": None, "change": None, "changePercentage": None}


def test_a_divided_previous_close_is_served():
    block, row = _check(196.8)
    assert block["status"] == "split_adjusted"
    assert row["previousClose"] == 196.8 and row["changePercentage"] == -78.2


def test_no_split_or_an_old_one_reads_nothing_more():
    assert _check(984.0, events=[])[0] == {"status": "no_recent_split"}
    old = [{"at": AT - 30 * DAY, "day": "2026-11-10", "ratio": 5.0}]
    assert _check(984.0, events=old)[0] == {"status": "no_recent_split"}
    assert not spc.needs_daily(_quote(984.0), old)
    assert spc.needs_daily(_quote(984.0), SPLIT)


def test_a_split_still_to_come_is_not_the_latest():
    assert _check(196.8, traded=AT - 3600)[0] == {"status": "no_recent_split"}


def test_a_small_ratio_is_not_judged():
    small = [{"at": AT, "day": "2026-12-10", "ratio": 1.05}]
    block, row = _check(984.0, events=small)
    assert block["status"] == "ratio_too_small_to_judge" and row["previousClose"] == 984.0
    assert not spc.needs_daily(_quote(984.0), small)


# --- La route `/quote`, sur la cotation réelle de `SPAL.NS` au gel du 2026-12-10 23:16 UTC


def _spal_ns():
    frozen = json.loads(sonde.FREEZE.read_text(encoding="utf-8"))
    row = frozen[-1]["rows"]["SPAL.NS"]
    info = {**row["quote"], "symbol": "SPAL.NS", "shortName": "SPAL"}
    events = [{"at": at, "day": "2026-12-10 00:00:00+05:30", "ratio": n / d} for at, n, d in row["events"]]
    return info, events, row["daily"]


class _YF:
    def __init__(self, info, events, daily):
        self.info, self.events, self.daily = info, events, daily
        self.daily_calls: list[str] = []

    async def get_quote_snapshot(self, symbol):
        return self.info

    async def get_split_events(self, symbol):
        if isinstance(self.events, Exception):
            raise self.events
        return self.events

    async def get_recent_daily_closes(self, symbol):
        self.daily_calls.append(symbol)
        return self.daily


class _NoFMP:
    async def get_quote(self, symbol):
        raise AssertionError("yfinance répond, FMP n'est pas appelé")


def _get(yf):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.state.fmp, app.state.edgar, app.state.yfinance, app.state.twelvedata = _NoFMP(), None, yf, None
    return TestClient(app).get("/api/v1/ticker/SPAL.NS/quote").json()


def test_the_quote_route_withdraws_the_undivided_previous_close_of_spal_ns():
    yf = _YF(*_spal_ns())
    payload = _get(yf)
    quote = payload["data"][0]
    assert payload["source"] == "yfinance"
    assert quote["price"] == 214.05
    assert (quote["previousClose"], quote["change"], quote["changePercentage"]) == (None, None, None)
    assert quote["previous_close_check"]["status"] == "previous_close_not_split_adjusted"
    assert quote["previous_close_check"]["split_ratio"] == 5.0


def test_without_a_recent_split_the_daily_series_is_not_read():
    info, _, daily = _spal_ns()
    yf = _YF(info, [], daily)
    quote = _get(yf)["data"][0]
    assert quote["previousClose"] == 984.0
    assert quote["previous_close_check"] == {"status": "no_recent_split"}
    assert yf.daily_calls == []


def test_an_unreadable_split_plan_keeps_the_quote_served_and_named():
    info, _, daily = _spal_ns()
    quote = _get(_YF(info, RuntimeError("down"), daily))["data"][0]
    assert quote["price"] == 214.05 and quote["previousClose"] == 984.0
    assert quote["previous_close_check"]["reason"] == "split_plan_unreadable"


def test_what_cannot_be_read_is_named_and_the_quote_is_served():
    block, row = _check(984.0, daily=RuntimeError("down"))
    assert (block["status"], block["reason"]) == ("unverifiable", "daily_closes_unreadable")
    assert row["previousClose"] == 984.0
    assert _check(984.0, daily=[[AT, 214.0]])[0]["reason"] == "no_daily_close_before_session"
    assert _check(984.0, events=RuntimeError("down"))[0] == {
        "status": "unverifiable",
        "reason": "split_plan_unreadable",
    }
