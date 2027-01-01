"""Charge les réserves de charbon des États de l'EIA en base (R149-5b, lot P25).

Seconde étape du job `worldbank_wdi` (`app/services/scheduled_refresh.py`),
lançable à la main :

    python -m scripts.refresh_eia_coal              # lit et écrit
    python -m scripts.refresh_eia_coal --dry-run    # lit et compte, n'écrit rien

Un téléchargement par passage : le fichier complet `INTL` (16,7 Mo), dont on
ne garde que les 230 séries de réserves de charbon, ~4 000 valeurs (mesure du
2027-01-01, `docs/phase0/etats-charbon-eia.md`).

**Ajout ou mise à jour, jamais de suppression.** Une valeur identique ne
réécrit rien ; une valeur révisée avance `captured_on`. La série
(`unchanged_since`, `source_updated`…) est réécrite à chaque passage, et son
`checked_on` date le jeu dans `/health`.

**Le fichier se traite entier ou pas du tout** : refusé (le 403 d'Akamai vu par
`curl` à R149), illisible, ou sous le plancher de séries → rien n'est écrit,
les séries gardent leur `checked_on` d'avant, et le script sort en 1.

Codes de sortie : 0 écrit, 1 fichier en échec, 2 usage invalide, 3 base
indisponible.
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
from app.db.models import EiaCoalSeries, EiaCoalValue
from app.log_redaction import install_secret_redaction
from app.services import eia_coal

logger = logging.getLogger("refresh_eia_coal")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

#: 230 séries mesurées le 2027-01-01 ; au-dessous de 200, le fichier est tenu
#: pour tronqué ou changé de forme.
MIN_SERIES = 200

Reader = Callable[[], Awaitable[list[eia_coal.CoalSeries]]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def read_from_eia() -> list[eia_coal.CoalSeries]:
    client = eia_coal.EiaCoalClient()
    try:
        return await client.read()
    finally:
        await client.close()


def _series_values(s: eia_coal.CoalSeries, today: date) -> dict[str, Any]:
    years = sorted(s.values)
    return {
        "name": s.name,
        "units": s.units or eia_coal.UNIT,
        "is_country": eia_coal.is_country(s.entity),
        "first_year": years[0] if years else None,
        "last_year": years[-1] if years else None,
        "unchanged_since": eia_coal.unchanged_since(s.values),
        "source_updated": s.source_updated,
        "checked_on": today,
    }


async def persist(session_factory: Any, series: list[eia_coal.CoalSeries], *, today: date) -> dict[str, int]:
    """Écrit le fichier en UNE transaction. Rend les comptes."""
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    async with session_factory() as session:
        known = set((await session.execute(select(EiaCoalSeries.entity))).scalars().all())
        existing = {
            (e, y): v for e, y, v in (
                await session.execute(select(EiaCoalValue.entity, EiaCoalValue.year, EiaCoalValue.value))
            ).all()
        }
        fresh: list[dict[str, Any]] = []
        for s in series:
            values = _series_values(s, today)
            if s.entity in known:
                await session.execute(
                    update(EiaCoalSeries).where(EiaCoalSeries.entity == s.entity).values(**values)
                )
            else:
                await session.execute(insert(EiaCoalSeries).values(entity=s.entity, **values))
            for year, value in sorted(s.values.items()):
                old = existing.get((s.entity, year))
                if old is None:
                    fresh.append({"entity": s.entity, "year": year, "value": value, "captured_on": today})
                elif old != value:
                    await session.execute(
                        update(EiaCoalValue)
                        .where(EiaCoalValue.entity == s.entity, EiaCoalValue.year == year)
                        .values(value=value, captured_on=today)
                    )
                    counts["updated"] += 1
                else:
                    counts["unchanged"] += 1
        for start in range(0, len(fresh), 2_000):
            await session.execute(insert(EiaCoalValue), fresh[start:start + 2_000])
        counts["inserted"] = len(fresh)
        await session.commit()
    return counts


async def run(*, session_factory: Any, read: Reader, today: date, dry_run: bool) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    try:
        series = await read()
    except Exception as exc:  # noqa: BLE001 — nommé, et le job sort en 1
        logger.error("EIA charbon | ILLISIBLE OU INJOIGNABLE | %s: %s", type(exc).__name__, exc)
        return EXIT_FAILED
    if len(series) < MIN_SERIES:
        logger.error("EIA charbon | TRONQUÉ | %d séries < plancher %d", len(series), MIN_SERIES)
        return EXIT_FAILED
    points = sum(len(s.values) for s in series)
    markers = sum(len(s.markers) for s in series)
    _write(
        f"EIA charbon {today.isoformat()}" + (" (DRY-RUN)" if dry_run else "")
        + f" | {len(series)} séries, {points} valeurs, {markers} marqueurs non écrits"
    )
    if dry_run:
        return EXIT_OK
    try:
        counts = await persist(session_factory, series, today=today)
    except Exception as exc:  # noqa: BLE001
        logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
        return EXIT_NO_DATABASE
    _write(f"  {counts['inserted']} insérées, {counts['updated']} révisées, {counts['unchanged']} inchangées")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Charge les réserves de charbon des États (EIA).")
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
        run(session_factory=db_module.AsyncSessionLocal, read=read_from_eia, today=today, dry_run=args.dry_run)
    )


if __name__ == "__main__":
    raise SystemExit(main())
