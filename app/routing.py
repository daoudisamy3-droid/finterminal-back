"""Logique de routing entre sources de données.

Détermine si un ticker est US ou international, et fournit la liste
ordonnée des sources à essayer pour chaque famille de données.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Awaitable, Callable

from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)

logger = logging.getLogger(__name__)

_US_TICKER_RE = re.compile(r"^[A-Z]{1,5}$")

_US_ROUTING: dict[str, list[str]] = {
    "profile": ["fmp", "yfinance"],
    "quote": ["fmp", "yfinance"],
    "ohlcv": ["fmp", "yfinance"],
    "fundamentals": ["fmp", "yfinance"],
    "fundamentals_long": ["edgar", "fmp"],
    # Scores de qualité : EDGAR seul. Le repli FMP de `fundamentals_long` sert
    # un compte de résultat à une autre forme, que les scores ne lisent pas.
    "quality": ["edgar"],
    "ratios": ["fmp", "yfinance"],
    # `analyst_estimates` : FMP, puis yfinance — et ce yfinance-là n'est PAS
    # celui qui a été retiré. L'ancien repli servait `.recommendations`, un
    # COMPTAGE D'AVIS, sous une famille qui promet des PRÉVISIONS DE CHIFFRES ;
    # le comptage vit désormais dans `recommendations`. Le repli actuel sert
    # `earnings_estimate` + `revenue_estimate` : la MÊME donnée que FMP
    # (fourchettes d'EPS et de CA par exercice), traduite vers la forme FMP
    # par `normalize.yfinance_estimates_to_fmp`. Mesuré le 2026-09-16 : FMP
    # refuse les quatre lignes du portefeuille, yfinance les sert toutes.
    "analyst_estimates": ["fmp", "yfinance"],
    # `recommendations` : yfinance PRIMAIRE, et l'ordre vient d'une mesure.
    # yfinance couvre AAPL, EOG et RIO avec ses 4 périodes natives ; FMP
    # `grades-consensus` ne couvre qu'AAPL (EOG et RIO rendent []) et n'a
    # qu'une seule période. La source la plus riche et la mieux couverte passe
    # devant — c'est l'inverse de l'ordre habituel, et c'est mesuré.
    "recommendations": ["yfinance", "fmp"],
    "insiders": ["edgar", "fmp", "yfinance"],
    "holders": ["fmp", "yfinance"],
    "dividends_splits": ["fmp", "yfinance"],
    "earnings_calendar": ["fmp", "yfinance"],
    "news": ["fmp", "yfinance"],
    "filings": ["edgar"],
    # Alertes de dépôt : EDGAR seul, et il n'y a pas de repli possible. Elles
    # se lisent dans l'index `submissions` de la SEC ; aucune autre source ne
    # publie la colonne `items` d'un 8-K.
    "filing_alerts": ["edgar"],
    "ownership_filings": ["edgar"],
    "governance": ["edgar"],
    "price_target": ["fmp", "yfinance"],
}

_INTL_ROUTING: dict[str, list[str]] = {
    "profile": ["yfinance"],
    "quote": ["yfinance"],
    "ohlcv": ["yfinance"],
    "fundamentals": ["yfinance"],
    "fundamentals_long": [],
    "quality": [],
    "ratios": ["yfinance"],
    # yfinance seul hors US. Ce commentaire disait « yfinance n'en publie tout
    # simplement pas » : c'était vrai de l'accesseur alors branché
    # (`.recommendations`), faux de la source. Mesuré le 2026-09-16 : AIXA.DE
    # sert `0y`/`+1y` à 15 analystes sur l'EPS, RIO.L à 19. FMP ne publie rien
    # hors US, d'où son absence ici.
    "analyst_estimates": ["yfinance"],
    "recommendations": ["yfinance"],
    "insiders": [],
    "holders": [],
    "dividends_splits": ["yfinance"],
    "earnings_calendar": ["yfinance"],
    "news": ["yfinance"],
    "filings": [],
    "filing_alerts": [],
    "ownership_filings": [],
    "governance": [],
    "price_target": ["yfinance"],
}


def is_us_ticker(symbol: str) -> bool:
    """True si le symbole est un ticker US classique (1 à 5 lettres majuscules).

    Les tickers contenant un point (ex: AIXA.DE, BRK.B) sont considérés
    non-US dans cette version du MVP.
    """
    if not symbol:
        return False
    return bool(_US_TICKER_RE.match(symbol.upper()))


def get_data_sources(symbol: str) -> dict[str, list[str]]:
    """Retourne le plan de routing par famille de données pour ce ticker."""
    if is_us_ticker(symbol):
        return {k: list(v) for k, v in _US_ROUTING.items()}
    return {k: list(v) for k, v in _INTL_ROUTING.items()}


FetchFunc = Callable[[str], Awaitable[Any]] | None


async def try_sources(
    symbol: str,
    data_family: str,
    fetch_funcs: dict[str, FetchFunc],
) -> dict[str, Any]:
    """Essaie les sources dans l'ordre du routing pour cette famille.

    Retourne {"source", "data", "symbol", "family"} dès qu'une source répond.
    Lève TickerNotFoundError si au moins une source l'a remonté et que
    toutes ont échoué. Lève SourceUnavailableError sinon.
    """
    plan = get_data_sources(symbol).get(data_family, [])
    if not plan:
        raise SourceUnavailableError(
            "none", f"Aucune source disponible pour {data_family} sur ce ticker"
        )

    saw_not_found = False
    errors: list[str] = []

    for source in plan:
        func = fetch_funcs.get(source)
        if func is None:
            logger.info("Source %s non câblée pour %s/%s", source, symbol, data_family)
            continue
        try:
            result = await func(symbol)
            return {
                "source": source,
                "data": result,
                "symbol": symbol,
                "family": data_family,
            }
        except TickerNotFoundError:
            logger.info("%s : ticker %s introuvable", source, symbol)
            saw_not_found = True
            errors.append(f"{source}: ticker introuvable")
            continue
        except RateLimitError as e:
            logger.info("%s : rate limit (%s)", source, e)
            errors.append(f"{source}: rate limit")
            continue
        except SourceUnavailableError as e:
            logger.warning(
                "%s indisponible : %s", source, e.reason, exc_info=True
            )
            errors.append(f"{source}: {e.reason}")
            continue
        except DataIncompleteError:
            logger.info("%s : données incomplètes pour %s", source, symbol)
            errors.append(f"{source}: données incomplètes")
            continue

    if saw_not_found:
        raise TickerNotFoundError()
    raise SourceUnavailableError(
        "all", " | ".join(errors) if errors else "Toutes les sources ont échoué"
    )


ChainSource = tuple[str, Callable[[], Awaitable[Any]]]


async def try_sources_chain(
    sources: list[ChainSource], symbol: str | None = None
) -> tuple[str, Any]:
    """Essaie une liste ORDONNÉE de sources, retourne (nom, data) au 1er succès.

    Chaque source est un tuple (nom, callable async sans argument). Un succès =
    résultat non None. Si une source lève ou renvoie None, on passe à la suivante.
    Si toutes échouent, retourne ("none", None) — jamais d'exception remontée.
    Chaque tentative est loggée en INFO (source, timing ms, succès/échec).
    """
    for name, fetch in sources:
        started = time.monotonic()
        try:
            result = await fetch()
        except (TickerNotFoundError, RateLimitError, SourceUnavailableError, DataIncompleteError) as e:
            elapsed = (time.monotonic() - started) * 1000
            logger.info(
                "routing %s/%s échec en %.0fms : %s", name, symbol, elapsed, e
            )
            continue
        except Exception as e:  # noqa: BLE001
            elapsed = (time.monotonic() - started) * 1000
            logger.warning(
                "routing %s/%s erreur inattendue en %.0fms : %s",
                name,
                symbol,
                elapsed,
                e,
            )
            continue

        elapsed = (time.monotonic() - started) * 1000
        if result is not None:
            logger.info(
                "routing %s/%s succès en %.0fms", name, symbol, elapsed
            )
            return name, result
        logger.info(
            "routing %s/%s vide en %.0fms, fallback", name, symbol, elapsed
        )

    logger.info("routing %s : toutes les sources ont échoué", symbol)
    return "none", None
