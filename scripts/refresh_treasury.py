"""Charge la dette et la charge d'intérêts du Trésor américain (P25/R127).

Planifié (`treasury_fiscal` dans `app/services/scheduled_refresh.py`) et
lançable à la main :

    python -m scripts.refresh_treasury              # charge et écrit
    python -m scripts.refresh_treasury --dry-run    # lit et compte, n'écrit rien

**Premier passage** (table vide pour un jeu) : tout l'historique — 8 461 dates
de dette depuis 1993, 7 435 lignes d'intérêts depuis 2010-05 (mesure du
2026-12-28), une page de 10 000 lignes chacun.

**Passages suivants** : complément depuis la dernière date écrite moins une
marge (`LOOKBACK_DAYS`), pour reprendre une révision récente de la source.
Ajout ou mise à jour en place, **jamais de suppression**. Une valeur relue à
l'identique n'est pas touchée : `captured_on` n'avance que sur du neuf.

**Une source muette n'écrit RIEN** pour ce jeu, et le script sort en 1 : l'âge
monte dans `/health`, c'est le signal voulu.

Codes de sortie : 0 écrit, 1 un jeu muet ou vide, 2 usage invalide,
3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import TreasuryFiscalValue
from app.services import treasury as tsy

logger = logging.getLogger("refresh_treasury")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_NO_DATABASE = 3

#: Marge de relecture par jeu. La dette : deux semaines (une révision tardive
#: d'un jour ouvré). Les intérêts : trois mois (le mois publié peut être repris).
LOOKBACK_DAYS: dict[str, int] = {tsy.DATASET_DEBT: 14, tsy.DATASET_INTEREST: 93}

DATASETS: tuple[str, ...] = (tsy.DATASET_DEBT, tsy.DATASET_INTEREST)

Fetcher = Callable[[str, date | None], Awaitable[list[dict[str, Any]] | None]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def fetch_from_treasury(dataset: str, since: date | None) -> list[dict[str, Any]] | None:
    """Les lignes du jeu par le client du dépôt. Cache non connecté : un job
    quotidien doit lire ce que la source publie AUJOURD'HUI."""
    from app.cache import Cache

    client = tsy.TreasuryFiscalClient(cache=Cache())
    try:
        return await client.fetch_rows(dataset, since=since)
    finally:
        await client.close()


async def last_value_date(session_factory: Any, dataset: str) -> date | None:
    async with session_factory() as session:
        return (
            await session.execute(
                select(func.max(TreasuryFiscalValue.value_date)).where(
                    TreasuryFiscalValue.dataset == dataset
                )
            )
        ).scalar_one_or_none()


def _same(stored: Any, new: Decimal) -> bool:
    if stored is None:
        return False
    return Decimal(str(stored)).quantize(Decimal("0.01")) == new.quantize(Decimal("0.01"))


async def persist(
    session_factory: Any,
    values: list[tsy.TreasuryValue],
    *,
    since: date | None,
    today: date,
) -> tuple[int, int, int]:
    """Ajoute ou met à jour en place. Rend (insérées, modifiées, inchangées)."""
    if not values:
        return 0, 0, 0
    dataset = values[0].dataset
    inserted = updated = unchanged = 0
    async with session_factory() as session:
        query = select(TreasuryFiscalValue).where(TreasuryFiscalValue.dataset == dataset)
        if since is not None:
            query = query.where(TreasuryFiscalValue.value_date >= since)
        existing = {
            (row.series_id, row.value_date): row
            for row in (await session.execute(query)).scalars()
        }
        for v in values:
            row = existing.get((v.series_id, v.value_date))
            if row is None:
                session.add(
                    TreasuryFiscalValue(
                        dataset=v.dataset,
                        series_id=v.series_id,
                        value_date=v.value_date,
                        published_on=None,
                        captured_on=today,
                        value=v.value,
                        unit=v.unit,
                        frequency=v.frequency,
                        source=tsy.SOURCE,
                    )
                )
                inserted += 1
            elif _same(row.value, v.value):
                unchanged += 1
            else:
                row.value = v.value
                row.captured_on = today
                updated += 1
        await session.commit()
    return inserted, updated, unchanged


async def run(
    *,
    session_factory: Any,
    fetch: Fetcher,
    today: date,
    dry_run: bool,
) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE

    status = EXIT_OK
    for dataset in DATASETS:
        since: date | None = None
        if session_factory is not None:
            try:
                last = await last_value_date(session_factory, dataset)
            except Exception as exc:  # noqa: BLE001
                logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
                return EXIT_NO_DATABASE
            if last is not None:
                since = last - timedelta(days=LOOKBACK_DAYS[dataset])

        rows = await fetch(dataset, since)
        if rows is None:
            logger.error("TREASURY %s | SOURCE MUETTE", dataset)
            status = EXIT_FAILED
            continue
        values, absent = tsy.PARSERS[dataset](rows)
        if not values and since is None:
            logger.error("TREASURY %s | AUCUNE VALEUR au premier chargement", dataset)
            status = EXIT_FAILED
            continue
        first = min((v.value_date for v in values), default=None)
        last_d = max((v.value_date for v in values), default=None)
        line = (
            f"TREASURY {dataset}"
            + (" (DRY-RUN)" if dry_run else "")
            + f" | depuis {since.isoformat() if since else 'le début'}"
            + f" | {len(rows)} lignes, {len(values)} valeurs {first} -> {last_d}"
            + f" | absences {sum(absent.values())}"
        )
        if not dry_run:
            try:
                ins, upd, same = await persist(session_factory, values, since=since, today=today)
            except Exception as exc:  # noqa: BLE001
                logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
                return EXIT_NO_DATABASE
            line += f" | +{ins} ~{upd} ={same}"
        _write(line)
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Charge la dette et la charge d'intérêts du Trésor américain."
    )
    parser.add_argument("--dry-run", action="store_true", help="lit et compte, n'écrit rien.")
    parser.add_argument("--today", help="jour de capture (ISO). Défaut : aujourd'hui UTC.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    today = datetime.now(UTC).date()
    if args.today:
        try:
            today = date.fromisoformat(args.today)
        except ValueError:
            logger.error("--today illisible : %s", args.today)
            return 2
    return asyncio.run(
        run(
            session_factory=db_module.AsyncSessionLocal,
            fetch=fetch_from_treasury,
            today=today,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
