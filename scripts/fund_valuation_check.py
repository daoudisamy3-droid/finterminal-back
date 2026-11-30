"""Le livre fictif recalculé au centime (lot 20-1) : signale, n'écrit RIEN.

Chaque ligne de `fund_valuation` est refaite depuis ses propres termes et ceux
de sa position, avec l'arithmétique de `FundBookService._append_valuation` :

- `value_eur = quantity × close_native × fx_rate_to_eur` ;
- `cost_eur = quantity × entry_price × entry_fx_rate_to_eur` ;
- `pnl_eur = value_eur − cost_eur`, recalculé depuis les TERMES et non depuis
  les deux colonnes écrites : une valeur et un coût faussés ensemble laissent
  la soustraction stockée juste.

Un terme absent exige `null` ; une valeur calculable exige une valeur (`0` est
une mesure, pas une absence). La séance doit aussi être une séance
d'exposition de la ligne (`fund_scorecard.exposed_on`, la règle du job).
Recalculer depuis la position est sûr : son entrée est gelée à l'écriture
(trigger du lot 16, réécrire une colonne posée est refusé).

Ce n'est pas encore un contrôle INDÉPENDANT : la clôture et le change relus
sont ceux que le job a écrits. La seconde source est le volet 20-2.

    python -m scripts.fund_valuation_check

Sort en **0** (conforme, livre vide compris), **4** (au moins un écart : chaque
ligne est nommée), **3** sans base, **1** sur toute autre erreur. Lecture dans
une transaction `REPEATABLE READ READ ONLY`.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import select, text

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import FundPosition, FundValuation
from app.services.fund_scorecard import exposed_on

logger = logging.getLogger("fund_valuation_check")

SNAPSHOT_SQL = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"

# « Au centime » : deux montants qui s'arrondissent au même centime. Le job et
# ce script font la même multiplication de flottants, donc une ligne intacte
# sort à l'écart 0 ; le demi-centime ne tolère que l'arrondi.
HALF_CENT_EUR = 0.005

FIELDS = ("value_eur", "cost_eur", "pnl_eur")


def _product(*terms: Any) -> float | None:
    if any(t is None for t in terms):
        return None
    result = 1.0
    for t in terms:
        result *= float(t)
    return result


def expected(row: Mapping[str, Any]) -> dict[str, float | None]:
    value = _product(row["quantity"], row["close_native"], row["fx_rate_to_eur"])
    cost = _product(row["quantity"], row["entry_price"], row["entry_fx_rate_to_eur"])
    pnl = value - cost if value is not None and cost is not None else None
    return {"value_eur": value, "cost_eur": cost, "pnl_eur": pnl}


def check_valuation(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Les écarts d'une ligne, dans l'ordre exposition, valeur, coût, P&L."""

    def finding(field: str, reason: str, stored: Any = None, want: Any = None) -> dict:
        return {
            "valuation_id": row["valuation_id"],
            "position_id": row["position_id"],
            "symbol": row["symbol"],
            "session_date": row["session_date"],
            "field": field,
            "reason": reason,
            "stored": stored,
            "expected": want,
        }

    findings = []
    if not exposed_on(row, row["session_date"]):
        findings.append(finding("exposure", "not_exposed"))
    for field, want in expected(row).items():
        stored = row[field]
        if want is None and stored is None:
            continue
        if want is None:
            findings.append(finding(field, "unexpected", stored))
        elif stored is None:
            findings.append(finding(field, "missing", None, want))
        elif abs(float(stored) - want) > HALF_CENT_EUR:
            findings.append(finding(field, "differs", stored, want))
    return findings


def check_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [f for row in rows for f in check_valuation(row)]


_ROWS = (
    select(
        FundValuation.id.label("valuation_id"),
        FundValuation.position_id,
        FundPosition.symbol,
        FundValuation.session_date,
        FundValuation.close_native,
        FundValuation.fx_rate_to_eur,
        FundValuation.value_eur,
        FundValuation.cost_eur,
        FundValuation.pnl_eur,
        FundPosition.quantity,
        FundPosition.entry_price,
        FundPosition.entry_fx_rate_to_eur,
        FundPosition.entry_date,
        FundPosition.exit_date,
    )
    .join(FundPosition, FundPosition.id == FundValuation.position_id)
    .order_by(FundValuation.session_date, FundValuation.id)
)


async def read_rows(conn: Any) -> list[dict[str, Any]]:
    return [dict(r) for r in (await conn.execute(_ROWS)).mappings().all()]


def _eur(amount: Any) -> str:
    return "null" if amount is None else f"{float(amount):.2f} EUR"


def report(rows: int, findings: Sequence[Mapping[str, Any]]) -> int:
    """Affiche le compte rendu et rend le code de sortie.

    Sortie en ASCII : la console du poste est en cp1252, et un accent y lève
    `UnicodeEncodeError` après coup (doctrine, « Pas d'accent »).
    """
    print(f"{rows} valorisation(s) relue(s), {len(findings)} ecart(s).")
    for f in findings:
        print(
            f"  - fund_valuation id={f['valuation_id']} {f['symbol']} "
            f"{f['session_date']} {f['field']} : {f['reason']} "
            f"(ecrit {_eur(f['stored'])}, recalcule {_eur(f['expected'])})"
        )
    return 4 if findings else 0


async def _run() -> int:
    if db_module.engine is None:
        logger.error("DATABASE_URL absente : impossible de lire la base.")
        return 3
    try:
        async with db_module.engine.connect() as conn:
            await conn.execute(text(SNAPSHOT_SQL))
            rows = await read_rows(conn)
    finally:
        await db_module.engine.dispose()
    return report(len(rows), check_rows(rows))


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Livre fictif : recalcule chaque valorisation au centime, n'écrit rien"
    )
    parser.parse_args(list(argv) if argv is not None else None)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        return asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC recalcul : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
