"""Inscrit UNE demande de dérogation à la porte de limites (lot 16-2a, `#716`).

Même construction que les autres registres du fonds : **aucune route
d'écriture, aucun outil MCP d'écriture**, un script local, une table en ajout
seul, l'horodatage de la base. La demande ne lève RIEN : elle attend une
approbation (`scripts.approve_override`), et une demande de Samy ne s'approuve
qu'après le délai de réflexion de 24 h [À CALIBRER].

    python -m scripts.request_override --requested-by agent --ticker RIO \
        --max-amount-eur 1500 --expires-at 2026-12-15T18:00:00+01:00 \
        --reason "Ligne à 21 % après l'achat, limite 20 % : ..."

Garanties :
- **seule la porte de limites se déroge** : `--gate` n'admet que `limits`, et la
  base le vérifie aussi (CHECK) ; une exclusion publiée ou un statut halal ne
  passent pas par ici ;
- un ticker, un montant maximal positif, une justification non vide et une
  expiration AVEC son fuseau, tous obligatoires ;
- une demande de Samy qui expire avant la fin de son délai de réflexion est
  refusée (elle ne pourrait jamais être approuvée) ;
- **ajout seul** : ni `--update`, ni `--delete`, ni `--force` ;
- `--dry-run` valide sur l'horloge du POSTE (aucune base ouverte) et le dit.

Codes de sortie : 0 succès, 2 demande refusée, 3 base indisponible, 1 le reste.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import func, insert, select

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import ComplianceOverride
from app.services.compliance_override import (
    COOLING_OFF,
    GATES,
    REQUESTED_BY,
    ComplianceOverrideError,
    validate_request,
)

logger = logging.getLogger("request_override")


async def db_now(session: Any) -> datetime:
    """L'horloge de la BASE, jamais celle du poste. Sans fuseau = UTC (SQLite)."""
    value = (await session.execute(select(func.now()))).scalar_one()
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _render(fields: dict[str, Any]) -> None:
    # Pas d'accent dans les libellés : la console du poste est en cp1252.
    print("\n--- demande de derogation a inscrire ---")
    print(f"  requested_by    : {fields['requested_by']}")
    print(f"  scope_ticker    : {fields['scope_ticker']}")
    print(f"  max_amount_eur  : {fields['max_amount_eur']:.2f}")
    print(f"  gate_overridden : {fields['gate_overridden']}")
    print(f"  expires_at      : {fields['expires_at'].isoformat()}")
    print(f"  reason          : {ascii(fields['reason'])}")
    print("  requested_at    : pose par la BASE a l'insertion (jamais ici)")


async def _write(raw: dict[str, Any]) -> int:
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error(
            "DATABASE_URL absente : impossible d'ecrire. Renseigner .env avant "
            "de relancer."
        )
        return 3
    async with session_factory() as session:
        now = await db_now(session)
        try:
            fields = validate_request(raw, now)
        except ComplianceOverrideError as exc:
            logger.error("demande refusee : %s", ascii(str(exc)))
            return 2
        _render(fields)
        result = await session.execute(insert(ComplianceOverride).values(**fields))
        await session.commit()
        override_id = result.inserted_primary_key[0]
    print(f"\nInscrite : demande de derogation #{override_id}.")
    if fields["requested_by"] == "samy":
        hours = COOLING_OFF.total_seconds() / 3600
        print(f"Approbation possible dans {hours:.0f} h, pas avant.")
    # La reconfirmation n'est PAS pré-remplie : la recopier ne confirmerait rien.
    print(
        "Approuver : python -m scripts.approve_override --override-id "
        f'{override_id} --approved-by samy --confirm "<SYMBOLE> <MONTANT, deux decimales>"'
    )
    return 0


def _parse_expiry(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def main(argv: Iterable[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(
        description=(
            "Inscrit une demande de derogation a la porte de limites du fonds "
            "fictif. Ajout seul : ce script ne sait ni modifier ni supprimer."
        )
    )
    parser.add_argument("--requested-by", required=True, choices=list(REQUESTED_BY))
    parser.add_argument("--ticker", required=True, help="symbole, forme portefeuille")
    parser.add_argument("--max-amount-eur", required=True, type=float)
    parser.add_argument("--reason", required=True, help="la justification, verbatim")
    parser.add_argument(
        "--expires-at",
        required=True,
        help="ISO 8601 avec fuseau, ex. 2026-12-15T18:00:00+01:00",
    )
    parser.add_argument("--gate", default=GATES[0], help="seule valeur admise : limits")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    raw = {
        "requested_by": args.requested_by,
        "scope_ticker": args.ticker,
        "max_amount_eur": args.max_amount_eur,
        "gate_overridden": args.gate,
        "reason": args.reason,
        "expires_at": _parse_expiry(args.expires_at),
    }
    if args.dry_run:
        try:
            fields = validate_request(raw, datetime.now(tz=timezone.utc))
        except ComplianceOverrideError as exc:
            logger.error("demande refusee : %s", ascii(str(exc)))
            return 2
        _render(fields)
        print("\n--dry-run : horloge du POSTE, rien n'a ete ecrit.")
        return 0
    return asyncio.run(_write(raw))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
