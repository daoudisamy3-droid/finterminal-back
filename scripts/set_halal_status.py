"""Saisie MANUELLE du statut halal d'un titre — le seul chemin d'écriture.

Il n'existe **aucun endpoint d'écriture et aucun outil MCP d'écriture** pour
cette donnée, et ce script est la raison pour laquelle on peut s'en passer.
Les deux motifs, dans l'ordre de force :

1. **La clé partagée n'est pas un secret.** Elle part en clair dans le bundle
   du SPA (`app/middleware.py` : « une gêne, pas un secret »). Un PUT derrière
   elle serait ouvert à quiconque ouvre les devtools — acceptable pour une
   cible d'épargne, pas pour un verdict de conformité religieuse.
2. **Un agent ne pose pas ce verdict.** La garantie vient de l'ABSENCE d'outil
   MCP, pas d'un contrôle d'accès. Un script local qu'un humain lance depuis
   son poste ne peut pas être appelé par un modèle.

AUCUN APPEL RÉSEAU. Ce script n'a pas de client HTTP, n'interroge aucun
certificateur, aucune API de marché, aucun LLM. Il ne parle qu'à la base de
l'application. Le verdict vient des yeux du product owner, et de nulle part
ailleurs — c'est tout l'objet du chantier.

EXÉCUTION MANUELLE UNIQUEMENT, jamais au boot, jamais en cron :

    python -m scripts.set_halal_status --symbol AIXA \
        --verdict COMPLIANT \
        --source "Musaffa, abonnement personnel, écran stock-overview" \
        --verified-at 2026-09-07

    python -m scripts.set_halal_status --symbol TMDX --verdict QUESTIONABLE \
        --source "..." --verified-at 2026-09-07 --valid-for-days 30 \
        --notes "à 7,7 % du seuil de dette, cf. Phase 0 §5.2"

    python -m scripts.set_halal_status --symbol AIXA ... --dry-run

Garanties :
- **rien n'est écrit si un champ obligatoire manque, est vide, ou porte une
  valeur inconnue** — la garde est `halal_status.validate_entry`, testée seule
  et sans base ;
- la ligne est affichée AVANT et APRÈS écriture, et l'état dérivé avec elle ;
- `--dry-run` valide et affiche sans jamais ouvrir de transaction ;
- l'upsert est idempotent : relancer la même saisie ne crée pas de doublon
  dans `halal_status` ;
- chaque saisie écrite laisse sa trace dans `halal_status_history`, en ajout
  seul, dans la même transaction (lot 16-1a) : relancer la même saisie est une
  re-vérification, elle se trace ;
- aucune autre table n'est touchée. `transactions` n'est ni lue ni écrite ici.

Codes de sortie : 0 succès, 2 saisie refusée, 3 base indisponible, 1 le reste.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import date, datetime, timezone
from typing import Any, Iterable

from sqlalchemy import func, select

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import HalalStatus, HalalStatusHistory
from app.services.halal_status import (
    DEFAULT_VALID_FOR_DAYS,
    VERDICTS,
    HalalStatusError,
    build_payload,
)

logger = logging.getLogger("set_halal_status")


def _parse_day(raw: str) -> date:
    """`YYYY-MM-DD` strict. Une date approximative n'est pas une date de vérification."""
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"date invalide {raw!r} — format attendu AAAA-MM-JJ"
        ) from exc


def _render(label: str, symbol: str, row: dict[str, Any] | None, today: date) -> None:
    """Affiche la ligne et l'état qu'elle produit, ou son absence.

    L'état est affiché à côté du verdict parce que c'est lui qui décide de ce
    que l'API servira : une saisie datée d'il y a six mois avec 90 jours de
    validité est écrite avec succès ET immédiatement périmée. Le product owner
    doit le voir au moment de la saisie, pas le découvrir dans le payload.
    """
    print(f"\n--- {label} ---")
    if row is None:
        print(f"  {symbol} : AUCUNE LIGNE (état « jamais vérifié »)")
        return
    payload = build_payload(symbol, row, today)
    print(f"  symbol          : {payload['symbol']}")
    print(f"  verdict         : {payload['verdict']}")
    print(f"  state           : {payload['state']}")
    print(f"  verified_at     : {payload['verified_at']}  (âge {payload['age_days']} j)")
    print(f"  valid_for_days  : {payload['valid_for_days']}")
    print(f"  expires_at      : {payload['expires_at']}")
    if payload["expired_since_days"] is not None:
        print(f"  expired_since   : {payload['expired_since_days']} j")
    print(f"  verified_source : {payload['verified_source']}")
    print(f"  isin            : {payload['isin']}")
    print(f"  company         : {payload['company']}")
    print(f"  notes           : {payload['notes']}")


async def _write(fields: dict[str, Any], dry_run: bool, today: date) -> int:
    """Lit la ligne existante, l'affiche, écrit, relit et réaffiche."""
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error(
            "DATABASE_URL absente : impossible d'écrire. "
            "Renseigner .env avant de relancer."
        )
        return 3

    symbol = fields["symbol"]
    async with session_factory() as session:
        existing = (
            await session.execute(
                select(HalalStatus).where(HalalStatus.symbol == symbol)
            )
        ).scalar_one_or_none()
        _render("AVANT", symbol, existing.to_dict() if existing else None, today)

        if dry_run:
            print("\n--- DRY RUN : rien n'a été écrit ---")
            return 0

        if existing is None:
            session.add(HalalStatus(**fields))
            action = "créée"
        else:
            for key, value in fields.items():
                setattr(existing, key, value)
            # `onupdate` ne se déclenche que si SQLAlchemy voit un changement ;
            # une re-saisie strictement identique ne bougerait donc pas
            # `updated_at`. On le pose explicitement : relancer la commande est
            # une re-vérification, et elle doit se dater.
            existing.updated_at = datetime.now(timezone.utc)
            action = "mise à jour"

        # La trace de CETTE saisie, dans la même transaction (lot 16-1a) :
        # `halal_status` est écrasée, l'historique ne l'est jamais.
        session.add(HalalStatusHistory(**fields))
        await session.commit()

        traces = (
            await session.execute(
                select(func.count())
                .select_from(HalalStatusHistory)
                .where(HalalStatusHistory.symbol == symbol)
            )
        ).scalar_one()

        written = (
            await session.execute(
                select(HalalStatus).where(HalalStatus.symbol == symbol)
            )
        ).scalar_one_or_none()

    _render("APRÈS", symbol, written.to_dict() if written else None, today)
    print(f"\nLigne {action} pour {symbol}. Historique : {traces} saisie(s).")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Saisie manuelle du statut halal d'un titre (aucun appel réseau)"
    )
    # Les quatre obligatoires. `required=True` côté argparse ET `validate_entry`
    # côté logique : argparse attrape l'option absente, la validation attrape
    # l'option présente mais vide (`--source "   "` passe l'un et pas l'autre).
    parser.add_argument(
        "--symbol",
        required=True,
        help="symbole sous sa FORME PORTEFEUILLE (AIXA, pas AIXA.DE)",
    )
    parser.add_argument(
        "--verdict", required=True, help=f"l'un de {', '.join(VERDICTS)}"
    )
    parser.add_argument(
        "--source",
        required=True,
        help="qui a vérifié, où, comment — texte libre, jamais vide",
    )
    parser.add_argument(
        "--verified-at",
        required=True,
        type=_parse_day,
        help="jour de la vérification manuelle (AAAA-MM-JJ)",
    )
    parser.add_argument(
        "--valid-for-days",
        type=int,
        default=None,
        help=f"péremption de CETTE ligne (défaut {DEFAULT_VALID_FOR_DAYS})",
    )
    parser.add_argument("--isin", default=None, help="audit, clé de contrôle vérifiée")
    parser.add_argument("--company", default=None, help="raison sociale à la saisie")
    parser.add_argument("--notes", default=None, help="réserves du vérificateur")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="valide et affiche, n'écrit rien",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    today = date.today()
    try:
        fields = validate_args(args, today)
    except HalalStatusError as exc:
        logger.error("SAISIE REFUSÉE — %s. Rien n'a été écrit.", exc)
        return 2

    try:
        return asyncio.run(_write(fields, args.dry_run, today))
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC écriture : %s", exc)
        return 1


def validate_args(args: argparse.Namespace, today: date) -> dict[str, Any]:
    """Passe les arguments à la garde du service. Fonction séparée pour être testée.

    Elle ne valide rien elle-même : tout le contrat vit dans
    `halal_status.validate_entry`, et le dupliquer ici en ferait deux vérités
    dont l'une finirait par diverger.
    """
    from app.services.halal_status import validate_entry

    return validate_entry(
        symbol=args.symbol,
        verdict=args.verdict,
        verified_source=args.source,
        verified_at=args.verified_at,
        valid_for_days=args.valid_for_days,
        isin=args.isin,
        company=args.company,
        notes=args.notes,
        today=today,
    )


if __name__ == "__main__":
    sys.exit(main())
