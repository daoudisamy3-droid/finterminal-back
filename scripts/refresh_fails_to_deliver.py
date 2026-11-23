"""Lit un an de défauts de livraison de la SEC pour les titres suivis et l'écrit (R40-1a).

Planifié (`fails_to_deliver` dans `app/services/scheduled_refresh.py`) et
lançable à la main :

    python -m scripts.refresh_fails_to_deliver                 # titres suivis
    python -m scripts.refresh_fails_to_deliver --symbols EOG   # un titre
    python -m scripts.refresh_fails_to_deliver --dry-run       # n'écrit rien
    python -m scripts.refresh_fails_to_deliver --force         # relit tout

Périmètre : la watchlist et les positions ouvertes, comme R34-1a. Tout le
marché ferait ~1,41 million de lignes par an (R40-0, C6) pour un bloc qui ne
montre que les titres suivis.

**Le jeu se remplace ENTIER, en une transaction** : les `WINDOW` derniers
fichiers listés par la page, tous lus le même jour pour les mêmes symboles.
C'est la condition du zéro cité de R40-1b — un fichier lu pour d'autres
symboles ne dit rien d'un titre ajouté depuis. Un fichier refusé (en-tête,
queue) ou injoignable : rien n'est écrit, l'ancien jeu reste et son âge monte.

**Rien de neuf, rien de relu** : si la page liste les mêmes fichiers et que
les titres suivis n'ont pas changé, seul `checked_on` avance (une lecture de
la page, ~420 Ko, au lieu de ~34 Mo).

Codes de sortie : 0 fait, 1 un fichier refusé ou injoignable (rien écrit),
2 ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT` (la SEC refuse un client sans
contact déclaré), 3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from typing import Any, Callable

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import FailsToDeliver, FailsToDeliverFile
from app.log_redaction import install_secret_redaction
from app.services.fails_to_deliver import PAGE, FailsFile, UnreadableFile, list_files, parse_file

logger = logging.getLogger("refresh_fails_to_deliver")

#: Un an : deux fichiers par mois. ≈ 10 Ko par an pour le pire titre du
#: panel (AAPL, R40-0 C5), sous le plafond de 50 000 octets fixé d'avance.
WINDOW = 24

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2
EXIT_NO_DATABASE = 3

NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, OSError)


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


# --- lecture SEC, injectée dans `run` pour que les tests la jouent -------------


def sec_get(url: str) -> bytes:
    """Les octets d'une adresse SEC ; une relecture sur erreur réseau, puis l'erreur."""
    req = urllib.request.Request(url, headers={"User-Agent": _identity() or "", "Accept-Encoding": "identity"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError:
            raise
        except NETWORK_ERRORS:
            # Le DNS du poste tombe par moments (doctrine, 2026-11-22) : une relecture.
            if attempt == 2:
                raise
            time.sleep(5)
    raise AssertionError("inatteignable")


# --- périmètre ----------------------------------------------------------------


async def tracked_symbols(session_factory: Any) -> list[str]:
    """La watchlist et les positions ouvertes : le périmètre de R34-1a."""
    from scripts.refresh_presented_statements import tracked_symbols as tracked

    return await tracked(session_factory)


# --- écriture -----------------------------------------------------------------


async def _stored(session_factory: Any) -> tuple[list[str], list[str] | None]:
    """Les périodes du jeu en base, et les symboles pour lesquels elles ont été lues."""
    async with session_factory() as session:
        files = list((await session.execute(
            select(FailsToDeliverFile).order_by(FailsToDeliverFile.period)
        )).scalars())
    if not files:
        return [], None
    return [f.period for f in files], json.loads(files[0].symbols)


async def _touch(session_factory: Any, today: date) -> None:
    async with session_factory() as session:
        for f in (await session.execute(select(FailsToDeliverFile))).scalars():
            f.checked_on = today
        await session.commit()


async def persist(
    session_factory: Any,
    files: list[tuple[str, FailsFile]],
    symbols: list[str],
    *,
    today: date,
) -> int:
    """Remplace tout le jeu en une transaction. Rend le nombre de lignes écrites."""
    rows = [r for _, f in files for r in f.rows]
    async with session_factory() as session:
        await session.execute(delete(FailsToDeliver))
        await session.execute(delete(FailsToDeliverFile))
        for url, f in files:
            session.add(FailsToDeliverFile(
                period=f.period, url=url, checked_on=today, read_on=today,
                rows_total=f.rows_total, trailer_quantity=f.trailer_quantity,
                settlement_dates=json.dumps(f.settlement_dates, separators=(",", ":")),
                symbols=json.dumps(symbols, separators=(",", ":")),
            ))
            for r in f.rows:
                session.add(FailsToDeliver(
                    symbol=r["symbol"], settlement_date=date.fromisoformat(r["settlement_date"]),
                    cusip=r["cusip"], quantity=r["quantity"], price=r["price"],
                    description=r["description"], period=f.period,
                ))
        await session.commit()
    return len(rows)


async def run(
    *,
    session_factory: Any,
    symbols: list[str],
    get: Callable[[str], bytes],
    today: date,
    dry_run: bool,
    force: bool,
) -> int:
    """Une exécution complète. La lecture SEC est injectée."""
    try:
        return await _run(session_factory=session_factory, symbols=symbols, get=get,
                          today=today, dry_run=dry_run, force=force)
    except SQLAlchemyError as exc:
        # Le cas le plus probable est un schéma non encore déployé : les tables
        # naissent au `create_all` du démarrage de l'app.
        logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
        return EXIT_NO_DATABASE


async def _run(
    *,
    session_factory: Any,
    symbols: list[str],
    get: Callable[[str], bytes],
    today: date,
    dry_run: bool,
    force: bool,
) -> int:
    symbols = sorted(set(symbols))
    try:
        page = await asyncio.to_thread(get, PAGE)
    except Exception as exc:  # noqa: BLE001 - l'échec est nommé, rien n'est écrit
        _write(f"FTD | ECHEC | page : {type(exc).__name__}")
        return EXIT_FAILED
    listed = list_files(page.decode("utf-8", "replace"))
    window = list(listed)[-WINDOW:]
    if len(window) < WINDOW:
        _write(f"FTD | ECHEC | la page ne liste que {len(listed)} fichiers")
        return EXIT_FAILED

    if session_factory is not None and not force:
        periods, stored_symbols = await _stored(session_factory)
        if periods == window and stored_symbols == symbols:
            if not dry_run:
                await _touch(session_factory, today)
            _write(f"FTD | INCHANGE | {window[0]} a {window[-1]}, {len(symbols)} titres")
            return EXIT_OK

    wanted = set(symbols)
    files: list[tuple[str, FailsFile]] = []
    for period in window:
        url = listed[period]
        try:
            blob = await asyncio.to_thread(get, url)
            f = parse_file(period, blob, wanted)
        except UnreadableFile as exc:
            _write(f"FTD {period} | REFUSE | {exc}")
            return EXIT_FAILED
        except Exception as exc:  # noqa: BLE001
            _write(f"FTD {period} | ECHEC | {type(exc).__name__}")
            return EXIT_FAILED
        _write(f"FTD {period} | {f.rows_total} lignes | {len(f.settlement_dates)} dates | "
               f"{len(f.rows)} gardees")
        files.append((url, f))

    rows = [r for _, f in files for r in f.rows]
    cusips: dict[str, set[str]] = {}
    for r in rows:
        cusips.setdefault(r["symbol"], set()).add(r["cusip"])
    for sym in symbols:
        _write(f"FTD {sym} | {sum(1 for r in rows if r['symbol'] == sym)} lignes | "
               f"CUSIP {','.join(sorted(cusips.get(sym, ()))) or '-'}")
    if dry_run:
        _write(f"FTD | DRY-RUN | {len(rows)} lignes, rien d'ecrit")
        return EXIT_OK
    written = await persist(session_factory, files, symbols, today=today)
    _write(f"FTD | {window[0]} a {window[-1]} | {len(symbols)} titres | {written} lignes ecrites")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Lit un an de défauts de livraison de la SEC pour les titres suivis et l'écrit."
    )
    parser.add_argument("--symbols", help="liste séparée par des virgules ; défaut : titres suivis")
    parser.add_argument("--dry-run", action="store_true", help="lit et contrôle, n'écrit rien")
    parser.add_argument("--force", action="store_true", help="relit même si rien n'a changé")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    install_secret_redaction()

    if not _identity():
        logger.error("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien lu")
        return EXIT_CONFIG

    factory = db_module.AsyncSessionLocal
    if factory is None and not (args.dry_run and args.symbols):
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE

    async def _go() -> int:
        if args.symbols:
            symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
        else:
            try:
                symbols = await tracked_symbols(factory)
            except Exception as exc:  # noqa: BLE001
                logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
                return EXIT_NO_DATABASE
        return await run(
            session_factory=factory,
            symbols=symbols,
            get=sec_get,
            today=datetime.now(timezone.utc).date(),
            dry_run=args.dry_run,
            force=args.force,
        )

    return asyncio.run(_go())


if __name__ == "__main__":
    raise SystemExit(main())
