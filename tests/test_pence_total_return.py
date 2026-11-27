"""Rendement total des lignes cotées en sous-unité — hors réseau, fixtures réelles.

Fixtures : `python -m scripts.extract_pence_fixtures` (réponses brutes de
`yfinance.Ticker.history`, `auto_adjust=True` ET `False`, 2 ans, extraites le
2026-09-17). Mesures : `docs/phase0/pence-total-return.md`.

Trois choses sont prouvées ici :

1. le défaut est dans la fixture (facteur servi = `1 − d/(100·P)`) ;
2. `YFinanceService.get_history` le corrige sur les lignes en pence, et
   seulement là, sur la foi de la devise servie par la même réponse ;
3. les lignes qui ne sont pas en sous-unité sortent AU BIT PRÈS comme avant.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.services import risk_metrics, total_return
from app.services import yfinance_service as yfs
from app.services.risk import (
    PORTFOLIO_SHAPE_VERSION,
    TICKER_VOLATILITY_SHAPE_VERSION,
    build_ticker_volatility_cache_key,
)
from app.services.total_return import (
    SOURCE_ADJUSTED_RULE,
    TOTAL_RETURN_RULE,
    adjustment_rule,
    is_minor_unit_currency,
    parse_dividends,
    rebuild_adjusted_records,
)
from app.services.yfinance_service import YFinanceService

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "pence_total_return"
PENCE_WITH_COUPONS = ("RIO_L", "BP_L", "VOD_L")
CONTROLS = ("VUSA_L", "ISDW_L", "AAPL", "AIXA_DE")


def run(coro):
    return asyncio.run(coro)


def _load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _records(block: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(zip(block["columns"], row)) for row in block["rows"]]


def _day(record: dict[str, Any]) -> date:
    return datetime.fromisoformat(record["Date"][:19]).date()


def _bits(records: list[dict[str, Any]]) -> str:
    """Empreinte exacte : `json` écrit chaque float par son `repr`, NaN compris."""
    return json.dumps(records)


def _implied_factors(adjusted, raw) -> list[tuple[float, float, float]]:
    """Par détachement : (facteur servi, `d / clôture veille`, facteur attendu)."""
    out = []
    for index in range(1, len(raw)):
        amount = raw[index]["Dividends"]
        if not amount:
            continue
        prev_raw, day_raw = raw[index - 1]["Close"], raw[index]["Close"]
        prev_adj, day_adj = adjusted[index - 1]["Close"], adjusted[index]["Close"]
        served = (prev_adj / prev_raw) / (day_adj / day_raw)
        out.append((served, amount / prev_raw, 1.0 - amount / prev_raw))
    return out


# --- Règle de devise -----------------------------------------------------------


@pytest.mark.parametrize("code", ["GBp", "GBX", "ZAc", "ILA"])
def test_minor_unit_currencies_trigger_the_rebuild(code):
    assert is_minor_unit_currency(code) is True
    assert adjustment_rule(code) == TOTAL_RETURN_RULE


@pytest.mark.parametrize("code", ["GBP", "USD", "EUR", "gbp", "GBP ", "", None])
def test_every_other_currency_keeps_the_source_series(code):
    """`GBP` (la livre) n'est PAS `GBp` (le penny) : VUSA.L est juste chez la source."""
    assert is_minor_unit_currency(code) is False
    assert adjustment_rule(code) == SOURCE_ADJUSTED_RULE


def test_the_fixture_currencies_are_the_served_ones():
    """La règle lit la devise ; le suffixe `.L` ne dit rien (GBp, GBP et USD)."""
    served = {name: _load(name)["currency"] for name in PENCE_WITH_COUPONS + CONTROLS}
    assert served == {
        "RIO_L": "GBp",
        "BP_L": "GBp",
        "VOD_L": "GBp",
        "VUSA_L": "GBP",
        "ISDW_L": "USD",
        "AAPL": "USD",
        "AIXA_DE": "EUR",
    }
    assert _load("OCDO_L")["currency"] == "GBp"


# --- Le défaut, dans la réponse de la source -------------------------------------


@pytest.mark.parametrize("name", PENCE_WITH_COUPONS)
def test_the_source_applies_pence_coupons_one_hundred_times_too_weakly(name):
    fixture = _load(name)
    factors = _implied_factors(_records(fixture["adjusted"]), _records(fixture["raw"]))
    assert factors, "la fixture doit porter au moins un détachement"
    for served, ratio, _ in factors:
        assert (1.0 - served) / ratio == pytest.approx(0.01, abs=2e-3)


@pytest.mark.parametrize("name", CONTROLS)
def test_the_source_is_right_on_every_other_currency(name):
    fixture = _load(name)
    factors = _implied_factors(_records(fixture["adjusted"]), _records(fixture["raw"]))
    assert factors
    for served, _, expected in factors:
        assert served == pytest.approx(expected, abs=1e-5)


# --- La reconstruction --------------------------------------------------------------


@pytest.mark.parametrize("name", PENCE_WITH_COUPONS)
def test_the_rebuilt_series_applies_the_coupon_in_pence(name):
    fixture = _load(name)
    raw = _records(fixture["raw"])
    rebuilt = rebuild_adjusted_records(raw)
    for served, _, expected in _implied_factors(rebuilt, raw):
        assert served == pytest.approx(expected, rel=1e-12)


def test_rio_l_over_two_years_regains_seventeen_points_of_coupons():
    fixture = _load("RIO_L")
    source = _records(fixture["adjusted"])
    rebuilt = rebuild_adjusted_records(_records(fixture["raw"]))
    served = source[-1]["Close"] / source[0]["Close"] - 1
    corrected = rebuilt[-1]["Close"] / rebuilt[0]["Close"] - 1
    assert served * 100 == pytest.approx(52.9974, abs=1e-3)
    assert corrected * 100 == pytest.approx(70.2906, abs=1e-3)
    assert len(parse_dividends(_records(fixture["raw"]))) == 4


@pytest.mark.parametrize("name", PENCE_WITH_COUPONS + ("OCDO_L",) + CONTROLS)
def test_the_rebuilt_records_have_the_exact_shape_of_auto_adjust(name):
    """Mêmes clés, même ordre, mêmes dates ; volume et actions recopiés."""
    fixture = _load(name)
    source = _records(fixture["adjusted"])
    raw = _records(fixture["raw"])
    rebuilt = rebuild_adjusted_records(raw)
    assert len(rebuilt) == len(source) == len(raw)
    for got, want, before in zip(rebuilt, source, raw):
        assert list(got) == list(want)
        assert got["Date"] == want["Date"]
        for key in ("Volume", "Dividends", "Stock Splits"):
            assert got[key] == before[key]
    # Après le dernier détachement, le prix est le prix coté.
    assert rebuilt[-1]["Close"] == raw[-1]["Close"]


def test_a_pence_line_without_coupon_is_rebuilt_identical_to_the_source():
    """OCDO.L : sans coupon, reconstruire ne change pas un bit."""
    fixture = _load("OCDO_L")
    assert parse_dividends(_records(fixture["raw"])) == {}
    rebuilt = rebuild_adjusted_records(_records(fixture["raw"]))
    assert _bits(rebuilt) == _bits(_records(fixture["adjusted"]))


@pytest.mark.parametrize("name", CONTROLS)
def test_the_rebuild_matches_the_source_where_the_source_is_right(name):
    """Même règle que Yahoo : 3e-7 d'écart au plus par rendement quotidien."""
    fixture = _load(name)
    source = _records(fixture["adjusted"])
    rebuilt = rebuild_adjusted_records(_records(fixture["raw"]))
    worst = max(
        abs((s1["Close"] / s0["Close"]) / (r1["Close"] / r0["Close"]) - 1)
        for s0, s1, r0, r1 in zip(source, source[1:], rebuilt, rebuilt[1:])
    )
    assert worst < 1e-6


def test_a_row_without_a_close_takes_the_factor_of_the_previous_session():
    raw = [
        {"Date": "2026-01-05T00:00:00+00:00", "Open": 100.0, "High": 101.0, "Low": 99.0,
         "Close": 100.0, "Adj Close": 100.0, "Volume": 1, "Dividends": 0.0, "Stock Splits": 0.0},
        {"Date": "2026-01-06T00:00:00+00:00", "Open": 99.0, "High": 99.5, "Low": 98.0,
         "Close": float("nan"), "Adj Close": float("nan"), "Volume": 0, "Dividends": 10.0,
         "Stock Splits": 0.0},
        {"Date": "2026-01-07T00:00:00+00:00", "Open": 90.0, "High": 91.0, "Low": 89.0,
         "Close": 90.0, "Adj Close": 90.0, "Volume": 1, "Dividends": 0.0, "Stock Splits": 0.0},
    ]
    rebuilt = rebuild_adjusted_records(raw)
    # Coupon du 06 (jour sans clôture) porté sur le 07 : les séances d'avant
    # sont multipliées par 1 − 10/100.
    assert rebuilt[0]["Close"] == pytest.approx(90.0)
    assert rebuilt[1]["Open"] == pytest.approx(99.0 * 0.9)
    assert rebuilt[1]["Close"] != rebuilt[1]["Close"]  # NaN conservé
    assert rebuilt[2]["Close"] == 90.0
    assert "Adj Close" not in rebuilt[0]


def test_risk_metrics_uses_the_shared_reconstruction():
    """Un seul chemin : `risk_metrics` réexporte, il ne recopie pas."""
    assert risk_metrics.total_return_levels is total_return.total_return_levels
    assert risk_metrics.parse_dividends is total_return.parse_dividends
    assert risk_metrics.TOTAL_RETURN_RULE == TOTAL_RETURN_RULE


# --- Le service : le point unique -------------------------------------------------


class _FakeTicker:
    """`yf.Ticker` rejoué depuis une fixture : deux réponses, une métadonnée."""

    def __init__(self, fixture: dict[str, Any], calls: list) -> None:
        self._fixture = fixture
        self._calls = calls
        self.history_metadata: dict[str, Any] = {}

    def _frame(self, block: dict[str, Any]) -> pd.DataFrame:
        records = _records(block)
        index = pd.DatetimeIndex(
            pd.to_datetime([r["Date"] for r in records], utc=True)
        ).tz_convert(self._fixture["exchange_timezone"])
        index.name = "Date"
        columns = [c for c in block["columns"] if c != "Date"]
        return pd.DataFrame(
            {c: [r[c] for r in records] for c in columns}, index=index
        )

    def history(self, period, interval, auto_adjust):
        self._calls.append((period, interval, auto_adjust))
        self.history_metadata = {
            "currency": self._fixture["currency"],
            "exchangeTimezoneName": self._fixture["exchange_timezone"],
        }
        return self._frame(self._fixture["adjusted" if auto_adjust else "raw"])


class _RecordingCache:
    enabled = True

    def __init__(self) -> None:
        self.keys: list[str] = []

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        self.keys.append(key)

    @staticmethod
    def build_key(namespace, *parts):
        from app.cache import Cache

        return Cache.build_key(namespace, *parts)


def _service(monkeypatch, name: str):
    fixture = _load(name)
    calls: list = []
    monkeypatch.setattr(
        yfs.yf, "Ticker", lambda symbol, session=None: _FakeTicker(fixture, calls)
    )
    cache = _RecordingCache()
    service = YFinanceService(cache=cache)
    return service, fixture, calls, cache


def _close(service):
    close = getattr(service, "close", None)
    if close is not None:
        run(close())


def test_the_fake_ticker_round_trips_the_fixture_bit_for_bit(monkeypatch):
    """Garde-fou du test lui-même : sans lui, « au bit près » ne prouverait rien."""
    fixture = _load("AAPL")
    frame = _FakeTicker(fixture, [])._frame(fixture["adjusted"])
    assert _bits(yfs._df_to_records(frame)) == _bits(_records(fixture["adjusted"]))


@pytest.mark.parametrize("name", CONTROLS + ("OCDO_L",))
def test_other_lines_are_served_unchanged_bit_for_bit_with_one_call(monkeypatch, name):
    service, fixture, calls, _ = _service(monkeypatch, name)
    try:
        rows = run(service.get_history(name, period="2y", interval="1d"))
    finally:
        _close(service)
    if fixture["currency"] == "GBp":  # OCDO.L : reconstruit, et identique
        assert calls == [("2y", "1d", True), ("2y", "1d", False)]
    else:
        assert calls == [("2y", "1d", True)]
    assert _bits(rows) == _bits(_records(fixture["adjusted"]))


@pytest.mark.parametrize("name", PENCE_WITH_COUPONS)
def test_pence_lines_are_served_rebuilt(monkeypatch, name):
    service, fixture, calls, _ = _service(monkeypatch, name)
    try:
        rows = run(service.get_history(name, period="2y", interval="1d"))
    finally:
        _close(service)
    assert calls == [("2y", "1d", True), ("2y", "1d", False)]
    assert _bits(rows) == _bits(rebuild_adjusted_records(_records(fixture["raw"])))
    assert _bits(rows) != _bits(_records(fixture["adjusted"]))


def test_the_raw_series_is_never_rebuilt(monkeypatch):
    service, fixture, calls, cache = _service(monkeypatch, "RIO_L")
    try:
        rows = run(service.get_history("RIO.L", period="2y", auto_adjust=False))
    finally:
        _close(service)
    assert calls == [("2y", "1d", False)]
    assert _bits(rows) == _bits(_records(fixture["raw"]))
    # Namespace brut : ni version de forme, ni reconstruction — son CONTENU n'a
    # pas bougé. Il porte en revanche la SÉANCE depuis le lot « bougie
    # partielle / clé de cache », et l'intention épinglée ici est le préfixe,
    # pas la chaîne entière : recopier la date reviendrait à épingler une
    # horloge.
    from app.cache import Cache
    from app.services.risk import last_closed_session_date

    assert len(cache.keys) == 1
    assert cache.keys[0] == Cache.build_key(
        "yfinance",
        YFinanceService.history_namespace(
            "2y", "1d", auto_adjust=False, session=last_closed_session_date()
        ),
        "RIO.L",
    )
    assert cache.keys[0].startswith("yfinance:HISTORY_2Y_1D_RAW_SESSION_")
    assert YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION.upper() not in cache.keys[0]


@pytest.mark.parametrize("interval", ["1wk", "1mo"])
def test_the_second_call_is_always_daily_whatever_the_interval(monkeypatch, interval):
    """Ce test épinglait une ABSENCE ; il épingle désormais la granularité.

    Dans sa première écriture (2026-09-17) il verrouillait le fait que SEUL
    `1d` était reconstruit — `get_history` lisait
    `if not auto_adjust or interval != "1d"`. La raison était juste et elle est
    mesurée : un facteur reconstruit sur des clôtures hebdomadaires est faux
    de 1,04 % en mensuel sur RIO.L. Mais la conséquence était de servir le
    défaut ×100 intact en hebdomadaire — +165,59 % de rendement total au lieu
    de +461,35 % sur 10 ans (`docs/phase0/ohlcv-weekly-monthly.md` §6.2).

    Le lot « OHLCV hebdomadaire et mensuel » corrige ces deux intervalles en
    AGRÉGEANT le quotidien corrigé. Ce qui reste à verrouiller, et que ce test
    verrouille, c'est que le second appel est **toujours quotidien** : c'est
    la seule granularité où le facteur est celui de la veille.

    Les intervalles hors des trois (`1h`, `5d`…) sortent toujours de la source
    en un seul appel, cf. `test_an_interval_outside_the_three_keeps_one_call`.
    """
    service, _, calls, _ = _service(monkeypatch, "RIO_L")
    try:
        run(service.get_history("RIO.L", period="2y", interval=interval))
    finally:
        _close(service)
    assert calls == [("2y", interval, True), ("2y", "1d", False)]


@pytest.mark.parametrize("interval", ["1h", "5d", "3mo"])
def test_an_interval_outside_the_three_keeps_one_call(monkeypatch, interval):
    """`REBUILT_INTERVALS` est la liste CLOSE des intervalles corrigés."""
    service, _, calls, _ = _service(monkeypatch, "RIO_L")
    try:
        run(service.get_history("RIO.L", period="2y", interval=interval))
    finally:
        _close(service)
    assert calls == [("2y", interval, True)]


# --- Caches -------------------------------------------------------------------------


def test_the_adjusted_namespace_is_bumped_and_the_raw_one_is_not(monkeypatch):
    from app.cache import Cache
    from app.services.risk import last_closed_session_date

    assert YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION == "v2"
    service, _, _, cache = _service(monkeypatch, "AAPL")
    try:
        run(service.get_history("AAPL", period="2y"))
        run(service.get_history("AAPL", period="2y", auto_adjust=False))
    finally:
        _close(service)
    seance = last_closed_session_date()
    assert cache.keys == [
        Cache.build_key(
            "yfinance",
            YFinanceService.history_namespace(
                "2y", "1d", auto_adjust=True, session=seance
            ),
            "AAPL",
        ),
        Cache.build_key(
            "yfinance",
            YFinanceService.history_namespace(
                "2y", "1d", auto_adjust=False, session=seance
            ),
            "AAPL",
        ),
    ]
    # Les deux formes restent DISTINCTES, et la version de forme ne vit que
    # dans l'ajustée — c'est l'intention de ce test, et la séance ajoutée au
    # namespace ne la change pas.
    assert "HISTORY_V2_2Y_1D_SESSION_" in cache.keys[0]
    assert "HISTORY_2Y_1D_RAW_SESSION_" in cache.keys[1]
    # L'ancienne clé ajustée (sans version NI séance) n'est plus jamais écrite.
    assert Cache.build_key("yfinance", "history_2y_1d", "AAPL") not in cache.keys
    assert Cache.build_key("yfinance", "history_v2_2y_1d", "AAPL") not in cache.keys
    assert Cache.build_key("yfinance", "history_2y_1d_raw", "AAPL") not in cache.keys


def test_the_payload_versions_protecting_rebuilt_content_are_bumped():
    """Les deux versions ont bien été bumpées PAR CE CHANTIER, et au moins.

    `PORTFOLIO_SHAPE_VERSION` était épinglé littéralement à `"v6"` ici, et
    l'épingle a fait ce qu'une épingle littérale finit toujours par faire :
    elle est tombée sur un bump de `/portfolio/risk` qui n'avait rien à voir
    avec les cotations en sous-unité (la décomposition d'Euler,
    `docs/portfolio-risk-contribution.md`, v7). C'est exactement la leçon déjà
    payée par `test_the_dca_version_is_INDEPENDENT_of_the_summary_one` : elle
    mesurait le NUMÉRO au lieu de l'INTENTION.

    L'intention de CE chantier est que la version soit **au moins** celle de
    son propre bump — v5 → v6 — et qu'elle entre dans la clé de cache. C'est
    vrai à tous les numéros au-dessus.

    `TICKER_VOLATILITY_SHAPE_VERSION` a connu le même sort à D36-1 (v2 → v3,
    garde de demi-vie du GARCH) : même règle, au moins v2.
    """
    assert int(TICKER_VOLATILITY_SHAPE_VERSION.removeprefix("v")) >= 2
    assert int(PORTFOLIO_SHAPE_VERSION.removeprefix("v")) >= 6
    key = build_ticker_volatility_cache_key("RIO.L", date(2026, 9, 16))
    assert TICKER_VOLATILITY_SHAPE_VERSION.upper() in key.split(":")
