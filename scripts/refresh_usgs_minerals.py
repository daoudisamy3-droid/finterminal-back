"""Charge la production et les réserves des métaux par pays de l'USGS en base (R162, lot P22).

Troisième étape du job `worldbank_wdi` (`app/services/scheduled_refresh.py`),
lançable à la main :

    python -m scripts.refresh_usgs_minerals              # lit et écrit
    python -m scripts.refresh_usgs_minerals --dry-run    # lit et compte, n'écrit rien

Trois requêtes par passage : la recherche du catalogue ScienceBase (38 s
mesurées à R156), la fiche de la dernière édition, le fichier
(`MCS2026_Commodities_Data.csv`, 3,2 Mo, 8 886 lignes), dont on garde les
lignes mondiales des neuf produits du panel (`app/services/usgs_minerals.py`).

**Ajout ou mise à jour, jamais de suppression.** La clé porte l'édition : une
édition neuve s'ajoute à côté de l'ancienne. Une case identique ne réécrit
rien ; une case révisée dans la même édition avance `captured_on`. La fiche de
l'édition est réécrite à chaque passage, et son `checked_on` date le jeu dans
`/health`.

**Le fichier se traite entier ou pas du tout** : refusé, illisible, sans
licence du domaine public, ou privé d'un des neuf produits → rien n'est écrit,
l'édition garde son `checked_on` d'avant, et le script sort en 1.

Codes de sortie : 0 écrit, 1 fichier en échec, 2 usage invalide, 3 base
indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import re
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import insert, select, update

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import UsgsMcsEdition, UsgsMcsValue
from app.log_redaction import install_secret_redaction
from app.services import usgs_minerals as usgs

logger = logging.getLogger("refresh_usgs_minerals")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

#: Chacun des neuf produits doit porter au moins ce nombre de lignes mondiales :
#: 33 au moins mesurées le 2027-01-02 (nickel). Au-dessous, le fichier a changé.
MIN_ROWS_PER_COMMODITY = 20
PUBLIC_DOMAIN_RE = re.compile(r"public domain|CC0", re.I)

Reader = Callable[[], Awaitable[usgs.Download]]
_FIELDS = ("unit", "raw", "value", "absent_reason", "lower_bound", "notes", "is_aggregate")


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def read_from_usgs() -> usgs.Download:
    client = usgs.UsgsMineralsClient()
    try:
        return await client.read()
    finally:
        await client.close()


def check(download: usgs.Download) -> str | None:
    """La raison de refuser le fichier, ou `None`."""
    if not PUBLIC_DOMAIN_RE.search(download.edition.rights):
        return "la fiche ne dit plus domaine public"
    counts = {key: 0 for key in usgs.PANEL}
    for row in download.rows:
        counts[row.commodity] += 1
    short = {k: n for k, n in counts.items() if n < MIN_ROWS_PER_COMMODITY}
    if short:
        return f"produits sous le plancher de {MIN_ROWS_PER_COMMODITY} lignes : {short}"
    keys = [(r.commodity, r.country, r.statistic, r.detail, r.year) for r in download.rows]
    if len(set(keys)) != len(keys):
        return f"{len(keys) - len(set(keys))} cases en double"
    return None


def _values(row: usgs.Row) -> dict[str, Any]:
    return {
        "unit": row.unit,
        "raw": row.raw,
        "value": row.cell.value,
        "absent_reason": row.cell.absent_reason,
        "lower_bound": row.cell.lower_bound,
        "notes": row.notes,
        "is_aggregate": row.is_aggregate,
    }


async def persist(session_factory: Any, download: usgs.Download, *, today: date) -> dict[str, int]:
    """Écrit l'édition en UNE transaction. Rend les comptes."""
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    ed = download.edition
    async with session_factory() as session:
        head = {
            "item_id": ed.item_id,
            "doi": ed.doi,
            "published_on": ed.published_on,
            "rights": ed.rights,
            "file_name": ed.file_name,
            "file_url": ed.file_url,
            "sha256": download.sha256,
            "file_bytes": download.size,
            "rows_read": len(download.rows),
            "checked_on": today,
        }
        known = await session.get(UsgsMcsEdition, ed.edition)
        if known is None:
            await session.execute(insert(UsgsMcsEdition).values(edition=ed.edition, loaded_on=today, **head))
        else:
            if known.sha256 != download.sha256:
                head["loaded_on"] = today
            await session.execute(update(UsgsMcsEdition).where(UsgsMcsEdition.edition == ed.edition).values(**head))
        existing = {
            (r.commodity, r.country, r.statistic, r.detail, r.year): r
            for r in (await session.execute(
                select(UsgsMcsValue).where(UsgsMcsValue.edition == ed.edition)
            )).scalars()
        }
        fresh: list[dict[str, Any]] = []
        for row in download.rows:
            key = (row.commodity, row.country, row.statistic, row.detail, row.year)
            values = _values(row)
            old = existing.get(key)
            if old is None:
                fresh.append({"edition": ed.edition, "commodity": row.commodity, "country": row.country,
                              "statistic": row.statistic, "detail": row.detail, "year": row.year,
                              "captured_on": today, **values})
            elif any(getattr(old, f) != values[f] for f in _FIELDS):
                await session.execute(
                    update(UsgsMcsValue).where(
                        UsgsMcsValue.edition == ed.edition, UsgsMcsValue.commodity == row.commodity,
                        UsgsMcsValue.country == row.country, UsgsMcsValue.statistic == row.statistic,
                        UsgsMcsValue.detail == row.detail, UsgsMcsValue.year == row.year,
                    ).values(captured_on=today, **values)
                )
                counts["updated"] += 1
            else:
                counts["unchanged"] += 1
        for start in range(0, len(fresh), 2_000):
            await session.execute(insert(UsgsMcsValue), fresh[start:start + 2_000])
        counts["inserted"] = len(fresh)
        await session.commit()
    return counts


async def run(*, session_factory: Any, read: Reader, today: date, dry_run: bool) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    try:
        download = await read()
    except Exception as exc:  # noqa: BLE001 — nommé, et le job sort en 1
        logger.error("USGS métaux | ILLISIBLE OU INJOIGNABLE | %s: %s", type(exc).__name__, exc)
        return EXIT_FAILED
    refused = check(download)
    if refused:
        logger.error("USGS métaux | REFUSÉ | édition %d : %s", download.edition.edition, refused)
        return EXIT_FAILED
    absent = sum(1 for r in download.rows if r.cell.value is None)
    _write(
        f"USGS métaux {today.isoformat()}" + (" (DRY-RUN)" if dry_run else "")
        + f" | édition {download.edition.edition}, {len(download.rows)} cases mondiales,"
        + f" {absent} sans valeur numérique (jamais écrites à 0)"
    )
    if dry_run:
        return EXIT_OK
    try:
        counts = await persist(session_factory, download, today=today)
    except Exception as exc:  # noqa: BLE001
        logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
        return EXIT_NO_DATABASE
    _write(f"  {counts['inserted']} insérées, {counts['updated']} révisées, {counts['unchanged']} inchangées")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Charge la production et les réserves des métaux (USGS).")
    parser.add_argument("--dry-run", action="store_true", help="lit, n'écrit rien.")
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
    return asyncio.run(
        run(session_factory=db_module.AsyncSessionLocal, read=read_from_usgs, today=today, dry_run=args.dry_run)
    )


if __name__ == "__main__":
    raise SystemExit(main())
