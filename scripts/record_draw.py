"""Inscrit UN tirage du comité noté — le seul chemin d'écriture (lot 11c-3d-1).

Même construction que `scripts/record_claim.py`, pour la même raison : il
n'existe **aucune route d'écriture et aucun outil MCP d'écriture**, et un
tirage qui désigne le côté d'un agent ne peut pas être inscrit par une surface
que l'agent atteint. Un script local, une table en ajout seul, l'horodatage de
la base.

Le tirage s'inscrit AVANT les deux arguments : la pièce dit lequel des deux
agents est haussier sur ce titre, l'autre est baissier (Phase 0
`docs/phase0/comite-tirage.md`).

    python -m scripts.record_draw --symbol RIO \\
        --agent "comite - Jupiter" --agent "comite - Saturne" --horizon-days 90

Garanties :
- **ajout seul** : ni `--update`, ni `--delete`, ni `--force`, et il n'y en aura
  pas ; aucun drapeau ne fixe le haussier ;
- la pièce (`secrets.randbelow(2)`) n'est lancée qu'une fois la saisie acceptée
  ET la base disponible : une saisie refusée, un `--dry-run` ou une base absente
  ne voient jamais tomber un côté ;
- `--dry-run` valide et affiche la paire sans lancer la pièce.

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
from app.db.models import CommitteeDraw
from app.services.committee_draws import (
    CommitteeDrawError,
    draw_row,
    toss,
    validate_draw,
)

logger = logging.getLogger("record_draw")


def _render(pair: dict[str, Any]) -> None:
    # Pas d'accent ni de flèche dans les libellés : la console du poste est en
    # cp1252 (doctrine).
    print("\n--- tirage a inscrire ---")
    for name in ("symbol", "agent_a", "agent_b", "horizon_days"):
        print(f"  {name:<13}: {pair[name]}")
    print("  bull_agent   : tire par la piece a l'inscription (jamais ici)")
    print("  drawn_at     : pose par la BASE a l'insertion (jamais ici)")


async def _write(pair: dict[str, Any]) -> int:
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error(
            "DATABASE_URL absente : impossible d'ecrire. Renseigner .env avant "
            "de relancer."
        )
        return 3
    row = draw_row(pair, toss())
    async with session_factory() as session:
        result = await session.execute(insert(CommitteeDraw).values(**row))
        draw_id = result.inserted_primary_key[0]
        await session.commit()
    bear = row["agent_b"] if row["bull_agent"] == row["agent_a"] else row["agent_a"]
    print(f"\nInscrit : tirage #{draw_id}.")
    print(f"  haussier : {row['bull_agent']}")
    print(f"  baissier : {bear}")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(
        description=(
            "Inscrit un tirage du comite note : une piece designe le haussier "
            "de la paire. Ajout seul : ce script ne sait ni modifier ni supprimer."
        )
    )
    parser.add_argument("--symbol", required=True, help="symbole, forme portefeuille")
    parser.add_argument(
        "--agent",
        required=True,
        action="append",
        dest="agents",
        help="un agent de la paire ; a donner DEUX fois",
    )
    parser.add_argument("--horizon-days", required=True, type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        pair = validate_draw(
            {"symbol": args.symbol, "agents": args.agents, "horizon_days": args.horizon_days}
        )
    except CommitteeDrawError as exc:
        logger.error("saisie refusee : %s", exc)
        return 2

    _render(pair)
    if args.dry_run:
        print("\n--dry-run : rien n'a ete ecrit, la piece n'a pas ete lancee.")
        return 0
    return asyncio.run(_write(pair))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
