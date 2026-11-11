"""Tranche et fige les affirmations échues du comité noté (lot 11c-2b).

    python -m scripts.resolve_claims

Lit les affirmations sans verdict, la série `1day` de rendement total (jambe
yfinance, celle que sert `ticker_ohlcv`), et écrit en AJOUT SEUL dans
`committee_verdict` celles que la règle tranche. Logique :
`app/services/committee_pass.py`. Décision : `docs/comite-verdicts.md`.

IDEMPOTENT PAR LE SCHÉMA : `claim_id` est UNIQUE, et seules les affirmations
sans verdict sont lues. Une relance ne change rien ; `pending` et `unresolved`
ne s'écrivent pas et se recalculent au passage suivant.

Planifié comme DEUXIÈME étape du job `fund_valuation` (23:30 UTC, lundi à
vendredi), après la valorisation du livre — lot 11c-2b2,
`docs/phase0/comite-job-soir.md`. Reste lançable à la main.

Codes de sortie : 0 succès (zéro verdict compris), 3 base indisponible, 1 le reste.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime
from typing import Iterable

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.cache import Cache
from app.db import database as db_module
from app.services.committee_pass import run_pass
from app.services.yfinance_service import YFinanceService

logger = logging.getLogger("resolve_claims")


async def _run(now: datetime | None) -> int:
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error("DATABASE_URL absente : rien a trancher.")
        return 3
    # `Cache()` non connecté est un no-op : le passage lit la source fraîche,
    # comme le job du soir du livre fictif.
    yfinance = YFinanceService(cache=Cache())
    try:
        report = await run_pass(session_factory, yfinance, now=now)
    finally:
        close = getattr(yfinance, "close", None)
        if close is not None:
            try:
                await close()
            except Exception as e:  # noqa: BLE001
                logger.warning("fermeture yfinance : %s", e)

    # Pas d'accent ni de flèche sur la sortie standard : console cp1252 (doctrine).
    print("\n--- comite note, passage des verdicts ---")
    for key, value in report.items():
        print(f"  {key:24s} : {value}")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Tranche les affirmations echues du comite.")
    parser.add_argument(
        "--now",
        default=None,
        help="instant de reference ISO 8601 AVEC fuseau, pour rejouer un passage.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    moment: datetime | None = None
    if args.now:
        try:
            moment = datetime.fromisoformat(args.now)
        except ValueError:
            logger.error("--now illisible : %r (attendu ISO 8601)", args.now)
            return 1
        if moment.tzinfo is None:
            logger.error("--now sans fuseau : la seance de base en dependrait")
            return 1

    try:
        return asyncio.run(_run(moment))
    except Exception as e:  # noqa: BLE001
        logger.error("passage en echec : %s", e)
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
