"""Inscrit UN risque au dossier d'un titre — le seul chemin d'écriture (lot 11d-1).

Même construction que `scripts/record_draw.py`, pour la même raison : il
n'existe **aucune route d'écriture et aucun outil MCP d'écriture**, et un
dossier qui décide si le risque d'un baissier est neuf ne peut pas être écrit
par une surface que l'agent atteint. Un script local, une table en ajout seul,
l'horodatage de la base.

Le dossier qui juge un baissier est celui des inscriptions STRICTEMENT
antérieures à son tirage (Phase 0 `docs/phase0/comite-risques.md` §4.1) : une
inscription faite après compte pour les tirages suivants, pas pour celui-là.

    python -m scripts.record_risk --symbol RIO --label "risque de change"

Garanties :
- **ajout seul** : ni `--update`, ni `--delete`, ni `--force`, et il n'y en aura
  pas ; la clé est calculée, jamais saisie ;
- une retape d'un risque déjà au dossier du titre (même clé
  `nfkc_casefold_espaces`) est refusée en 2 et nomme la ligne qui le porte ;
  `UNIQUE(symbol, label_key)` la refuse aussi si deux inscriptions se croisent ;
- `--dry-run` valide et affiche l'étiquette et sa clé, sans base.

Codes de sortie : 0 succès, 2 saisie refusée ou déjà au dossier, 3 base
indisponible, 1 le reste.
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
from app.db.models import CommitteeRisk
from app.services.committee_risks import CommitteeRiskError, validate_risk

logger = logging.getLogger("record_risk")


def _render(row: dict[str, Any]) -> None:
    # Pas d'accent ni de flèche dans les libellés : la console du poste est en
    # cp1252 (doctrine). L'étiquette elle-même passe par `ascii()`.
    print("\n--- risque a inscrire ---")
    print(f"  symbol      : {row['symbol']}")
    print(f"  label       : {ascii(row['label'])}")
    print(f"  label_key   : {ascii(row['label_key'])}")
    print(f"  comparator  : {row['comparator']}")
    print("  recorded_at : pose par la BASE a l'insertion (jamais ici)")


async def _write(row: dict[str, Any]) -> int:
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error(
            "DATABASE_URL absente : impossible d'ecrire. Renseigner .env avant "
            "de relancer."
        )
        return 3
    async with session_factory() as session:
        existing = (
            await session.execute(
                select(CommitteeRisk).where(
                    CommitteeRisk.symbol == row["symbol"],
                    CommitteeRisk.label_key == row["label_key"],
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            logger.error(
                "deja au dossier de %s : risque #%s, %s",
                row["symbol"], existing.id, ascii(existing.label),
            )
            return 2
        try:
            result = await session.execute(insert(CommitteeRisk).values(**row))
            await session.commit()
        except IntegrityError:
            # Deux inscriptions croisées entre la lecture et l'écriture : le
            # schéma tranche, et la seconde n'écrit rien.
            await session.rollback()
            logger.error("deja au dossier de %s (inscription concurrente)", row["symbol"])
            return 2
        risk_id = result.inserted_primary_key[0]
    print(f"\nInscrit : risque #{risk_id} au dossier de {row['symbol']}.")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(
        description=(
            "Inscrit un risque au dossier d'un titre du comite note. Ajout seul : "
            "ce script ne sait ni modifier ni supprimer."
        )
    )
    parser.add_argument("--symbol", required=True, help="symbole, forme portefeuille")
    parser.add_argument("--label", required=True, help="l'etiquette du risque, verbatim")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        row = validate_risk({"symbol": args.symbol, "label": args.label})
    except CommitteeRiskError as exc:
        logger.error("saisie refusee : %s", ascii(str(exc)))
        return 2

    _render(row)
    if args.dry_run:
        print("\n--dry-run : rien n'a ete ecrit.")
        return 0
    return asyncio.run(_write(row))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
