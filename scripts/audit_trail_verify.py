"""La piste d'audit du fonds (lot 16-1c) : recalcule la chaîne, n'écrit RIEN.

Trois contrôles, sur une seule photographie de la base (transaction
`REPEATABLE READ READ ONLY` : une saisie qui arrive pendant la lecture ne se
lit pas comme une ligne hors chaîne) :

1. chaque maillon suit le précédent et porte l'empreinte de son contenu ;
2. la ligne que le maillon a haché existe encore, à l'identique ;
3. aucune ligne d'un registre n'est hors de la chaîne.

    python -m scripts.audit_trail_verify

Sort en **0** (intacte), **4** (rompue : le premier maillon est nommé), **2**
(triggers ou table absents : rien ne garantit la suite, voir
`scripts.audit_trail_ddl`), **3** sans base, **1** sur toute autre erreur.

Deux limites. Le retrait des DERNIERS maillons avec leurs lignes ne se voit
pas depuis la base seule : la tête de chaîne affichée est à noter ailleurs. Une
ligne saisie avant le passage du DDL sort comme « hors chaîne » : elle l'est.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Iterable
from typing import Any

from sqlalchemy import text

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.services.audit_trail import (
    CHAINED_TABLES,
    GENESIS_HASH,
    check_state,
    first_broken_link,
)
from scripts.audit_trail_ddl import read_state

logger = logging.getLogger("audit_trail_verify")

# Une seule photographie, et aucun chemin d'écriture.
SNAPSHOT_SQL = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"

_LINKS_SQL = text(
    "SELECT id, table_name, row_id, row_json, prev_hash, hash "
    "FROM audit_chain ORDER BY id"
)


def _altered_sql(table: str) -> Any:
    # La comparaison se fait sur la ligne TYPÉE, pas sur le texte haché :
    # `row_to_json` écrit les horodatages dans le fuseau de la session qui a
    # inséré, qui n'est pas forcément celui de la session qui vérifie.
    # `table` vient de CHAINED_TABLES, jamais de la base.
    return text(
        f"SELECT c.id, c.row_id, t.id IS NULL "
        f"FROM audit_chain c LEFT JOIN {table} t ON t.id = c.row_id "
        f"WHERE c.table_name = :name AND (t.id IS NULL OR "
        f"to_jsonb(json_populate_record(NULL::{table}, c.row_json::json)) "
        f"IS DISTINCT FROM to_jsonb(t)) "
        f"ORDER BY c.id LIMIT 1"
    )


def _unchained_sql(table: str) -> Any:
    return text(
        f"SELECT t.id FROM {table} t WHERE NOT EXISTS "
        f"(SELECT 1 FROM audit_chain c WHERE c.table_name = :name AND c.row_id = t.id) "
        f"ORDER BY t.id"
    )


async def read_and_verify(conn: Any) -> dict[str, Any]:
    """Les faits que `report` rend, lus sur une connexion ouverte."""
    state, reasons = check_state(**await read_state(conn))
    facts: dict[str, Any] = {
        "state": state,
        "state_reasons": reasons,
        "links": 0,
        "head": GENESIS_HASH,
        "first_break": None,
        "unchained": [],
    }
    # `refused` : pas de `audit_chain` à lire (ou un Postgres sans sha256).
    if state == "refused":
        return facts

    links = [tuple(row) for row in (await conn.execute(_LINKS_SQL)).all()]
    facts["links"] = len(links)
    if links:
        facts["head"] = links[-1][5]
    facts["first_break"] = first_broken_link(links)
    # Chaîne rompue : son contenu ne fait plus foi, on ne le compare pas.
    if facts["first_break"] is not None:
        return facts

    for table in CHAINED_TABLES:
        altered = (await conn.execute(_altered_sql(table), {"name": table})).first()
        if altered is not None:
            link_id, row_id, missing = altered
            current = facts["first_break"]
            if current is None or link_id < current["link_id"]:
                facts["first_break"] = {
                    "link_id": link_id,
                    "table": table,
                    "row_id": row_id,
                    "reason": "row_missing" if missing else "row_differs",
                }
        rows = (await conn.execute(_unchained_sql(table), {"name": table})).all()
        facts["unchained"] += [(table, row[0]) for row in rows]
    return facts


def report(facts: dict[str, Any]) -> int:
    """Affiche le compte rendu et rend le code de sortie."""
    broken, unchained = facts["first_break"], facts["unchained"]
    for reason in facts["state_reasons"]:
        print(f"  - {reason}")
    if broken is not None:
        print(
            f"CHAÎNE ROMPUE au maillon {broken['link_id']} : "
            f"{broken['table']} id={broken['row_id']}, {broken['reason']}."
        )
    if unchained:
        print(f"{len(unchained)} ligne(s) hors de la chaîne, dont :")
        for table, row_id in unchained[:20]:
            print(f"  - {table} id={row_id}")
    print(f"{facts['links']} maillon(s) lus. Tête : {facts['head']}")
    # Chaîne vide et piste non posée : les lignes hors chaîne sont attendues.
    if broken is not None or (unchained and (facts["state"] == "ok" or facts["links"])):
        return 4
    if facts["state"] != "ok":
        print("Piste d'audit non posée : voir python -m scripts.audit_trail_ddl.")
        return 2
    print("Chaîne intacte. Noter la tête : le retrait des derniers maillons ne se voit qu'ainsi.")
    return 0


async def _run() -> int:
    if db_module.engine is None:
        logger.error("DATABASE_URL absente : impossible de lire la base.")
        return 3
    try:
        async with db_module.engine.connect() as conn:
            await conn.execute(text(SNAPSHOT_SQL))
            facts = await read_and_verify(conn)
    finally:
        await db_module.engine.dispose()
    return report(facts)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Piste d'audit du fonds : recalcule la chaîne, n'écrit rien"
    )
    parser.parse_args(list(argv) if argv is not None else None)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        return asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC vérification : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
