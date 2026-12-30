"""La piste d'audit du fonds (lot 16-1b) : dit ce qu'il manque, rend le DDL, n'écrit RIEN.

Les triggers qui verrouillent les registres et remplissent `audit_chain` sont
du DDL : ils se passent À LA MAIN, une fois, par le product owner
(`docs/no-nominal-ddl.md`). Ce script lit la base et :

- sort en **0** si les 3 fonctions et les 45 triggers sont posés, à jour
  (le nombre affiché se lit dans `expected_triggers`, jamais écrit à la main) ;
- sort en **2** et rend le DDL exact s'il en manque un (le DDL est idempotent,
  il se repasse en entier) ;
- sort en **2** SANS DDL si Postgres est antérieur à 11, ou si `audit_chain`,
  `mcp_call_log` ou `decision_log` n'existe pas encore (elles naissent du
  `create_all` du démarrage : déployer d'abord) ;
- sort en **3** sans base, en **1** sur toute autre erreur.

Il ne passe jamais le DDL lui-même : il n'a aucun chemin d'écriture.

    python -m scripts.audit_trail_ddl            # lit la base, rend le DDL si besoin
    python -m scripts.audit_trail_ddl --print    # rend le DDL, sans base

Le DDL se passe ensuite dans `psql` (il porte son `BEGIN` et son `COMMIT`),
puis on relance le script : il doit sortir en 0.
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
    APPEND_ONLY_TABLES,
    CHAIN_TABLE,
    FUNCTION_BODIES,
    check_state,
    expected_triggers,
    required_ddl,
)

logger = logging.getLogger("audit_trail_ddl")

# `current_schema()` et non `public` : la même requête lit le schéma jetable
# d'un test et celui de la production. `tgenabled <> 'D'` : un trigger
# désactivé ne protège rien, il compte comme absent.
_TRIGGERS_SQL = text(
    "SELECT c.relname, t.tgname, p.proname "
    "FROM pg_trigger t "
    "JOIN pg_class c ON c.oid = t.tgrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace "
    "JOIN pg_proc p ON p.oid = t.tgfoid "
    "WHERE NOT t.tgisinternal AND t.tgenabled <> 'D' "
    "AND n.nspname = current_schema()"
)
_FUNCTIONS_SQL = text(
    "SELECT p.proname, p.prosrc "
    "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
    "WHERE n.nspname = current_schema() AND p.proname = ANY(:names)"
)


async def read_state(conn: Any) -> dict[str, Any]:
    """Les quatre faits que `check_state` juge, lus sur une connexion ouverte."""
    version = int(
        (await conn.execute(text("SELECT current_setting('server_version_num')"))).scalar_one()
    )
    chain_exists = (
        await conn.execute(
            text("SELECT to_regclass(quote_ident(current_schema()) || '.' || :t) IS NOT NULL"),
            {"t": CHAIN_TABLE},
        )
    ).scalar_one()
    missing = [
        table
        for table in APPEND_ONLY_TABLES
        if not (
            await conn.execute(
                text("SELECT to_regclass(quote_ident(current_schema()) || '.' || :t) IS NOT NULL"),
                {"t": table},
            )
        ).scalar_one()
    ]
    triggers = [tuple(row) for row in (await conn.execute(_TRIGGERS_SQL)).all()]
    functions = {
        name: src
        for name, src in (
            await conn.execute(_FUNCTIONS_SQL, {"names": list(FUNCTION_BODIES)})
        ).all()
    }
    return {
        "server_version_num": version,
        "chain_table_exists": bool(chain_exists),
        "triggers": triggers,
        "function_sources": functions,
        "missing_tables": missing,
    }


def report(state: str, reasons: list[str]) -> int:
    """Affiche le verdict de `check_state` et rend le code de sortie."""
    if state == "ok":
        print(
            f"Piste d'audit posée : {len(FUNCTION_BODIES)} fonctions et "
            f"{len(expected_triggers())} triggers, à jour."
        )
        return 0
    for reason in reasons:
        print(f"  - {reason}")
    if state == "refused":
        print("\nAucun DDL à passer dans cet état. Rien n'a été écrit.")
        return 2
    print(
        f"\n{len(reasons)} élément(s) manquant(s) ou périmé(s). Le DDL ci-dessous "
        "est à passer À LA MAIN, une fois, dans psql (idempotent, une seule "
        "transaction). Rien n'a été écrit.\n"
    )
    print(required_ddl())
    return 2


async def _run() -> int:
    if db_module.engine is None:
        logger.error("DATABASE_URL absente : impossible de lire la base.")
        return 3
    try:
        async with db_module.engine.connect() as conn:
            facts = await read_state(conn)
    finally:
        await db_module.engine.dispose()
    return report(*check_state(**facts))


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Piste d'audit du fonds : vérifie la base, rend le DDL, n'écrit rien"
    )
    parser.add_argument(
        "--print", action="store_true", dest="print_only", help="rend le DDL sans lire la base"
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if args.print_only:
        print(required_ddl())
        return 0
    try:
        return asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC lecture : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
