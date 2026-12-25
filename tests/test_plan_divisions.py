"""D137 — un plan de divisions non lu n'est pas « aucune division ».

Mesures : `docs/phase0/plan-divisions.md`. Les réponses de Yahoo sont réduites à
ce que le lecteur lit ; les dates et rapports sont ceux du gel.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest
from curl_cffi import requests as curl_requests

from app.cache import Cache
from app.exceptions import RateLimitError, SourceUnavailableError, TickerNotFoundError
from app.routes import portfolio as portfolio_routes
from app.services.portfolio_engine import parse_splits
from app.services.portfolio_service import PortfolioService, load_positions
from app.services.risk import RiskService, positions_fingerprint
from app.services.yfinance_service import YFinanceService

run = asyncio.run

# 2024-06-10 et 2001-09-12 à 09:30, New York.
NVDA_2024, NVDA_2001 = 1718026200, 1000301400


class _Cache(Cache):
    def __init__(self) -> None:
        super().__init__()
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value


class _Response:
    def __init__(self, payload: Any = None, status: int = 200) -> None:
        self.status_code, self._payload = status, payload

    def json(self) -> Any:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code != 200:
            raise curl_requests.exceptions.HTTPError(f"HTTP Error {self.status_code}: x")


class _Session:
    """Rend (ou lève) ses réponses dans l'ordre, la dernière indéfiniment."""

    def __init__(self, *answers: Any) -> None:
        self.answers, self.calls = list(answers), []

    def get(self, url: str, **kwargs: Any) -> Any:
        self.calls.append((url, kwargs["params"]))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _chart(*splits: tuple[float, float, float], zone: str = "America/New_York", candles: int = 300):
    result: dict[str, Any] = {
        "meta": {"exchangeTimezoneName": zone},
        "timestamp": list(range(candles)),
    }
    if splits:
        result["events"] = {
            "splits": {
                str(when): {"date": when, "numerator": new, "denominator": old}
                for when, new, old in splits
            }
        }
    return _Response({"chart": {"result": [result], "error": None}})


def _yf(*answers: Any) -> YFinanceService:
    service = YFinanceService(_Cache())
    service.session = _Session(*answers)
    return service


# --- La lecture ---------------------------------------------------------------


def test_the_plan_is_read_at_the_day_of_the_exchange_in_the_shape_callers_parse():
    service = _yf(_chart((NVDA_2024, 10, 1), (NVDA_2001, 2, 1)))

    raw = run(service.get_splits("NVDA"))

    assert raw == {"2001-09-12 00:00:00-04:00": 2.0, "2024-06-10 00:00:00-04:00": 10.0}
    assert parse_splits(raw) == [(date(2001, 9, 12), 2.0), (date(2024, 6, 10), 10.0)]
    # Le mensuel : entier la veille et le jour d'une division, quand le quotidien
    # est amputé (14 plans sur 14).
    (url, params), = service.session.calls
    assert url.endswith("/NVDA") and params["interval"] == "1mo"


def test_a_session_that_opens_the_day_before_in_utc_keeps_its_own_day():
    """Sydney ouvre à 23:00 UTC la veille."""
    opening = int(datetime(2024, 2, 4, 23, 0, tzinfo=timezone.utc).timestamp())

    raw = run(_yf(_chart((opening, 2, 1), zone="Australia/Sydney")).get_splits("X.AX"))

    assert parse_splits(raw) == [(date(2024, 2, 5), 2.0)]


def test_a_split_that_has_not_taken_effect_is_left_out():
    """`5606.KL`, lue avant son ouverture : le cours n'est pas encore divisé."""
    soon = int((datetime.now(timezone.utc) + timedelta(hours=7)).timestamp())

    assert run(_yf(_chart((soon, 3, 1))).get_splits("SITM")) == {}


def test_no_split_is_an_answer_and_is_kept():
    service = _yf(_chart())

    assert run(service.get_splits("TTAN")) == {}
    assert run(service.get_splits("TTAN")) == {}
    assert len(service.session.calls) == 1


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (curl_requests.exceptions.Timeout("coupé"), SourceUnavailableError),
        (_Response(status=503), SourceUnavailableError),
        (_Response(status=429), RateLimitError),
        (_Response(status=404), TickerNotFoundError),
        (_chart(candles=0), SourceUnavailableError),
        (_Response({"chart": {"result": None, "error": None}}), SourceUnavailableError),
    ],
    ids=["reseau", "503", "429", "404", "sans-bougie", "sans-resultat"],
)
def test_a_plan_that_was_not_read_raises_and_is_never_kept(answer: Any, error: type[Exception]):
    service = _yf(answer, _chart((NVDA_2024, 10, 1)))

    with pytest.raises(error):
        run(service.get_splits("NVDA"))
    assert service.cache.store == {}
    assert list(run(service.get_splits("NVDA")).values()) == [10.0]


# --- Le portefeuille ----------------------------------------------------------


def _tx(kind: str, day: str, quantity: float, price: float, ticker: str = "NVDA") -> dict[str, Any]:
    sign = -1 if kind == "BUY" else 1
    return {
        "id": 1, "date": day, "transaction_type": kind, "ticker": ticker, "company": ticker,
        "isin": None, "quantity": quantity, "unit_price": price, "currency": "EUR", "fees": 0.0,
        "net_cash_flow": sign * quantity * price, "fx_rate_to_eur": 1.0, "dividend_amount": None,
    }


class _Row:
    def __init__(self, tx: dict[str, Any]) -> None:
        self.tx = tx

    def to_dict(self) -> dict[str, Any]:
        return dict(self.tx)


class _DB:
    def __init__(self, *txs: dict[str, Any]) -> None:
        self.txs = txs

    async def execute(self, _: Any) -> "_DB":
        return self

    def scalars(self) -> "_DB":
        return self

    def mappings(self) -> "_DB":
        return _DB()

    def all(self) -> list[Any]:
        return [_Row(tx) for tx in self.txs]


class _FX:
    async def get_eurusd_snapshot(self) -> dict[str, Any]:
        return {"rate": 1.1, "as_of": None}

    async def get_eurusd_daily_series(self, period: str) -> dict[str, float]:
        return {}


class _Source:
    """Cours et clôtures présents ; seul le plan de `mute` n'est pas lu."""

    def __init__(self, *mute: str) -> None:
        self.mute, self.asked = mute, []

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []  # aucune division autour de l'instant lu (D140)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        self.asked.append(symbol)
        if symbol in self.mute:
            raise SourceUnavailableError("yfinance", "coupé")
        return {"2024-06-10 00:00:00-04:00": 10.0} if symbol == "NVDA" else {}

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        return {"2024-09-12 00:00:00-04:00": 0.01} if symbol == "NVDA" else {}

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        return {"regularMarketPrice": 129.0, "regularMarketTime": 1787169603}

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return {"exchangeTimezoneName": "America/New_York"}

    async def get_history(self, symbol: str, **_: Any) -> list[dict[str, Any]]:
        start = date(2024, 7, 1)
        return [
            {"Date": f"{start + timedelta(days=n)} 00:00:00-04:00", "Close": 120.0 + n % 3}
            for n in range(60)
        ]


BOOK = (_tx("BUY", "2024-01-02", 10.0, 481.0), _tx("BUY", "2024-01-02", 1.0, 100.0, "EOG"))


def _summary(source: Any, *txs: dict[str, Any]) -> dict[str, Any]:
    return run(PortfolioService(None, _FX(), source).get_portfolio_summary(_DB(*txs)))


def test_a_line_whose_plan_was_not_read_is_not_valued_and_says_why():
    """Mesuré : 1 294 $ et -73 % servis au lieu de 12 942 $ et +169 %."""
    payload = _summary(_Source("NVDA"), *BOOK)
    nvda, eog = payload["open_positions"]

    assert nvda["valuation_unavailable_reason"] == "split_plan_unavailable"
    assert nvda["current_price_native"] == 129.0
    for field in ("current_value_native", "current_value_eur", "capital_pnl_pct", "total_pnl_eur", "weight"):
        assert nvda[field] is None, field
    assert nvda["split_adjusted"] is None
    # Le brut d'un détachement est un montant par action : même inconnue.
    assert nvda["dividends_status"] == "unknown"
    assert payload["totals"]["unpriced_lines"] == 1
    assert payload["totals"]["all_lines"]["pnl_eur"] is None
    # La valeur d'EOG seule n'est pas la valeur finale du portefeuille.
    assert payload["totals"]["xirr"] is None
    assert payload["totals"]["xirr_unavailable_reason"] == "no_valuation"
    assert eog["valuation_unavailable_reason"] is None
    assert eog["current_value_native"] == 129.0


def test_the_same_line_is_valued_once_the_plan_is_read():
    nvda = _summary(_Source(), *BOOK)["open_positions"][0]

    assert nvda["quantity"] == 100.0
    assert nvda["current_value_native"] == 12900.0
    assert nvda["split_adjusted"] is True
    assert nvda["valuation_unavailable_reason"] is None


def test_a_sale_across_an_unread_split_has_no_realized_result():
    """1 achetée, 10 pour 1, 10 vendues : sans le plan, dix fois le coût est sorti."""
    txs = (_tx("BUY", "2024-01-02", 1.0, 481.0), _tx("SELL", "2024-07-01", 10.0, 120.0))

    read = _summary(_Source(), *txs)
    assert read["closed_positions"][0]["realized_pnl_eur"] == pytest.approx(719.0)

    unread = _summary(_Source("NVDA"), *txs)
    assert unread["closed_positions"][0]["realized_pnl_native"] is None
    assert unread["closed_positions"][0]["realized_pnl_eur"] is None
    assert unread["totals"]["realized_pnl_eur"] is None


def test_the_curve_leaves_the_line_out_and_names_it():
    source = _Source("NVDA")
    payload = run(
        PortfolioService(None, _FX(), source).get_portfolio_history(
            _DB(*BOOK), until=date(2024, 8, 1)
        )
    )

    assert payload["silent_sources"] == ["NVDA"]
    assert payload["points"][-1]["unpriced_lines"] == ["NVDA"]
    assert payload["points"][-1]["complete"] is False


def test_risk_degrades_the_line_and_does_not_share_the_key_of_the_read_plan():
    source = _Source("NVDA")
    positions = run(load_positions(source, [*BOOK, _tx("DEPOSIT", "2024-01-01", 0.0, 0.0, "CASH")]))
    service = RiskService(cache=_Cache(), yfinance=source, ecb=_Ecb())

    _, histories, _ = run(service._load_inputs(positions, date(2024, 8, 1)))

    assert [p["ticker"] for p in positions] == ["NVDA", "EOG"]
    assert "CASH" not in source.asked
    assert histories[0] is None and histories[1]
    # EOG n'a jamais divisé : la même quantité, plan lu ou non, sous deux clés.
    read, unread = (run(load_positions(_Source(*m), BOOK[1:])) for m in ((), ("EOG",)))
    assert read[0]["quantity_held"] == unread[0]["quantity_held"]
    assert positions_fingerprint(read) != positions_fingerprint(unread)


class _Ecb:
    async def get_eurusd_reference_rates(self, *_: Any, **__: Any) -> dict[str, float]:
        return {}


def test_dividends_owed_are_unknown_without_the_plan():
    """Le brut dû est un montant par action fois une quantité à l'échelle."""

    class _State:
        yfinance = _Source("NVDA")

    class _Request:
        class app:  # noqa: N801
            state = _State

    _, _, plan, devises = run(
        portfolio_routes._dividend_inputs(_Request, _DB(*BOOK))
    )

    assert plan == {"NVDA": None, "EOG": []}
    # D273 : la quatrième valeur, les devises de COTATION. Cette source ne sert
    # pas de `currency` — elle rend donc `None` pour les deux, et surtout
    # JAMAIS la chaîne vide : comparée à une autre chaîne vide, elle passerait
    # pour un accord, et deux sources muettes se confirmeraient l'une l'autre.
    assert devises == {"NVDA": None, "EOG": None}
