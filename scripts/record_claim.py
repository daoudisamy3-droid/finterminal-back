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
- `--dry-run` valide et affiche sans ouvrir de transaction ;
- `--draw-id N` (lot 11c-3d-2) joue un tirage de `scripts.record_draw` : même
  titre, même horizon, un agent de la paire, et le côté que la PIÈCE lui a
  donné — sinon refus (code 2), rien d'écrit. La liaison
  (`committee_claim_draw`) s'écrit dans la MÊME transaction que l'affirmation.
  Une affirmation sans `--draw-id` reste permise et ne compte pas au classement.
- `--new-risk "<étiquette>"` (lot 11d-2) : le baissier d'un tirage APPORTE un
  risque, refusé si sa clé est dans le dossier du titre STRICTEMENT avant le
  `drawn_at` (`committee_risks.claim_risk`). Exigé du baissier d'un tirage,
  refusé du haussier et sans `--draw-id`. La liaison `committee_claim_risk`
  porte l'étiquette et sa clé ; le risque entre au dossier (`committee_risk`)
  sauf si sa clé y est déjà, inscrite après le tirage — le tout dans la MÊME
  transaction que l'affirmation.

Codes de sortie : 0 succès, 2 saisie refusée, 3 base indisponible, 1 le reste.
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
from app.db.models import (
    CommitteeClaim,
    CommitteeClaimDraw,
    CommitteeClaimRisk,
    CommitteeDraw,
    CommitteeRisk,
)
from app.services.committee_claims import (
    CATALOGUE,
    COMPARATORS,
    SIDES,
    CommitteeClaimError,
    validate_claim,
)
from app.services.committee_draws import CommitteeDrawError, check_claim_against_draw
from app.services.committee_risks import (
    CommitteeRiskError,
    claim_risk,
    frozen_risks,
    validate_risk,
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


async def _write(
    fields: dict[str, Any], draw_id: int | None = None, new_risk: str | None = None
) -> int:
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error(
            "DATABASE_URL absente : impossible d'ecrire. Renseigner .env avant "
            "de relancer."
        )
        return 3
    async with session_factory() as session:
        side = None
        risk = None
        to_dossier = None
        if draw_id is not None:
            draw = (
                await session.execute(select(CommitteeDraw).where(CommitteeDraw.id == draw_id))
            ).scalar_one_or_none()
            if draw is None:
                logger.error("saisie refusee : tirage #%s introuvable", draw_id)
                return 2
            try:
                side = check_claim_against_draw(fields, draw.to_dict())
            except CommitteeDrawError as exc:
                logger.error("saisie refusee : %s (tirage #%s)", exc, draw_id)
                return 2
            dossier = (
                await session.execute(
                    select(CommitteeRisk).where(CommitteeRisk.symbol == draw.symbol)
                )
            ).scalars().all()
            rows = [row.to_dict() | {"recorded_at": row.recorded_at} for row in dossier]
            try:
                risk = claim_risk(
                    side, new_risk, frozen_risks(rows, symbol=draw.symbol, drawn_at=draw.drawn_at)
                )
            except CommitteeRiskError as exc:
                logger.error("saisie refusee : %s (tirage #%s)", ascii(str(exc)), draw_id)
                return 2
            # Au dossier aussi, sinon le meme risque "neuf" resservirait a chaque
            # tirage suivant du titre ; sauf si sa cle y est deja, inscrite APRES
            # le tirage — le dossier la porte, la liaison porte la sienne.
            if risk is not None and not any(r["label_key"] == risk["label_key"] for r in rows):
                to_dossier = validate_risk({"symbol": draw.symbol, "label": risk["label"]})
        try:
            result = await session.execute(insert(CommitteeClaim).values(**fields))
            claim_id = result.inserted_primary_key[0]
            if draw_id is not None:
                await session.execute(
                    insert(CommitteeClaimDraw).values(
                        claim_id=claim_id, draw_id=draw_id, side=side
                    )
                )
            if risk is not None:
                await session.execute(
                    insert(CommitteeClaimRisk).values(claim_id=claim_id, **risk)
                )
            if to_dossier is not None:
                await session.execute(insert(CommitteeRisk).values(**to_dossier))
            await session.commit()
        except IntegrityError:
            # (draw_id, side) UNIQUE : ce tirage a deja son haussier ou son
            # baissier ; ou le meme risque vient d'entrer au dossier par une
            # ecriture croisee. Rien n'est ecrit, l'affirmation non plus.
            await session.rollback()
            logger.error(
                "saisie refusee : le tirage #%s a deja une affirmation %s, ou "
                "le risque vient d'entrer au dossier par une autre ecriture "
                "(relancer pour le savoir)",
                draw_id, side,
            )
            return 2
    print(f"\nInscrite : affirmation #{claim_id}.")
    if draw_id is not None:
        print(f"  liee au tirage #{draw_id} ({side}).")
    if risk is not None:
        print(f"  risque neuf : {ascii(risk['label'])}.")
        if to_dossier is None:
            print("  deja au dossier, inscrit APRES le tirage : pas de seconde ligne.")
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
    parser.add_argument(
        "--draw-id",
        type=int,
        default=None,
        help="le tirage (scripts.record_draw) que cette affirmation joue",
    )
    parser.add_argument(
        "--new-risk",
        default=None,
        help="le risque neuf du BAISSIER d'un tirage, verbatim (exige --draw-id)",
    )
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

    # Ce qui se juge sans base, avant toute lecture : sans tirage aucun
    # `drawn_at`, donc aucune liste figee ne jugerait le risque ; avec un
    # tirage, le cote inscrit doit de toute facon etre celui de la piece.
    if args.new_risk is not None and args.draw_id is None:
        logger.error("saisie refusee : new-risk exige --draw-id (aucun tirage, aucune liste figee)")
        return 2
    if args.draw_id is not None:
        try:
            claim_risk(fields["side"], args.new_risk, [])
        except CommitteeRiskError as exc:
            logger.error("saisie refusee : %s", ascii(str(exc)))
            return 2

    _render(fields)
    if args.new_risk is not None:
        print(f"  new_risk        : {ascii(args.new_risk.strip())}")
    if args.dry_run:
        print("\n--dry-run : rien n'a ete ecrit.")
        if args.draw_id is not None:
            print(f"  le tirage #{args.draw_id} n'a PAS ete lu : correspondance non verifiee.")
        if args.new_risk is not None:
            print("  le dossier du titre n'a PAS ete lu : nouveaute du risque non verifiee.")
        return 0
    return asyncio.run(_write(fields, args.draw_id, args.new_risk))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
