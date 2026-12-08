"""D140 — la quantité détenue suit l'échelle du cours servi, pas l'horloge.

Mesures : `docs/phase0/division-echelle.md`. Cours, veilles et instants sont ceux
du gel `docs/phase0/division-echelle.json`, sauf le cas marqué dérivé.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any

import pytest

from app.cache import Cache
from app.config import CACHE_TTL
from app.services import yfinance_service
from app.services.portfolio_engine import parse_splits
from app.services.portfolio_service import PortfolioService
from app.services.yfinance_service import YFinanceService

run = asyncio.run

RC_OPENS = 1796740200  # 2026-12-08 14:30:00 UTC
STUTTGART_OPENS = 1796713200  # 2026-12-08 07:00:00 UTC
KLANG_OPENS = 1796691600  # 2026-12-08 01:00:00 UTC


class _Cache(Cache):
    def __init__(self) -> None:
        super().__init__()
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value


class _Session:
    """La réponse mensuelle de Yahoo, réduite à ce que le lecteur lit."""

    def __init__(self, zone: str, *splits: tuple[int, float, float]) -> None:
        self.calls = 0
        self.result = {
            "meta": {"exchangeTimezoneName": zone},
            "timestamp": [1],
            "events": {
                "splits": {
                    str(at): {"date": at, "numerator": new, "denominator": old}
                    for at, new, old in splits
                }
            },
        }

    def get(self, url: str, **_: Any) -> "_Session":
        self.calls += 1
        return self

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return {"chart": {"result": [self.result]}}


class _Yahoo(YFinanceService):
    """Le vrai lecteur du plan ; seuls la cotation et les dividendes sont posés."""

    def __init__(self, session: _Session, quote: dict[str, Any] | None = None) -> None:
        super().__init__(_Cache())
        self.session, self.quote = session, quote

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        return dict(self.quote or {})

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        return {}


def _at(monkeypatch: pytest.MonkeyPatch, clock: str) -> None:
    moment = datetime.fromisoformat(f"2026-12-{clock}:00+00:00")

    class _Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return moment

    monkeypatch.setattr(yfinance_service, "datetime", _Clock)


def _epoch(clock: str) -> int:
    return int(datetime.fromisoformat(f"2026-12-{clock}:00+00:00").timestamp())


# --- Le plan gardé ------------------------------------------------------------


def test_a_plan_kept_since_before_the_split_applies_it_at_its_instant(monkeypatch):
    """`RC` : au plan depuis 05:01, en vigueur à 14:30. Gardé, il restait vide 24 h."""
    service = _Yahoo(_Session("America/New_York", (RC_OPENS, 1, 10)))

    _at(monkeypatch, "08 05:01")
    assert run(service.get_splits("RC")) == {}
    _at(monkeypatch, "08 14:31")
    assert parse_splits(run(service.get_splits("RC"))) == [(date(2026, 12, 8), 0.1)]
    assert service.session.calls == 1


def test_a_plan_is_kept_for_less_time_than_a_split_is_announced():
    """Plus petite avance datée : `0RK9.IL`, au plan à 00:03 pour 08:00."""
    assert CACHE_TTL["splits"] < 7 * 3600 + 56 * 60


# --- La ligne du portefeuille -------------------------------------------------


class _Row:
    def __init__(self, day: str) -> None:
        self.day = day

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": 1, "date": self.day, "transaction_type": "BUY", "ticker": "X", "company": "X",
            "isin": None, "quantity": 100.0, "unit_price": 1.0, "currency": "EUR", "fees": 0.0,
            "net_cash_flow": -100.0, "fx_rate_to_eur": 1.0, "dividend_amount": None,
        }


class _DB:
    def __init__(self, *days: str) -> None:
        self.days = days

    async def execute(self, _: Any) -> "_DB":
        return self

    def scalars(self) -> "_DB":
        return self

    def mappings(self) -> "_DB":
        return _DB()

    def all(self) -> list[Any]:
        return [_Row(day) for day in self.days]


class _FX:
    async def get_eurusd_snapshot(self) -> dict[str, Any]:
        return {"rate": 1.1, "as_of": None}


def _line(
    split: tuple[str, int, float, float],
    price: float,
    previous: float,
    traded: int,
    bought: str = "2026-12-01",
) -> dict[str, Any]:
    zone, *event = split
    quote = {
        "regularMarketPrice": price,
        "regularMarketPreviousClose": previous,
        "regularMarketTime": traded,
    }
    service = _Yahoo(_Session(zone, tuple(event)), quote)
    payload = run(PortfolioService(None, _FX(), service).get_portfolio_summary(_DB(bought)))
    (line,) = payload["open_positions"]
    return line


RC = ("America/New_York", RC_OPENS, 1, 10)
STUTTGART = ("Europe/Berlin", STUTTGART_OPENS, 1, 10)
KLANG = ("Asia/Kuala_Lumpur", KLANG_OPENS, 42, 41)


@pytest.mark.parametrize(
    ("clock", "split", "price", "previous", "traded", "value"),
    [
        # Avant l'ouverture : cours, veille et quantité à l'ancienne échelle.
        ("08 13:43", RC, 0.445, 0.5344, _epoch("07 21:00"), 44.5),
        # Premier échange passé : la quantité est regroupée avec le cours.
        ("08 14:35", RC, 4.47, 4.42, 1796740446, 44.7),
        # Petit rapport (1,024) : un écart de séance ordinaire ne prouve rien.
        ("08 00:30", KLANG, 2.48, 2.42, _epoch("07 08:57"), 248.0),
    ],
    ids=["veille", "echange", "petit-rapport"],
)
def test_the_line_is_valued_at_the_scale_of_its_quote(
    monkeypatch, clock, split, price, previous, traded, value
):
    _at(monkeypatch, clock)
    line = _line(split, price, previous, traded)

    assert line["current_value_native"] == pytest.approx(value)
    assert line["valuation_unavailable_reason"] is None


@pytest.mark.parametrize(
    ("clock", "split", "price", "previous", "traded"),
    [
        # `0SZ.F` : division passée, aucun échange depuis, cours resté à 0,4834.
        ("08 12:00", STUTTGART, 0.4834, 0.593, _epoch("07 07:11")),
        # `0SZ.SG` après 07:04 : même forme, cours remis à l'échelle. Rien dans la
        # cotation ne sépare ces deux cas.
        ("08 12:00", STUTTGART, 4.092, 4.092, _epoch("07 20:56")),
        # `0SZ.SG` à 05:01 : cours déjà regroupé, deux heures avant l'instant.
        ("08 05:01", STUTTGART, 4.092, 0.4894, _epoch("07 20:56")),
        # Dérivé de `RC` : ouvert, premier échange pas encore servi.
        ("08 14:31", RC, 0.445, 0.5344, _epoch("07 21:00")),
    ],
    ids=["ancien-cours", "cours-regroupe", "avant-l-instant", "ouverture"],
)
def test_a_line_whose_scale_is_unknown_is_not_valued_and_says_why(
    monkeypatch, clock, split, price, previous, traded
):
    _at(monkeypatch, clock)
    line = _line(split, price, previous, traded)

    assert line["valuation_unavailable_reason"] == "split_scale_unknown"
    assert line["current_price_native"] == price
    for field in ("current_value_native", "current_value_eur", "total_pnl_eur", "weight"):
        assert line[field] is None, field


def test_a_split_older_than_the_order_does_not_judge_the_line(monkeypatch):
    """Achetée le jour de la division : la quantité saisie est déjà la nouvelle."""
    _at(monkeypatch, "08 14:31")
    line = _line(RC, 4.45, 4.45, _epoch("07 21:00"), bought="2026-12-08")

    assert line["current_value_native"] == pytest.approx(445.0)
    assert line["valuation_unavailable_reason"] is None


def test_a_quote_without_an_instant_is_judged_as_before(monkeypatch):
    """Sans heure d'échange, rien à comparer : le plan s'applique à son instant."""
    _at(monkeypatch, "08 15:00")
    line = _line(RC, 4.47, 4.42, 0)

    assert line["price_priced_at"] is None
    assert line["current_value_native"] == pytest.approx(44.7)
