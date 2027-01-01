"""Tests des snapshots marchés via yfinance (fetcher mocké)."""

import asyncio
from types import SimpleNamespace

import pytest

from app.services.yfinance_service import YFinanceService
from tests.conftest import FakeCache


def _run(coro):
    return asyncio.run(coro)


def _synthetic_closes(n: int = 260, start: float = 100.0, step: float = 0.1):
    """Retourne n closes croissants commençant en 2025-01-01 (jours ouvrés simulés)."""
    from datetime import date, timedelta

    out: list[tuple[str, float]] = []
    d = date(2025, 1, 1)
    for i in range(n):
        out.append((d.isoformat(), start + i * step))
        d += timedelta(days=1)
    return out


def _make_service(fake_history):
    svc = YFinanceService(cache=FakeCache())
    svc._sync_fetch_market_history = fake_history  # type: ignore[assignment]
    return svc


def test_indices_snapshot_returns_enriched_format():
    closes = _synthetic_closes(260)

    def fake(yahoo_ticker):
        return {"closes": closes, "currency": "USD"}

    svc = _make_service(fake)
    snap = _run(svc.get_indices_snapshot())
    assert set(snap.keys()) == set(YFinanceService.YAHOO_INDICES.keys())
    entry = snap["SP500"]
    expected_keys = {
        "symbol", "name", "price", "change", "percent_change", "currency",
        "perf_5d_pct", "perf_1mo_pct", "perf_ytd_pct",
        "high_52w", "low_52w", "position_in_52w_pct",
        "sparkline_30d", "previous_close",
    }
    assert expected_keys <= set(entry)
    assert entry["currency"] == "USD"
    assert entry["high_52w"] >= entry["low_52w"]
    assert len(entry["sparkline_30d"]) == 30


def test_indices_partial_failure_returns_others():
    closes = _synthetic_closes(260)

    def fake(yahoo_ticker):
        if yahoo_ticker == "^IXIC":
            raise RuntimeError("simulated failure")
        if yahoo_ticker == "^DJI":
            return None
        return {"closes": closes, "currency": "USD"}

    svc = _make_service(fake)
    snap = _run(svc.get_indices_snapshot())
    assert snap["NASDAQ"] is None
    assert snap["DOW"] is None
    assert snap["SP500"] is not None
    assert "sparkline_30d" in snap["SP500"]


def test_forex_and_commodities_snapshots_use_same_format():
    def fake(_):
        return {"closes": _synthetic_closes(60), "currency": "USD"}

    svc = _make_service(fake)
    fx = _run(svc.get_yfx_snapshot())
    cm = _run(svc.get_ycommodities_snapshot())
    assert "EUR/USD" in fx
    assert "GOLD" in cm
    for d in (fx["EUR/USD"], cm["GOLD"]):
        for key in (
            "symbol", "name", "price", "change", "percent_change", "currency",
            "perf_5d_pct", "high_52w", "low_52w", "sparkline_30d",
        ):
            assert key in d


def test_enriched_quote_reads_official_quote_from_fetch():
    """D59 : le cours et la veille viennent de la cotation officielle relevée au fetch."""
    closes = _synthetic_closes(60)

    def fake(_):
        return {
            "closes": closes,
            "currency": "USD",
            "quote": {
                "price": 200.0,
                "previous_close": 190.0,
                "time": 1795798800,
                "timezone": "UTC",
            },
        }

    svc = _make_service(fake)
    out = _run(svc.get_yahoo_quote_enriched("^GSPC"))
    assert out["price"] == 200.0
    assert out["previous_close"] == 190.0
    assert out["price_date"] == "2026-11-27"


class _SaturdayTicker:
    """`yf.Ticker` d'un samedi : métadonnées datées du 05/12, barres d'une heure."""

    calls: list[dict] = []
    hourly_fails = False
    history_metadata = {
        "regularMarketPrice": 173.25,
        "previousClose": 173.985,
        "regularMarketTime": 1796479607,
        "exchangeTimezoneName": "Europe/London",
        "currency": "JPY",
        "instrumentType": "CURRENCY",
    }

    def __init__(self, *_args, **_kwargs):
        pass

    def history(self, **kwargs):
        import pandas as pd

        type(self).calls.append(kwargs)
        if kwargs.get("interval") == "1h":
            if self.hourly_fails:
                raise RuntimeError("simulated failure")
            index = ["2026-12-04 21:00+00:00", "2026-12-04 22:00+00:00"]
            values = [173.951, 173.996]
        else:
            index = ["2026-12-04 00:00+00:00", "2026-12-05 00:00+00:00"]
            values = [174.017, 173.25]
        return pd.DataFrame({"Close": values}, index=pd.to_datetime(index))


def test_saturday_quote_reads_hourly_bars(monkeypatch):
    """D103 : une cotation datée du samedi fait relire le dernier échange du vendredi."""
    from app.services import yfinance_service

    _SaturdayTicker.calls, _SaturdayTicker.hourly_fails = [], False
    monkeypatch.setattr(yfinance_service.yf, "Ticker", _SaturdayTicker)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("EURJPY=X"))
    assert out["price"] == 173.951
    assert out["price_time"] == "2026-12-04T21:00:00Z"
    assert [c.get("interval") for c in _SaturdayTicker.calls] == [None, "1h"]


def test_saturday_quote_with_unreadable_hourly_bars_still_serves(monkeypatch):
    from app.services import yfinance_service

    _SaturdayTicker.calls, _SaturdayTicker.hourly_fails = [], True
    monkeypatch.setattr(yfinance_service.yf, "Ticker", _SaturdayTicker)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("EURJPY=X"))
    assert out["price"] == 174.017
    assert out["discarded_quote"]["replaced_by"] == "last_weekday_daily_bar"


def test_saturday_quote_reuses_the_year_of_hourly_bars(monkeypatch):
    """D105 : une seule requête d'une heure (un an) sert la courbe ET le samedi."""
    from app.services import yfinance_service

    _SaturdayTicker.calls, _SaturdayTicker.hourly_fails = [], False
    monkeypatch.setattr(yfinance_service.yf, "Ticker", _SaturdayTicker)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("EURJPY=X"))
    assert [(c.get("interval"), c.get("period")) for c in _SaturdayTicker.calls] == [
        (None, "1y"),
        ("1h", "1y"),
    ]
    assert out["closes_basis"] == "last_hourly_bar_before_17h_new_york"


def test_fx_with_unreadable_hourly_bars_names_its_daily_basis(monkeypatch):
    from app.services import yfinance_service

    _SaturdayTicker.calls, _SaturdayTicker.hourly_fails = [], True
    monkeypatch.setattr(yfinance_service.yf, "Ticker", _SaturdayTicker)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("EURJPY=X"))
    assert out["closes_basis"] == "fx_daily_bar_near_open"


class _WeekdayFxTicker(_SaturdayTicker):
    """Paire datée d'un jeudi : la barre quotidienne porte l'ouverture du jour."""

    history_metadata = {
        **_SaturdayTicker.history_metadata,
        "regularMarketPrice": 1.0870,
        "previousClose": 1.0850,
        "regularMarketTime": 1796328000,  # jeudi 2026-12-03 20:00 UTC
    }

    def history(self, **kwargs):
        import pandas as pd

        type(self).calls.append(kwargs)
        if kwargs.get("interval") == "1h":
            # Mardi et mercredi : barres de 16:00 (retenue) et 17:00 à New York.
            index = [
                "2026-12-01 21:00+00:00", "2026-12-01 22:00+00:00",
                "2026-12-02 21:00+00:00", "2026-12-02 22:00+00:00",
            ]
            values = [1.0810, 1.0899, 1.0850, 1.0899]
        else:
            index = ["2026-12-01 00:00+00:00", "2026-12-02 00:00+00:00", "2026-12-03 00:00+00:00"]
            values = [1.0700, 1.0790, 1.0840]
        return pd.DataFrame({"Close": values}, index=pd.to_datetime(index))


def test_fx_closes_come_from_the_hourly_bar_before_17h_new_york(monkeypatch):
    """D105 : la « clôture » quotidienne du change est une ouverture (K1, 10/10)."""
    from app.services import yfinance_service

    _WeekdayFxTicker.calls = []
    monkeypatch.setattr(yfinance_service.yf, "Ticker", _WeekdayFxTicker)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("EURUSD=X"))
    assert out["sparkline_30d"] == [1.0810, 1.0850, 1.0870]
    assert out["low_52w"] == 1.0810  # 1,0700 : la barre quotidienne du mardi
    assert out["previous_close"] == 1.0850
    assert out["closes_basis"] == "last_hourly_bar_before_17h_new_york"


class _IndexTicker(_WeekdayFxTicker):
    history_metadata = {
        **_WeekdayFxTicker.history_metadata,
        "instrumentType": "INDEX",
        "exchangeTimezoneName": "America/New_York",
    }


def test_non_fx_symbols_keep_their_daily_bars_without_extra_request(monkeypatch):
    from app.services import yfinance_service

    _IndexTicker.calls = []
    monkeypatch.setattr(yfinance_service.yf, "Ticker", _IndexTicker)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("^GSPC"))
    assert [c.get("interval") for c in _IndexTicker.calls] == [None]
    assert out["sparkline_30d"] == [1.0700, 1.0790, 1.0870]
    assert out["closes_basis"] == "daily_bar"


class _WheatTicker:
    """D118, relevé le 2026-12-06 : `ZW=F` rejoint `ZWH27.CBT` le 04/12 seulement."""

    days = ["2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    rows = {
        "ZW=F": [566.5, 560.5, 564.5, 564.5, 561.5, 584.5],
        "ZWH27.CBT": [591.0, 589.0, 591.75, 593.0, 589.5, 584.5],
    }
    contract: str | None = "ZWH27.CBT"
    contract_days = days
    calls: list[str] = []
    history_metadata = {
        "regularMarketPrice": 584.5,
        "previousClose": 589.5,
        "regularMarketTime": 1796411998,  # vendredi 2026-12-04 19:19:58 UTC
        "exchangeTimezoneName": "America/New_York",
        "currency": "USX",
        "instrumentType": "FUTURE",
    }

    v7_reads: list[tuple[str, dict]] = []

    def __init__(self, symbol, **_kwargs):
        # `yf.Ticker` porte son symbole dans `.ticker`, pas `.symbol` (D296-a1 :
        # six contrats refusés au premier relevé réseau, tests verts).
        self.ticker = symbol
        self._symbol = symbol
        self._data = SimpleNamespace(get_raw_json=self.v7)

    @property
    def symbol(self):
        raise AssertionError("`yf.Ticker` n'a pas de `.symbol`")

    @property
    def info(self):
        """D296-a1 : `.info` tirait `quoteSummary` et `fundamentals-timeseries` en plus."""
        raise AssertionError("`.info` ne doit plus être lu pour un contrat")

    def v7(self, url, params=None, **_kwargs):
        type(self).v7_reads.append((url, params))
        return {"quoteResponse": {"result": [{
            "symbol": self._symbol,
            "underlyingExchangeSymbol": self.contract,
            "expireIsoDate": "2027-03-12T00:00:00Z",
        }], "error": None}}

    def history(self, **_kwargs):
        import pandas as pd

        type(self).calls.append(self._symbol)
        days = self.days if self._symbol == "ZW=F" else self.contract_days
        values = self.rows[self._symbol][-len(days):] if days else []
        index = pd.to_datetime(days).tz_localize("America/New_York")
        return pd.DataFrame({"Close": values}, index=index)


def _wheat(monkeypatch, **overrides):
    from app.services import yfinance_service

    fake = type("_Wheat", (_WheatTicker,), {"calls": [], "v7_reads": [], **overrides})
    monkeypatch.setattr(yfinance_service.yf, "Ticker", fake)
    return _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("ZW=F")), fake


def test_future_history_comes_from_the_listed_contract(monkeypatch):
    """D118 : la série continue disait +3,18 % sur cinq séances, le contrat -1,10 %."""
    out, fake = _wheat(monkeypatch)
    assert out["symbol"] == "ZW=F"
    assert round(out["perf_5d_pct"], 2) == -1.10
    assert out["sparkline_30d"] == _WheatTicker.rows["ZWH27.CBT"]
    assert (out["high_52w"], out["low_52w"]) == (593.0, 584.5)
    assert out["closes_basis"] == "listed_contract"
    assert out["futures_contract"] == {"symbol": "ZWH27.CBT", "expires": "2027-03-12"}
    # Cours et variation restent ceux de la cotation officielle.
    assert (out["price"], out["previous_close"]) == (584.5, 589.5)
    assert fake.calls == ["ZW=F", "ZWH27.CBT"]


def test_merged_previous_close_reads_change_percent_from_metadata(monkeypatch):
    """D120 : le dimanche, `previousClose` est le cours ; le blé sortait à 0 %."""
    out, _ = _wheat(monkeypatch, history_metadata={
        **_WheatTicker.history_metadata,
        "previousClose": 584.5,
        "regularMarketChangePercent": -0.848,
    })
    assert out["percent_change"] == -0.848
    assert out["previous_close"] == pytest.approx(589.5, rel=2e-4)


def _assert_no_history(out):
    assert out["price"] == 584.5
    assert round(out["percent_change"], 2) == -0.85
    for key in (
        "perf_5d_pct", "perf_1mo_pct", "perf_ytd_pct",
        "high_52w", "low_52w", "position_in_52w_pct", "futures_contract",
    ):
        assert out[key] is None, key
    assert out["sparkline_30d"] == []
    assert out["closes_basis"] == "futures_contract_unavailable"


def _named_quote(**quote):
    """La cotation du contrat nommé diffère de celle du symbole `=F`."""

    def metadata(self):
        base = _WheatTicker.history_metadata
        return base if self._symbol == "ZW=F" else {**base, **quote}

    return property(metadata)


def test_named_contract_quoting_something_else_serves_no_history(monkeypatch):
    """D148, relevé le 2026-12-11 : `BZ=F` cote `BZH27` (83,48, veille 88,17) quand
    `.info` nomme encore `BZG27` (85,09, veille 90,18) : cinq séances à -8,89 %
    servies, cours d'une échéance contre clôtures d'une autre."""
    out, _ = _wheat(monkeypatch, history_metadata=_named_quote(
        regularMarketPrice=596.0, previousClose=601.0
    ))
    _assert_no_history(out)


@pytest.mark.parametrize("quote", [
    # Le cours a bougé entre les deux lectures, la veille tient.
    {"regularMarketPrice": 586.0},
    # Veille fondue avec le cours d'un seul côté (D120) : le cours tient.
    {"previousClose": 584.5},
])
def test_named_contract_agreeing_on_price_or_previous_close_is_kept(monkeypatch, quote):
    out, _ = _wheat(monkeypatch, history_metadata=_named_quote(**quote))
    assert out["closes_basis"] == "listed_contract"


def test_future_without_named_contract_serves_no_history(monkeypatch):
    """Jamais de repli sur la série continue : elle mêle deux échéances."""
    out, _ = _wheat(monkeypatch, contract=None)
    _assert_no_history(out)


def test_future_with_unreadable_contract_serves_no_history(monkeypatch):
    out, _ = _wheat(monkeypatch, contract_days=[])
    _assert_no_history(out)


def test_future_whose_contract_starts_late_serves_no_history(monkeypatch):
    """Un contrat plus court que la série ferait passer sa première ligne pour janvier."""
    out, _ = _wheat(
        monkeypatch,
        days=["2026-11-20", *_WheatTicker.days[1:]],
        contract_days=_WheatTicker.days[1:],
    )
    _assert_no_history(out)


def _v7_failing(times, error=ConnectionError("source muette")):
    """La `v7` du symbole lève `times` fois avant de répondre (D149)."""
    left = [times]

    def v7(self, url, params=None, **kwargs):
        if left[0]:
            left[0] -= 1
            raise error
        return _WheatTicker.v7(self, url, params, **kwargs)

    return v7


def _v7_result(result):
    """La `v7` répond, avec `result` pour liste de cotations."""

    def v7(self, url, params=None, **_kwargs):
        return {"quoteResponse": {"result": result, "error": None}}

    return v7


def test_listed_contract_is_read_again_after_a_passing_failure(monkeypatch):
    """D149, relevé le 2026-12-11 : quatre contrats bien nommés refusés à 12:47,
    relus justes à 12:51."""
    out, _ = _wheat(monkeypatch, v7=_v7_failing(1))
    assert out["closes_basis"] == "listed_contract"
    assert out["futures_contract_refusal"] is None


def test_listed_contract_is_named_by_one_v7_read(monkeypatch):
    """D296-a1, mesuré le 2026-12-29 : les deux champs lus sont dans la `v7`
    6 fois sur 6, dans `quoteSummary` 0 fois sur 6 ; `.info` tirait les deux
    plus `fundamentals-timeseries`, 1 à 2 requêtes de trop par contrat."""
    out, fake = _wheat(monkeypatch)
    assert out["futures_contract"] == {"symbol": "ZWH27.CBT", "expires": "2027-03-12"}
    assert fake.v7_reads == [
        ("https://query1.finance.yahoo.com/v7/finance/quote", {"symbols": "ZW=F", "formatted": "false"}),
    ]


def test_a_source_that_does_not_answer_is_not_a_missing_field(monkeypatch):
    """D296-a1 : la `v7` d'yfinance (`_fetch_additional_info`) avale l'`HTTPError`
    en `None`, qui serait sorti en `contract_not_named` — un champ manquant au
    lieu d'une source muette. La lecture directe laisse l'erreur remonter."""
    from curl_cffi.requests.exceptions import HTTPError

    out, _ = _wheat(monkeypatch, v7=_v7_failing(2, HTTPError("500 Server Error")))
    _assert_no_history(out)
    assert out["futures_contract_refusal"] == "contract_read_error:HTTPError"


@pytest.mark.parametrize("result", [
    [],
    # Une cotation qui n'est pas celle du symbole demandé ne nomme rien.
    [{"symbol": "ZC=F", "underlyingExchangeSymbol": "ZCH27.CBT"}],
])
def test_a_v7_without_the_symbol_names_no_contract(monkeypatch, result):
    out, _ = _wheat(monkeypatch, v7=_v7_result(result))
    _assert_no_history(out)
    assert out["futures_contract_refusal"] == "contract_not_named"


@pytest.mark.parametrize("overrides, refusal", [
    ({"v7": _v7_failing(2)}, "contract_read_error:ConnectionError"),
    ({"contract": None}, "contract_not_named"),
    ({"contract_days": []}, "contract_history_empty"),
    (
        {"history_metadata": _named_quote(regularMarketPrice=None, previousClose=None)},
        "contract_quote_unavailable",
    ),
    (
        {"history_metadata": _named_quote(regularMarketPrice=596.0, previousClose=601.0)},
        "other_contract_quoted",
    ),
    (
        {"days": ["2026-11-20", *_WheatTicker.days[1:]], "contract_days": _WheatTicker.days[1:]},
        "contract_history_too_short",
    ),
])
def test_refused_contract_names_its_branch(monkeypatch, overrides, refusal):
    """D149 : les journaux de production ne se lisent pas, la réponse le dit."""
    out, _ = _wheat(monkeypatch, **overrides)
    _assert_no_history(out)
    assert out["futures_contract_refusal"] == refusal


def test_a_rate_limited_contract_is_not_read_again(monkeypatch):
    """D149, reproduit depuis le poste : « Too Many Requests. Try after a while »."""
    from yfinance.exceptions import YFRateLimitError

    reads = []

    def v7(self, url, params=None, **_kwargs):
        reads.append(self._symbol)
        raise YFRateLimitError()

    out, _ = _wheat(monkeypatch, v7=v7)
    assert out["futures_contract_refusal"] == "contract_read_error:YFRateLimitError"
    assert reads == ["ZW=F"]


def test_a_disagreeing_contract_is_not_read_twice(monkeypatch):
    out, fake = _wheat(monkeypatch, history_metadata=_named_quote(
        regularMarketPrice=596.0, previousClose=601.0
    ))
    assert fake.calls == ["ZW=F", "ZWH27.CBT"]


@pytest.mark.parametrize("refusal, ttl", [
    (None, 300),
    ("other_contract_quoted", 300),
    ("contract_history_too_short", 300),
    ("contract_not_named", 60),
    ("contract_read_error:YFRateLimitError", 60),
])
def test_snapshot_missing_a_contract_by_failure_is_kept_a_minute(refusal, ttl):
    """D149 : une panne passagère ne reste pas cinq minutes à l'écran."""
    from types import SimpleNamespace

    from app.routes.markets import _resolve_snapshot

    class _Cache(FakeCache):
        ttls: list[int] = []

        async def set(self, key, value, ttl):
            self.ttls.append(ttl)

    class _Yahoo:
        async def snap(self):
            return {"SILVER": {"futures_contract_refusal": refusal}, "GOLD": None}

    cache = _Cache()
    cache.ttls = []
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(cache=cache, yfinance=_Yahoo()))
    )
    _run(_resolve_snapshot(request, "commodities", "snap", "none"))
    # La clé fraîche d'abord (le TTL testé ici), puis la dernière copie (24 h).
    assert cache.ttls == [ttl, 24 * 3600]


def test_non_future_carries_no_contract(monkeypatch):
    from app.services import yfinance_service

    monkeypatch.setattr(yfinance_service.yf, "Ticker", _IndexTicker)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("^GSPC"))
    assert out["futures_contract"] is None


def test_get_yahoo_quote_enriched_returns_none_on_no_data():
    def fake(_):
        return None

    svc = _make_service(fake)
    assert _run(svc.get_yahoo_quote_enriched("^GSPC")) is None


def test_index_session_start_is_read_from_metadata(monkeypatch):
    """D126 : avant le premier cours de la séance, la veille de Yahoo est le cours."""
    import pandas as pd

    from app.services import yfinance_service

    class _HangSeng:
        history_metadata = {
            "regularMarketPrice": 22272.52,
            "previousClose": 22272.52,
            "regularMarketChangePercent": 0.0,
            "regularMarketTime": 1796371714,
            "exchangeTimezoneName": "Asia/Hong_Kong",
            "currency": "HKD",
            "instrumentType": "INDEX",
            "currentTradingPeriod": {"regular": {"start": 1796607000, "end": 1796630400}},
        }

        def __init__(self, *_args, **_kwargs):
            pass

        def history(self, **_kwargs):
            return pd.DataFrame(
                {"Close": [22536.619140625, 22272.51953125]},
                index=pd.DatetimeIndex(["2026-12-03", "2026-12-04"], tz="Asia/Hong_Kong"),
            )

    monkeypatch.setattr(yfinance_service.yf, "Ticker", _HangSeng)
    out = _run(YFinanceService(cache=FakeCache()).get_yahoo_quote_enriched("^HSI"))
    assert out["percent_change"] == pytest.approx(-1.1718, abs=1e-3)
    assert out["change_basis"] == "previous_daily_row"


def test_every_served_index_has_a_calendar():
    """D209 : un indice sans calendrier garderait ses séances sautées sans le dire."""
    from datetime import date

    from app.services.exchange_sessions import recent_sessions

    assert set(YFinanceService.INDEX_CALENDARS) == set(YFinanceService.YAHOO_INDICES.values())
    for mic in set(YFinanceService.INDEX_CALENDARS.values()):
        found = recent_sessions(mic, date(2026, 12, 15))
        assert found[0] >= "2026-11-15" and found[-2:] == ["2026-12-15", "2026-12-16"]


def test_index_quote_carries_the_sessions_of_its_exchange(monkeypatch):
    import app.services.yfinance_service as mod

    monkeypatch.setattr(mod.yf, "Ticker", lambda *_a, **_k: _IndexTicker())
    svc = YFinanceService(cache=FakeCache())
    assert svc._sync_fetch_market_history("^HSI")["quote"]["sessions"]
    assert "sessions" not in svc._sync_fetch_market_history("^TWII")["quote"]
