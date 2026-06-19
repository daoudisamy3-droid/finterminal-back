"""Endpoints REST /api/v1/ticker/{symbol}/...

Chaque endpoint passe par `try_sources` qui consomme le plan de routing
défini dans `app.routing`. La source qui a effectivement répondu est
remontée dans la réponse.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.config_routing import ROUTING_POLICY
from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routing import is_us_ticker, try_sources, try_sources_chain
from app.services import normalize
from app.services.edgar import EDGARService
from app.services.fmp import FMPService
from app.services.yfinance_service import YFinanceService
from app.utils.ticker_classifier import is_us_ticker as is_us_listed

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ticker", tags=["ticker"])


def get_services(request: Request) -> tuple[FMPService, EDGARService, YFinanceService]:
    """Récupère les services depuis app.state."""
    return (
        request.app.state.fmp,
        request.app.state.edgar,
        request.app.state.yfinance,
    )


async def _route(
    symbol: str,
    family: str,
    fmp_func: Callable[[str], Awaitable[Any]] | None,
    edgar_func: Callable[[str], Awaitable[Any]] | None,
    yf_func: Callable[[str], Awaitable[Any]] | None,
) -> dict[str, Any]:
    """Coordonne l'appel multi-source et traduit en HTTPException."""
    symbol = symbol.upper()
    fetch_funcs = {
        "fmp": fmp_func,
        "edgar": edgar_func,
        "yfinance": yf_func,
    }
    try:
        return await try_sources(symbol, family, fetch_funcs)
    except TickerNotFoundError:
        raise HTTPException(404, f"Ticker {symbol} introuvable")
    except SourceUnavailableError as e:
        raise HTTPException(503, f"Toutes les sources indisponibles : {e.reason}")
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Erreur inattendue sur %s/%s", symbol, family)
        raise HTTPException(500, f"Erreur interne : {e}")


async def _route_chain(
    symbol: str,
    family: str,
    sources: list[tuple[str, Callable[[], Awaitable[Any]]]],
    empty: Any = None,
) -> dict[str, Any]:
    """Routeur multi-source à fallback. Ne lève jamais : data vide + 200 si KO.

    Conserve le format de réponse {source, data, symbol, family}.
    """
    name, data = await try_sources_chain(sources, symbol)
    if data is None:
        return {
            "source": "none",
            "data": [] if empty is None else empty,
            "symbol": symbol,
            "family": family,
        }
    return {"source": name, "data": data, "symbol": symbol, "family": family}


@router.get("/{symbol}/profile")
async def get_profile(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Fiche d'identité de l'entreprise."""
    fmp, _, yfsvc = services
    return await _route(
        symbol,
        "profile",
        fmp_func=lambda s: fmp.get_profile(s),
        edgar_func=None,
        yf_func=lambda s: yfsvc.get_info(s),
    )


@router.get("/{symbol}/quote")
async def get_quote(
    symbol: str,
    request: Request,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Cotation temps réel. FMP prioritaire, fallback yfinance puis TwelveData.

    Format de réponse FMP préservé quelle que soit la source (normalisation).
    """
    symbol = symbol.upper()
    fmp, _, yfsvc = services
    twelvedata = getattr(request.app.state, "twelvedata", None)

    async def _fmp() -> Any:
        return await fmp.get_quote(symbol)

    async def _yf() -> Any:
        info = await yfsvc.get_info(symbol)
        return normalize.yfinance_quote_to_fmp(info, symbol) or None

    async def _td() -> Any:
        if twelvedata is None:
            return None
        q = await twelvedata.get_quote(symbol)
        return normalize.twelvedata_quote_to_fmp(q, symbol) or None

    builders = {"fmp": _fmp, "yfinance": _yf, "twelvedata": _td}
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY["quote"]
        if name in builders
    ]
    return await _route_chain(symbol, "quote", sources)


@router.get("/{symbol}/ohlcv")
async def get_ohlcv(
    symbol: str,
    period: str = Query("max"),
    timeframe: str = Query("1day", description="Bougie : 1day, 1hour, 4hour"),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Historique de prix OHLCV.

    timeframe :
    - `1day` (défaut) : bougies daily, FMP + fallback yfinance.
    - `1hour` / `4hour` : bougies intraday, FMP `/stable/historical-chart/...` uniquement.
      Pas de fallback yfinance ; renvoie `data: []` si FMP ne couvre pas le ticker.
    """
    if timeframe not in ("1day", "1hour", "4hour"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid timeframe: {timeframe}. Use 1day, 1hour, or 4hour.",
        )

    fmp, _, yfsvc = services
    symbol_u = symbol.upper()

    if timeframe == "1day":
        return await _route(
            symbol,
            "ohlcv",
            fmp_func=lambda s: fmp.get_historical_prices(s),
            edgar_func=None,
            yf_func=lambda s: yfsvc.get_history(s, period=period),
        )

    base_response = {
        "source": "fmp",
        "symbol": symbol_u,
        "family": "ohlcv",
    }
    try:
        data = await fmp.get_historical_chart(symbol_u, timeframe)
        return {**base_response, "data": data}
    except (TickerNotFoundError, DataIncompleteError):
        logger.warning(
            "FMP historical-chart %s : ticker %s non couvert", timeframe, symbol_u
        )
        return {**base_response, "data": []}
    except (SourceUnavailableError, RateLimitError) as e:
        logger.warning(
            "FMP historical-chart %s indisponible pour %s : %s",
            timeframe,
            symbol_u,
            e,
        )
        return {**base_response, "data": []}


@router.get("/{symbol}/fundamentals")
async def get_fundamentals(
    symbol: str,
    period: str = Query("annual"),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Composite {income, balance_sheet, cashflow} depuis une seule source."""
    fmp, _, yfsvc = services

    async def _fmp_composite(s: str) -> dict[str, Any]:
        income, balance, cashflow = await asyncio.gather(
            fmp.get_income_statement(s, period=period),
            fmp.get_balance_sheet(s, period=period),
            fmp.get_cash_flow(s, period=period),
            return_exceptions=False,
        )
        return {"income": income, "balance_sheet": balance, "cashflow": cashflow}

    async def _yf_composite(s: str) -> dict[str, Any]:
        income, balance, cashflow = await asyncio.gather(
            yfsvc.get_financials(s, period=period),
            yfsvc.get_balance_sheet(s, period=period),
            yfsvc.get_cashflow(s, period=period),
            return_exceptions=False,
        )
        return {"income": income, "balance_sheet": balance, "cashflow": cashflow}

    return await _route(
        symbol,
        "fundamentals",
        fmp_func=_fmp_composite,
        edgar_func=None,
        yf_func=_yf_composite,
    )


@router.get("/{symbol}/fundamentals/long")
async def get_fundamentals_long(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Historique long de fondamentaux (EDGAR prioritaire pour la profondeur)."""
    fmp, edgar, _ = services
    return await _route(
        symbol,
        "fundamentals_long",
        fmp_func=lambda s: fmp.get_income_statement(s, limit=20),
        edgar_func=lambda s: edgar.get_company_facts(s),
        yf_func=None,
    )


@router.get("/{symbol}/ratios")
async def get_ratios(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Ratios financiers."""
    fmp, _, yfsvc = services

    async def _yf_ratios(s: str) -> dict[str, Any]:
        info = await yfsvc.get_info(s)
        keys = [
            "trailingPE",
            "forwardPE",
            "priceToBook",
            "priceToSalesTrailing12Months",
            "pegRatio",
            "enterpriseToRevenue",
            "enterpriseToEbitda",
            "profitMargins",
            "operatingMargins",
            "grossMargins",
            "returnOnAssets",
            "returnOnEquity",
            "debtToEquity",
            "currentRatio",
            "quickRatio",
            "dividendYield",
            "payoutRatio",
            "beta",
        ]
        return {k: info.get(k) for k in keys if k in info}

    return await _route(
        symbol,
        "ratios",
        fmp_func=lambda s: fmp.get_ratios(s),
        edgar_func=None,
        yf_func=_yf_ratios,
    )


@router.get("/{symbol}/analyst-estimates")
async def get_analyst_estimates(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Estimations d'analystes."""
    fmp, _, yfsvc = services
    return await _route(
        symbol,
        "analyst_estimates",
        fmp_func=lambda s: fmp.get_analyst_estimates(s),
        edgar_func=None,
        yf_func=lambda s: yfsvc.get_recommendations(s),
    )


@router.get("/{symbol}/earnings-surprises")
async def get_earnings_surprises(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Earnings surprises historiques."""
    fmp, _, yfsvc = services
    return await _route(
        symbol,
        "earnings_calendar",
        fmp_func=lambda s: fmp.get_earnings_surprises(s),
        edgar_func=None,
        yf_func=lambda s: yfsvc.get_earnings_dates(s),
    )


@router.get("/{symbol}/insiders")
async def get_insiders(
    symbol: str,
    window_days: int = Query(180, ge=1, le=730),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Transactions d'initiés. Edgar/Form 4 Smart Money est primaire (signal calculé
    en interne sur la fenêtre `window_days`, défaut 180j). FMP/yfinance restent en
    fallback si edgar échoue (identité absente, parsing total fail).
    Non-US → 503 (routing vide)."""
    fmp, edgar, yfsvc = services
    return await _route(
        symbol,
        "insiders",
        fmp_func=lambda s: fmp.get_insider_trading(s),
        edgar_func=lambda s: edgar.get_smart_money(s, window_days=window_days),
        yf_func=lambda s: yfsvc.get_insider_transactions(s),
    )


@router.get("/{symbol}/holders")
async def get_holders(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Composite {institutional, mutualfund, major} des détenteurs."""
    fmp, _, yfsvc = services

    async def _fmp_holders(s: str) -> dict[str, Any]:
        inst = await fmp.get_institutional_holders(s)
        return {"institutional": inst, "mutualfund": None, "major": None}

    async def _yf_holders(s: str) -> dict[str, Any]:
        results = await asyncio.gather(
            yfsvc.get_institutional_holders(s),
            yfsvc.get_mutualfund_holders(s),
            yfsvc.get_major_holders(s),
            return_exceptions=True,
        )
        inst, mut, maj = results

        def _ok(x: Any) -> Any:
            return None if isinstance(x, Exception) else x

        return {
            "institutional": _ok(inst),
            "mutualfund": _ok(mut),
            "major": _ok(maj),
        }

    return await _route(
        symbol,
        "holders",
        fmp_func=_fmp_holders,
        edgar_func=None,
        yf_func=_yf_holders,
    )


@router.get("/{symbol}/dividends-splits")
async def get_dividends_splits(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Composite {dividends, splits}."""
    fmp, _, yfsvc = services

    async def _fmp_ds(s: str) -> dict[str, Any]:
        results = await asyncio.gather(
            fmp.get_dividends_history(s),
            fmp.get_splits_history(s),
            return_exceptions=True,
        )
        div, splits = results

        def _ok(x: Any) -> Any:
            return None if isinstance(x, Exception) else x

        return {"dividends": _ok(div), "splits": _ok(splits)}

    async def _yf_ds(s: str) -> dict[str, Any]:
        div, splits = await asyncio.gather(
            yfsvc.get_dividends(s),
            yfsvc.get_splits(s),
            return_exceptions=False,
        )
        return {"dividends": div, "splits": splits}

    return await _route(
        symbol,
        "dividends_splits",
        fmp_func=_fmp_ds,
        edgar_func=None,
        yf_func=_yf_ds,
    )


@router.get("/{symbol}/analyst-grades")
async def get_analyst_grades(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Breakdown des recommandations analystes (Strong Buy / Buy / Hold / Sell / Strong Sell).

    Source : FMP /stable/grades-consensus. Pas de fallback yfinance.
    Pour les tickers non couverts par FMP (typiquement les internationaux),
    retourne `data: []` avec un statut 200 plutôt qu'une erreur.
    """
    symbol = symbol.upper()
    fmp, _, _ = services
    base_response = {
        "source": "fmp",
        "symbol": symbol,
        "family": "analyst_grades",
    }
    try:
        data = await fmp.get_grades_consensus(symbol)
        return {**base_response, "data": data}
    except (TickerNotFoundError, DataIncompleteError):
        logger.warning("FMP grades-consensus : ticker %s non couvert", symbol)
        return {**base_response, "data": []}
    except (SourceUnavailableError, RateLimitError) as e:
        logger.warning("FMP grades-consensus indisponible pour %s : %s", symbol, e)
        return {**base_response, "data": []}


@router.get("/{symbol}/price-target")
async def get_price_target(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Consensus des price targets analystes."""
    fmp, _, yfsvc = services
    return await _route(
        symbol,
        "price_target",
        fmp_func=lambda s: fmp.get_price_target(s),
        edgar_func=None,
        yf_func=lambda s: yfsvc.get_price_target(s),
    )


@router.get("/{symbol}/earnings-calendar")
async def get_earnings_calendar(
    symbol: str,
    request: Request,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Calendrier des résultats. Finnhub prioritaire (normalisé FMP), FMP en fallback."""
    symbol = symbol.upper()
    fmp, _, _ = services
    finnhub = getattr(request.app.state, "finnhub", None)

    to_date = date.today() + timedelta(days=180)
    from_date = date.today() - timedelta(days=180)

    async def _finnhub() -> Any:
        if finnhub is None:
            return None
        payload = await finnhub.get_earnings_calendar(
            from_date.isoformat(), to_date.isoformat(), symbol=symbol
        )
        if payload is None:
            return None
        return normalize.finnhub_earnings_to_fmp(payload) or None

    async def _fmp() -> Any:
        return await fmp.get_earnings_surprises(symbol)

    builders = {"finnhub": _finnhub, "fmp": _fmp}
    us_listed = is_us_listed(symbol)
    if not us_listed:
        logger.info(
            "routing %s/earnings-calendar : finnhub skipped (non-US ticker)", symbol
        )
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY["earnings_calendar"]
        if name in builders and (name != "finnhub" or us_listed)
    ]
    return await _route_chain(symbol, "earnings_calendar", sources)


@router.get("/{symbol}/news")
async def get_news(
    symbol: str,
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """News financières. Finnhub prioritaire (normalisé FMP), FMP puis TwelveData."""
    symbol = symbol.upper()
    fmp, _, _ = services
    finnhub = getattr(request.app.state, "finnhub", None)
    twelvedata = getattr(request.app.state, "twelvedata", None)

    to_date = date.today()
    from_date = to_date - timedelta(days=30)

    async def _finnhub() -> Any:
        if finnhub is None:
            return None
        items = await finnhub.get_company_news(
            symbol, from_date.isoformat(), to_date.isoformat()
        )
        if items is None:
            return None
        return normalize.finnhub_news_to_fmp(items, symbol)[:limit] or None

    async def _fmp() -> Any:
        return await fmp.get_news(symbol, limit=limit)

    async def _td() -> Any:
        if twelvedata is None:
            return None
        return await twelvedata.get_news(symbol)

    builders = {"finnhub": _finnhub, "fmp": _fmp, "twelvedata": _td}
    us_listed = is_us_listed(symbol)
    if not us_listed:
        logger.info("routing %s : finnhub skipped (non-US ticker)", symbol)
    sources = [
        (name, builders[name])
        for name in ROUTING_POLICY["news"]
        if name in builders and (name != "finnhub" or us_listed)
    ]
    return await _route_chain(symbol, "news", sources)


@router.get("/{symbol}/filings")
async def get_filings(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Filings SEC (US uniquement)."""
    if not is_us_ticker(symbol):
        raise HTTPException(
            400, "Filings disponibles uniquement pour les tickers US"
        )
    _, edgar, _ = services
    return await _route(
        symbol,
        "filings",
        fmp_func=None,
        edgar_func=lambda s: edgar.get_submissions(s),
        yf_func=None,
    )


@router.get("/{symbol}/filings/search")
async def search_filings(
    symbol: str,
    q: str = Query(..., min_length=1),
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Recherche textuelle dans les filings SEC."""
    if not is_us_ticker(symbol):
        raise HTTPException(
            400, "Recherche de filings disponible uniquement pour les tickers US"
        )
    _, edgar, _ = services
    return await _route(
        symbol,
        "filings",
        fmp_func=None,
        edgar_func=lambda s: edgar.search_filings(s, q),
        yf_func=None,
    )


@router.get("/{symbol}/all")
async def get_all(
    symbol: str,
    services: tuple[FMPService, EDGARService, YFinanceService] = Depends(get_services),
) -> dict[str, Any]:
    """Tout-en-un : profile + quote + ratios + news en parallèle.

    Les erreurs partielles n'arrêtent pas la requête : elles sont signalées
    dans la clé `errors`.
    """
    fmp, _, yfsvc = services
    symbol = symbol.upper()

    async def _safe(fetch: Callable[[], Awaitable[Any]], label: str) -> tuple[str, Any, str | None]:
        try:
            result = await fetch()
            return label, result, None
        except (TickerNotFoundError, RateLimitError, SourceUnavailableError, DataIncompleteError) as e:
            return label, None, f"{type(e).__name__}: {e}"
        except Exception as e:
            return label, None, f"unexpected: {e}"

    async def _profile() -> dict[str, Any]:
        return await try_sources(
            symbol,
            "profile",
            {"fmp": lambda s: fmp.get_profile(s), "edgar": None, "yfinance": lambda s: yfsvc.get_info(s)},
        )

    async def _quote() -> dict[str, Any]:
        return await try_sources(
            symbol,
            "quote",
            {"fmp": lambda s: fmp.get_quote(s), "edgar": None, "yfinance": lambda s: yfsvc.get_info(s)},
        )

    async def _ratios() -> dict[str, Any]:
        return await try_sources(
            symbol,
            "ratios",
            {"fmp": lambda s: fmp.get_ratios(s), "edgar": None, "yfinance": lambda s: yfsvc.get_info(s)},
        )

    async def _news() -> dict[str, Any]:
        return await try_sources(
            symbol,
            "news",
            {"fmp": lambda s: fmp.get_news(s), "edgar": None, "yfinance": lambda s: yfsvc.get_news(s)},
        )

    results = await asyncio.gather(
        _safe(_profile, "profile"),
        _safe(_quote, "quote"),
        _safe(_ratios, "ratios"),
        _safe(_news, "news"),
    )

    payload: dict[str, Any] = {"symbol": symbol, "errors": []}
    for label, data, err in results:
        payload[label] = data
        if err:
            payload["errors"].append({"family": label, "reason": err})
    return payload
