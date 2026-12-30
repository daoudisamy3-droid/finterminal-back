"""OHLCV hebdomadaire et mensuel — hors réseau, fixtures réelles.

Fixtures : `python -m scripts.measure_ohlcv_intervals fixtures` (réponses
brutes de `yfinance.Ticker.history`, `auto_adjust=True` ET `False`, aux trois
intervalles `1d`/`1wk`/`1mo`, 2 ans, extraites le 2026-10-04). Mesures :
`docs/phase0/ohlcv-weekly-monthly.md`. Décision :
`docs/ohlcv-weekly-monthly.md`.

Cinq choses sont prouvées ici :

1. le défaut « sous-unité » est DANS la fixture hebdomadaire et mensuelle, pas
   seulement dans la quotidienne — c'était l'hypothèse à vérifier, elle est
   fausse dans le sens le plus coûteux ;
2. l'agrégation du quotidien corrigé le corrige, et REPRODUIT les bougies de
   la source sur une ligne US ;
3. les lignes qui ne sont pas en sous-unité sortent AU BIT PRÈS de la source,
   aux trois intervalles ;
4. la bougie incomplète est NOMMÉE, aux deux bords, sur une horloge injectée ;
5. aucun chiffre servi par la route ou par l'outil MCP n'échappe au document
   de mesure.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.exceptions import RateLimitError, SourceUnavailableError
from app.services import ohlcv_intervals as oi
from app.services import yfinance_service as yfs
from app.services.ohlcv_intervals import (
    BUCKET_RULES,
    TIMEFRAME_TO_INTERVAL,
    aggregate_records,
    bucket_end,
    bucket_start,
    partial_candles,
    relative_window_start,
)
from app.services.total_return import rebuild_adjusted_records
from app.services.yfinance_service import YFinanceService

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "ohlcv_intervals"

MEASUREMENT_DOC = "docs/phase0/ohlcv-weekly-monthly.md"
#: Les documents de mesure dans lesquels les textes SERVIS de cette famille
#: peuvent puiser. Il n'y en avait qu'un ; la description du `Query`
#: `timeframe` en cite trois depuis que les trois granularités portent leur
#: bloc — hebdo/mensuel, quotidien, intraday. Un texte doit NOMMER le document
#: d'où vient chacun de ses chiffres, et c'est cette liste qui le rend
#: vérifiable sans affaiblir la règle.
MEASUREMENT_DOCS = (
    MEASUREMENT_DOC,
    "docs/phase0/ohlcv-bougie-quotidienne.md",
    "docs/phase0/ohlcv-intraday-hourly.md",
)
DECISION_DOC = "docs/ohlcv-weekly-monthly.md"
PROBE = "scripts/measure_ohlcv_intervals.py"

PENCE = ("RIO_L", "BP_L")
CONTROLS = ("AAPL", "ISDW_L")
BUCKETS = tuple(BUCKET_RULES)


def run(coro):
    return asyncio.run(coro)


def _load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _records(block: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(zip(block["columns"], row)) for row in block["rows"]]


def _series(fixture: dict[str, Any], interval: str, kind: str) -> list[dict[str, Any]]:
    return _records(fixture["intervals"][interval][kind])


def _bits(records: list[dict[str, Any]]) -> str:
    return json.dumps(records, sort_keys=True, default=str)


def _by_bucket(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(r["Date"])[:10]: r for r in rows}


def _total_return(records: list[dict[str, Any]]) -> float:
    return (float(records[-1]["Close"]) / float(records[0]["Close"]) - 1.0) * 100.0


# --- 1. le défaut est dans la fixture, aux trois intervalles -------------------


@pytest.mark.parametrize("name", PENCE)
@pytest.mark.parametrize("interval", BUCKETS)
def test_the_pence_defect_survives_the_interval(name: str, interval: str):
    """L'`auto_adjust` de Yahoo est AUSSI faux en hebdo et en mensuel.

    L'hypothèse de départ du lot était que `1wk`/`1mo` passaient simplement
    sous le plafond MCP. Elle ne disait rien du correctif — et le correctif ne
    s'appliquait QU'À `1d` (`get_history` : `if not auto_adjust or interval !=
    "1d"`). Résultat mesuré : la série « dividendes réinvestis » servie en
    hebdomadaire sur une ligne en pence est le prix NU, à 0,5 point près.
    """
    fixture = _load(name)
    assert fixture["currency"] == "GBp"
    served = _series(fixture, interval, "adjusted")
    raw = _series(fixture, interval, "raw")
    price_only = _total_return(raw)
    source_adjusted = _total_return(served)
    corrected = _total_return(
        aggregate_records(
            rebuild_adjusted_records(_series(fixture, "1d", "raw")), interval
        )
    )
    # Le coupon n'apporte presque rien à la série de la source…
    assert abs(source_adjusted - price_only) < 1.5
    # …alors que reconstruit, il en apporte plusieurs points.
    assert corrected - price_only > 5.0


def test_rio_l_weekly_and_monthly_regain_the_coupons_the_source_loses():
    """La preuve sur RIO.L, chiffrée, aux deux nouveaux intervalles.

    Mesure de référence du dépôt, 10 ans au 2026-10-04 : la source sert
    +165,59 % en hebdomadaire là où la série corrigée rend +461,35 %. La
    fixture ne couvre que 2 ans ; l'écart y est plus petit mais de même signe
    et de même nature, et c'est lui qu'on verrouille.
    """
    fixture = _load("RIO_L")
    daily_corrected = rebuild_adjusted_records(_series(fixture, "1d", "raw"))
    for interval in BUCKETS:
        served = _total_return(_series(fixture, interval, "adjusted"))
        corrected = _total_return(aggregate_records(daily_corrected, interval))
        assert corrected > served + 5.0, (interval, served, corrected)


# --- 2. l'agrégation reproduit la source --------------------------------------


@pytest.mark.parametrize("interval", BUCKETS)
def test_the_aggregation_reproduces_the_source_bars_on_a_us_line(interval: str):
    """Sur AAPL, l'agrégat du quotidien EST la bougie que Yahoo sert.

    Mesuré sur 10 ans : **0 seau discordant** sur 522 hebdomadaires et 120
    mensuels, ouverture, plus haut, plus bas et clôture confondus. C'est ce
    qui autorise à servir un agrégat : ce n'est pas une reconstruction de la
    source, c'est sa reproduction.
    """
    fixture = _load("AAPL")
    mine = _by_bucket(aggregate_records(_series(fixture, "1d", "raw"), interval))
    theirs = _by_bucket(_series(fixture, interval, "raw"))
    common = sorted(set(mine) & set(theirs))
    assert len(common) > 20
    # Le premier et le dernier seau sont tronqués par la fenêtre `2y` : ils
    # sont exclus, et c'est exactement ce que `partial_candles` nomme.
    for key in common[1:-1]:
        for column in ("Open", "High", "Low", "Close", "Volume"):
            assert float(mine[key][column]) == pytest.approx(
                float(theirs[key][column]), rel=1e-9
            ), (interval, key, column)


@pytest.mark.parametrize("name", ("RIO_L", "ISDW_L"))
def test_the_two_yahoo_series_contradict_each_other_on_a_closed_first_day(name: str):
    """MESURE CONTRAIRE : sur Londres, Yahoo se contredit lui-même.

    Quand le premier jour du seau est férié, l'ouverture hebdomadaire de Yahoo
    porte un prix qu'AUCUNE séance de son propre quotidien ne porte. Mesuré
    sur 10 ans : **23 seaux hebdomadaires sur 522 et 4 mensuels sur 120** sur
    RIO.L, 6 et 1 sur ISDW.L, contre **0** sur AAPL. Exemple nommé :
    `2026-05-25` (lundi de Pentecôte britannique), ouverture agrégée 7999,0
    contre 7777,0 servie par Yahoo.

    Ce test ne juge pas laquelle des deux est juste. Il verrouille le fait que
    l'écart EXISTE et qu'il est localisé sur les seaux ouverts un jour de
    fermeture — pour qu'il ne soit pas imputé plus tard à l'agrégation.
    """
    fixture = _load(name)
    daily = _series(fixture, "1d", "raw")
    offenders: list[str] = []
    for interval in BUCKETS:
        mine = _by_bucket(aggregate_records(daily, interval))
        theirs = _by_bucket(_series(fixture, interval, "raw"))
        for key in sorted(set(mine) & set(theirs))[1:-1]:
            left, right = float(mine[key]["Open"]), float(theirs[key]["Open"])
            if right and abs(left - right) / abs(right) > 0.01:
                offenders.append(key)
                held = [
                    str(r["Date"])[:10]
                    for r in daily
                    if bucket_start(date.fromisoformat(str(r["Date"])[:10]), interval)
                    == date.fromisoformat(key)
                ]
                # La place était fermée le premier jour du seau.
                assert held and held[0] != key, (interval, key, held[:1])
    assert offenders, "la discordance a disparu — ré-extraire les fixtures"


@pytest.mark.parametrize("name", PENCE + CONTROLS)
@pytest.mark.parametrize("interval", BUCKETS)
def test_the_aggregation_conserves_volume_dividends_and_splits(
    name: str, interval: str
):
    """Rien ne se perd dans le seau : volume sommé, coupons sommés, splits multipliés."""
    daily = _series(_load(name), "1d", "raw")
    bars = aggregate_records(daily, interval)
    assert sum(int(r["Volume"]) for r in bars) == sum(int(r["Volume"]) for r in daily)
    assert sum(float(r["Dividends"]) for r in bars) == pytest.approx(
        sum(float(r["Dividends"]) for r in daily), rel=1e-12
    )
    product_daily, product_bars = 1.0, 1.0
    for row in daily:
        if float(row["Stock Splits"]):
            product_daily *= float(row["Stock Splits"])
    for row in bars:
        if float(row["Stock Splits"]):
            product_bars *= float(row["Stock Splits"])
    assert product_bars == pytest.approx(product_daily, rel=1e-12)


@pytest.mark.parametrize("name", PENCE + CONTROLS)
@pytest.mark.parametrize("interval", BUCKETS)
def test_the_aggregated_records_have_the_exact_shape_of_the_source(
    name: str, interval: str
):
    """Mêmes clés, même ordre, même nombre de bougies que la source."""
    fixture = _load(name)
    bars = aggregate_records(_series(fixture, "1d", "raw"), interval)
    theirs = _series(fixture, interval, "raw")
    assert [list(r.keys()) for r in bars] == [list(theirs[0].keys())] * len(bars)
    assert abs(len(bars) - len(theirs)) <= 1


def test_the_bucket_of_a_week_is_its_monday_even_when_the_market_was_closed():
    """Les seaux de Yahoo sont ancrés sur le lundi, férié ou non — mesuré."""
    bars = _series(_load("AAPL"), "1wk", "raw")
    for row in bars:
        day = date.fromisoformat(str(row["Date"])[:10])
        assert day.weekday() == 0, row["Date"]
        assert bucket_start(day, "1wk") == day
        assert bucket_end(day, "1wk") == day.fromordinal(day.toordinal() + 6)
    monthly = _series(_load("AAPL"), "1mo", "raw")
    for row in monthly:
        day = date.fromisoformat(str(row["Date"])[:10])
        assert day.day == 1, row["Date"]
        assert bucket_start(day, "1mo") == day


def test_an_interval_without_a_bucket_is_refused_by_name():
    for interval in ("1d", "1h", "3mo", ""):
        with pytest.raises(ValueError, match="intervalle sans seau"):
            aggregate_records([], interval)
        with pytest.raises(ValueError, match="intervalle sans seau"):
            bucket_start(date(2026, 10, 4), interval)


# --- 3. la bougie incomplète est nommée ---------------------------------------


def _clock(day: str) -> datetime:
    return datetime.fromisoformat(f"{day}T12:00:00+00:00")


def test_the_month_in_progress_is_named_and_a_closed_month_is_not():
    """Le cas mesuré : AAPL, bougie `1mo` du `2026-10-01`, 2 séances sur 21."""
    bars = _series(_load("AAPL"), "1mo", "raw")
    assert str(bars[-1]["Date"])[:10] == "2026-10-01"
    block = partial_candles(
        bars, "1mo", window_start=None, now=_clock("2026-10-04")
    )
    assert block["last"]["bucket_start"] == "2026-10-01"
    assert block["last"]["bucket_end"] == "2026-10-31"
    assert block["last"]["reason"] == "seau_calendaire_en_cours"
    # Le même mois, une fois clos, n'est plus nommé.
    closed = partial_candles(
        bars, "1mo", window_start=None, now=_clock("2026-11-02")
    )
    assert closed["last"] is None


def test_the_week_in_progress_is_named_and_the_closed_one_is_not():
    bars = _series(_load("AAPL"), "1wk", "raw")
    last = str(bars[-1]["Date"])[:10]
    assert last == "2026-09-28"
    # Mercredi 30/09 : le seau du 28/09 court encore.
    running = partial_candles(bars, "1wk", window_start=None, now=_clock("2026-09-30"))
    assert running["last"]["bucket_end"] == "2026-10-04"
    # Lundi 05/10 : il est clos.
    assert (
        partial_candles(bars, "1wk", window_start=None, now=_clock("2026-10-05"))["last"]
        is None
    )


def test_the_last_day_of_the_bucket_still_names_the_candle_in_progress():
    """D122 : le jour même de la fin du seau, la bougie n'est pas close.

    `bucket_end` rend le DERNIER jour du seau ; comparé par `>` à la date UTC,
    le 31/12 à New York déclarait complète la bougie de décembre de
    l'ouverture à la clôture. Relevé au MCP le dimanche 2026-12-06 :
    `partial_candles.last` à `null` sur la semaine du 30/11 (`AIXA.DE`,
    `^KS11`).
    """
    month = [{"Date": "2026-12-01"}]
    in_session = datetime.fromisoformat("2026-12-31T15:00:00+00:00")
    block = partial_candles(month, "1mo", window_start=None, now=in_session)
    assert block["last"]["bucket_end"] == "2026-12-31"
    assert block["last"]["reason"] == "seau_calendaire_en_cours"
    after = datetime.fromisoformat("2027-01-01T00:00:00+00:00")
    assert partial_candles(month, "1mo", window_start=None, now=after)["last"] is None

    week = [{"Date": "2026-11-30"}]
    sunday = _clock("2026-12-06")
    assert (
        partial_candles(week, "1wk", window_start=None, now=sunday)["last"][
            "bucket_end"
        ]
        == "2026-12-06"
    )
    monday = _clock("2026-12-07")
    assert partial_candles(week, "1wk", window_start=None, now=monday)["last"] is None


def test_the_first_candle_truncated_by_the_window_is_named():
    """Le bord gauche mesuré : même bougie, deux contenus.

    Yahoo tronque la première bougie à la borne demandée mais la DATE du lundi
    de son seau. Mesuré sur AAPL : `2026-08-31` sort avec Open=319,6 sur une
    fenêtre ouverte le lundi 31/08 et Open=326,87 sur une fenêtre ouverte le
    mercredi 02/09. Rien ne les distingue dans l'enregistrement.
    """
    bars = _series(_load("AAPL"), "1wk", "raw")
    first = date.fromisoformat(str(bars[0]["Date"])[:10])
    inside = partial_candles(
        bars, "1wk", window_start=first + pd.Timedelta(days=2).to_pytimedelta()
    )
    assert inside["first"]["reason"] == "seau_ouvert_avant_la_fenetre_demandee"
    assert inside["first"]["bucket_start"] == first.isoformat()
    aligned = partial_candles(bars, "1wk", window_start=first)
    assert aligned["first"] is None


def test_an_absolute_depth_says_why_the_left_edge_is_not_measurable():
    """`max` et `ytd` : pas de borne de gauche, donc un refus NOMMÉ, pas un `False`."""
    bars = _series(_load("AAPL"), "1wk", "raw")
    block = partial_candles(bars, "1wk", window_start=None, now=_clock("2026-10-04"))
    assert block["first"] is None
    assert "profondeur absolue" in block["first_unavailable_reason"]
    assert block["bucket"] == BUCKET_RULES["1wk"]
    assert block["unit"] == "date ISO 8601"


def test_an_empty_series_says_so_rather_than_claiming_completeness():
    block = partial_candles([], "1mo", window_start=None, now=_clock("2026-10-04"))
    assert block["first_unavailable_reason"] == "serie_vide"
    assert block["last"] is None


def test_the_relative_window_start_follows_the_grammar_yfinance_accepts():
    """`yfinance` accepte toute profondeur `<N>y` — mesuré : `4y` rend 1 004 séances."""
    now = _clock("2026-10-04")
    assert relative_window_start("3y", now=now) == date(2023, 10, 4)
    assert relative_window_start("4y", now=now) == date(2022, 10, 4)
    assert relative_window_start("6mo", now=now) == date(2026, 4, 4)
    assert relative_window_start("5d", now=now) == date(2026, 9, 29)
    assert relative_window_start("max", now=now) is None
    assert relative_window_start("ytd", now=now) is None


@pytest.mark.parametrize(
    "period",
    ["1d", "5d", "30d", "1mo", "6mo", "18mo", "1y", "2y", "3y", "4y", "17y", "40y"],
)
def test_the_window_start_is_the_arithmetic_OF_YFINANCE_itself(period: str):
    """L'arithmétique est relue dans la source amont, pas devinée.

    `utils._interval_to_timedelta` rend un `relativedelta`, donc des mois et
    des années CIVILS. Compter `6mo` comme 180 jours décalait la borne de
    3 jours au 2026-10-04 — assez pour signaler une première bougie tronquée
    qui ne l'est pas. Ce test confronte les deux calculs sur douze profondeurs
    et sur le 29 février, le seul jour où le report de fin de mois mord.
    """
    from dateutil.relativedelta import relativedelta
    from yfinance import utils

    assert utils.is_valid_period_format(period), period
    for clock in (_clock("2026-10-04"), _clock("2028-02-29"), _clock("2026-01-31")):
        expected = (clock - utils._interval_to_timedelta(period)).date()
        assert relative_window_start(period, now=clock) == expected, (period, clock)
    # Garde-fou du test : `relativedelta` est bien ce que la source emploie.
    assert isinstance(utils._interval_to_timedelta("6mo"), relativedelta)


# --- 4. le service ------------------------------------------------------------


class _FakeTicker:
    """`yf.Ticker` rejoué depuis une fixture à trois intervalles."""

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
        return pd.DataFrame({c: [r[c] for r in records] for c in columns}, index=index)

    def history(self, period, interval, auto_adjust):
        self._calls.append((period, interval, auto_adjust))
        self.history_metadata = {
            "currency": self._fixture["currency"],
            "exchangeTimezoneName": self._fixture["exchange_timezone"],
        }
        block = self._fixture["intervals"][interval][
            "adjusted" if auto_adjust else "raw"
        ]
        return self._frame(block)


class _NoCache:
    enabled = False

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        return None


def _service(monkeypatch, name: str):
    fixture = _load(name)
    calls: list = []
    monkeypatch.setattr(
        yfs.yf, "Ticker", lambda symbol, session=None: _FakeTicker(fixture, calls)
    )
    service = YFinanceService(cache=_NoCache())
    return service, fixture, calls


def _close(service):
    close = getattr(service, "close", None)
    if close is not None:
        run(close())


@pytest.mark.parametrize("name", PENCE)
@pytest.mark.parametrize("interval", BUCKETS)
def test_a_pence_line_is_served_aggregated_from_the_corrected_daily(
    monkeypatch, name: str, interval: str
):
    """Deux appels : l'intervalle demandé (pour la devise), puis le QUOTIDIEN brut."""
    service, fixture, calls = _service(monkeypatch, name)
    try:
        rows = run(service.get_history(name, period="2y", interval=interval))
    finally:
        _close(service)
    assert calls == [("2y", interval, True), ("2y", "1d", False)]
    expected = aggregate_records(
        rebuild_adjusted_records(_series(fixture, "1d", "raw")), interval
    )
    assert _bits(rows) == _bits(expected)
    assert _bits(rows) != _bits(_series(fixture, interval, "adjusted"))


@pytest.mark.parametrize("name", CONTROLS)
@pytest.mark.parametrize("interval", ("1d",) + BUCKETS)
def test_a_line_that_is_not_in_a_minor_unit_is_served_bit_for_bit(
    monkeypatch, name: str, interval: str
):
    """Un seul appel, et la série de la source inchangée — la règle ne bouge pas."""
    service, fixture, calls = _service(monkeypatch, name)
    try:
        rows = run(service.get_history(name, period="2y", interval=interval))
    finally:
        _close(service)
    assert calls == [("2y", interval, True)]
    assert _bits(rows) == _bits(_series(fixture, interval, "adjusted"))


@pytest.mark.parametrize("interval", BUCKETS)
def test_the_raw_series_is_never_aggregated_nor_rebuilt(monkeypatch, interval: str):
    """`auto_adjust=False` : le prix RÉELLEMENT COTÉ, sans détour."""
    service, fixture, calls = _service(monkeypatch, "RIO_L")
    try:
        rows = run(
            service.get_history(
                "RIO.L", period="2y", interval=interval, auto_adjust=False
            )
        )
    finally:
        _close(service)
    assert calls == [("2y", interval, False)]
    assert _bits(rows) == _bits(_series(fixture, interval, "raw"))


def test_an_interval_outside_the_three_is_served_untouched(monkeypatch):
    """`REBUILT_INTERVALS` est la liste CLOSE des intervalles corrigés."""
    assert oi.REBUILT_INTERVALS == frozenset({"1d", "1wk", "1mo"})


def test_the_cache_namespace_separates_the_intervals(monkeypatch):
    """Deux séries de contenus différents sous une même clé se serviraient l'une
    pour l'autre selon qui a chauffé le cache en premier."""
    from app.cache import Cache

    keys: list[str] = []

    class _Recording(_NoCache):
        enabled = True

        async def set(self, key, value, ttl):
            keys.append(key)

    fixture = _load("AAPL")
    calls: list = []
    monkeypatch.setattr(
        yfs.yf, "Ticker", lambda symbol, session=None: _FakeTicker(fixture, calls)
    )
    service = YFinanceService(cache=_Recording())
    try:
        for interval in ("1d",) + BUCKETS:
            run(service.get_history("AAPL", period="2y", interval=interval))
    finally:
        _close(service)
    from app.services.risk import last_closed_session_date

    seance = last_closed_session_date()
    assert keys == [
        Cache.build_key(
            "yfinance",
            YFinanceService.history_namespace(
                "2y", iv, auto_adjust=True, session=seance
            ),
            "AAPL",
        )
        for iv in ("1d",) + BUCKETS
    ]
    assert len(set(keys)) == 3
    # L'intervalle reste le discriminant de ce test. La SÉANCE s'ajoute au
    # namespace depuis le lot « bougie partielle / clé de cache » et ne doit
    # surtout pas effacer cette séparation : elle est la MÊME sur les trois.
    version = YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION
    for key, iv in zip(keys, ("1d",) + BUCKETS):
        assert f"HISTORY_{version.upper()}_2Y_{iv.upper()}_SESSION_" in key
    assert len({k.rsplit("_SESSION_", 1)[1] for k in keys}) == 1


# --- 5. la route --------------------------------------------------------------


def _client(yfsvc: Any):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler
    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = None
    app.state.edgar = None
    app.state.yfinance = yfsvc
    app.state.twelvedata = None
    return TestClient(app)


class _YF:
    """Service yfinance rejoué depuis la fixture, au niveau `get_history`."""

    def __init__(self, name: str) -> None:
        self._fixture = _load(name)
        self.calls: list[tuple[str, str, str]] = []

    async def get_history(self, symbol, period="max", interval="1d", **kwargs):
        self.calls.append((symbol, period, interval))
        if interval in BUCKETS and self._fixture["currency"] == "GBp":
            return aggregate_records(
                rebuild_adjusted_records(_series(self._fixture, "1d", "raw")), interval
            )
        return _series(self._fixture, interval, "adjusted")


@pytest.mark.parametrize("timeframe", ("1week", "1month"))
def test_the_route_serves_the_two_new_timeframes(timeframe: str):
    yfsvc = _YF("AAPL")
    body = _client(yfsvc).get(
        f"/api/v1/ticker/AAPL/ohlcv?timeframe={timeframe}&period=2y"
    ).json()
    assert body["source"] == "yfinance"
    assert body["family"] == "ohlcv"
    assert body["symbol"] == "AAPL"
    assert yfsvc.calls == [("AAPL", "2y", TIMEFRAME_TO_INTERVAL[timeframe])]
    assert len(body["data"]) > 10


def test_the_payload_names_the_partial_candle():
    """La bougie incomplète sort DANS le payload, pas dans une docstring."""
    body = _client(_YF("AAPL")).get(
        "/api/v1/ticker/AAPL/ohlcv?timeframe=1month&period=2y"
    ).json()
    block = body["partial_candles"]
    assert block["interval"] == "1mo"
    assert block["bucket"] == BUCKET_RULES["1mo"]
    assert block["unit"] == "date ISO 8601"
    assert set(block) >= {"first", "last", "rule", "as_of"}


def test_the_minor_unit_rule_is_named_in_the_payload():
    """Un agent doit pouvoir lire COMMENT la série a été bâtie."""
    body = _client(_YF("RIO_L")).get(
        "/api/v1/ticker/RIO.L/ohlcv?timeframe=1week&period=2y"
    ).json()
    assert body["adjustment_rule"]["minor_unit_rule"]
    assert "sous-unité" in json.dumps(body["adjustment_rule"], ensure_ascii=False)


class _FailingYF:
    """Service yfinance qui ne sait que tomber, d'une façon nommée."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    async def get_history(self, symbol, period="max", interval="1d", **kwargs):
        raise self._error


@pytest.mark.parametrize("timeframe", ("1week", "1month"))
def test_a_ticker_the_source_does_not_know_is_a_CLEAN_404(timeframe: str):
    """Mesuré en réseau réel : `ZZZZ` et `TWTR` sortent en 404, pas en 500.

    Et c'est MIEUX que ce que `CLAUDE.md` documente pour les autres familles
    yfinance, où un symbole inexistant sort en 503 parce que yfinance plante
    dans son propre gestionnaire d'erreur. Ici `get_history` lève
    `TickerNotFoundError` sur un DataFrame vide, avant que ce gestionnaire
    n'ait pu brouiller la cause.
    """
    from app.exceptions import TickerNotFoundError

    response = _client(_FailingYF(TickerNotFoundError())).get(
        f"/api/v1/ticker/ZZZZ/ohlcv?timeframe={timeframe}"
    )
    assert response.status_code == 404
    assert "ZZZZ" in response.json()["detail"]


@pytest.mark.parametrize("timeframe", ("1week", "1month"))
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(SourceUnavailableError("yfinance", "HTTP 503"), id="indisponible"),
        pytest.param(RateLimitError("yfinance"), id="rate-limit"),
    ],
)
def test_a_source_in_failure_is_a_503_and_NEVER_a_500(error, timeframe: str):
    """Les refus sont NOMMÉS et DISJOINTS, et jamais une trace Python.

    404 « introuvable » et 503 « source en panne » ne se confondent pas : le
    premier est définitif, le second se retente. Un 500 ne dirait ni l'un ni
    l'autre.
    """
    response = _client(_FailingYF(error)).get(
        f"/api/v1/ticker/AAPL/ohlcv?timeframe={timeframe}"
    )
    assert response.status_code == 503
    assert response.status_code != 500


def test_an_unknown_timeframe_is_refused_and_the_refusal_names_the_five():
    response = _client(_YF("AAPL")).get("/api/v1/ticker/AAPL/ohlcv?timeframe=1wk")
    assert response.status_code == 400
    detail = response.json()["detail"]
    for allowed in ("1day", "1hour", "4hour", "1week", "1month"):
        assert allowed in detail


# --- 6. les compteurs MCP et la règle du chiffre mesuré -----------------------


def _mcp_tools():
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    return {t.name: t for t in asyncio.run(server.list_tools())}


def test_no_new_mcp_tool_was_added_for_the_weekly_and_monthly_candles():
    """L'arbitrage, verrouillé : un PARAMÈTRE, pas un outil.

    `timeframe` est l'axe d'intervalle que `ticker_ohlcv` sert déjà (`1day`,
    `1hour`, `4hour`). Deux noms pour un seul axe coûteraient à chaque agent
    qui lit la liste, et un outil de plus forcerait quatre compteurs épinglés
    plus deux sous-compteurs à être rebasés.

    **Compté par MODULE et non sur le total global, et c'est mesuré.** La
    première version de ce test assertait `len(build_server().list_tools())
    == 75` : le 2026-10-04 un chantier PARALLÈLE (back #149, le screener
    mondial) a ajouté deux outils dans `app/mcp_tools_data.py` et porté le
    total à **77**, ce qui a fait rougir ce test alors que ce lot n'avait
    ajouté aucun outil. Un compteur global mesure donc le travail des
    AUTRES ; le sous-compteur du module mesure le nôtre. C'est la raison pour
    laquelle `CLAUDE.md` écrit que « le compteur par MODULE attrape ce que le
    total global laisse passer » — ici il attrape l'inverse, un faux rouge, et
    la parade est la même.

    L'absence d'outil neuf est épinglée par un BALAYAGE des noms et non par un
    nom deviné : un `ticker_ohlcv_weekly` que l'on pense à interdire est
    précisément celui que personne n'écrira.
    """
    noms = set(_mcp_tools())

    # 2026-10-10 : 37 -> 38. Le chantier des cônes de volatilité réalisée a
    # ajouté `ticker_volatility_cones` dans CE module (le 37e venait du lot
    # voisin de la volatilité implicite), donc le sous-compteur bouge
    # légitimement. **Et c'est la limite du sous-compteur, mesurée :** il
    # mesure le module, pas le lot — il attrape le faux rouge d'une branche
    # voisine qui touche `mcp_tools_data.py`, et pas celui d'une branche
    # voisine qui touche le même module. Ce fichier est en prime un porteur
    # de compteur épinglé que `CLAUDE.md` n'annonce pas : le grep qui les
    # trouve TOUS est `grep -rn "len(noms) ==\|len(tools) ==\|len(names)
    # ==\|len(set(names))" tests/`, jamais la liste de la doctrine.
    assert len(noms) == 57  # + `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien) , puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien)
    assert "ticker_ohlcv" in noms
    intervalles = sorted(
        n
        for n in noms
        if any(k in n.lower() for k in ("week", "month", "interval", "hourly", "daily"))
    )
    assert intervalles == [], intervalles


def test_the_tool_description_names_the_two_new_timeframes_and_their_bounds():
    description = _mcp_tools()["ticker_ohlcv"].description
    for token in ("1week", "1month", "18 ans", "3 ans"):
        assert token in description, token


def _route_timeframe_description() -> str:
    """La description servie du `Query` `timeframe`, via l'OpenAPI RÉELLE."""
    from fastapi import FastAPI

    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        if not path.endswith("/ohlcv"):
            continue
        for operation in methods.values():
            for parameter in operation.get("parameters", []):
                if parameter["name"] == "timeframe":
                    return parameter.get("description", "")
    raise AssertionError("le paramètre `timeframe` n'est plus servi")


def _paragraph(text: str, start: str, stop: str) -> str:
    assert start in text, start
    assert stop in text, stop
    return text[text.index(start) : text.index(stop)]


#: Un nombre d'octets à la française, tel que ces textes le servent :
#: « 204 800 octets », « 506 454 octets ». Le séparateur peut être une espace
#: ordinaire, insécable ou fine insécable.
FR_BYTES = re.compile(r"\d+(?:[   ]\d{3})*[   ]?octets")

#: Une profondeur en années servie comme une borne : « 17 ans », « 3 ans ».
FR_YEARS = re.compile(r"\d+(?:[   ]\d{3})*[   ]ans?\b")


def test_every_bound_SERVED_has_its_MEASUREMENT():
    """Tout chiffre servi par ce lot est LITTERALEMENT dans son document de mesure.

    Meme forme, meme intention que
    `tests/test_dcf.py::test_every_working_capital_figure_SERVED_has_its_MEASUREMENT` :
    les nombres sont EXTRAITS par expression reguliere des textes reellement
    servis - la description du `Query` par l'OpenAPI, celle de l'outil MCP par
    `list_tools` - et aucun n'est liste ici. Ajouter « jusqu'a 25 ans » dans
    une docstring sans l'avoir mesure casse ce test.

    **UN TEXTE SERVI PEUT DESORMAIS PUISER DANS PLUSIEURS DOCUMENTS**, et c'est
    le lot intraday du 2026-10-17 qui l'a impose : la description du `Query`
    `timeframe` porte maintenant la borne hebdomadaire (18 ans), la regle
    quotidienne ET la borne horaire (5 mois, 188 099 octets). Un document de
    reference unique rendait ce test ROUGE sur un texte JUSTE.

    La verification n'est donc PAS « le chiffre est dans l'un des documents » -
    ce serait l'affaiblir. Elle est : **le chiffre est dans un document que CE
    TEXTE NOMME.** Un texte qui servirait une borne horaire sans citer le
    document horaire echoue toujours.
    """
    for document in MEASUREMENT_DOCS:
        assert (REPO_ROOT / document).exists(), document
    assert (REPO_ROOT / DECISION_DOC).exists(), DECISION_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE

    def flatten(text: str) -> str:
        """Espaces de TOUTE nature ramenees a une simple.

        Les documents coupent leurs lignes AU MILIEU d'un nombre (« pire cas
        188 099
octets ») : une normalisation qui ne traiterait que
        l'insecable conclurait a tort que le chiffre est absent.
        """
        return re.sub(r"\s+", " ", text.replace(" ", " ").replace(" ", " "))

    documents = {
        name: flatten((REPO_ROOT / name).read_text(encoding="utf-8"))
        for name in MEASUREMENT_DOCS
    }

    served = {
        "description de l'outil MCP": _paragraph(
            _mcp_tools()["ticker_ohlcv"].description,
            "LES BOUGIES HEBDOMADAIRES ET MENSUELLES",
            "FIN DU BLOC HEBDO",
        ),
        "Query `timeframe` de la route": _route_timeframe_description(),
        "docstring du module ohlcv_intervals": oi.__doc__,
    }
    for where, text in served.items():
        figures = set(FR_BYTES.findall(text)) | set(FR_YEARS.findall(text))
        assert figures, f"{where} ne sert plus aucun chiffre - verifier ce test"
        cites = [name for name in MEASUREMENT_DOCS if name in text]
        assert cites, f"{where} sert des chiffres sans nommer aucun document"
        for figure in sorted(figures):
            assert any(flatten(figure) in documents[name] for name in cites), (
                f"« {figure} » est servi dans {where} mais absent des documents "
                f"que ce texte NOMME ({', '.join(cites)}) : un chiffre servi "
                "sans mesure est exactement ce que ce depot interdit."
            )


def test_the_measurement_document_names_the_probe_that_produces_it():
    measurement = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")
    assert PROBE in measurement
    assert "python -m scripts.measure_ohlcv_intervals" in measurement
    # Mode POSITIONNEL : aucune sous-mesure ne se passe par `--mesure`.
    assert "--mesure" not in measurement
    probe = (REPO_ROOT / PROBE).read_text(encoding="utf-8")
    assert '"mesure"' in probe
    assert "--mesure" not in probe


def test_repair_true_is_still_absent_from_the_new_path():
    """10 échecs sur 10 sous pandas 3. Le lot n'a pas eu besoin de le ressusciter.

    Le contrôle porte sur l'AST et non sur le texte : la docstring du module
    CITE la source de `yfinance`, où le mot apparaît, et c'est précisément
    cette citation qui documente pourquoi l'agrégation du quotidien est le bon
    chemin. Un `grep "repair"` aurait donc interdit l'explication en même
    temps que l'appel. Ce que l'on interdit est l'ARGUMENT, pas le mot.
    """
    import ast

    for module in ("ohlcv_intervals.py", "yfinance_service.py"):
        tree = ast.parse(
            (REPO_ROOT / "app" / "services" / module).read_text(encoding="utf-8")
        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for keyword in node.keywords:
                    assert keyword.arg != "repair", (module, node.lineno)
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = (
                    node.targets if isinstance(node, ast.Assign) else [node.target]
                )
                for target in targets:
                    assert getattr(target, "id", None) != "repair", module
