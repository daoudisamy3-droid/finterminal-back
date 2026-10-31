"""Job du soir du livre fictif — pose les entrées, les sorties, et valorise.

Planifié sur Railway (`fund_valuation` dans `app/services/scheduled_refresh.py`),
et lançable à la main. Trois choses, dans cet ordre :

1. **les entrées** — pour chaque ligne sans prix d'entrée, la première clôture
   POSTÉRIEURE à l'instant de la proposition. C'est la garantie de
   non-connaissance du futur, et c'est la DATE qui la porte ;
2. **les sorties** — même règle, à partir de l'instant de la proposition
   `EXIT` ;
3. **une valorisation par ligne exposée**, pour la dernière séance close.

IDEMPOTENT PAR CONSTRUCTION, et c'est ce qui permet de ne pas lui demander
s'il a déjà tourné :

- une entrée déjà posée n'est jamais réécrite (`WHERE entry_price IS NULL`) ;
- une sortie déjà posée non plus ;
- une valorisation déjà présente heurte `UniqueConstraint(position_id,
  session_date)`.

Une relance le même soir ne change donc rien, et une exécution ratée se
rattrape au tour suivant — la propriété que `scheduled_refresh` cherche partout
ailleurs, obtenue ici par le schéma plutôt que par une décision sur l'âge.

AUCUN PRIX N'EST REPORTÉ. Une ligne sans clôture exactement à la séance du jour
n'est pas valorisée ce soir-là, et la séance est écartée de la série de
rendements plutôt que de servir un total partiel.

Codes de sortie : 0 succès, 3 base indisponible, 1 le reste.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime
from typing import Any, Iterable

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.cache import Cache
from app.db import database as db_module
from app.services.ecb import EcbClient
from app.services.fund_book import FundBookService
from app.services.yfinance_service import YFinanceService

logger = logging.getLogger("value_fund_book")


async def _run(now: datetime | None) -> int:
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error("DATABASE_URL absente : rien à valoriser.")
        return 3

    # `Cache()` est un no-op tant qu'on ne l'a pas connecté, et c'est ce qu'on
    # veut ici : le job lit la source une fois par soir, et un cache de 24 h
    # pourrait lui servir la clôture de la veille pour la séance du jour.
    cache = Cache()
    yfinance = YFinanceService(cache=cache)
    ecb = EcbClient(cache=cache)
    service = FundBookService(session_factory, yfinance, ecb)
    try:
        report = await service.run_evening(now=now)
    finally:
        for client in (yfinance, ecb):
            close = getattr(client, "close", None)
            if close is not None:
                try:
                    await close()
                except Exception as e:  # noqa: BLE001
                    logger.warning("fermeture %s : %s", type(client).__name__, e)

    print("\n--- livre fictif, passage du soir ---")
    for key, value in report.items():
        print(f"  {key:22s} : {value}")

    # Un soir sans aucune ligne n'est PAS un échec : le livre peut être vide,
    # et une sortie non nulle apprendrait à ignorer l'alerte du cron.
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(
        description="Valorise le livre fictif pour la dernière séance close."
    )
    parser.add_argument(
        "--now",
        default=None,
        help=(
            "instant de référence ISO 8601 AVEC fuseau, pour rejouer un soir "
            "précis. Sans fuseau, la règle d'entrée refuse l'instant."
        ),
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    moment: datetime | None = None
    if args.now:
        try:
            moment = datetime.fromisoformat(args.now)
        except ValueError:
            logger.error("--now illisible : %r (attendu ISO 8601)", args.now)
            return 1

    try:
        return asyncio.run(_run(moment))
    except Exception as e:  # noqa: BLE001
        logger.error("passage du soir en échec : %s", e)
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
