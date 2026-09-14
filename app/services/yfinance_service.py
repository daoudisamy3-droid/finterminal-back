"""Service yfinance (wrapper async).

yfinance est synchrone : on délègue chaque appel à un thread via asyncio.to_thread.
Toutes les exceptions yfinance sont traduites en exceptions custom.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Callable

import yfinance as yf
from curl_cffi import requests as curl_requests

from app.cache import Cache
from app.config import CACHE_TTL
from app.exceptions import (
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services import markets_enrichment

logger = logging.getLogger(__name__)

# `Response.raise_for_status` de curl_cffi : `HTTP Error {code}: {raison}`.
# Ancré sur trois chiffres pour ne pas capturer un nombre qui traînerait dans
# un message — et confronté au type de l'exception, cf. `_http_status`.
_HTTP_STATUS_RE = re.compile(r"HTTP Error (\d{3})")


def _stringify_keys(obj: Any) -> Any:
    """Convertit récursivement les clés non-str (Timestamp...) en str."""
    if isinstance(obj, dict):
        return {str(k): _stringify_keys(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_stringify_keys(v) for v in obj]
    return obj


def _df_to_records(df: Any) -> list[dict[str, Any]]:
    """DataFrame → list[dict] avec dates en isoformat."""
    if df is None:
        return []
    try:
        if hasattr(df, "empty") and df.empty:
            return []
        records = df.reset_index().to_dict("records")
        cleaned: list[dict[str, Any]] = []
        for rec in records:
            cleaned_rec: dict[str, Any] = {}
            for k, v in rec.items():
                key = str(k)
                if hasattr(v, "isoformat"):
                    cleaned_rec[key] = v.isoformat()
                else:
                    cleaned_rec[key] = v
            cleaned.append(cleaned_rec)
        return cleaned
    except Exception as e:
        logger.debug("DataFrame conversion error : %s", e)
        return []


def _df_to_dict(df: Any) -> dict[str, Any]:
    """DataFrame → dict (orient='index') avec dates stringifiées."""
    if df is None:
        return {}
    try:
        if hasattr(df, "empty") and df.empty:
            return {}
        d = df.to_dict(orient="index")
        return _stringify_keys(d)
    except Exception as e:
        logger.debug("DataFrame to_dict error : %s", e)
        return {}


def _series_to_dict(series: Any) -> dict[str, Any]:
    """Series pandas → dict avec dates stringifiées."""
    if series is None:
        return {}
    try:
        if hasattr(series, "empty") and series.empty:
            return {}
        return _stringify_keys(series.to_dict())
    except Exception as e:
        logger.debug("Series to_dict error : %s", e)
        return {}


class YFinanceService:
    """Wrapper async pour yfinance."""

    # Tickers Yahoo officiels pour les indices mondiaux.
    YAHOO_INDICES: dict[str, str] = {
        "SP500": "^GSPC",
        "NASDAQ": "^IXIC",
        "DOW": "^DJI",
        "RUSSELL2000": "^RUT",
        "VIX": "^VIX",
        "CAC40": "^FCHI",
        "DAX": "^GDAXI",
        "FTSE100": "^FTSE",
        "EURO_STOXX_50": "^STOXX50E",
        "NIKKEI": "^N225",
        "HANG_SENG": "^HSI",
        "KOSPI": "^KS11",
        "ASX200": "^AXJO",
    }

    # Forex via yfinance (format SYMBOL=X).
    YAHOO_FOREX: dict[str, str] = {
        "EUR/USD": "EURUSD=X",
        "GBP/USD": "GBPUSD=X",
        "USD/JPY": "USDJPY=X",
        "USD/CHF": "USDCHF=X",
        "USD/CAD": "USDCAD=X",
        "AUD/USD": "AUDUSD=X",
        "NZD/USD": "NZDUSD=X",
        "EUR/GBP": "EURGBP=X",
        "EUR/JPY": "EURJPY=X",
        "EUR/CHF": "EURCHF=X",
    }

    # Commodities via yfinance futures (=F).
    YAHOO_COMMODITIES: dict[str, str] = {
        "GOLD": "GC=F",
        "SILVER": "SI=F",
        "WTI": "CL=F",
        "BRENT": "BZ=F",
        "NATGAS": "NG=F",
        "COPPER": "HG=F",
        "WHEAT": "ZW=F",
        "CORN": "ZC=F",
        "PLATINUM": "PL=F",
    }

    def __init__(self, cache: Cache) -> None:
        self.cache = cache
        self.session = curl_requests.Session(impersonate="chrome124")

    async def close(self) -> None:
        """Ferme la session curl_cffi."""
        try:
            self.session.close()
        except Exception:
            pass

    @staticmethod
    def _http_status(e: Exception) -> int | None:
        """Remonte la chaîne d'exceptions et rend le code HTTP de curl_cffi.

        Pourquoi il faut creuser au lieu de lire `str(e)` : sur un symbole
        inconnu, yfinance **plante dans son propre gestionnaire d'erreur**.
        `_fetch` rattrape l'HTTPError puis fait `e.response.text` alors que
        `raise_for_status` n'attache jamais de `response` — d'où un
        `AttributeError("'NoneType' object has no attribute 'text'")` qui
        masque complètement la cause.

        Ce message est le MÊME pour 404, 500, 502, 503, 429 et 401 (mesuré).
        Le lire pour en déduire « ticker introuvable » transformerait chaque
        panne Yahoo en faux 404 — pire que le 503 qu'on corrige. Le code de
        statut, lui, ne survit que dans `__context__`, sous la forme
        `HTTP Error {code}: {raison}` produite par `Response.raise_for_status`
        de curl_cffi — une chaîne de la LIBRAIRIE, pas de Yahoo.

        On exige donc le type `curl_cffi HTTPError` en plus du motif : un
        message qui ressemblerait à un statut sans en être un ne passe pas.
        Chaîne non reconnue -> `None` -> l'ancien comportement s'applique.
        """
        node: BaseException | None = e
        seen: set[int] = set()
        for _ in range(10):
            if node is None or id(node) in seen:
                break
            seen.add(id(node))
            if isinstance(node, curl_requests.exceptions.HTTPError):
                found = _HTTP_STATUS_RE.search(str(node))
                if found:
                    return int(found.group(1))
            node = node.__context__ or node.__cause__
        return None

    @classmethod
    def _classify_error(cls, e: Exception) -> Exception:
        # Le statut HTTP d'abord : c'est une mesure, pas une heuristique de
        # sous-chaîne. Les tests de message ci-dessous restent en second.
        status = cls._http_status(e)
        if status == 404:
            # Yahoo répond 404 sur `quoteSummary/{symbole}` pour un symbole
            # qu'il ne connaît pas. Loggé en WARNING à dessein : si Yahoo
            # déplaçait un jour la route, TOUS les tickers tomberaient ici et
            # le flot de warnings le dirait — un 404 en masse est un symptôme,
            # pas une routine.
            logger.warning("yfinance : HTTP 404 -> ticker traité comme introuvable")
            return TickerNotFoundError()
        if status == 429:
            return RateLimitError("yfinance")
        if status is not None:
            # 5xx, 401, 403… : la source est en panne ou nous refuse. Surtout
            # PAS un 404 — le ticker n'est pas en cause.
            return SourceUnavailableError("yfinance", f"HTTP {status} ({e})")

        msg = str(e)
        msg_lower = msg.lower()
        if (
            "expecting value" in msg_lower
            or "429" in msg
            or "rate limit" in msg_lower
            or "too many requests" in msg_lower
        ):
            return RateLimitError("yfinance")
        if (
            "delisted" in msg_lower
            or "not found" in msg_lower
            or "no data found" in msg_lower
        ):
            return TickerNotFoundError()
        # Panne réseau (DNSError, ConnectionError, Timeout de curl_cffi) : pas
        # d'HTTPError dans la chaîne, donc pas de statut, donc 503. C'est la
        # branche qui garantit qu'une coupure ne devient jamais un 404.
        return SourceUnavailableError("yfinance", msg)

    async def _safe_call(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        try:
            return await asyncio.to_thread(func, *args, **kwargs)
        except (TickerNotFoundError, RateLimitError, SourceUnavailableError):
            raise
        except Exception as e:
            logger.exception("yfinance call failed (func=%s)", getattr(func, "__name__", "?"))
            raise self._classify_error(e)

    async def _get_or_fetch(
        self,
        symbol: str,
        namespace: str,
        ttl_key: str,
        fetch_callable: Callable[[], Any],
    ) -> Any:
        cache_key = Cache.build_key("yfinance", namespace, symbol)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached
        data = await self._safe_call(fetch_callable)
        await self.cache.set(cache_key, data, CACHE_TTL[ttl_key])
        return data

    def _info_fetcher(self, symbol: str) -> Callable[[], dict[str, Any]]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            info = ticker.info or {}
            if not info or not any(
                info.get(k) for k in ("symbol", "shortName", "longName")
            ):
                raise TickerNotFoundError()
            return _stringify_keys(info)

        return _fetch

    async def get_info(self, symbol: str) -> dict[str, Any]:
        """Profil : identité, devise, place, fuseau. Caché 7 jours (`profile`).

        **Ne pas y lire un prix.** `.info` mêle deux natures de données sous
        une seule clé : un profil qui ne bouge pas d'une semaine à l'autre, et
        un instantané de marché (`regularMarketPrice`, `regularMarketTime`,
        `marketState`) qui bouge à chaque tick. Un cache ne peut servir les
        deux : le TTL du plus lent gagne, et le prix se fige avec le profil.

        Le cas s'est produit. `/portfolio/summary` lisait son prix ici et a
        servi les quatre lignes du portefeuille aux clôtures du 14/08 jusqu'au
        20/08 — AIXA à 41,27 contre 37,30 en clôture, soit +10,6 %. Pour un
        prix, utiliser `get_quote_snapshot`.
        """
        return await self._get_or_fetch(symbol, "info", "profile", self._info_fetcher(symbol))

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        """Le même `.info`, sous sa propre clé et son propre TTL (`quote`, 60 s).

        Même appel réseau, deux caches : la donnée est une, ses fréquences de
        changement sont deux. Le namespace `quote` porte celle du marché, le
        namespace `info` celle du profil — et aucun des deux ne périme l'autre.

        Coût mesuré : 1,67 s pour les 4 lignes du portefeuille en série, soit
        le plafond par minute écoulée. 8 % du timeout front de 20 s.
        """
        return await self._get_or_fetch(symbol, "quote", "quote", self._info_fetcher(symbol))

    async def get_history(
        self,
        symbol: str,
        period: str = "max",
        interval: str = "1d",
        *,
        auto_adjust: bool = True,
    ) -> list[dict[str, Any]]:
        """Séries OHLCV. `auto_adjust=False` rend le prix RÉELLEMENT COTÉ.

        **Le défaut de yfinance rétro-ajuste les DIVIDENDES**, pas seulement
        les splits : `Close` y vaut `Adj Close`, c'est-à-dire une série
        rebasée pour qu'un réinvestissement des coupons donne une performance
        continue. C'est ce qu'il faut pour un rendement — d'où le défaut
        inchangé, que `/ticker/{symbol}/ohlcv` et `/portfolio/risk` gardent.

        Ce n'est PAS ce qu'il faut pour une valeur de portefeuille. Mesuré sur
        RIO au 2026-03-05 : clôture réelle **93,37**, clôture ajustée
        **88,88**, et le prix de transaction saisi ce jour-là vaut 93,44.
        Une courbe bâtie sur la série ajustée descend donc sous ce qui a
        réellement été payé. Effet mesuré sur le portefeuille : **117 points
        sur 123 déplacés, jusqu'à −4,77 %.**

        Le paramètre entre dans le NAMESPACE DE CACHE, pas seulement dans
        l'appel : deux séries de contenus différents sous une même clé
        serviraient l'une pour l'autre selon qui a chauffé le cache en
        premier. Le namespace historique reste inchangé pour `auto_adjust=True`
        — les entrées déjà écrites gardent leur sens.
        """

        def _fetch() -> list[dict[str, Any]]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = ticker.history(
                period=period, interval=interval, auto_adjust=auto_adjust
            )
            if df is None or df.empty:
                raise TickerNotFoundError()
            return _df_to_records(df)

        namespace = f"history_{period}_{interval}"
        if not auto_adjust:
            namespace += "_raw"
        return await self._get_or_fetch(symbol, namespace, "ohlcv_daily", _fetch)

    async def get_financials(
        self, symbol: str, period: str = "annual"
    ) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = (
                ticker.financials if period == "annual" else ticker.quarterly_financials
            )
            return _df_to_dict(df)

        namespace = f"financials_{period}"
        return await self._get_or_fetch(symbol, namespace, "fundamentals", _fetch)

    async def get_balance_sheet(
        self, symbol: str, period: str = "annual"
    ) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = (
                ticker.balance_sheet
                if period == "annual"
                else ticker.quarterly_balance_sheet
            )
            return _df_to_dict(df)

        namespace = f"balance_{period}"
        return await self._get_or_fetch(symbol, namespace, "fundamentals", _fetch)

    async def get_cashflow(
        self, symbol: str, period: str = "annual"
    ) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            df = ticker.cashflow if period == "annual" else ticker.quarterly_cashflow
            return _df_to_dict(df)

        namespace = f"cashflow_{period}"
        return await self._get_or_fetch(symbol, namespace, "fundamentals", _fetch)

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        def _fetch() -> dict[str, Any]:
            return _series_to_dict(yf.Ticker(symbol, session=self.session).dividends)

        return await self._get_or_fetch(symbol, "dividends", "fundamentals", _fetch)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        """Historique des splits, `{date stringifiée: ratio}`.

        TTL `splits` (24 h) et non `fundamentals` (7 j) : `/portfolio/summary`
        et `/portfolio/risk` s'en servent pour remettre les quantités saisies
        dans la base du prix rétro-ajusté, et un plan périmé laisse la ligne
        valorisée à `1/ratio`. La clé de cache ne change pas — les entrées déjà
        écrites gardent leur TTL de 7 jours jusqu'à expiration, puis se rangent
        sur 24 h.
        """

        def _fetch() -> dict[str, Any]:
            return _series_to_dict(yf.Ticker(symbol, session=self.session).splits)

        return await self._get_or_fetch(symbol, "splits", "splits", _fetch)

    async def get_major_holders(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).major_holders
            if df is None:
                return []
            try:
                return _df_to_records(df)
            except Exception:
                return []

        return await self._get_or_fetch(symbol, "major_holders", "fundamentals", _fetch)

    async def get_institutional_holders(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).institutional_holders
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "institutional_holders", "fundamentals", _fetch
        )

    async def get_mutualfund_holders(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).mutualfund_holders
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "mutualfund_holders", "fundamentals", _fetch
        )

    async def get_insider_transactions(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).insider_transactions
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "insider_transactions", "fundamentals", _fetch
        )

    async def get_recommendations(self, symbol: str) -> Any:
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).recommendations
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "recommendations", "fundamentals", _fetch
        )

    async def get_earnings_dates(self, symbol: str) -> Any:
        """Dates de publication. TTL `earnings_dates` (24 h), namespace `_v2`.

        Même raison que `FMPService.get_earnings_surprises` : le TTL suit la
        fréquence à laquelle une date se CONFIRME, et la clé change avec lui
        pour que les entrées de 7 jours déjà écrites ne survivent pas au
        déploiement.
        """
        def _fetch() -> Any:
            df = yf.Ticker(symbol, session=self.session).earnings_dates
            if df is None:
                return []
            return _df_to_records(df)

        return await self._get_or_fetch(
            symbol, "earnings_dates_v2", "earnings_dates", _fetch
        )

    async def get_news(self, symbol: str) -> list[dict[str, Any]]:
        def _fetch() -> list[dict[str, Any]]:
            news = yf.Ticker(symbol, session=self.session).news or []
            return list(news)

        return await self._get_or_fetch(symbol, "news", "news", _fetch)

    async def get_price_target(self, symbol: str) -> dict[str, Any]:
        """Récupère les price targets analystes depuis yfinance .info."""

        def _fetch() -> dict[str, Any]:
            ticker = yf.Ticker(symbol, session=self.session)
            info = ticker.info or {}
            return {
                "targetMeanPrice": info.get("targetMeanPrice"),
                "targetHighPrice": info.get("targetHighPrice"),
                "targetLowPrice": info.get("targetLowPrice"),
                "numberOfAnalystOpinions": info.get("numberOfAnalystOpinions"),
            }

        return await self._get_or_fetch(
            symbol, "price_target", "fundamentals", _fetch
        )

    def _sync_fetch_market_quote(self, yahoo_ticker: str) -> dict[str, Any] | None:
        """Fetch synchrone (history 5j + fast_info) pour indices/forex/commodities."""
        ticker = yf.Ticker(yahoo_ticker, session=self.session)
        df = ticker.history(period="5d")
        if df is None or df.empty:
            return None
        closes = df["Close"].dropna()
        if len(closes) == 0:
            return None
        last = float(closes.iloc[-1])
        prev = float(closes.iloc[-2]) if len(closes) >= 2 else last
        currency: str | None = None
        try:
            fi = ticker.fast_info
            if hasattr(fi, "currency"):
                currency = getattr(fi, "currency", None)
            elif hasattr(fi, "get"):
                currency = fi.get("currency")
        except Exception:
            currency = None
        return {"price": last, "prev_close": prev, "currency": currency}

    async def get_yahoo_quote(self, yahoo_ticker: str) -> dict[str, Any] | None:
        """Quote normalisée pour un ticker Yahoo (indice/forex/commodity).

        Format : {symbol, name, price, change, percent_change, currency}.
        None si yfinance n'a pas de données.
        """
        try:
            raw = await asyncio.to_thread(
                self._sync_fetch_market_quote, yahoo_ticker
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("yfinance market %s failed: %s", yahoo_ticker, e)
            return None
        if raw is None:
            return None
        change = raw["price"] - raw["prev_close"]
        pct = (
            (change / raw["prev_close"] * 100.0) if raw["prev_close"] else None
        )
        return {
            "symbol": yahoo_ticker,
            "name": yahoo_ticker,
            "price": raw["price"],
            "change": change,
            "percent_change": pct,
            "currency": raw["currency"],
        }

    def _sync_fetch_market_history(
        self, yahoo_ticker: str
    ) -> dict[str, Any] | None:
        """Fetch history(1y) + currency pour l'enrichissement marchés."""
        ticker = yf.Ticker(yahoo_ticker, session=self.session)
        df = ticker.history(period="1y")
        if df is None or df.empty:
            return None
        closes: list[tuple[str, float]] = []
        for ts, close in zip(df.index, df["Close"]):
            if close is None:
                continue
            try:
                if isinstance(close, float) and close != close:  # NaN
                    continue
                value = float(close)
            except (TypeError, ValueError):
                continue
            try:
                iso = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)
            except Exception:
                iso = str(ts)
            closes.append((iso, value))
        if not closes:
            return None
        currency: str | None = None
        try:
            fi = ticker.fast_info
            if hasattr(fi, "currency"):
                currency = getattr(fi, "currency", None)
            if currency is None and hasattr(fi, "get"):
                currency = fi.get("currency")
        except Exception:
            currency = None
        return {"closes": closes, "currency": currency}

    async def get_yahoo_quote_enriched(
        self, yahoo_ticker: str
    ) -> dict[str, Any] | None:
        """Quote enrichie : snapshot + perfs 5d/1mo/YTD + 52w + sparkline 30j."""
        try:
            raw = await asyncio.to_thread(
                self._sync_fetch_market_history, yahoo_ticker
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "yfinance enriched %s failed: %s", yahoo_ticker, e
            )
            return None
        if raw is None:
            return None
        if len(raw["closes"]) < 30:
            logger.warning(
                "yfinance %s : moins de 30 closes (%d), sparkline tronquée",
                yahoo_ticker,
                len(raw["closes"]),
            )
        return markets_enrichment.build_enriched_quote(
            yahoo_ticker, raw["closes"], raw["currency"]
        )

    async def _market_snapshot(
        self, mapping: dict[str, str]
    ) -> dict[str, dict[str, Any] | None]:
        labels = list(mapping.keys())
        results = await asyncio.gather(
            *(self.get_yahoo_quote_enriched(mapping[k]) for k in labels),
            return_exceptions=True,
        )
        out: dict[str, dict[str, Any] | None] = {}
        for label, res in zip(labels, results):
            out[label] = None if isinstance(res, Exception) else res
        return out

    async def get_indices_snapshot(self) -> dict[str, Any]:
        """Snapshot des indices mondiaux via yfinance (parallélisé)."""
        return await self._market_snapshot(self.YAHOO_INDICES)

    async def get_yfx_snapshot(self) -> dict[str, Any]:
        """Snapshot forex via yfinance."""
        return await self._market_snapshot(self.YAHOO_FOREX)

    async def get_ycommodities_snapshot(self) -> dict[str, Any]:
        """Snapshot commodities via yfinance."""
        return await self._market_snapshot(self.YAHOO_COMMODITIES)
