"""Charge le panel FAOSTAT de production des quinze produits en base (R154, R163, lot P22).

Quatrième étape du job quotidien `bis` (`app/services/scheduled_refresh.py`),
lançable à la main :

    python -m scripts.refresh_faostat_production              # vérifie, et charge si l'archive a changé
    python -m scripts.refresh_faostat_production --dry-run    # télécharge et compte, n'écrit rien
    python -m scripts.refresh_faostat_production --force      # recharge même si l'ETag n'a pas bougé

**Un `HEAD` par passage, le téléchargement seulement quand l'archive a
changé.** L'archive pèse 34,5 Mo (2026-12-31) et la FAO la republie quelques
fois par an (`DateUpdate` du catalogue de la FAO : 2026-12-31 ; R108 l'avait
lue en novembre à 33,9 Mo). Son `ETag` est gardé en base : inchangé, seul le
`checked_on` avance, et c'est lui que `/health` lit. Exception : un panel
stocké sous une autre liste de produits que `fs.PANEL` se recharge (R163).

**Le panel est remplacé en entier, en une transaction** : le classement des dix
premiers pays change avec la dernière année du fichier, donc un pays peut
entrer ou sortir. Archive refusée, illisible, d'une autre forme, ou panel sous
le plancher → rien n'est écrit, le `checked_on` d'avant reste, sortie 1.

Codes de sortie : 0 vérifié ou écrit, 1 archive en échec, 2 usage invalide,
3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import sys
import tempfile
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, insert, select, update

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import FaostatProduction, FaostatProductionFile
from app.log_redaction import install_secret_redaction
from app.services import faostat_production as fs

logger = logging.getLogger("refresh_faostat_production")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

#: 10 218 lignes sur quinze produits, mesurées le 2027-01-02 (R163 ; 5 533 sur
#: les huit de R153) ; au-dessous de 9 000, le panel est tenu pour tronqué.
MIN_PANEL_ROWS = 9000
_BATCH = 1000

Head = Callable[[], Awaitable["fs.Head | Exception"]]
Fetch = Callable[[Path], Awaitable["int | Exception"]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def head_from_faostat() -> fs.Head | Exception:
    client = fs.FaostatClient()
    try:
        return await client.head()
    except Exception as exc:  # noqa: BLE001 — rendu à `run`, qui le nomme
        return exc
    finally:
        await client.close()


async def fetch_from_faostat(dest: Path) -> int | Exception:
    client = fs.FaostatClient()
    try:
        return await client.download(dest)
    except Exception as exc:  # noqa: BLE001 — rendu à `run`, qui le nomme
        return exc
    finally:
        await client.close()


async def _stored(session_factory: Any) -> tuple[FaostatProductionFile | None, int, set[str]]:
    async with session_factory() as session:
        row = await session.get(FaostatProductionFile, fs.DATASET)
        n = (await session.execute(select(func.count()).select_from(FaostatProduction))).scalar_one()
        crops = set((await session.execute(select(FaostatProduction.crop).distinct())).scalars())
        return row, n, crops


async def _touch(session_factory: Any, today: date) -> None:
    async with session_factory() as session:
        await session.execute(
            update(FaostatProductionFile)
            .where(FaostatProductionFile.dataset == fs.DATASET)
            .values(checked_on=today)
        )
        await session.commit()


async def persist(session_factory: Any, panel: fs.Panel, head: fs.Head, *, size: int, today: date) -> None:
    """Remplace le panel et l'en-tête en UNE transaction."""
    meta = {
        "url": fs.URL,
        "etag": head.etag,
        "last_modified": head.last_modified,
        "archive_bytes": size,
        "rows_read": panel.rows_read,
        "first_year": panel.first_year,
        "last_year": panel.last_year,
        "flags": json.dumps(panel.flags, ensure_ascii=False, separators=(",", ":")),
        "loaded_on": today,
        "checked_on": today,
    }
    rows = [
        {"crop": r.crop, "area_code": r.area_code, "year": r.year, "area": r.area,
         "tonnes": r.tonnes, "flag": r.flag}
        for r in panel.rows
    ]
    async with session_factory() as session:
        await session.execute(delete(FaostatProduction))
        for i in range(0, len(rows), _BATCH):
            await session.execute(insert(FaostatProduction), rows[i:i + _BATCH])
        if await session.get(FaostatProductionFile, fs.DATASET) is None:
            await session.execute(insert(FaostatProductionFile).values(dataset=fs.DATASET, **meta))
        else:
            await session.execute(
                update(FaostatProductionFile).where(FaostatProductionFile.dataset == fs.DATASET).values(**meta)
            )
        await session.commit()


async def run(
    *,
    session_factory: Any,
    head: Head,
    fetch: Fetch,
    today: date,
    dry_run: bool,
    force: bool = False,
    parse: Callable[[Path], fs.Panel] = fs.parse_archive,
) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    h = await head()
    if isinstance(h, Exception) or h is None:
        logger.error("FAOSTAT | HEAD REFUSÉ OU INJOIGNABLE | %s: %s", type(h).__name__, h)
        return EXIT_FAILED
    if session_factory is not None and not dry_run and not force:
        try:
            stored, n, crops = await _stored(session_factory)
        except Exception as exc:  # noqa: BLE001
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return EXIT_NO_DATABASE
        # Un panel chargé sous une autre liste de produits (les huit de R154 avant
        # R163) se recharge même à ETag égal : sinon les produits ajoutés
        # attendraient la prochaine republication de la FAO, des mois.
        if stored is not None and n and h.etag is not None and stored.etag == h.etag and crops == set(fs.PANEL):
            await _touch(session_factory, today)
            _write(f"FAOSTAT {today.isoformat()} | archive inchangée (ETag identique, "
                   f"Last-Modified {h.last_modified}), {n} lignes gardées, années {stored.first_year}-{stored.last_year}")
            return EXIT_OK
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "faostat.zip"
        size = await fetch(path)
        if isinstance(size, Exception):
            logger.error("FAOSTAT | TÉLÉCHARGEMENT EN ÉCHEC | %s: %s", type(size).__name__, size)
            return EXIT_FAILED
        try:
            panel = await asyncio.to_thread(parse, path)
        except fs.FaostatFormatError as exc:
            logger.error("FAOSTAT | ARCHIVE D'UNE AUTRE FORME | %s", exc)
            return EXIT_FAILED
    if len(panel.rows) < MIN_PANEL_ROWS:
        logger.error("FAOSTAT | TRONQUÉ | %d lignes < plancher %d", len(panel.rows), MIN_PANEL_ROWS)
        return EXIT_FAILED
    _write(
        f"FAOSTAT {today.isoformat()}" + (" (DRY-RUN)" if dry_run else "")
        + f" | {size} octets, {panel.rows_read} lignes lues, {panel.first_year}-{panel.last_year},"
        f" panel de {len(panel.rows)} lignes"
    )
    if not dry_run:
        try:
            await persist(session_factory, panel, h, size=size, today=today)
        except Exception as exc:  # noqa: BLE001
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return EXIT_NO_DATABASE
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Charge le panel FAOSTAT de production.")
    parser.add_argument("--dry-run", action="store_true", help="télécharge et compte, n'écrit rien.")
    parser.add_argument("--force", action="store_true", help="recharge même si l'ETag n'a pas changé.")
    parser.add_argument("--today", help="jour de vérification (ISO). Défaut : aujourd'hui UTC.")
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
    return asyncio.run(run(
        session_factory=db_module.AsyncSessionLocal, head=head_from_faostat, fetch=fetch_from_faostat,
        today=today, dry_run=args.dry_run, force=args.force,
    ))


if __name__ == "__main__":
    raise SystemExit(main())
