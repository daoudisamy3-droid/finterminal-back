"""Charge l'indice FAO des prix alimentaires en base (R152, lot P22).

Troisième étape du job quotidien `bis` (`app/services/scheduled_refresh.py`),
lançable à la main :

    python -m scripts.refresh_fao_food_prices              # lit et écrit
    python -m scripts.refresh_fao_food_prices --dry-run    # lit et compte, n'écrit rien

Deux téléchargements par passage : la page de l'indice, pour y relever
l'adresse du CSV, puis le CSV (48 318 octets, six séries de 443 mois au
2027-01-01, `docs/phase0/fao-food-prices.md`).

**Un millésime par changement, jamais de mise à jour ni de suppression.** Une
valeur identique au dernier millésime connu n'écrit rien ; une valeur révisée
ou un mois neuf entre comme une ligne datée du jour. L'en-tête de chaque série
est réécrit à chaque passage, et son `checked_on` date le jeu dans `/health`.

**Le fichier se traite entier ou pas du tout** : refusé, illisible, ou une
série sous le plancher de mois → rien n'est écrit, les séries gardent leur
`checked_on` d'avant, et le script sort en 1.

Codes de sortie : 0 écrit, 1 fichier en échec, 2 usage invalide,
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
from app.db.models import FaoFoodPrice, FaoFoodPriceSeries
from app.log_redaction import install_secret_redaction
from app.services import fao_food_prices as fao

logger = logging.getLogger("refresh_fao_food_prices")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

#: 443 mois mesurés le 2027-01-01 pour chacune des six séries ; au-dessous de
#: 430, le fichier est tenu pour tronqué.
MIN_MONTHS = 430

Reader = Callable[[], Awaitable["fao.Download | Exception"]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def read_from_fao() -> fao.Download | Exception:
    """La page puis le CSV. Un échec est RENDU, nommé par `run`, jamais avalé."""
    client = fao.FaoClient()
    try:
        return await client.read()
    except Exception as exc:  # noqa: BLE001 — rendu à `run`, qui le nomme
        return exc
    finally:
        await client.close()


def _by_series(observations: list[fao.Observation]) -> dict[str, list[fao.Observation]]:
    out: dict[str, list[fao.Observation]] = {key: [] for key in fao.SERIES}
    for o in observations:
        out[o.series].append(o)
    return out


async def persist(session_factory: Any, download: fao.Download, *, today: date) -> dict[str, int]:
    """Écrit le fichier lu en UNE transaction. Rend les comptes."""
    counts = {"new_months": 0, "revised": 0, "unchanged": 0}
    async with session_factory() as session:
        known = set((await session.execute(select(FaoFoodPriceSeries.series))).scalars().all())
        # Le DERNIER millésime de chaque mois : c'est à lui qu'on compare.
        latest: dict[tuple[str, str], tuple[date, float]] = {}
        for s, m, c, v in (await session.execute(
            select(FaoFoodPrice.series, FaoFoodPrice.month, FaoFoodPrice.captured_on, FaoFoodPrice.value)
        )).all():
            if (s, m) not in latest or c > latest[(s, m)][0]:
                latest[(s, m)] = (c, v)
        fresh: list[dict[str, Any]] = []
        for key, rows in _by_series(download.observations).items():
            head = {
                "url": download.url,
                "months": len(rows),
                "first_month": rows[0].month,
                "last_month": rows[-1].month,
                "checked_on": today,
            }
            if key in known:
                await session.execute(
                    update(FaoFoodPriceSeries).where(FaoFoodPriceSeries.series == key).values(**head)
                )
            else:
                await session.execute(insert(FaoFoodPriceSeries).values(series=key, **head))
            for o in rows:
                old = latest.get((key, o.month))
                if old is not None and old[1] == o.value:
                    counts["unchanged"] += 1
                    continue
                counts["new_months" if old is None else "revised"] += 1
                fresh.append({"series": key, "month": o.month, "captured_on": today, "value": o.value})
        if fresh:
            await session.execute(insert(FaoFoodPrice), fresh)
        await session.commit()
    return counts


async def run(*, session_factory: Any, read: Reader, today: date, dry_run: bool) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    result = await read()
    if isinstance(result, Exception) or result is None:
        name = type(result).__name__ if result is not None else "absent"
        logger.error("FAO | ILLISIBLE OU INJOIGNABLE | %s: %s", name, result)
        return EXIT_FAILED
    by = _by_series(result.observations)
    short = {k: len(v) for k, v in by.items() if len(v) < MIN_MONTHS}
    if short:
        logger.error("FAO | TRONQUÉ | %s < plancher %d mois", short, MIN_MONTHS)
        return EXIT_FAILED
    food = by["food"]
    _write(
        f"FAO {today.isoformat()}" + (" (DRY-RUN)" if dry_run else "")
        + f" | {len(by)} séries, {food[0].month} → {food[-1].month}, indice général {food[-1].value}"
    )
    if not dry_run:
        try:
            counts = await persist(session_factory, result, today=today)
        except Exception as exc:  # noqa: BLE001
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return EXIT_NO_DATABASE
        _write(f"  {counts['new_months']} mois neufs, {counts['revised']} révisés, "
               f"{counts['unchanged']} inchangés")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Charge l'indice FAO des prix alimentaires.")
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
        run(session_factory=db_module.AsyncSessionLocal, read=read_from_fao, today=today, dry_run=args.dry_run)
    )


if __name__ == "__main__":
    raise SystemExit(main())
