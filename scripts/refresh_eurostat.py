"""Charge et complète l'historique Eurostat par pays (lot P24, R130).

Planifié (`eurostat` dans `app/services/scheduled_refresh.py`) et lançable à la main :

    python -m scripts.refresh_eurostat              # complète (ou charge tout si vide)
    python -m scripts.refresh_eurostat --full       # relit tout l'historique
    python -m scripts.refresh_eurostat --dry-run    # lit et parse, n'écrit rien

Cinq appels par passage (le cinquième, les stocks de gaz, depuis R170), un par indicateur, TOUJOURS filtrés (un appel sans
filtre pèse 311 Mo) et sans filtre de zone : toutes les zones publiées.

- **Premier chargement** (aucune ligne pour le jeu, ou `--full`) : tout
  l'historique, ~200 Ko de JSON par jeu (mesuré le 2026-12-28).
- **Complément** : depuis la dernière période connue MOINS une fenêtre de
  révision (36 mois, 12 trimestres) — Eurostat révise le passé récent, et une
  valeur révisée doit remplacer l'ancienne.

Écriture idempotente sur `(dataset, geo, period)` ; aucune suppression. Une
réponse vide ou illisible n'écrit RIEN pour ce jeu : son âge monte, et le job
sort en 1. Une dernière période plus vieille que le seuil de l'indicateur
(jeu peut-être figé, comme `prc_hicp_manr` arrêté à 2025-12) s'écrit quand même
mais fait sortir le job en 1.

Codes de sortie : 0 tout écrit, 1 un jeu muet, illisible ou figé, 2 usage
invalide, 3 base indisponible.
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
from app.db.models import EurostatObservation
from app.services.eurostat import (
    INDICATORS,
    SOURCE,
    EurostatClient,
    parse_updated,
    period_end,
    period_start,
    shift_period,
)

logger = logging.getLogger("refresh_eurostat")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

#: Fenêtre de révision relue à chaque complément, en périodes.
REVISION_WINDOW = {"M": 36, "Q": 12}

#: Lignes par instruction : Postgres plafonne à 32 767 paramètres, 15 colonnes.
BATCH = 1000

Fetcher = Callable[[str, "str | None"], Awaitable[tuple[dict[str, Any] | None, str | None]]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def rows_from_parsed(
    key: str, parsed: dict[str, Any], *, today: date
) -> list[dict[str, Any]]:
    """Observations parsées → lignes de `eurostat_observations`."""
    updated = parse_updated(parsed.get("updated"))
    return [
        {
            "dataset": parsed["dataset"],
            "geo": o["geo"],
            "period": o["period"],
            "period_start": period_start(o["period"]),
            "indicator": key,
            "geo_label": o.get("geo_label"),
            "value": o["value"],
            "unit": parsed["unit"],
            "unit_label": parsed.get("unit_label"),
            "frequency": parsed["frequency"],
            "status": o.get("status"),
            "dataset_updated": updated,
            "first_captured_on": today,
            "captured_on": today,
            "source": SOURCE,
        }
        for o in parsed["observations"]
    ]


def _insert_for(session: Any):
    if session.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    return insert


async def upsert(session_factory: Any, rows: list[dict[str, Any]]) -> int:
    """Ajout ou mise à jour sur la clé ; `first_captured_on` n'est jamais réécrit."""
    if not rows:
        return 0
    async with session_factory() as session:
        insert = _insert_for(session)
        for i in range(0, len(rows), BATCH):
            stmt = insert(EurostatObservation).values(rows[i : i + BATCH])
            excluded = stmt.excluded
            stmt = stmt.on_conflict_do_update(
                index_elements=["dataset", "geo", "period"],
                set_={
                    c: getattr(excluded, c)
                    for c in (
                        "period_start", "indicator", "geo_label", "value", "unit",
                        "unit_label", "frequency", "status", "dataset_updated",
                        "captured_on", "source",
                    )
                },
            )
            await session.execute(stmt)
        await session.commit()
    return len(rows)


async def last_period(session_factory: Any, dataset: str) -> str | None:
    """La période la plus récente déjà en base pour ce jeu, toutes zones."""
    async with session_factory() as session:
        start = (
            await session.execute(
                select(func.max(EurostatObservation.period_start)).where(
                    EurostatObservation.dataset == dataset
                )
            )
        ).scalar_one_or_none()
        if start is None:
            return None
        return (
            await session.execute(
                select(EurostatObservation.period)
                .where(
                    EurostatObservation.dataset == dataset,
                    EurostatObservation.period_start == start,
                )
                .limit(1)
            )
        ).scalar_one_or_none()


async def fetch_from_eurostat(key: str, since: str | None):
    client = EurostatClient(cache=None)
    try:
        return await client.fetch(key, since=since, use_cache=False)
    finally:
        await client.close()


async def run(
    *,
    session_factory: Any,
    fetch: Fetcher,
    today: date,
    full: bool = False,
    dry_run: bool = False,
    only: list[str] | None = None,
) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    exit_code = EXIT_OK
    for key in only or list(INDICATORS):
        ind = INDICATORS[key]
        since = None
        if not full and session_factory is not None:
            try:
                last = await last_period(session_factory, ind.dataset)
            except Exception as exc:  # noqa: BLE001 — table pas encore créée
                logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
                return EXIT_NO_DATABASE
            if last is not None:
                since = shift_period(last, -REVISION_WINDOW[ind.frequency])

        parsed, reason = await fetch(key, since)
        if parsed is None:
            _write(f"EUROSTAT {key} ({ind.dataset}) | SOURCE MUETTE | {reason}")
            exit_code = EXIT_FAILED
            continue

        rows = rows_from_parsed(key, parsed, today=today)
        newest = max(rows, key=lambda r: r["period_start"])["period"]
        age = (today - period_end(newest)).days
        geos = len({r["geo"] for r in rows})
        _write(
            f"EUROSTAT {key} ({ind.dataset}) {today.isoformat()}"
            + (" (DRY-RUN)" if dry_run else "")
            + f" | depuis {since or 'origine'} | {len(rows)} valeurs, {geos} zones"
            + f" | dernière période {newest} ({age} j) | jeu mis à jour {parsed.get('updated')}"
        )
        if age > ind.max_period_age_days:
            _write(
                f"  DERNIÈRE PÉRIODE PÉRIMÉE : {age} j > {ind.max_period_age_days} j "
                "(jeu figé ou retard de publication)"
            )
            exit_code = EXIT_FAILED
        if dry_run:
            continue
        try:
            await upsert(session_factory, rows)
        except Exception as exc:  # noqa: BLE001
            logger.error("écriture impossible (%s) : %s", key, type(exc).__name__)
            return EXIT_NO_DATABASE
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Charge et complète l'historique Eurostat.")
    parser.add_argument("--full", action="store_true", help="relit tout l'historique.")
    parser.add_argument("--dry-run", action="store_true", help="lit et parse, n'écrit rien.")
    parser.add_argument(
        "--only", help=f"indicateurs séparés par des virgules ({', '.join(INDICATORS)})."
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    only = None
    if args.only:
        only = [k.strip() for k in args.only.split(",") if k.strip()]
        unknown = [k for k in only if k not in INDICATORS]
        if unknown:
            logger.error("indicateur inconnu : %s", ", ".join(unknown))
            return EXIT_USAGE
    return asyncio.run(
        run(
            session_factory=db_module.AsyncSessionLocal,
            fetch=fetch_from_eurostat,
            today=datetime.now(UTC).date(),
            full=args.full,
            dry_run=args.dry_run,
            only=only,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
