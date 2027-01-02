"""Garde chaque soir la clôture de chaque contrat à terme daté des 21 matières (R171, lot P22).

Seconde étape du job `valuation_multiples` (`app/services/scheduled_refresh.py`,
22:40 UTC du lundi au vendredi), lançable à la main :

    python -m scripts.refresh_futures_curve              # lit et écrit
    python -m scripts.refresh_futures_curve --dry-run    # lit et compte, n'écrit rien

Pour chaque matière de `app/services/futures_curve.py`, les symboles datés du
mois passé à 24 mois, sur les seuls codes de mois qui cotaient au relevé de
R160 ; chacun en UNE requête d'historique brut (`1mo`, prix cotés), une à la
fois. Un symbole que Yahoo ne connaît pas est « non coté », pas une erreur.

**Ajout ou remplacement, jamais de suppression**, sur (séance, contrat) : les
cinq séances relues rattrapent un soir manqué. Yahoo ne garde pas les contrats
échus (R160), donc rien de ce qui est écrit ici ne se relit ailleurs.

Codes de sortie : 0 écrit ; 1 au moins une matière sans AUCUNE clôture lue (ce
qui a été lu est écrit quand même) ; 2 usage invalide ; 3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Any

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import FuturesCurveClose
from app.exceptions import TickerNotFoundError
from app.log_redaction import install_secret_redaction
from app.services import futures_curve as fc

logger = logging.getLogger("refresh_futures_curve")

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

KEY = ["session_date", "contract"]
#: Une requête Yahoo à la fois, une demi-seconde entre deux (R160 en prenait
#: une seconde sur 651 sondes sans refus).
PAUSE_SECONDS = 0.5
RETRY_SECONDS = 5.0

HistoryFetch = Callable[[str], Awaitable[list[dict[str, Any]]]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def capture(fetch: HistoryFetch, *, today: date) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Un passage complet, sans écriture. Rend (lignes, compte-rendu)."""
    rows: dict[tuple[date, str], dict[str, Any]] = {}
    report: dict[str, Any] = {
        "captured_on": today.isoformat(),
        "probed": 0,
        "not_listed": 0,
        "source_errors": [],
        "contracts_with_close": {},
        "without_any_close": [],
    }
    for key in fc.COMMODITIES:
        quoted = 0
        for contract in fc.contracts_for(key, today):
            report["probed"] += 1
            try:
                records = await fetch(contract.symbol)
            except TickerNotFoundError:
                report["not_listed"] += 1
                continue
            except Exception as exc:  # noqa: BLE001 — nommée dans le compte-rendu
                logger.warning("courbe %s : %s", contract.symbol, type(exc).__name__)
                report["source_errors"].append(f"{contract.symbol}: {type(exc).__name__}")
                continue
            fresh = fc.rows_from_history(contract, records, captured_on=today)
            if fresh:
                quoted += 1
            for r in fresh:
                rows[(r["session_date"], r["contract"])] = r
        report["contracts_with_close"][key] = quoted
        if quoted == 0:
            report["without_any_close"].append(key)
    return list(rows.values()), report


def _upsert(rows: list[dict[str, Any]], dialect: str) -> Any:
    """UPSERT idempotent ; Postgres en production, SQLite en test."""
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        from sqlalchemy.dialects.postgresql import insert
    statement = insert(FuturesCurveClose).values(rows)
    updatable = {
        c.name: statement.excluded[c.name]
        for c in FuturesCurveClose.__table__.columns
        if c.name not in KEY
    }
    return statement.on_conflict_do_update(index_elements=KEY, set_=updatable)


async def write_rows(session_factory: Any, rows: list[dict[str, Any]]) -> None:
    """UNE transaction, par tranches (plafond de paramètres des pilotes)."""
    async with session_factory() as session:
        dialect = session.get_bind().dialect.name
        async with session.begin():
            for start in range(0, len(rows), 500):
                await session.execute(_upsert(rows[start : start + 500], dialect))


def _read_bars(symbol: str) -> list[dict[str, Any]]:
    """Les barres BRUTES d'un contrat : une requête, aucune retouche.

    PAS `YFinanceService.get_history` : mesuré le 2027-01-02, il relit chaque
    symbole en `5d`, `3mo`, `1y` et sa cotation (contrôles d'amputation et de
    clôture manquante), 603 s pour 340 symboles, et complète une clôture absente
    depuis la cotation — une courbe ne garde que des clôtures de séance.
    """
    import yfinance as yf

    df = yf.Ticker(symbol).history(period=fc.HISTORY_PERIOD, interval="1d", auto_adjust=False)
    if df is None or df.empty:
        raise TickerNotFoundError()
    return [{"Date": ts.isoformat(), "Close": c} for ts, c in zip(df.index, df["Close"])]


async def _yahoo_fetch(symbol: str) -> list[dict[str, Any]]:
    try:
        return await asyncio.to_thread(_read_bars, symbol)
    except TickerNotFoundError:
        raise
    except Exception:  # noqa: BLE001 — une reprise, puis l'erreur est nommée par `capture`
        await asyncio.sleep(RETRY_SECONDS)
        return await asyncio.to_thread(_read_bars, symbol)
    finally:
        await asyncio.sleep(PAUSE_SECONDS)


async def _yahoo_run(today: date) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return await capture(_yahoo_fetch, today=today)


async def run(
    *,
    session_factory: Any,
    today: date,
    dry_run: bool,
    read: Callable[[date], Awaitable[tuple[list[dict[str, Any]], dict[str, Any]]]] = _yahoo_run,
) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    started = time.perf_counter()
    rows, report = await read(today)
    sessions = sorted({r["session_date"] for r in rows})
    _write(
        f"courbe des échéances {today.isoformat()}" + (" (DRY-RUN)" if dry_run else "")
        + f" | {report['probed']} symboles sondés, {report['not_listed']} non cotés,"
        + f" {len(report['source_errors'])} en erreur, {len(rows)} clôtures"
        + f" sur {len(sessions)} séances ({sessions[0] if sessions else '-'} au {sessions[-1] if sessions else '-'}),"
        + f" {time.perf_counter() - started:.1f} s"
    )
    _write("  contrats cotés par matière : " + ", ".join(
        f"{k} {n}" for k, n in report["contracts_with_close"].items()
    ))
    if report["source_errors"]:
        _write("  en erreur : " + ", ".join(report["source_errors"]))
    if report["without_any_close"]:
        logger.error("matières sans aucune clôture : %s", report["without_any_close"])
    if not dry_run and rows:
        try:
            await write_rows(session_factory, rows)
        except Exception as exc:  # noqa: BLE001
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return EXIT_NO_DATABASE
    return EXIT_PARTIAL if report["without_any_close"] else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Garde la clôture de chaque contrat à terme daté.")
    parser.add_argument("--dry-run", action="store_true", help="lit, n'écrit rien.")
    parser.add_argument("--today", help="jour de la capture (ISO). Défaut : aujourd'hui UTC.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    install_secret_redaction()

    today = datetime.now(UTC).date()
    if args.today:
        try:
            today = date.fromisoformat(args.today)
        except ValueError:
            logger.error("--today illisible : %s", args.today)
            return EXIT_USAGE
    return asyncio.run(run(session_factory=db_module.AsyncSessionLocal, today=today, dry_run=args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
