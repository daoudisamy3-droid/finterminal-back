"""Banque mondiale, WDI : charge l'historique en base, puis le complète (R131, lot P24).

Planifié (`worldbank_wdi` dans `app/services/scheduled_refresh.py`) et lançable
à la main :

    python -m scripts.refresh_worldbank              # complément (ou historique si vide)
    python -m scripts.refresh_worldbank --full       # tout l'historique, 1960 →
    python -m scripts.refresh_worldbank --dry-run    # lit et parse, n'écrit rien

**Premier chargement** : pour un indicateur sans aucune ligne en base, tout
l'historique en UN appel (`per_page=20000`, 17 556 lignes mesurées, ~1 s).
**Complément** : les `WINDOW_YEARS` dernières années seulement (`date=a:b`),
parce que la Banque mondiale publie l'année N en décembre N+1 et RÉVISE les
années récentes. `--full` relit tout, pour rattraper une révision ancienne.

Écriture : ajout ou mise à jour EN PLACE sur (indicateur, entité, année),
**jamais de suppression**. Chaque ligne relue reçoit la date de capture du
jour : c'est ce que `/api/v1/health` date.

**Une source muette n'écrit RIEN pour cet indicateur** et le script sort en 1,
mais les autres indicateurs sont écrits : une panne sur l'inflation ne doit
pas geler la population.

Codes de sortie : 0 tout écrit, 1 au moins un indicateur muet ou illisible,
2 usage invalide, 3 base indisponible.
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

from sqlalchemy import func, select

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import WorldBankIndicatorValue
from app.services import wdi

logger = logging.getLogger("refresh_worldbank")

#: Fenêtre du complément, en années. Dix ans : large au-delà des révisions
#: observées sur les années récentes, et 2 660 lignes par indicateur au lieu
#: de 17 556.
WINDOW_YEARS = 10

#: Lignes par instruction : 14 colonnes × 500 = 7 000 paramètres, sous les
#: plafonds de Postgres (32 767) et de SQLite (32 766).
CHUNK = 500

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

Fetcher = Callable[[str, "tuple[int, int] | None"], Awaitable[tuple[dict[str, Any] | None, str | None]]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def _insert_for(session: Any):
    """`INSERT … ON CONFLICT` du dialecte de la session (Postgres en prod, SQLite en test)."""
    name = session.get_bind().dialect.name
    if name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:  # pragma: no cover - aucun autre moteur dans ce dépôt
        raise RuntimeError(f"dialecte non pris en charge : {name}")
    return insert


_UPDATED = (
    "entity_name",
    "entity_kind",
    "value_date",
    "value",
    "unavailable_reason",
    "unit",
    "frequency",
    "source",
    "source_last_updated",
    "captured_on",
    "captured_at",
)


async def upsert(
    session_factory: Any, rows: list[dict[str, Any]], *, captured_on: date, now: datetime
) -> int:
    """Ajoute ou met à jour en place. Jamais de suppression. Rend le nombre de lignes écrites."""
    if not rows:
        return 0
    async with session_factory() as session:
        insert = _insert_for(session)
        for start in range(0, len(rows), CHUNK):
            chunk = [
                {**r, "captured_on": captured_on, "captured_at": now}
                for r in rows[start : start + CHUNK]
            ]
            stmt = insert(WorldBankIndicatorValue).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=["indicator_code", "entity_code", "period"],
                set_={col: getattr(stmt.excluded, col) for col in _UPDATED},
            )
            await session.execute(stmt)
        await session.commit()
    return len(rows)


async def has_rows(session_factory: Any, indicator: str) -> bool:
    async with session_factory() as session:
        count = (
            await session.execute(
                select(func.count())
                .select_from(WorldBankIndicatorValue)
                .where(WorldBankIndicatorValue.indicator_code == indicator)
            )
        ).scalar_one()
    return count > 0


async def _run_with_worldbank(*, today: date, full: bool, dry_run: bool) -> int:
    """UN client pour les quinze indicateurs : la liste des entités n'est lue
    qu'une fois (son cache en mémoire du client tient sans Redis). Le cache
    Redis n'est pas connecté : le job doit lire ce qui est publié aujourd'hui."""
    from app.cache import Cache
    from app.services.worldbank import WorldBankClient

    client = WorldBankClient(cache=Cache())

    async def fetch(
        indicator: str, years: tuple[int, int] | None
    ) -> tuple[dict[str, Any] | None, str | None]:
        return await client.get_wdi_indicator(indicator, years=years)

    try:
        return await run(
            session_factory=db_module.AsyncSessionLocal,
            fetch=fetch,
            today=today,
            full=full,
            dry_run=dry_run,
        )
    finally:
        await client.close()


async def run(
    *,
    session_factory: Any,
    fetch: Fetcher,
    today: date,
    full: bool,
    dry_run: bool,
    now: datetime | None = None,
) -> int:
    """Une exécution complète. Les E/S sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    now = now or datetime.now(UTC)
    failed = 0
    for indicator in wdi.INDICATORS:
        years: tuple[int, int] | None = None
        if not full and session_factory is not None:
            try:
                if await has_rows(session_factory, indicator):
                    years = (today.year - WINDOW_YEARS, today.year)
            except Exception as exc:  # noqa: BLE001
                # Le cas le plus probable est un schéma non encore déployé : la
                # table naît au `create_all` du démarrage de l'app.
                logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
                return EXIT_NO_DATABASE
        mode = "historique complet" if years is None else f"complément {years[0]}:{years[1]}"
        parsed, reason = await fetch(indicator, years)
        if parsed is None:
            _write(f"WDI {indicator} | {mode} | SOURCE MUETTE OU ILLISIBLE : {reason}")
            failed += 1
            continue
        rows = parsed["rows"]
        with_value = sum(1 for r in rows if r["value"] is not None)
        periods = sorted({r["period"] for r in rows})
        _write(
            f"WDI {indicator} | {mode}"
            + (" (DRY-RUN)" if dry_run else "")
            + f" | {len(rows)} lignes, {with_value} avec valeur"
            + (f" | {periods[0]} -> {periods[-1]}" if periods else "")
            + f" | publié le {parsed['last_updated']}"
        )
        if not rows:
            failed += 1
            continue
        if dry_run:
            continue
        try:
            written = await upsert(session_factory, rows, captured_on=today, now=now)
        except Exception as exc:  # noqa: BLE001
            logger.error("écriture impossible : %s", type(exc).__name__)
            return EXIT_NO_DATABASE
        _write(f"  {written} lignes écrites (ajout ou mise à jour)")
    return EXIT_FAILED if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Charge les indicateurs WDI de la Banque mondiale en base."
    )
    parser.add_argument("--full", action="store_true", help="relit tout l'historique.")
    parser.add_argument("--dry-run", action="store_true", help="lit et parse, n'écrit rien.")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    today = datetime.now(UTC).date()
    return asyncio.run(_run_with_worldbank(today=today, full=args.full, dry_run=args.dry_run))

if __name__ == "__main__":
    raise SystemExit(main())
