"""D54-1 : une série quotidienne ne se garde 24 h que si sa dernière ligne est close.

Le défaut (D54-0, `docs/phase0/courbe-derniere-seance.md`) : la première
lecture après la rotation de clé (21:00 UTC en hiver) fige pendant 24 h ce que
Yahoo sert à cet instant. Le 26/11/2026, la série d'`AIXA.DE` lue alors ne
portait pas la clôture du jour ; New York étant fermé (Thanksgiving), aucune
autre ligne ne portait la date, et la courbe de valeur s'est arrêtée au 25.

Ce que la sonde de séance a tranché (D54-1, 2026-12-01, pendant XETRA) : Yahoo
sert la séance EN COURS en VALEUR PARTIELLE, jamais en `NaN`. Un TTL court
réservé aux séries finissant en `NaN` aurait donc relu la série en séance et y
aurait figé la bougie partielle jusqu'à la rotation. La règle porte sur les
DEUX cas : une dernière ligne en `NaN`, ou datée APRÈS la séance de la clé
(une séance pas encore close à l'horloge de la clé), vit `ohlcv_daily_open`.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd
import pytest

from app.config import CACHE_TTL
from app.services import yfinance_service as yfs
from app.services.risk import last_closed_session_date
from app.services.yfinance_service import YFinanceService, last_row_is_closed


def run(coro):
    return asyncio.run(coro)


_COLONNES = ("Open", "High", "Low", "Close", "Adj Close", "Volume",
             "Dividends", "Stock Splits")


class _TickerXetra:
    """`yf.Ticker` rejoué sur une ligne de Francfort : index à minuit de Berlin."""

    def __init__(self, etat: dict, calls: list) -> None:
        self._etat = etat
        self._calls = calls
        self.history_metadata: dict[str, Any] = {"currency": "EUR"}

    def history(self, period, interval, auto_adjust):
        self._calls.append((period, interval, auto_adjust))
        jours, clotures = zip(*self._etat["lignes"])
        index = pd.DatetimeIndex(
            [pd.Timestamp(j.isoformat()).tz_localize("Europe/Berlin") for j in jours]
        )
        index.name = "Date"
        data = {}
        for colonne in _COLONNES:
            if colonne in ("Close", "Adj Close", "Open", "High", "Low"):
                data[colonne] = [float("nan") if c is None else c for c in clotures]
            elif colonne == "Volume":
                data[colonne] = [1000] * len(jours)
            else:
                data[colonne] = [0.0] * len(jours)
        return pd.DataFrame(data, index=index)


class _CacheHorloge:
    """Cache en mémoire qui HONORE le TTL, sur une horloge injectée."""

    enabled = True

    def __init__(self, etat: dict) -> None:
        self._etat = etat
        self.store: dict[str, tuple[Any, datetime]] = {}
        self.ttls: list[int] = []

    async def get(self, key):
        entree = self.store.get(key)
        if entree is None or entree[1] <= self._etat["instant"]:
            return None
        return entree[0]

    async def set(self, key, value, ttl):
        self.ttls.append(ttl)
        self.store[key] = (value, self._etat["instant"] + pd.Timedelta(seconds=ttl))


def _service(monkeypatch, etat):
    calls: list = []
    monkeypatch.setattr(
        yfs.yf, "Ticker", lambda symbol, session=None: _TickerXetra(etat, calls)
    )
    monkeypatch.setattr(
        yfs, "last_closed_session_date", lambda: last_closed_session_date(etat["instant"])
    )
    # D134 : deux lignes pour un an, et les mêmes en mensuel, se liraient comme un
    # historique amputé. Ce fichier juge le CACHE ; la règle a ses propres tests
    # (`test_truncated_history.py`).
    monkeypatch.setattr(YFinanceService, "_refuse_truncated", staticmethod(lambda *a: None))
    cache = _CacheHorloge(etat)
    return YFinanceService(cache=cache), cache, calls


def _lire(service, interval="1d"):
    try:
        return run(
            service.get_history("AIXA.DE", period="1y", interval=interval, auto_adjust=False)
        )
    finally:
        close = getattr(service, "close", None)
        if close is not None:
            run(close())


def _utc(j, h, m=0):
    return datetime(2026, 11, j, h, m, tzinfo=timezone.utc)


# --- 1. La règle, seule ------------------------------------------------------


def test_the_rule_on_the_three_measured_shapes():
    s = date(2026, 11, 26)
    close = [{"Date": "2026-11-26T00:00:00+01:00", "Close": 26.02}]
    nan = [{"Date": "2026-11-26T00:00:00+01:00", "Close": float("nan")}]
    ouverte = [{"Date": "2026-11-27T00:00:00+01:00", "Close": 26.50}]
    assert last_row_is_closed(close, s)
    assert not last_row_is_closed(nan, s), "clôture en NaN : la séance n'est pas servie"
    assert not last_row_is_closed(ouverte, s), "ligne datée après la séance de la clé"
    assert not last_row_is_closed([{"Date": None, "Close": 1.0}], s)
    assert not last_row_is_closed([], s)


def test_the_short_TTL_exists_and_the_long_one_does_not_move():
    assert CACHE_TTL["ohlcv_daily"] == 86400
    assert 0 < CACHE_TTL["ohlcv_daily_open"] < CACHE_TTL["ohlcv_daily"]


# --- 2. Le cas du 26/11, rejoué ---------------------------------------------


def test_D54_a_NaN_close_read_at_rotation_is_not_kept_24_hours(monkeypatch):
    """21:01 UTC le 26/11 : Yahoo sert la clôture du 26 en NaN, puis la corrige.

    Avant D54-1, l'entrée vivait 24 h et la courbe restait au 25 jusqu'à la
    rotation suivante. Ce test rougit si le TTL redevient celui d'une série close.
    """
    etat = {
        "instant": _utc(26, 21, 1),
        "lignes": [(date(2026, 11, 25), 25.51), (date(2026, 11, 26), None)],
    }
    service, cache, calls = _service(monkeypatch, etat)
    premiere = _lire(service)
    assert premiere[-1]["Close"] != premiere[-1]["Close"]  # NaN, tel que servi
    assert cache.ttls == [CACHE_TTL["ohlcv_daily_open"]]

    # Yahoo a corrigé ; on relit après l'expiration du TTL court, MÊME clé.
    etat["lignes"] = [(date(2026, 11, 25), 25.51), (date(2026, 11, 26), 26.02)]
    etat["instant"] = _utc(26, 21, 1) + pd.Timedelta(
        seconds=CACHE_TTL["ohlcv_daily_open"] + 1
    )
    seconde = _lire(YFinanceService(cache=cache))
    assert seconde[-1]["Close"] == pytest.approx(26.02)
    assert len(calls) == 2
    assert cache.ttls[-1] == CACHE_TTL["ohlcv_daily"], "série close : 24 h"


# --- 3. La bougie partielle n'est pas figée ----------------------------------


def test_a_partial_candle_read_during_XETRA_is_not_frozen_until_rotation(monkeypatch):
    """Mesuré le 2026-12-01 à 11:54 UTC : la séance du jour servie en valeur.

    Clé `session_26` (avant 21:00 UTC le 27), série lue à 12:00 UTC : la ligne
    du 27 est PARTIELLE. Gardée 24 h, elle serait servie jusqu'à la rotation,
    après la clôture de 16:30 UTC. Relue après le TTL court, la clôture sort.
    """
    etat = {
        "instant": _utc(27, 12, 0),
        "lignes": [(date(2026, 11, 26), 26.02), (date(2026, 11, 27), 26.50)],
    }
    service, cache, calls = _service(monkeypatch, etat)
    assert last_closed_session_date(etat["instant"]) == date(2026, 11, 26)
    _lire(service)
    assert cache.ttls == [CACHE_TTL["ohlcv_daily_open"]]

    etat["instant"] = _utc(27, 17, 0)
    etat["lignes"] = [(date(2026, 11, 26), 26.02), (date(2026, 11, 27), 26.89)]
    apres = _lire(YFinanceService(cache=cache))
    assert apres[-1]["Close"] == pytest.approx(26.89)
    assert len(calls) == 2


def test_a_series_read_at_rotation_with_its_close_still_lives_24_hours(monkeypatch):
    """Le cas ordinaire ne coûte AUCUN fetch de plus : c'est ce qui borne le prix."""
    etat = {
        "instant": _utc(27, 21, 1),
        "lignes": [(date(2026, 11, 26), 26.02), (date(2026, 11, 27), 26.89)],
    }
    service, cache, calls = _service(monkeypatch, etat)
    _lire(service)
    assert cache.ttls == [CACHE_TTL["ohlcv_daily"]]
    etat["instant"] = _utc(28, 12, 0)
    _lire(YFinanceService(cache=cache))
    assert len(calls) == 1


def test_weekly_and_monthly_keep_their_own_TTL(monkeypatch):
    """La règle ne vise que `1d` : une bougie hebdomadaire est datée du lundi."""
    etat = {
        "instant": _utc(27, 12, 0),
        "lignes": [(date(2026, 11, 26), 26.02), (date(2026, 11, 27), 26.50)],
    }
    service, cache, _ = _service(monkeypatch, etat)
    _lire(service, interval="1wk")
    assert cache.ttls == [CACHE_TTL["ohlcv_periodic"]]
