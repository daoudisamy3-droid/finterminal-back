"""Charge le noyau OFR dans `ofr_observations` (R128, lot P14).

Planifié (`ofr` dans `app/services/scheduled_refresh.py`) et lançable à la main :

    python -m scripts.refresh_ofr              # complément (ou historique si vide)
    python -m scripts.refresh_ofr --full       # réécrit tout l'historique servi
    python -m scripts.refresh_ofr --dry-run    # lit et parse, n'écrit rien

Trois appels par passage : `fsi.csv` (tout l'historique, ~520 Ko) et deux
`series/multifull` (`/v1` et `/hf/v1`), qui rendent eux aussi tout l'historique
de chaque série. Il n'existe pas de lecture « depuis une date » côté source :
le complément se fait donc À L'ÉCRITURE.

- **Premier chargement** (série absente de la table, ou `--full`) : toutes les
  observations.
- **Complément** : les observations postérieures à la dernière date stockée
  moins `LOOKBACK_DAYS`, pour reprendre les révisions des séries
  préliminaires et la valeur trimestrielle d'avant.

Ajout ou mise à jour en place, idempotent, **jamais de suppression**. Une
valeur relue identique ne change que `checked_on` ; une valeur révisée change
`value` et `captured_at`.

**Un accès muet n'efface rien et n'empêche pas les autres** : ce qui a répondu
est écrit, et le script sort en 1 pour que l'échec se voie. Rien de lu du tout :
aucune écriture, l'âge monte dans `/health`.

Codes de sortie : 0 tout écrit, 1 au moins un accès muet ou illisible,
2 usage invalide, 3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import OfrObservation
from app.services import ofr

logger = logging.getLogger("refresh_ofr")

#: Fenêtre relue au complément. 400 jours couvrent une révision de préliminaire
#: (quelques jours), deux publications mensuelles et le trimestre d'avant du
#: Form PF (publié ~70 jours après la fin du trimestre).
LOOKBACK_DAYS = 400

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_NO_DATABASE = 3

Fetched = tuple[list[dict[str, Any]], list[str]]
Fetcher = Callable[[], Awaitable[Fetched]]


def _write(text: str) -> None:
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def fetch_from_ofr() -> Fetched:
    """(observations, accès en échec). Le cache n'est pas connecté : le job
    doit lire ce que l'OFR publie aujourd'hui."""
    from app.cache import Cache

    client = ofr.OfrClient(cache=Cache())
    observations: list[dict[str, Any]] = []
    failures: list[str] = []
    try:
        text = await client.fetch_fsi_csv()
        if text is None:
            failures.append("fsi")
        else:
            try:
                observations += ofr.parse_fsi_csv(text)
            except ValueError as exc:
                logger.error("OFR fsi.csv illisible : %s", exc)
                failures.append("fsi")
        for access in ("v1", "hf/v1"):
            wanted = ofr.api_mnemonics(access)
            payload = await client.fetch_multifull(access, wanted)
            if payload is None:
                failures.append(access)
                continue
            rows, absent = ofr.parse_multifull(payload)
            observations += rows
            missing = sorted(set(wanted) - {r["series_id"] for r in rows} | set(absent))
            if missing:
                logger.error("OFR %s : séries absentes de la réponse %s", access, missing)
                failures.append(f"{access}:{','.join(missing)}")
    finally:
        await client.close()
    return observations, failures


def select_window(
    observations: list[dict[str, Any]],
    last_stored: dict[str, date],
    *,
    full: bool,
) -> list[dict[str, Any]]:
    """Ce qu'on écrit : tout pour une série neuve (ou `--full`), la fenêtre de
    complément sinon."""
    if full:
        return observations
    kept = []
    for obs in observations:
        last = last_stored.get(obs["series_id"])
        if last is None or obs["obs_date"] >= last - timedelta(days=LOOKBACK_DAYS):
            kept.append(obs)
    return kept


async def read_last_stored(session_factory: Any) -> dict[str, date]:
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(OfrObservation.series_id, func.max(OfrObservation.obs_date)).group_by(
                    OfrObservation.series_id
                )
            )
        ).all()
    return {sid: last for sid, last in rows}


async def persist(
    session_factory: Any,
    observations: list[dict[str, Any]],
    *,
    today: date,
    now: datetime,
) -> dict[str, int]:
    """Ajout ou mise à jour en place. Rend les compteurs insert/update/unchanged."""
    counts = {"insert": 0, "update": 0, "unchanged": 0}
    by_series: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for obs in observations:
        by_series[obs["series_id"]].append(obs)
    async with session_factory() as session:
        for sid, rows in by_series.items():
            start = min(r["obs_date"] for r in rows)
            existing = {
                row.obs_date: row
                for row in (
                    await session.execute(
                        select(OfrObservation).where(
                            OfrObservation.series_id == sid,
                            OfrObservation.obs_date >= start,
                        )
                    )
                ).scalars()
            }
            for obs in rows:
                row = existing.get(obs["obs_date"])
                if row is None:
                    session.add(
                        OfrObservation(
                            **obs, first_captured_at=now, captured_at=now, checked_on=today
                        )
                    )
                    counts["insert"] += 1
                    continue
                row.checked_on = today
                changed = False
                for key in ("value", "missing_reason", "unit", "frequency", "dataset", "source"):
                    if getattr(row, key) != obs[key]:
                        setattr(row, key, obs[key])
                        changed = True
                if changed:
                    row.captured_at = now
                    counts["update"] += 1
                else:
                    counts["unchanged"] += 1
        await session.commit()
    return counts


async def run(
    *,
    session_factory: Any,
    fetch: Fetcher,
    today: date,
    dry_run: bool,
    full: bool = False,
    now: datetime | None = None,
) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    now = now or datetime.now(UTC)

    observations, failures = await fetch()
    per_series: dict[str, int] = defaultdict(int)
    for obs in observations:
        per_series[obs["series_id"]] += 1
    _write(
        f"OFR {today.isoformat()}" + (" (DRY-RUN)" if dry_run else "")
        + f" | {len(observations)} observations, {len(per_series)} séries"
        + (f" | ÉCHECS : {', '.join(failures)}" if failures else "")
    )
    if not observations:
        logger.error("OFR | SOURCE MUETTE | aucune observation lue")
        return EXIT_FAILED
    if dry_run:
        return EXIT_FAILED if failures else EXIT_OK

    try:
        last_stored = {} if full else await read_last_stored(session_factory)
        window = select_window(observations, last_stored, full=full)
        counts = await persist(session_factory, window, today=today, now=now)
    except Exception as exc:  # noqa: BLE001
        # Cas le plus probable : schéma non déployé (la table naît au
        # `create_all` du démarrage de l'app).
        logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
        return EXIT_NO_DATABASE
    _write(
        f"  {len(window)} lues dans la fenêtre | insert {counts['insert']} "
        f"| update {counts['update']} | inchangées {counts['unchanged']}"
    )
    return EXIT_FAILED if failures else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Charge le noyau OFR dans ofr_observations.")
    parser.add_argument("--dry-run", action="store_true", help="lit et parse, n'écrit rien.")
    parser.add_argument("--full", action="store_true", help="réécrit tout l'historique servi.")
    parser.add_argument("--today", help="jour de lecture (ISO), pour rejouer.")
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
            fetch=fetch_from_ofr,
            today=today,
            dry_run=args.dry_run,
            full=args.full,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
