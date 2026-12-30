"""Enregistre UNE proposition de l'équipe du fonds — le seul chemin d'écriture.

Il n'existe **aucun endpoint d'écriture et aucun outil MCP d'écriture** pour
cette donnée, et ce script est la raison pour laquelle on peut s'en passer.
Mesuré en Phase 0 §6 (`docs/phase0/equipe-fonds.md`) : sur les 86 `relay_get`
du serveur MCP, il y a **zéro** relais en écriture, dans aucun verbe.

Les trois chemins possibles ont été pesés, et les deux premiers ruinent la
garantie que le journal existe pour porter :

1. **une route derrière la clé partagée** — la clé part en clair dans le
   bundle du SPA (`app/middleware.py` : « une gêne, pas un secret »). Un
   journal qui sert à JUGER l'équipe serait falsifiable par quiconque ouvre
   les devtools, et son horodatage serait auto-déclaré ;
2. **une saisie humaine** (le modèle de `set_halal_status`) — l'horodatage
   deviendrait celui de la TRANSCRIPTION, et « prix d'entrée = première
   clôture APRÈS la proposition » tomberait avec. On garderait un journal
   inattaquable d'une date fausse. Le cas de `halal_status` ne se recopie pas :
   un statut halal est un verdict HUMAIN recopié d'un certificateur, une
   proposition est une sortie de MACHINE dont toute la valeur tient à
   l'instant de production ;
3. **un script local lancé par la session qui propose** — aucune surface
   publique, aucune clé nouvelle, et l'horodatage est celui de la BASE.

C'est le troisième. Coût assumé et nommé : une proposition ne peut être
enregistrée que depuis une session qui a `DATABASE_URL`, donc depuis le poste.
C'est déjà la condition de toutes les ingestions du dépôt (`refresh_*`).

AUCUN APPEL RÉSEAU, AUCUN PRIX LU. Ce script ne connaît pas le cours du titre
qu'on lui donne, et c'est voulu : le prix d'entrée est posé plus tard, par le
job du soir, à la première clôture postérieure à CET instant.

    python -m scripts.record_proposal --symbol MPWR --role "FO · analyste actions" \
        --action BUY --conviction 4 --horizon-days 180 \
        --thesis "Marge brute en hausse six trimestres, dette nette négative."

    python -m scripts.record_proposal --symbol MPWR --role "FO · analyste actions" \
        --action EXIT --conviction 2 --horizon-days 1 \
        --thesis "Thèse invalidée : la marge se contracte."

Garanties :
- **ajout seul** : ce script n'a ni `--update`, ni `--delete`, ni `--force`, et
  n'en aura pas ;
- **l'horodatage n'est jamais fourni** : `recorded_at` est un `server_default`
  de la base, et la garde refuse un champ `recorded_at` en entrée ;
- rien n'est écrit si un champ obligatoire manque, est vide une fois
  `strip()` appliqué, ou porte une valeur hors bornes
  (`fund_journal.validate_proposal`, testé seul et sans base) ;
- un `BUY` crée sa ligne fictive EN ATTENTE D'ENTRÉE dans la même transaction :
  une proposition sans ligne, ou une ligne sans proposition, n'existe jamais ;
- un `EXIT` exige une ligne ouverte du MÊME poste sur ce symbole, et refuse
  d'en solder une deuxième fois ;
- un `BUY` passe d'abord la **porte de conformité** (R90,
  `app/services/fund_compliance.py`, décision de Daoudi sur `#1091`) : titre sur
  une liste d'exclusion, ou statut charia absent, non conforme ou périmé → la
  proposition n'est pas écrite, le REFUS l'est (`fund_refusal`, motif et date),
  code 2. Aucune dérogation ne la lève (`#716`). Un `EXIT` ne la passe pas :
  sortir d'un titre devenu exclu doit rester possible ;
- il passe ensuite la **porte de limites** (lot 15-1,
  `app/services/fund_limits.py`, décision de Daoudi sur `#714`) : BLOCK →
  rien n'est écrit, code 2 ; REVIEW → écrit, et les raisons sont affichées ;
- `--override-id N` (lot 16-2b, `#716`) : un BUY bloqué par une LIMITE passe
  si la dérogation N est approuvée et non expirée (horloge de la base), porte
  sur le même symbole, et si son cumul levé plus ce montant tient sous son
  plafond. La liaison proposition ↔ dérogation s'écrit dans la même
  transaction, chaînée. Le manque de liquidités ne se déroge pas
  (`compliance_override.check_use`) ; une porte qui ne bloque pas non plus :
  rien n'est alors consommé, rien n'est écrit, code 2 ;
- **chaque verdict entre au journal des verdicts** (R121-2, `decision_log`) :
  une proposition écrite y porte, dans la même transaction, le verdict de la
  porte de limites, les règles déclenchées, l'instantané du fonds et la
  version des règles ; un BUY BLOQUÉ y entre aussi, sans proposition. La
  prévision (`--probability`, `--range P10 P50 P90`, `--prompt-version`,
  `--model`) est optionnelle et reste NULL quand elle manque ;
- `--dry-run` valide et affiche sans ouvrir de transaction (donc sans la
  porte, qui lit la base, ni la dérogation).

Codes de sortie : 0 succès, 2 saisie refusée, 3 base indisponible, 1 le reste.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from typing import Any, Iterable

from sqlalchemy import func, insert, select, update

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import (
    ComplianceOverride,
    ComplianceOverrideApproval,
    ComplianceOverrideUse,
    DecisionLog,
    FundPosition,
    FundProposal,
    FundRefusal,
    FundValuation,
    Transaction,
    Universe,
)
from app.routes.exclusions import check_exclusions
from app.routes.halal import get_halal_status
from app.services.compliance_override import ComplianceOverrideError, check_use
from app.services.decision_log import (
    OUTCOME_BLOCKED,
    OUTCOME_WRITTEN,
    DecisionLogError,
    decision_row,
    validate_forecast,
)
from app.services.fund_compliance import refusal_reasons
from app.services.fund_limits import BLOCK, check_proposal, fund_snapshot
from app.services.order_ticket import compute_order_ticket
from app.services.portfolio_service import load_sector_map
from app.services.fund_journal import (
    ACTION_BUY,
    ACTION_EXIT,
    ACTIONS,
    DEFAULT_NOTIONAL_EUR,
    MAX_CONVICTION,
    MIN_CONVICTION,
    PENDING_REASON_NO_SESSION_YET,
    FundJournalError,
    validate_proposal,
)
from app.services.ticker_mapping import resolve_quote_ticker
from scripts.request_override import db_now

logger = logging.getLogger("record_proposal")


def _render(fields: dict[str, Any], quote_symbol: str) -> None:
    print("\n--- proposition à enregistrer ---")
    print(f"  symbol          : {fields['symbol']}  (coté : {quote_symbol})")
    print(f"  role            : {fields['role']}")
    print(f"  action          : {fields['action']}")
    print(f"  conviction      : {fields['conviction']}")
    print(f"  horizon_days    : {fields['horizon_days']}")
    print(f"  notional_eur    : {fields['notional_eur']}")
    print(f"  thesis          : {fields['thesis']}")
    print(f"  notes           : {fields['notes']}")
    print("  recorded_at     : posé par la BASE à l'insertion (jamais ici)")


async def _refusal(
    session: Any, fields: dict[str, Any], quote_symbol: str
) -> list[dict[str, str]]:
    """Les raisons de la porte de conformité (R90, `#1091`), `[]` si elle s'ouvre.

    Les deux lectures sont celles que l'écran sert, appelées telles quelles :
    une seconde requête sur les listes finirait par donner une autre réponse.
    """
    exclusions = await check_exclusions(quote_symbol)
    status = await get_halal_status(fields["symbol"])
    in_universe = (
        await session.execute(select(Universe.symbol).where(Universe.symbol == quote_symbol))
    ).scalar_one_or_none()
    return refusal_reasons(
        quote_symbol, exclusions["data"], status["data"], in_universe is not None
    )


async def _gate(session: Any, fields: dict[str, Any]) -> dict[str, Any]:
    """Le verdict de la porte de limites (lot 15-1), lu dans la MÊME session.

    Lecture seule de `transactions` pour le frais observé, comme la fiche
    d'ordre : aucune écriture n'y passe.
    """
    proposals = [r.to_dict() for r in (await session.execute(select(FundProposal))).scalars()]
    positions = [r.to_dict() for r in (await session.execute(select(FundPosition))).scalars()]
    valuations = [
        r.to_dict() for r in (await session.execute(select(FundValuation))).scalars()
    ]
    snapshot = fund_snapshot(proposals, positions, valuations)
    sectors = await load_sector_map(
        session, [fields["symbol"], *snapshot["exposure_eur"]]
    )
    transactions = [
        tx.to_dict()
        for tx in (
            await session.execute(select(Transaction).order_by(Transaction.date, Transaction.id))
        ).scalars()
    ]
    fee = compute_order_ticket(transactions, fields["notional_eur"])["order_fee"]
    return check_proposal(fields, snapshot, sectors, fee["observed_fee_eur"])


def _render_gate(gate: dict[str, Any]) -> None:
    print(f"\n--- porte de limites : {gate['verdict']} (état du fonds : {gate['state']}) ---")
    weights = gate["weights"]
    if weights is not None:
        sector_after = weights["sector_after"]
        print(
            f"  ligne après achat : {weights['line_after']:.2%}  ·  secteur "
            f"{weights['sector'] or '—'} : "
            + (f"{sector_after:.2%}" if sector_after is not None else "—")
            + f"  ·  liquidités après : {weights['cash_after_eur']:.2f} €"
        )
    # R114 : la trésorerie qui a PRODUIT ce verdict, et non le seul verdict.
    # `insufficient_cash` se décide sur ces trois nombres ; les afficher permet
    # de refaire la soustraction à l'écran, sans relire le code ni la base.
    cash = gate.get("cash")
    if cash is not None:
        solde = cash["cash_eur"]
        flux = cash["cash_flows_total_eur"]
        print(
            "  trésorerie : capital "
            f"{cash['capital_eur']:.2f} €"
            + (f"  {flux:+.2f} € de flux" if flux is not None else "  flux INCONNU")
            + (f"  =  {solde:.2f} €" if solde is not None else "  =  INCONNU")
            + ("" if cash["reconciles"] is not False else "  ← NE REFERME PAS")
        )
        conv = cash["fee_convention"]
        # `#1317` : une sortie paie son propre frais. Le dire ici, devant
        # celui qui inscrit la vente, plutôt que de le laisser dans le payload.
        print(
            f"  frais : {conv['assumed_fee_rate']:.2%} à l'achat et à la vente, "
            f"sur le montant de chaque ordre ({conv['decision']})"
        )
        if conv["round_trip_fees_charged"] < conv["round_trip_fees_real"]:
            print(
                f"  frais : {conv['round_trip_fees_charged']} frais prélevé par "
                f"aller-retour au lieu de {conv['round_trip_fees_real']}"
            )
    for reason in gate["reasons"]:
        print(f"  {reason['verdict']:<6} {reason['code']} : {reason['detail']}")


async def _override(
    session: Any, override_id: int, fields: dict[str, Any], gate: dict[str, Any]
) -> dict[str, Any]:
    """La dérogation lève-t-elle ce BLOCK ? Lue dans la MÊME transaction.

    `FOR UPDATE` sur la demande : deux saisies simultanées sous la même
    dérogation liraient le même cumul et dépasseraient ensemble le plafond.
    Le verrou de ligne ne déclenche pas le refus d'UPDATE de la piste
    (16-1b), qui ne vise que les écritures. SQLite l'ignore.
    """
    request = (
        await session.execute(
            select(ComplianceOverride)
            .where(ComplianceOverride.id == override_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if request is None:
        raise ComplianceOverrideError(f"aucune demande de dérogation #{override_id}")
    approval = (
        await session.execute(
            select(ComplianceOverrideApproval).where(
                ComplianceOverrideApproval.override_id == override_id
            )
        )
    ).scalar_one_or_none()
    used = (
        await session.execute(
            select(func.coalesce(func.sum(FundProposal.notional_eur), 0.0))
            .join(ComplianceOverrideUse, ComplianceOverrideUse.proposal_id == FundProposal.id)
            .where(ComplianceOverrideUse.override_id == override_id)
        )
    ).scalar_one()
    return check_use(
        request.to_dict(),
        approval.to_dict() if approval is not None else None,
        float(used),
        fields,
        gate,
        await db_now(session),
    )


async def _write(
    fields: dict[str, Any],
    quote_symbol: str,
    override_id: int | None = None,
    forecast: dict[str, Any] | None = None,
) -> int:
    forecast = forecast if forecast is not None else validate_forecast()
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error(
            "DATABASE_URL absente : impossible d'écrire. Renseigner .env avant "
            "de relancer."
        )
        return 3

    async with session_factory() as session:
        if fields["action"] == ACTION_EXIT:
            # La ligne à solder : même symbole, MÊME POSTE, pas déjà soldée.
            # Le poste porte sa ligne de bout en bout — c'est ce qui rend la
            # notation par poste interprétable, et le prix est qu'un autre
            # poste ne peut pas solder à sa place.
            target = (
                await session.execute(
                    select(FundPosition)
                    .join(FundProposal, FundProposal.id == FundPosition.proposal_id)
                    .where(
                        FundPosition.symbol == fields["symbol"],
                        FundProposal.role == fields["role"],
                        FundPosition.exit_proposal_id.is_(None),
                    )
                    .order_by(FundPosition.id)
                )
            ).scalars().first()
            if target is None:
                logger.error(
                    "aucune ligne ouverte sur %s pour le poste %r : un EXIT ne "
                    "crée pas de position, il en solde une.",
                    fields["symbol"],
                    fields["role"],
                )
                return 2

        lifted: dict[str, Any] | None = None
        gate: dict[str, Any] | None = None
        if override_id is not None and fields["action"] != ACTION_BUY:
            logger.error("--override-id ne lève qu'un BUY bloqué : rien n'est écrit.")
            return 2
        if fields["action"] == ACTION_BUY:
            refused = await _refusal(session, fields, quote_symbol)
            if refused:
                await session.execute(
                    insert(FundRefusal).values(
                        symbol=fields["symbol"],
                        role=fields["role"],
                        notional_eur=fields["notional_eur"],
                        motifs=",".join(r["motif"] for r in refused),
                        detail=" | ".join(r["detail"] for r in refused),
                    )
                )
                await session.commit()
                print("\n--- porte de conformité : REFUS, inscrit au journal des refus ---")
                for reason in refused:
                    # Un nom de liste peut sortir du jeu de la console (cp1252).
                    print(f"  {reason['motif']} : {ascii(reason['detail'])}")
                logger.error("porte de conformite : achat refuse, aucune proposition ecrite.")
                return 2
            gate = await _gate(session, fields)
            _render_gate(gate)
            if override_id is not None:
                try:
                    lifted = await _override(session, override_id, fields, gate)
                except ComplianceOverrideError as exc:
                    logger.error("dérogation refusée, rien n'est écrit : %s", ascii(str(exc)))
                    return 2
                print(
                    f"  levé par la dérogation #{override_id} : {', '.join(lifted['lifted'])}"
                    f"  ·  reste {lifted['remaining_eur']:.2f} € sous son plafond"
                )
            elif gate["verdict"] == BLOCK:
                # R121-2 : le verdict s'écrit au journal, la proposition non.
                # Un journal qui ne garderait que les achats passés ne dirait
                # pas combien ont été tentés.
                await session.execute(
                    insert(DecisionLog).values(
                        **decision_row(
                            fields, gate, outcome=OUTCOME_BLOCKED, proposal_id=None,
                            forecast=forecast,
                        )
                    )
                )
                await session.commit()
                logger.error(
                    "porte de limites : BLOCK, aucune proposition écrite ; le verdict "
                    "est inscrit au journal des verdicts."
                )
                return 2

        result = await session.execute(insert(FundProposal).values(**fields))
        proposal_id = result.inserted_primary_key[0]

        # R121-2 : le verdict, les règles déclenchées et l'instantané, dans la
        # MÊME transaction — une proposition sans son verdict n'existe jamais.
        await session.execute(
            insert(DecisionLog).values(
                **decision_row(
                    fields, gate, outcome=OUTCOME_WRITTEN, proposal_id=proposal_id,
                    forecast=forecast,
                    override_id=override_id if lifted is not None else None,
                )
            )
        )

        if lifted is not None:
            await session.execute(
                insert(ComplianceOverrideUse).values(
                    proposal_id=proposal_id, override_id=override_id
                )
            )

        if fields["action"] == ACTION_BUY:
            await session.execute(
                insert(FundPosition).values(
                    proposal_id=proposal_id,
                    symbol=fields["symbol"],
                    quote_symbol=quote_symbol,
                    pending_reason=PENDING_REASON_NO_SESSION_YET,
                )
            )
        else:
            # `exit_proposal_id IS NULL` dans le WHERE : on ne solde pas deux
            # fois. La garde est dans la requête, pas dans une relecture
            # préalable qui laisserait une fenêtre entre les deux.
            await session.execute(
                update(FundPosition)
                .where(
                    FundPosition.id == target.id,
                    FundPosition.exit_proposal_id.is_(None),
                )
                .values(exit_proposal_id=proposal_id)
            )
        await session.commit()

    print(f"\nEnregistré : proposition #{proposal_id}.")
    print(
        "Le prix d'entrée sera posé par `python -m scripts.value_fund_book` à la "
        "première clôture POSTÉRIEURE à cet instant."
    )
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(
        description=(
            "Enregistre une proposition du portefeuille fictif. Ajout seul : "
            "ce script ne sait ni modifier ni supprimer."
        )
    )
    parser.add_argument("--symbol", required=True, help="symbole, forme portefeuille")
    parser.add_argument("--role", required=True, help="le poste qui propose")
    parser.add_argument("--action", required=True, choices=list(ACTIONS))
    parser.add_argument(
        "--conviction",
        required=True,
        type=float,
        help=f"échelle {MIN_CONVICTION} à {MAX_CONVICTION}",
    )
    parser.add_argument("--horizon-days", required=True, type=int)
    parser.add_argument("--thesis", required=True, help="pourquoi, verbatim")
    parser.add_argument(
        "--notional-eur",
        type=float,
        default=None,
        help=f"taille de la ligne fictive (défaut {DEFAULT_NOTIONAL_EUR:.0f} €)",
    )
    parser.add_argument("--notes", default=None)
    parser.add_argument(
        "--override-id",
        type=int,
        default=None,
        help="dérogation approuvée qui lève un BLOCK de limite (lot 16-2b)",
    )
    # R121-2 : la prévision qui accompagne le verdict, toute optionnelle.
    # Absente, elle reste NULL au journal — jamais un défaut.
    parser.add_argument(
        "--probability",
        type=float,
        default=None,
        help="probabilité de battre l'indice de référence à l'horizon, entre 0 et 1",
    )
    parser.add_argument(
        "--range",
        type=float,
        nargs=3,
        default=None,
        metavar=("P10", "P50", "P90"),
        help="fourchette du rendement total à l'horizon, en points de pourcentage",
    )
    parser.add_argument("--prompt-version", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        forecast = validate_forecast(
            probability=args.probability,
            fan=args.range,
            prompt_version=args.prompt_version,
            model=args.model,
        )
    except DecisionLogError as exc:
        logger.error("prévision refusée : %s", exc)
        return 2

    try:
        fields = validate_proposal(
            {
                "symbol": args.symbol,
                "role": args.role,
                "action": args.action,
                "conviction": args.conviction,
                "horizon_days": args.horizon_days,
                "thesis": args.thesis,
                "notional_eur": args.notional_eur,
                "notes": args.notes,
            }
        )
    except FundJournalError as exc:
        logger.error("saisie refusée : %s", exc)
        return 2

    quote_symbol = resolve_quote_ticker(fields["symbol"])
    _render(fields, quote_symbol)
    if args.dry_run:
        print("\n--dry-run : rien n'a été écrit.")
        return 0
    return asyncio.run(_write(fields, quote_symbol, args.override_id, forecast))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
