"""Charge les fichiers complets de la BRI dans `bis_series` / `bis_observations` (R129).

Planifié (`bis` dans `app/services/scheduled_refresh.py`) et lançable à la main :

    python -m scripts.refresh_bis              # télécharge, lit, écrit
    python -m scripts.refresh_bis --dry-run    # télécharge et lit, n'écrit rien
    python -m scripts.refresh_bis --dataset WS_CBPOL

Le premier passage charge tout l'historique publié (taux directeurs depuis
1945, crédit depuis 1940) ; les suivants le complètent. **Ajout ou mise à jour,
jamais de suppression** : une valeur absente du fichier du jour reste en base
telle qu'elle a été lue. Une valeur identique ne réécrit rien ; une valeur
révisée par la BRI est mise à jour, avec le `Last-Modified` du fichier qui l'a
révisée.

**Un jeu se traite entier ou pas du tout** : archive injoignable, forme
inattendue ou trop peu de séries (fichier tronqué) → rien n'est écrit pour ce
jeu, ses séries gardent leur `checked_on` d'avant, et le script sort en 1. Les
deux autres jeux sont traités normalement.

Codes de sortie : 0 tout écrit, 1 au moins un jeu en échec, 2 usage invalide,
3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import insert, select, update

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import BisObservation, BisSeries
from app.log_redaction import install_secret_redaction
from app.services import bis

logger = logging.getLogger("refresh_bis")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

#: Planchers de séries par jeu : au-dessous, le fichier est tenu pour tronqué.
#: Mesuré le 2026-12-28 : 49 séries quotidiennes de taux, 104 séries de crédit
#: retenues (96 pays + 8 d'agrégats), 132 d'écart. Le 2027-01-01 (R149-4a) :
#: 183 séries de crédit avec les administrations (47 nominales, 32 de marché) ;
#: le plancher suit, au même rapport qu'avant (80 / 104).
MIN_SERIES: dict[str, int] = {
    bis.DATASET_POLICY: 40,
    bis.DATASET_CREDIT: 140,
    bis.DATASET_GAP: 100,
}

_INSERT_CHUNK = 2_000

Fetcher = Callable[[str], Awaitable[bis.BulkFile]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def fetch_from_bis(dataset: str) -> bis.BulkFile:
    client = bis.BisClient()
    try:
        return await client.fetch_bulk(dataset)
    finally:
        await client.close()


def _series_values(s: bis.Series, bulk: bis.BulkFile, today: date, now: datetime) -> dict[str, Any]:
    return {
        "dataset": s.dataset,
        "series_key": s.series_key,
        "ref_area": s.ref_area,
        "ref_area_name": s.ref_area_name,
        "measure": s.measure,
        "frequency": s.frequency,
        "unit": s.unit,
        "title": s.title,
        "method_note": s.method_note,
        "compacted": s.compacted,
        "first_period": s.first_period,
        "last_period": s.last_period,
        "last_value_date": s.last_value_date,
        "file_url": bulk.url,
        "file_last_modified": bulk.last_modified,
        "checked_on": today,
        "checked_at": now,
    }


async def persist(
    session_factory: Any,
    bulk: bis.BulkFile,
    series: list[bis.Series],
    *,
    today: date,
    now: datetime,
) -> dict[str, int]:
    """Écrit un jeu en UNE transaction. Rend les comptes insérés / révisés / inchangés."""
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    async with session_factory() as session:
        known = {
            key for (key,) in (
                await session.execute(
                    select(BisSeries.series_key).where(BisSeries.dataset == bulk.dataset)
                )
            ).all()
        }
        for s in series:
            values = _series_values(s, bulk, today, now)
            if s.series_key in known:
                await session.execute(
                    update(BisSeries)
                    .where(BisSeries.dataset == s.dataset, BisSeries.series_key == s.series_key)
                    .values(**values)
                )
            else:
                await session.execute(insert(BisSeries).values(**values))

            existing = {
                d: v for d, v in (
                    await session.execute(
                        select(BisObservation.value_date, BisObservation.value).where(
                            BisObservation.dataset == s.dataset,
                            BisObservation.series_key == s.series_key,
                        )
                    )
                ).all()
            }
            fresh: list[dict[str, Any]] = []
            for period, value_date, value in s.points:
                old = existing.get(value_date)
                if old is None:
                    fresh.append({
                        "dataset": s.dataset,
                        "series_key": s.series_key,
                        "value_date": value_date,
                        "period": period,
                        "ref_area": s.ref_area,
                        "measure": s.measure,
                        "value": value,
                        "unit": s.unit,
                        "frequency": s.frequency,
                        "published_at": bulk.last_modified,
                        "captured_at": now,
                        "source": bis.SOURCE,
                    })
                elif old != value:
                    await session.execute(
                        update(BisObservation)
                        .where(
                            BisObservation.dataset == s.dataset,
                            BisObservation.series_key == s.series_key,
                            BisObservation.value_date == value_date,
                        )
                        .values(value=value, published_at=bulk.last_modified, captured_at=now)
                    )
                    counts["updated"] += 1
                else:
                    counts["unchanged"] += 1
            for start in range(0, len(fresh), _INSERT_CHUNK):
                await session.execute(insert(BisObservation), fresh[start:start + _INSERT_CHUNK])
            counts["inserted"] += len(fresh)
        await session.commit()
    return counts


async def run(
    *,
    session_factory: Any,
    fetch: Fetcher,
    today: date,
    dry_run: bool,
    datasets: tuple[str, ...] = bis.DATASETS,
    now: datetime | None = None,
) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    now = now or datetime.now(UTC)
    failed = 0
    for dataset in datasets:
        try:
            bulk = await fetch(dataset)
            series = bis.parse_bulk(bulk)
        except Exception as exc:  # noqa: BLE001 — un jeu en échec n'arrête pas les autres
            logger.error("BIS %s | ILLISIBLE OU INJOIGNABLE | %s: %s", dataset, type(exc).__name__, exc)
            failed += 1
            continue
        floor = MIN_SERIES[dataset]
        points = sum(len(s.points) for s in series)
        if len(series) < floor:
            logger.error("BIS %s | TRONQUÉ | %d séries < plancher %d", dataset, len(series), floor)
            failed += 1
            continue
        lm = bulk.last_modified.isoformat() if bulk.last_modified else "absent"
        _write(
            f"BIS {dataset} {today.isoformat()}" + (" (DRY-RUN)" if dry_run else "")
            + f" | {len(series)} séries, {points} valeurs | Last-Modified {lm}"
        )
        if dry_run:
            continue
        try:
            counts = await persist(session_factory, bulk, series, today=today, now=now)
        except Exception as exc:  # noqa: BLE001
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return EXIT_NO_DATABASE
        _write(
            f"  {counts['inserted']} insérées, {counts['updated']} révisées, "
            f"{counts['unchanged']} inchangées"
        )
    return EXIT_FAILED if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Charge les fichiers complets de la BRI.")
    parser.add_argument("--dry-run", action="store_true", help="lit, n'écrit rien.")
    parser.add_argument("--dataset", choices=bis.DATASETS, help="un seul jeu.")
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
        run(
            session_factory=db_module.AsyncSessionLocal,
            fetch=fetch_from_bis,
            today=today,
            dry_run=args.dry_run,
            datasets=(args.dataset,) if args.dataset else bis.DATASETS,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
