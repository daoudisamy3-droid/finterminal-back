"""Capture quotidienne des multiples de valorisation et de la volatilité implicite.

P26, priorité 1 (R132). Sans IA, sans clé :

    python -m scripts.refresh_capture_multiples                    # aujourd'hui
    python -m scripts.refresh_capture_multiples --date 2026-12-28  # rattrapage
    python -m scripts.refresh_capture_multiples --symbols EOG,RIO --dry-run
    python -m scripts.refresh_capture_multiples --skip-options     # ratios seuls

Planifié par `scheduled_refresh --job valuation_multiples` (cron proposé
`40 22 * * 1-5`).

**Périmètre** : les positions OUVERTES puis les titres suivis, lus en LECTURE
seule par les fonctions de `snapshot_estimates` (mêmes règles : positions
recalculées depuis les transactions, versements écartés, doublons de cotation
`AIXA`/`AIXA.DE` évités). Aucun montant n'est lu ni journalisé : seuls les
symboles sortent de la table des transactions.

**Aucun fournisseur n'est rappelé autrement que par les routes** :
`YFinanceService.get_quote_snapshot` est la lecture de `/ratios`,
`RiskService.compute_implied_volatility` celle de `/implied-volatility`.

Garanties :
- UPSERT sur (jour, symbole, champ, échéance) : rejouable sans doublon, aucune
  suppression ;
- une lecture en échec écrit ses champs à `null` avec la cause ;
- tout est écrit dans UNE transaction.

Codes de sortie : 0 fait ; 1 au moins un titre sans AUCUNE valeur lue (la
capture est écrite quand même) ; 2 base absente.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, date, datetime
from typing import Any

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db.database import engine
from app.db.models import ValuationMultiplesCapture
from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.log_redaction import install_secret_redaction
from app.services.multiples_capture import (
    REASON_UNKNOWN_SYMBOL,
    failure_rows,
    rows_from_implied_volatility,
    rows_from_quote,
)
from app.services.ticker_mapping import resolve_quote_ticker

logger = logging.getLogger("refresh_capture_multiples")

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_NO_DB = 2

KEY = ["capture_date", "symbol", "field", "expiration"]

QuoteFetch = Callable[[str], Awaitable[dict[str, Any]]]
IvFetch = Callable[[str], Awaitable[dict[str, Any]]]


async def scope_symbols() -> list[str]:
    """Positions ouvertes puis titres suivis — LECTURE seule, sans montant."""
    from app.services.estimates_snapshot import capture_symbols
    from scripts.snapshot_estimates import (
        CASH_TICKER,
        portfolio_symbols,
        watchlist_symbols,
    )

    held = await portfolio_symbols()
    return capture_symbols(held, await watchlist_symbols(), cash_ticker=CASH_TICKER)


async def capture(
    symbols: list[str],
    *,
    capture_day: date,
    quote_fetch: QuoteFetch,
    iv_fetch: IvFetch | None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Un passage complet, sans écriture. Rend (lignes, compte-rendu)."""
    rows: list[dict[str, Any]] = []
    report: dict[str, Any] = {
        "capture_date": capture_day.isoformat(),
        "symbols": len(symbols),
        "rows": 0,
        "values": 0,
        "quote_failed": [],
        "options_failed": [],
        "without_any_value": [],
    }
    for symbol in symbols:
        quote_symbol = resolve_quote_ticker(symbol)
        symbol_rows: list[dict[str, Any]] = []

        fetched_at = clock()
        try:
            info = await quote_fetch(quote_symbol)
        except Exception as exc:  # noqa: BLE001 — toute panne devient une ligne nommée
            logger.warning("cotation %s : %s", quote_symbol, type(exc).__name__)
            report["quote_failed"].append(symbol)
            symbol_rows += failure_rows(
                symbol, quote_symbol, f"source_error: {type(exc).__name__}",
                capture_date=capture_day, fetched_at=fetched_at, family="quote",
            )
        else:
            symbol_rows += rows_from_quote(
                symbol, quote_symbol, info,
                capture_date=capture_day, fetched_at=fetched_at,
            )

        if iv_fetch is not None:
            fetched_at = clock()
            try:
                payload = await iv_fetch(symbol)
            except TickerNotFoundError:
                report["options_failed"].append(symbol)
                symbol_rows += failure_rows(
                    symbol, quote_symbol, REASON_UNKNOWN_SYMBOL,
                    capture_date=capture_day, fetched_at=fetched_at, family="options",
                )
            except (SourceUnavailableError, Exception) as exc:  # noqa: BLE001
                logger.warning("options %s : %s", quote_symbol, type(exc).__name__)
                report["options_failed"].append(symbol)
                symbol_rows += failure_rows(
                    symbol, quote_symbol, f"source_error: {type(exc).__name__}",
                    capture_date=capture_day, fetched_at=fetched_at, family="options",
                )
            else:
                symbol_rows += rows_from_implied_volatility(
                    symbol, payload, capture_date=capture_day, fetched_at=fetched_at
                )

        values = sum(1 for r in symbol_rows if r["value"] is not None)
        if values == 0:
            report["without_any_value"].append(symbol)
        report["values"] += values
        rows += symbol_rows
    report["rows"] = len(rows)
    return rows, report


def _upsert(rows: list[dict[str, Any]], dialect: str) -> Any:
    """UPSERT idempotent ; Postgres en production, SQLite en test."""
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        from sqlalchemy.dialects.postgresql import insert
    statement = insert(ValuationMultiplesCapture).values(rows)
    updatable = {
        c.name: statement.excluded[c.name]
        for c in ValuationMultiplesCapture.__table__.columns
        if c.name not in KEY
    }
    return statement.on_conflict_do_update(index_elements=KEY, set_=updatable)


async def write_rows(rows: list[dict[str, Any]], session_factory: Any = None) -> None:
    """UNE transaction, par tranches (plafond de paramètres des pilotes)."""
    if session_factory is None:
        from app.db.database import AsyncSessionLocal as session_factory
    if session_factory is None:
        raise RuntimeError("DATABASE_URL absente")
    async with session_factory() as session:
        dialect = session.get_bind().dialect.name
        async with session.begin():
            for start in range(0, len(rows), 500):
                await session.execute(_upsert(rows[start : start + 500], dialect))


async def run(
    *, capture_day: date, symbols: list[str] | None, skip_options: bool, dry_run: bool
) -> tuple[int, dict[str, Any]]:
    from app.cache import Cache
    from app.services.ecb import EcbClient
    from app.services.risk import RiskService
    from app.services.yfinance_service import YFinanceService

    if engine is None and not dry_run:
        return EXIT_NO_DB, {"error": "DATABASE_URL absente"}

    targets = symbols if symbols is not None else await scope_symbols()
    cache = Cache()
    await cache.connect()
    yfsvc = YFinanceService(cache=cache)
    ecb = EcbClient(cache=cache)
    risk = RiskService(cache=cache, yfinance=yfsvc, ecb=ecb)
    started = time.perf_counter()
    try:
        rows, report = await capture(
            targets,
            capture_day=capture_day,
            quote_fetch=yfsvc.get_quote_snapshot,
            iv_fetch=None if skip_options else risk.compute_implied_volatility,
        )
    finally:
        for client in (ecb, yfsvc):
            close = getattr(client, "close", None)
            if close is not None:
                await close()
        await cache.close()
    report["seconds"] = round(time.perf_counter() - started, 2)

    if dry_run:
        report["written"] = False
    else:
        await write_rows(rows)
        report["written"] = True
    code = EXIT_PARTIAL if report["without_any_value"] else EXIT_OK
    return code, report


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", type=date.fromisoformat, default=None)
    parser.add_argument("--symbols", default=None, help="liste séparée par des virgules")
    parser.add_argument("--skip-options", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="n'écrit rien")
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    install_secret_redaction()
    symbols = (
        [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
        if args.symbols
        else None
    )
    code, report = asyncio.run(
        run(
            capture_day=args.date or datetime.now(UTC).date(),
            symbols=symbols,
            skip_options=args.skip_options,
            dry_run=args.dry_run,
        )
    )
    if code == EXIT_NO_DB:
        logger.error("ÉCHEC : DATABASE_URL absente")
        return code
    logger.info(
        "capture multiples %s : %d titres, %d lignes, %d valeurs, %.1f s | "
        "cotation en échec %s | options en échec %s | sans valeur %s | écrit=%s",
        report["capture_date"], report["symbols"], report["rows"], report["values"],
        report["seconds"], report["quote_failed"], report["options_failed"],
        report["without_any_value"], report["written"],
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
