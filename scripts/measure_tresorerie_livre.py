"""R114 / P10-2 — ce que la trésorerie du livre fictif fait DÉJÀ, et ce qui manque.

    python -m scripts.measure_tresorerie_livre

Critères : `docs/phase0/tresorerie-livre.md`, poussés avant toute lecture.

**Aucun réseau, aucune base.** Tout se mesure dans le code et sur des livres
construits : c'est une arithmétique, et les tables du fonds sont vides.

La raison d'être de cette sonde : la spécification P10 affirme que « le livre
n'a pas de trésorerie », en s'appuyant sur un `grep` fait sur **deux fichiers**
(`fund_book.py`, `fund_journal.py`) dont `fund_limits.py` ne faisait pas
partie. Or c'est là qu'elle vit. Avant de poser une table, on mesure donc ce
qui existe.

Codes de sortie : 0 toujours — c'est un relevé, pas une porte.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.fund_limits import (  # noqa: E402
    BLOCK,
    LIMITS,
    check_proposal,
    fund_snapshot,
)

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
JUGE = DOCS / "tresorerie-livre.json"


def _livre(notional: float, *, solde: bool, prix_sortie: float | None = None):
    """Un livre d'UNE ligne : proposition, position, et sa valorisation."""
    proposals = [{"id": 1, "symbol": "EOG", "notional_eur": notional, "action": "ENTRY"}]
    position: dict[str, Any] = {
        "id": 1,
        "proposal_id": 1,
        "symbol": "EOG",
        "quote_symbol": "EOG",
        "currency": "USD",
        "entry_date": date(2026, 12, 1),
        "entry_price": 100.0,
        "entry_fx_rate_to_eur": 1.0,
        "quantity": notional / 100.0,
        "entry_resolved_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
    }
    valuations = [
        {
            "id": 1,
            "position_id": 1,
            "session_date": date(2026, 12, 18),
            "close_native": prix_sortie or 100.0,
            "currency": "USD",
            "fx_rate_to_eur": 1.0,
            "value_eur": (prix_sortie or 100.0) * (notional / 100.0),
        }
    ]
    if solde:
        position["exit_proposal_id"] = 2
        position["exit_date"] = date(2026, 12, 18)
        position["exit_price"] = prix_sortie or 100.0
        position["exit_fx_rate_to_eur"] = 1.0
        position["exit_resolved_at"] = datetime(2026, 12, 18, tzinfo=timezone.utc)
        proposals.append(
            {"id": 2, "symbol": "EOG", "notional_eur": notional, "action": "EXIT"}
        )
    return proposals, [position], valuations


def main(argv: list[str] | None = None) -> int:
    fee = LIMITS["assumed_fee_rate"]
    capital = LIMITS["starting_capital_eur"]
    releve: dict[str, Any] = {
        "read_at": datetime.now(tz=timezone.utc).isoformat(),
        "capital_eur": capital,
        "assumed_fee_rate": fee,
    }

    # 1. La trésorerie EXISTE-t-elle ? Livre vide.
    vide = fund_snapshot([], [], [])
    releve["empty_book"] = {
        "cash_eur": vide["cash_eur"],
        "value_eur": vide["value_eur"],
        "cash_equals_capital": vide["cash_eur"] == capital,
    }

    # 2. Un achat retire-t-il le notionnel ET le frais ?
    props, pos, vals = _livre(1000.0, solde=False)
    ouvert = fund_snapshot(props, pos, vals)
    releve["after_one_entry"] = {
        "notional_eur": 1000.0,
        "cash_eur": ouvert["cash_eur"],
        "expected_if_fee_charged": capital - 1000.0 * (1 + fee),
        "fee_charged_on_buy": abs(ouvert["cash_eur"] - (capital - 1000.0 * (1 + fee))) < 1e-9,
    }

    # 3. L'ALLER-RETOUR : sortie au prix d'entrée, donc sans gain ni perte.
    #    Un vrai courtier prend un frais sur CHAQUE jambe. Combien le livre
    #    retient-il ?
    props, pos, vals = _livre(1000.0, solde=True, prix_sortie=100.0)
    boucle = fund_snapshot(props, pos, vals)
    cout_reel = capital - boucle["cash_eur"]
    releve["round_trip_flat"] = {
        "cash_eur": boucle["cash_eur"],
        "cost_charged_eur": round(cout_reel, 10),
        "one_fee_eur": round(1000.0 * fee, 10),
        "two_fees_eur": round(2 * 1000.0 * fee, 10),
        # Le point à trancher : un aller-retour à prix inchangé coûte-t-il un
        # frais ou deux ?
        "fees_charged": round(cout_reel / (1000.0 * fee), 6) if fee else None,
    }

    # 4. Le coût d'un aller-retour rapporté au FONDS, par taille de ligne.
    manques: list[dict[str, Any]] = []
    for part in (0.05, 0.10, 0.20):
        montant = capital * part
        props, pos, vals = _livre(montant, solde=True, prix_sortie=100.0)
        snap = fund_snapshot(props, pos, vals)
        manque = montant * fee  # la jambe de vente, non prélevée
        manques.append(
            {
                "line_weight": part,
                "notional_eur": montant,
                "cash_after_round_trip_eur": snap["cash_eur"],
                "sell_fee_not_charged_eur": round(manque, 10),
                "share_of_fund": round(manque / capital, 6),
            }
        )
    releve["sell_fee_gap_by_line_size"] = manques

    # 5. Un achat que le cash ne couvre pas est-il REFUSÉ ?
    snap = fund_snapshot([], [], [])
    verdict = check_proposal(
        {"symbol": "EOG", "notional_eur": capital * 2, "action": "ENTRY"},
        snap,
        {"EOG": "Energy"},
        None,
    )
    codes = [r["code"] for r in verdict["reasons"]]
    releve["uncovered_purchase"] = {
        "notional_eur": capital * 2,
        "verdict": verdict["verdict"],
        "codes": codes,
        "blocks_on_cash": verdict["verdict"] == BLOCK and "insufficient_cash" in codes,
    }

    # 6. Le solde est-il STOCKÉ quelque part ?
    from app.db import models

    colonnes = {
        t: [c.name for c in getattr(models, t).__table__.columns]
        for t in ("FundProposal", "FundPosition", "FundValuation", "FundRefusal")
    }
    releve["stored_balance"] = {
        "tables": {t: len(c) for t, c in colonnes.items()},
        "any_cash_column": sorted(
            f"{t}.{n}"
            for t, noms in colonnes.items()
            for n in noms
            if any(m in n.lower() for m in ("cash", "solde", "balance", "liquid"))
        ),
    }

    JUGE.write_text(json.dumps(releve, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for cle, val in releve.items():
        if cle in ("read_at",):
            continue
        print(f"{cle}: {json.dumps(val, ensure_ascii=False)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
