"""Inscrit UNE affirmation du comité noté — le seul chemin d'écriture (lot 11b).

Même construction que `scripts/record_proposal.py`, pour la même raison : il
n'existe **aucune route d'écriture et aucun outil MCP d'écriture**, et une
affirmation qui sert à JUGER un agent ne peut pas être inscrite par une surface
que l'agent atteint. Un script local, une table en ajout seul, l'horodatage de
la base. Coût assumé : on n'inscrit que depuis une session qui a
`DATABASE_URL`, donc depuis le poste.

AUCUN APPEL RÉSEAU, AUCUN PRIX LU. Le point de départ du rendement est la
première clôture POSTÉRIEURE à l'inscription, lue par la résolution (lot 11c).

    python -m scripts.record_claim --symbol RIO --agent "comité · baissier" \\
        --side BEAR --variable total_return --comparator "<=" --threshold -15 \\
        --horizon-days 90 --return-basis total \\
        --argument "Le minerai de fer recule et le dividende ne compensera pas."

Garanties :
- **ajout seul** : ni `--update`, ni `--delete`, ni `--force`, et il n'y en aura
  pas ;
- l'horodatage n'est jamais fourni, et l'outil qui tranche vient du catalogue
  (`committee_claims.CATALOGUE`), jamais de la ligne de commande ;
- une variable hors catalogue, ou fermée (un NIVEAU de cours, un rendement de
  PRIX), est refusée avec sa raison mesurée ;
- `--dry-run` valide et affiche sans ouvrir de transaction.

Codes de sortie : 0 succès, 2 saisie refusée, 3 base indisponible, 1 le reste.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from typing import Any, Iterable

from sqlalchemy import insert

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import CommitteeClaim
from app.services.committee_claims import (
    CATALOGUE,
    COMPARATORS,
    SIDES,
    CommitteeClaimError,
    validate_claim,
)

logger = logging.getLogger("record_claim")


def _render(fields: dict[str, Any]) -> None:
    # Pas d'accent ni de flèche dans les valeurs calculées ici : la console du
    # poste est en cp1252 (doctrine). Les libellés restent en ASCII.
    print("\n--- affirmation a inscrire ---")
    for name in (
        "symbol",
        "agent",
        "side",
        "variable",
        "comparator",
        "threshold",
        "unit",
        "return_basis",
        "horizon_days",
        "resolution_tool",
        "argument",
        "notes",
    ):
        print(f"  {name:<16}: {fields[name]}")
    print(
        f"  lecture         : {fields['variable']} {fields['comparator']} "
        f"{fields['threshold']:+.2f} % sur {fields['horizon_days']} j"
    )
    print("  recorded_at     : pose par la BASE a l'insertion (jamais ici)")


async def _write(fields: dict[str, Any]) -> int:
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error(
            "DATABASE_URL absente : impossible d'ecrire. Renseigner .env avant "
            "de relancer."
        )
        return 3
    async with session_factory() as session:
        result = await session.execute(insert(CommitteeClaim).values(**fields))
        claim_id = result.inserted_primary_key[0]
        await session.commit()
    print(f"\nInscrite : affirmation #{claim_id}.")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(
        description=(
            "Inscrit une affirmation du comite note. Ajout seul : ce script ne "
            "sait ni modifier ni supprimer."
        )
    )
    parser.add_argument("--symbol", required=True, help="symbole, forme portefeuille")
    parser.add_argument("--agent", required=True, help="l'agent qui affirme")
    parser.add_argument("--side", required=True, choices=list(SIDES))
    parser.add_argument(
        "--variable", required=True, help=f"catalogue : {', '.join(sorted(CATALOGUE))}"
    )
    parser.add_argument("--comparator", required=True, choices=list(COMPARATORS))
    parser.add_argument(
        "--threshold",
        required=True,
        type=float,
        help="en POINTS de pourcentage : -15 veut dire -15 %%",
    )
    parser.add_argument("--horizon-days", required=True, type=int)
    parser.add_argument("--return-basis", required=True, help="seul 'total' est accepte")
    parser.add_argument("--argument", required=True, help="l'argument, verbatim")
    parser.add_argument("--notes", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        fields = validate_claim(
            {
                "symbol": args.symbol,
                "agent": args.agent,
                "side": args.side,
                "variable": args.variable,
                "comparator": args.comparator,
                "threshold": args.threshold,
                "horizon_days": args.horizon_days,
                "return_basis": args.return_basis,
                "argument": args.argument,
                "notes": args.notes,
            }
        )
    except CommitteeClaimError as exc:
        logger.error("saisie refusee : %s", exc)
        return 2

    _render(fields)
    if args.dry_run:
        print("\n--dry-run : rien n'a ete ecrit.")
        return 0
    return asyncio.run(_write(fields))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
