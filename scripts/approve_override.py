"""Approuve UNE demande de dérogation à la porte de limites (lot 16-2a, `#716`).

« L'agent peut demander, jamais approuver. Si la demande vient de Samy,
l'approbation n'est possible qu'après un délai de réflexion de 24 h
[À CALIBRER] avec reconfirmation explicite. »

    python -m scripts.approve_override --override-id 7 --approved-by samy \
        --confirm "RIO 1500.00"

Garanties :
- `--approved-by` n'admet que `samy`, et la base le vérifie aussi (CHECK) ;
- **reconfirmation** : le symbole et le montant maximal de la demande, retapés,
  deux décimales — exigée pour toute approbation, pas seulement celles de Samy ;
- une demande de Samy ne s'approuve qu'une fois 24 h écoulées depuis son
  `requested_at`, sur l'horloge de la BASE ;
- une demande expirée ne s'approuve pas ; une demande ne s'approuve qu'une
  fois (`override_id` UNIQUE) ;
- **ajout seul** : l'approbation est une ligne de plus, chaînée, jamais une
  colonne réécrite sur la demande.

Ce que le script ne sait pas : QUI le lance. C'est écrit dans
`app/services/compliance_override.py`.

Codes de sortie : 0 succès, 2 approbation refusée, 3 base indisponible, 1 le reste.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from typing import Any, Iterable

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import ComplianceOverride, ComplianceOverrideApproval
from app.services.compliance_override import (
    APPROVED_BY,
    ComplianceOverrideError,
    check_approval,
)
from scripts.request_override import db_now

logger = logging.getLogger("approve_override")


async def _write(override_id: int, approved_by: str, confirmation: str) -> int:
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error(
            "DATABASE_URL absente : impossible d'ecrire. Renseigner .env avant "
            "de relancer."
        )
        return 3
    async with session_factory() as session:
        request = await session.get(ComplianceOverride, override_id)
        if request is None:
            logger.error("aucune demande de derogation #%s", override_id)
            return 2
        approval = (
            await session.execute(
                select(ComplianceOverrideApproval).where(
                    ComplianceOverrideApproval.override_id == override_id
                )
            )
        ).scalar_one_or_none()
        now = await db_now(session)
        try:
            row = check_approval(
                request.to_dict(),
                approval.to_dict() if approval is not None else None,
                approved_by,
                confirmation,
                now,
            )
        except ComplianceOverrideError as exc:
            logger.error("approbation refusee : %s", ascii(str(exc)))
            return 2
        try:
            await session.execute(insert(ComplianceOverrideApproval).values(**row))
            await session.commit()
        except IntegrityError:
            # Deux approbations croisées : `override_id` UNIQUE tranche.
            await session.rollback()
            logger.error("derogation #%s deja approuvee (approbation concurrente)", override_id)
            return 2
    print(
        f"\nApprouvee : derogation #{override_id}, {row['confirmation']} EUR au plus, "
        f"jusqu'au {request.expires_at.isoformat()}."
    )
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(
        description=(
            "Approuve une demande de derogation a la porte de limites. Ajout "
            "seul : ce script ne sait ni modifier ni retirer une approbation."
        )
    )
    parser.add_argument("--override-id", required=True, type=int)
    parser.add_argument("--approved-by", required=True, choices=list(APPROVED_BY))
    parser.add_argument(
        "--confirm", required=True, help='le symbole et le montant retapes, ex. "RIO 1500.00"'
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    return asyncio.run(_write(args.override_id, args.approved_by, args.confirm))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
