"""D147-1 : la séance close trouée complétée par la cotation qui la clôt.

Le gel de la Phase 0 (`docs/phase0/veille-sans-cours.json`) est rejoué par la
fonction de l'application : chaque lecture trouée qu'elle complète doit
s'accorder, prix par prix, à la ligne écrite ensuite par la source.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from app.services import closing_quote
from app.services.closing_quote import fill_last_closed_session, last_row_holed

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "veille-sans-cours.json"
PRICES = ("Open", "High", "Low", "Close")
GAP = 0.0005  # l'« accord » de la Phase 0

# AIXA.DE lu à 06:08:30 UTC le 11/12 : clôture du 10/12 absente, cotation de 16:35:05.
AIXA_ROWS = [
    {"Date": "2026-12-09T00:00:00+01:00", "Open": 28.06, "High": 29.14, "Low": 27.64,
     "Close": 28.75, "Volume": 820543, "Dividends": 0.0, "Stock Splits": 0.0},
    {"Date": "2026-12-10T00:00:00+01:00", "Open": 28.10, "High": 28.80, "Low": 27.99,
     "Close": float("nan"), "Volume": 678838, "Dividends": 0.0, "Stock Splits": 0.0},
]
AIXA_INFO = {
    "exchange": "GER", "exchangeTimezoneName": "Europe/Berlin",
    "regularMarketOpen": 28.1, "regularMarketDayHigh": 28.8,
    "regularMarketDayLow": 27.99, "regularMarketPrice": 28.45,
    "regularMarketVolume": 678838, "regularMarketTime": 1796920505,
}
MORNING = datetime(2026, 12, 11, 6, 8, 30, tzinfo=timezone.utc)


def _absent(value: object) -> bool:
    """Refusé, le prix reste tel que la source le sert : NaN, `null` au JSON."""
    return isinstance(value, float) and value != value


def _rows(**last: object) -> list[dict]:
    return [AIXA_ROWS[0], {**AIXA_ROWS[1], **last}]


def test_closing_quote_fills_the_missing_close_and_names_it() -> None:
    out = fill_last_closed_session(_rows(), AIXA_INFO, adjusted=False, now=MORNING)
    last = out[-1]
    assert last["Close"] == 28.45
    assert last["Open"] == 28.10  # la source l'avait : inchangé
    assert last["corrected_fields"] == {"Close": "closing_quote"}
    check = last["closing_quote_check"]
    assert check["status"] == "filled"
    assert check["reason"] is None
    assert check["session"] == "2026-12-10"
    assert check["session_close"] == "2026-12-10T16:30:00+00:00"
    assert check["quote_time"] == "2026-12-10T16:35:05+00:00"
    assert out[0] == AIXA_ROWS[0]


def test_adjusted_row_without_any_price_gets_all_four() -> None:
    # La série ajustée perd les quatre prix quand la clôture manque.
    nan = float("nan")
    out = fill_last_closed_session(
        _rows(Open=nan, High=nan, Low=nan), AIXA_INFO, adjusted=True, now=MORNING
    )
    assert [out[-1][k] for k in PRICES] == [28.1, 28.8, 27.99, 28.45]
    assert out[-1]["corrected_fields"] == dict.fromkeys(PRICES, "closing_quote")


def test_refused_row_names_every_missing_price() -> None:
    nan = float("nan")
    rows = _rows(Open=nan, High=nan, Low=nan)
    out = fill_last_closed_session(rows, {**AIXA_INFO, "exchange": "NYQ"}, adjusted=True, now=MORNING)
    assert all(_absent(out[-1][k]) for k in PRICES)
    assert out[-1]["corrected_fields"] == dict.fromkeys(PRICES, "unavailable")


def test_a_missing_day_range_in_the_quote_refuses_the_whole_row() -> None:
    nan = float("nan")
    rows = _rows(Open=nan, High=nan, Low=nan)
    info = {**AIXA_INFO, "regularMarketDayLow": None}
    out = fill_last_closed_session(rows, info, adjusted=True, now=MORNING)
    assert _absent(out[-1]["Close"])
    assert out[-1]["closing_quote_check"]["reason"] == "quote_unreadable"


def test_complete_row_is_left_untouched() -> None:
    rows = _rows(Close=28.45)
    assert not last_row_holed(rows)
    assert fill_last_closed_session(rows, AIXA_INFO, adjusted=False, now=MORNING) == rows


def test_row_with_a_close_is_not_read_against_the_quote() -> None:
    # Seule une clôture absente fait lire la cotation : sinon rien ne change.
    rows = _rows(Close=28.45, Low=float("nan"))
    assert not last_row_holed(rows)
    out = fill_last_closed_session(rows, AIXA_INFO, adjusted=False, now=MORNING)
    assert "closing_quote_check" not in out[-1]


def _refused(rows: list[dict], info: dict | None, reason: str, **kw: object) -> None:
    out = fill_last_closed_session(rows, info, adjusted=kw.pop("adjusted", False),
                                   now=kw.pop("now", MORNING))
    last = out[-1]
    assert _absent(last["Close"]), "jamais une clôture reportée ni inventée"
    assert last["corrected_fields"] == {"Close": "unavailable"}
    assert last["closing_quote_check"]["status"] == "unavailable"
    assert last["closing_quote_check"]["reason"] == reason


def test_quote_before_the_published_bell_does_not_close_the_session() -> None:
    # Stockholm, Phase 0 : cotation horodatée quelques secondes avant la cloche.
    _refused(_rows(), {**AIXA_INFO, "regularMarketTime": 1796920190}, "quote_before_session_close")


def test_quote_of_the_next_session_says_nothing_of_the_closed_one() -> None:
    # 08:24 UTC le 11/12 : la cotation porte déjà la séance du 11.
    _refused(_rows(), {**AIXA_INFO, "regularMarketTime": 1796977440},
             "quote_not_dated_session", now=datetime(2026, 12, 11, 8, 24, tzinfo=timezone.utc))


def test_volume_that_differs_refuses_the_quote() -> None:
    # 158 lectures sur 158 au gel : même volume des deux côtés. Un écart dit une
    # autre séance, ou une division portée par la série et pas par la cotation.
    _refused(_rows(), {**AIXA_INFO, "regularMarketVolume": 67884}, "volume_differs")


def test_missing_volume_cannot_prove_the_session() -> None:
    _refused(_rows(Volume=float("nan")), AIXA_INFO, "volume_differs")


def test_unknown_place_is_named_not_guessed() -> None:
    _refused(_rows(), {**AIXA_INFO, "exchange": "NYQ"}, "place_not_measured")


def test_unreadable_quote_is_named() -> None:
    _refused(_rows(), None, "quote_unreadable")
    _refused(_rows(), {**AIXA_INFO, "regularMarketPrice": None}, "quote_unreadable")


def test_row_older_than_the_last_closed_session_is_named() -> None:
    # Lue le 11/12 après la cloche : la dernière séance close est le 11.
    _refused(_rows(), AIXA_INFO, "row_not_last_closed_session",
             now=datetime(2026, 12, 11, 17, 0, tzinfo=timezone.utc))


def test_adjusted_series_refuses_when_a_dividend_detaches_after_the_session() -> None:
    # Ex-dividende le 11/12 : la ligne ajustée du 10 peut déjà porter le coupon.
    info = {**AIXA_INFO, "exDividendDate": 1796947200}  # 2026-12-11T00:00Z
    _refused(_rows(), info, "dividend_after_session", adjusted=True)
    # La série cotée n'est pas ajustée des coupons : complétée.
    out = fill_last_closed_session(_rows(), info, adjusted=False, now=MORNING)
    assert out[-1]["Close"] == 28.45


def test_future_dividend_does_not_block_the_adjusted_series() -> None:
    info = {**AIXA_INFO, "exDividendDate": 1810000000}  # mai 2027
    out = fill_last_closed_session(_rows(), info, adjusted=True, now=MORNING)
    assert out[-1]["Close"] == 28.45


def test_last_closed_session_follows_the_published_calendar() -> None:
    day, bell = closing_quote.last_closed_session("XLON", datetime(2026, 12, 11, 6, 0, tzinfo=timezone.utc))
    assert day == date(2026, 12, 10)
    assert bell == datetime(2026, 12, 10, 16, 30, tzinfo=timezone.utc)


# --- Le gel rejoué ---------------------------------------------------------


def _frozen_cases() -> list[tuple[dict, dict]]:
    """(lecture trouée, référence) : la référence est la dernière lecture complète."""
    frozen = json.loads(GEL.read_text(encoding="utf-8"))
    reads = sorted((r for r in frozen["reads"] if "error" not in r), key=lambda r: r["read_at"])
    reference: dict[tuple[str, str], dict] = {}
    for read in reads:
        for row in read["rows"]:
            if all(row[p.lower()] is not None for p in PRICES):
                reference[(read["symbol"], row["date"])] = row
    cases = []
    for read in reads:
        last = read["rows"][-1]
        if last["close"] is not None:
            continue
        ref = reference.get((read["symbol"], last["date"]))
        if ref is not None:
            cases.append((read, ref))
    return cases


def _as_app(read: dict) -> tuple[list[dict], dict, datetime]:
    nan = float("nan")
    rows = [
        {"Date": f"{r['date']}T00:00:00", "Volume": r["volume"],
         **{p: nan if r[p.lower()] is None else r[p.lower()] for p in PRICES}}
        for r in read["rows"]
    ]
    q = read["quote"]
    info = {
        "exchange": read["place"], "exchangeTimezoneName": read["tz"],
        "regularMarketOpen": q["open"], "regularMarketDayHigh": q["high"],
        "regularMarketDayLow": q["low"], "regularMarketPrice": q["close"],
        "regularMarketVolume": q["volume"], "regularMarketTime": q["time"],
    }
    now = datetime.fromisoformat(read["read_at"].replace("Z", "+00:00"))
    return rows, info, now


def test_frozen_holed_reads_filled_agree_with_the_close_written_later() -> None:
    # TOUT le gel, les six titres lus avant les critères compris.
    filled_cases, refused = set(), {}
    for read, ref in _frozen_cases():
        rows, info, now = _as_app(read)
        last = fill_last_closed_session(rows, info, adjusted=False, now=now)[-1]
        check = last["closing_quote_check"]
        if check["status"] != "filled":
            refused[check["reason"]] = refused.get(check["reason"], 0) + 1
            assert all(_absent(last[p]) for p in last["corrected_fields"])
            continue
        filled_cases.add(read["symbol"])
        assert abs(last["Close"] / ref["close"] - 1) <= GAP, read["symbol"]
        # L'étendue du jour de la cotation est celle de la ligne cotée du même
        # instant (182 sur 182) : MC.PA, plus bas révisé ensuite par la source.
        source = read["rows"][-1]
        quoted_rows, _, _ = _as_app({**read, "rows": [source]})
        for price in ("Open", "High", "Low"):
            # La série arrive en simple précision (191.02000427…), la cotation non.
            assert info[closing_quote.QUOTE_FIELDS[price]] == pytest.approx(
                quoted_rows[0][price], rel=1e-6
            )
    assert len(filled_cases) == 26
    # Stockholm : cotation avant la cloche, jamais complétée.
    assert set(refused) == {"quote_before_session_close"}


def test_frozen_stockholm_is_never_filled() -> None:
    for read, _ in _frozen_cases():
        if read["place"] != "STO":
            continue
        rows, info, now = _as_app(read)
        check = fill_last_closed_session(rows, info, adjusted=False, now=now)[-1]["closing_quote_check"]
        assert check["status"] == "unavailable"


# --- Le chemin partagé : `YFinanceService.get_history` -----------------------


class _NoCache:
    enabled = False

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        return None


class _Ticker:
    def __init__(self, currency: str = "EUR", info: object = AIXA_INFO) -> None:
        self.history_metadata = {"currency": currency}
        self._info = info
        self.info_reads = 0

    @property
    def info(self):
        self.info_reads += 1
        if isinstance(self._info, Exception):
            raise self._info
        return self._info

    def history(self, period=None, interval="1d", auto_adjust=True, start=None):
        import pandas as pd

        frame = pd.DataFrame(AIXA_ROWS)
        frame["Date"] = pd.to_datetime(frame["Date"], utc=True).dt.tz_convert("Europe/Berlin")
        return frame.set_index("Date")


def _served(monkeypatch, ticker: _Ticker, interval: str = "1d", auto_adjust: bool = True):
    import asyncio

    from app.services import yfinance_service as yfs

    monkeypatch.setattr(yfs.yf, "Ticker", lambda s, session=None: ticker)
    monkeypatch.setattr(yfs.YFinanceService, "_refuse_truncated", staticmethod(lambda *a: None))
    monkeypatch.setattr(
        closing_quote, "last_closed_session",
        lambda mic, now: (date(2026, 12, 10), datetime(2026, 12, 10, 16, 30, tzinfo=timezone.utc)),
    )
    service = yfs.YFinanceService(cache=_NoCache())
    return asyncio.run(service.get_history("AIXA.DE", period="1mo", interval=interval,
                                           auto_adjust=auto_adjust))


@pytest.mark.parametrize("auto_adjust", [True, False])
def test_get_history_takes_the_close_from_the_closing_quote(monkeypatch, auto_adjust) -> None:
    ticker = _Ticker()
    rows = _served(monkeypatch, ticker, auto_adjust=auto_adjust)
    assert rows[-1]["Close"] == 28.45
    assert rows[-1]["closing_quote_check"]["status"] == "filled"
    assert ticker.info_reads == 1


def test_get_history_minor_unit_line_is_filled_before_the_rebuild(monkeypatch) -> None:
    rows = _served(monkeypatch, _Ticker(currency="GBp"))
    assert rows[-1]["Close"] == pytest.approx(28.45)
    assert rows[-1]["corrected_fields"] == {"Close": "closing_quote"}


def test_get_history_unreadable_quote_leaves_the_close_null_and_named(monkeypatch) -> None:
    rows = _served(monkeypatch, _Ticker(info=RuntimeError("muet")))
    assert _absent(rows[-1]["Close"])
    assert rows[-1]["closing_quote_check"]["reason"] == "quote_unreadable"


def test_get_history_weekly_does_not_read_the_quote(monkeypatch) -> None:
    ticker = _Ticker()
    _served(monkeypatch, ticker, interval="1wk")
    assert ticker.info_reads == 0


@pytest.mark.parametrize("value", [None, float("nan"), 0, 0.0])
def test_holed_means_absent_or_zero(value: object) -> None:
    assert last_row_holed(_rows(Close=value))
