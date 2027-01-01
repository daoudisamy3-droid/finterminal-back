"""Charge les deux indices El Niño de la NOAA en base (R151, lot P22).

Seconde étape du job quotidien `bis` (`app/services/scheduled_refresh.py`),
lançable à la main :

    python -m scripts.refresh_climat_oni              # lit et écrit
    python -m scripts.refresh_climat_oni --dry-run    # lit et compte, n'écrit rien

Deux téléchargements par passage : `RONI.ascii.txt` (l'indice officiel depuis
le 2026-02-01) et `oni.ascii.txt` (l'indice historique), 922 saisons chacun au
2027-01-01, moins de 40 Ko en tout (`docs/phase0/climat-oni.md`).

**Ajout ou mise à jour, jamais de suppression.** Une valeur identique ne
réécrit rien ; une saison révisée avance `captured_on`. L'en-tête de l'indice
est réécrit à chaque passage, et son `checked_on` date le jeu dans `/health`.

**Chaque fichier se traite entier ou pas du tout** : refusé, illisible ou sous
le plancher de saisons → rien n'est écrit pour CET indice, il garde son
`checked_on` d'avant, l'autre est écrit quand même, et le script sort en 1.

Codes de sortie : 0 écrit, 1 un fichier au moins en échec, 2 usage invalide,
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
from app.db.models import ClimatOni, ClimatOniSeries
from app.log_redaction import install_secret_redaction
from app.services import climat_oni

logger = logging.getLogger("refresh_climat_oni")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

#: 922 saisons mesurées le 2027-01-01 pour chacun ; au-dessous de 900, le
#: fichier est tenu pour tronqué.
MIN_SEASONS = 900

Reader = Callable[[], Awaitable[dict[str, "list[climat_oni.Season] | Exception"]]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def read_from_noaa() -> dict[str, list[climat_oni.Season] | Exception]:
    """Un fichier par indice. Un échec est RENDU, nommé par `run`, jamais avalé."""
    client = climat_oni.ClimatOniClient()
    out: dict[str, list[climat_oni.Season] | Exception] = {}
    try:
        for key in climat_oni.INDICES:
            try:
                out[key] = await client.read(key)
            except Exception as exc:  # noqa: BLE001 — rendu à `run`, qui le nomme
                out[key] = exc
    finally:
        await client.close()
    return out


def _head(key: str, rows: list[climat_oni.Season], today: date) -> dict[str, Any]:
    return {
        "url": climat_oni.INDICES[key].url,
        "seasons": len(rows),
        "first_year": rows[0].year,
        "first_season": rows[0].season,
        "last_year": rows[-1].year,
        "last_season": rows[-1].season,
        "checked_on": today,
    }


async def persist(session_factory: Any, read: dict[str, list[climat_oni.Season]], *, today: date) -> dict[str, int]:
    """Écrit les indices lus en UNE transaction. Rend les comptes."""
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    async with session_factory() as session:
        known = set((await session.execute(select(ClimatOniSeries.index_name))).scalars().all())
        existing = {
            (k, y, s): (a, t) for k, y, s, a, t in (await session.execute(
                select(ClimatOni.index_name, ClimatOni.year, ClimatOni.season, ClimatOni.anomaly, ClimatOni.total)
            )).all()
        }
        fresh: list[dict[str, Any]] = []
        for key, rows in read.items():
            head = _head(key, rows, today)
            if key in known:
                await session.execute(
                    update(ClimatOniSeries).where(ClimatOniSeries.index_name == key).values(**head)
                )
            else:
                await session.execute(insert(ClimatOniSeries).values(index_name=key, **head))
            for row in rows:
                old = existing.get((key, row.year, row.season))
                if old is None:
                    fresh.append({"index_name": key, "year": row.year, "season": row.season,
                                  "anomaly": row.anomaly, "total": row.total, "captured_on": today})
                elif old != (row.anomaly, row.total):
                    await session.execute(
                        update(ClimatOni)
                        .where(ClimatOni.index_name == key, ClimatOni.year == row.year,
                               ClimatOni.season == row.season)
                        .values(anomaly=row.anomaly, total=row.total, captured_on=today)
                    )
                    counts["updated"] += 1
                else:
                    counts["unchanged"] += 1
        if fresh:
            await session.execute(insert(ClimatOni), fresh)
        counts["inserted"] = len(fresh)
        await session.commit()
    return counts


async def run(*, session_factory: Any, read: Reader, today: date, dry_run: bool) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    results = await read()
    good: dict[str, list[climat_oni.Season]] = {}
    failed = False
    for key in climat_oni.INDICES:
        result = results.get(key)
        if isinstance(result, Exception) or result is None:
            name = type(result).__name__ if result is not None else "absent"
            logger.error("NOAA %s | ILLISIBLE OU INJOIGNABLE | %s: %s", key, name, result)
            failed = True
            continue
        if len(result) < MIN_SEASONS:
            logger.error("NOAA %s | TRONQUÉ | %d saisons < plancher %d", key, len(result), MIN_SEASONS)
            failed = True
            continue
        good[key] = result
        last = result[-1]
        _write(
            f"NOAA {key} {today.isoformat()}" + (" (DRY-RUN)" if dry_run else "")
            + f" | {len(result)} saisons, {result[0].season} {result[0].year} → {last.season} {last.year}"
            + f" ({last.anomaly:+.2f})"
        )
    if good and not dry_run:
        try:
            counts = await persist(session_factory, good, today=today)
        except Exception as exc:  # noqa: BLE001
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return EXIT_NO_DATABASE
        _write(f"  {counts['inserted']} insérées, {counts['updated']} révisées, {counts['unchanged']} inchangées")
    return EXIT_FAILED if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Charge les indices El Niño de la NOAA (RONI et ONI).")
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
        run(session_factory=db_module.AsyncSessionLocal, read=read_from_noaa, today=today, dry_run=args.dry_run)
    )


if __name__ == "__main__":
    raise SystemExit(main())
