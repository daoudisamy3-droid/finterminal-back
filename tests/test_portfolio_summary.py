"""Tests de `/portfolio/summary` — fraîcheur du prix et honnêteté du payload.

Le bug corrigé ici n'était pas un mauvais calcul : c'était un bon prix lu par
la mauvaise clé de cache. `.info` mêle un profil hebdomadaire et un instantané
de marché ; `/summary` prenait le prix sous le TTL du profil (7 jours) et a
servi les quatre lignes du portefeuille aux clôtures du 14/08 jusqu'au 20/08 —
AIXA à 41,27 contre 37,30 en clôture, soit +10,6 % sur la ligne.

Ces tests verrouillent donc deux choses distinctes : la CLÉ empruntée (un test
de fraîcheur qui ne regarde pas les chiffres mais la porte par laquelle ils
entrent), et ce que le payload DIT du prix qu'il sert.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from app.config import CACHE_TTL
from app.services.portfolio_service import (
    SUMMARY_SHAPE_VERSION,
    PortfolioService,
    _epoch_to_iso,
)


def run(coro: Any) -> Any:
    """Même pattern que le reste de la suite : pas de pytest-asyncio."""
    return asyncio.run(coro)


# 2026-08-19 20:00:03 UTC — le `regularMarketTime` réellement servi par
# yfinance pour EOG à la clôture NYSE du jour de l'incident.
_MARKET_TIME = 1787169603
_MARKET_TIME_ISO = "2026-08-19T20:00:03Z"


class _FakeYFinance:
    """Compte les appels par méthode : c'est la clé lue qui est testée ici."""

    def __init__(self, info: dict[str, Any] | None = None, **quotes: dict[str, Any]):
        self._quotes = quotes
        self._info = info or {}
        self.info_calls: list[str] = []
        self.quote_calls: list[str] = []

    async def get_info(self, symbol: str) -> dict[str, Any]:
        self.info_calls.append(symbol)
        return dict(self._info)

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        self.quote_calls.append(symbol)
        key = symbol.replace(".", "_")
        if key not in self._quotes:
            raise RuntimeError(f"pas de cotation pour {symbol}")
        return dict(self._quotes[key])


class _FakeFX:
    """`as_of` par défaut renseigné : c'est le régime nominal en prod.

    `as_of=None` reste possible et sert le cas de repli — `.info` indisponible,
    taux servi depuis le close quotidien, provenance sans horodatage.
    """

    def __init__(
        self,
        eurusd: float | None = 1.1698642969,
        as_of: str | None = "2026-08-20T20:03:53+00:00",
    ) -> None:
        self._eurusd = eurusd
        self._as_of = as_of

    async def get_eurusd_rate_current(self) -> float | None:
        return self._eurusd

    async def get_eurusd_snapshot(self) -> dict:
        return {"rate": self._eurusd, "as_of": self._as_of}

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


class _FakeDB:
    """Assez de SQLAlchemy pour que `_load_transactions` tourne, pas plus."""

    def __init__(self, transactions: list[dict[str, Any]]) -> None:
        self._transactions = transactions

    async def execute(self, _stmt: Any) -> "_FakeDB":
        return self

    def scalars(self) -> "_FakeDB":
        return self

    def all(self) -> list[Any]:
        return [_FakeRow(tx) for tx in self._transactions]


class _FakeRow:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


def _buy(ticker: str, currency: str, qty: float, price: float, fx: float) -> dict[str, Any]:
    return {
        "id": 1,
        "date": "2024-01-15",
        "transaction_type": "BUY",
        "ticker": ticker,
        "company": ticker,
        "isin": None,
        "quantity": qty,
        "unit_price": price,
        "currency": currency,
        "fees": 0.0,
        "net_cash_flow": -qty * price,
        "fx_rate_to_eur": fx,
        "fx_rate_source": "test",
        "dividend_amount": None,
        "notes": None,
        "created_at": None,
    }


def _quote(price: float, **overrides: Any) -> dict[str, Any]:
    base = {
        "symbol": "X",
        "shortName": "X",
        "regularMarketPrice": price,
        "currentPrice": price,
        "regularMarketPreviousClose": price,
        "previousClose": price,
        "regularMarketTime": _MARKET_TIME,
        "marketState": "REGULAR",
        "currency": "USD",
    }
    base.update(overrides)
    return base


def _service(yfinance: _FakeYFinance, eurusd: float | None = 1.1698642969) -> PortfolioService:
    return PortfolioService(cache=None, fx=_FakeFX(eurusd), yfinance=yfinance)


# --- Fraîcheur : la clé empruntée, pas le chiffre servi ----------------------


def test_summary_reads_the_quote_key_and_never_the_profile_key():
    """Le test de non-régression du bug de fraîcheur.

    Il n'assert pas un prix : un prix juste servi par la clé `profile` serait
    juste aujourd'hui et vieux d'une semaine demain. Ce qui est verrouillé,
    c'est que `/summary` n'emprunte JAMAIS `get_info` pour valoriser.
    """
    yfinance = _FakeYFinance(EOG=_quote(149.48), AIXA_DE=_quote(37.30, currency="EUR"))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9), _buy("AIXA", "EUR", 1.0, 40.0, 1.0)])

    run(_service(yfinance).get_portfolio_summary(db))

    assert yfinance.quote_calls == ["EOG", "AIXA.DE"]
    assert yfinance.info_calls == []


def test_the_quote_ttl_is_short_enough_for_a_price_that_moves_each_tick():
    """Le TTL sous lequel `/summary` valorise se compte en minutes, pas en jours.

    7 jours = 604 800 s était la valeur du bug. Le plafond ci-dessous est
    volontairement lâche (une heure) : il ne prescrit pas 60 s, il interdit de
    revenir à la cadence d'un profil.
    """
    assert CACHE_TTL["quote"] <= 3600
    assert CACHE_TTL["profile"] > CACHE_TTL["quote"] * 24


# --- Ce que le payload dit du prix -------------------------------------------


def test_each_line_carries_the_timestamp_of_its_own_price():
    yfinance = _FakeYFinance(EOG=_quote(149.48))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))
    line = payload["open_positions"][0]

    assert line["current_price_native"] == 149.48
    assert line["price_priced_at"] == _MARKET_TIME_ISO
    assert line["price_source"] == "regularMarketPrice"
    assert line["market_state"] == "REGULAR"


def test_summary_declares_what_it_prices_and_names_risk_as_the_other_answer():
    """La condition de cohérence : deux prix pour une ligne, chacun étiqueté.

    `/summary` valorise au marché, `/risk` à la clôture `as_of`. Les deux
    chiffres peuvent différer pendant une séance — ce qui n'est plus permis,
    c'est de différer en silence.
    """
    yfinance = _FakeYFinance(EOG=_quote(149.48))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))

    assert payload["shape_version"] == SUMMARY_SHAPE_VERSION
    pricing = payload["pricing"]
    assert pricing["mode"] == "live"
    assert pricing["cache_ttl_seconds"] == CACHE_TTL["quote"]
    # Le payload pointe le champ qui date chaque ligne, et il existe.
    assert pricing["priced_at_field"] in payload["open_positions"][0]
    assert "/portfolio/risk" in pricing["note"]


def test_a_previous_close_fallback_is_not_dated_by_the_running_session():
    """Repli sur la clôture de la veille : `priced_at` est `null`, pas approximé.

    `regularMarketTime` horodate la séance en cours. L'accrocher à une clôture
    de la veille daterait le prix du mauvais jour — c'est-à-dire referait le
    bug en plus discret. `price_source` dit d'où sort le chiffre.
    """
    stale = _quote(0.0, regularMarketPrice=None, currentPrice=None, previousClose=148.70)
    stale["regularMarketPreviousClose"] = None
    yfinance = _FakeYFinance(EOG=stale)
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    line = run(_service(yfinance).get_portfolio_summary(db))["open_positions"][0]

    assert line["current_price_native"] == 148.70
    assert line["price_source"] == "previousClose"
    assert line["price_priced_at"] is None


# --- Dégradation : une source muette ne casse pas le portefeuille ------------


def test_an_unpriced_line_stays_null_and_leaves_the_others_valued():
    yfinance = _FakeYFinance(EOG=_quote(149.48))  # RIO absent -> lève
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9), _buy("RIO", "USD", 1.0, 90.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))
    lines = {p["ticker"]: p for p in payload["open_positions"]}

    assert lines["EOG"]["current_price_native"] == 149.48
    assert lines["RIO"]["current_price_native"] is None
    assert lines["RIO"]["price_priced_at"] is None
    assert lines["RIO"]["price_source"] is None
    # Le total reste servi : il agrège ce qui est valorisable, pas `None`.
    assert payload["totals"]["current_value_eur"] is not None


# --- Horodatage --------------------------------------------------------------


def test_epoch_to_iso_is_utc_and_refuses_to_invent_a_date():
    assert _epoch_to_iso(_MARKET_TIME) == _MARKET_TIME_ISO
    assert (
        datetime.fromisoformat(_epoch_to_iso(_MARKET_TIME).replace("Z", "+00:00")).tzinfo
        == timezone.utc
    )
    for absent in (None, 0, "", "pas une date", float("nan")):
        assert _epoch_to_iso(absent) is None


# --- Provenance du change : deux sources assumées, toutes deux nommées -------


def test_summary_names_its_fx_source_and_dates_it():
    """`/summary` valorise au marché du jour : sa source de change se dit.

    Décision actée : deux taux coexistent, `/summary` en spot yfinance et
    `/risk` au fixing ECB. Ce n'est pas un défaut à corriger, c'est deux
    questions différentes — mais l'écart doit être lisible dans les payloads
    plutôt que déductible. Mesuré le 20/08 : ECB 1,1576 (fixing du 18/08)
    contre spot 1,1693, soit 1,01 %.
    """
    yfinance = _FakeYFinance(EOG=_quote(149.48))
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(_service(yfinance).get_portfolio_summary(db))

    assert payload["fx_source"] == "yfinance"
    assert payload["fx_as_of"] == "2026-08-20T20:03:53+00:00"
    # Additif : le champ historique ne bouge pas.
    assert payload["fx_rate_eurusd"] == 1.1698642969


def test_an_undated_fx_rate_is_served_as_null_never_as_now():
    """Repli sans horodatage : `fx_as_of` est `null`, le taux reste servi.

    Même contrat que `priced_at` ligne par ligne — on préfère une provenance
    incomplète à une provenance inventée. `now()` ferait passer un taux tiré
    d'un close quotidien pour une cotation de l'instant.
    """
    service = PortfolioService(
        cache=None, fx=_FakeFX(as_of=None), yfinance=_FakeYFinance(EOG=_quote(149.48))
    )
    db = _FakeDB([_buy("EOG", "USD", 1.0, 100.0, 0.9)])

    payload = run(service.get_portfolio_summary(db))

    assert payload["fx_as_of"] is None
    assert payload["fx_source"] == "yfinance"
    assert payload["fx_rate_eurusd"] == 1.1698642969


def test_the_fx_provenance_is_additive_and_costs_no_shape_bump():
    """`/summary` n'est PAS caché : sa version de forme n'entre dans aucune clé.

    C'est ce qui distingue son traitement de celui de `/risk`, dont le payload
    est caché 7 jours avec `PORTFOLIO_SHAPE_VERSION` dans la clé et qui a donc
    dû être bumpé. Deux endpoints, deux régimes, une seule règle : bumper
    quand — et seulement quand — la version protège un cache.
    """
    import inspect

    from app.services import portfolio_service as module

    source = inspect.getsource(module)
    assert "SUMMARY_SHAPE_VERSION" in source
    assert "build_key" not in source
    assert SUMMARY_SHAPE_VERSION == "v2"
