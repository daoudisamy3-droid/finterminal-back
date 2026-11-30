"""Les garde-fous de `transactions` (lots 22-1, 22-1b, 22-2) : dit ce qu'il manque, rend le DDL, n'écrit RIEN.

Seize CHECK, une clé naturelle `UNIQUE NULLS NOT DISTINCT` et les deux
exclusions « un ticker = un ISIN » et « un ISIN = un ticker »
(`app/services/transactions_contract.py`).
`create_all` les pose sur une base neuve ; sur la base peuplée, la table existe
déjà et ils se passent À LA MAIN, une fois, par le product owner
(`docs/no-nominal-ddl.md`). Ce script lit la base dans une transaction en
lecture seule et :

- sort en **0** si les dix-neuf contraintes sont posées ;
- sort en **2** et rend le DDL de celles qui manquent, quand aucune ligne ne
  les viole ;
- sort en **2** SANS DDL et nomme chaque ligne fautive quand une ligne viole
  une règle manquante (le DDL échouerait en entier : la ligne se corrige
  d'abord, par Daoudi, depuis son relevé) ;
- nomme l'`UNIQUE` « non posable » sous Postgres 15, et les exclusions sans
  l'extension `btree_gist` sur le serveur, et rend le reste ;
- sort en **3** sans base, en **1** sur toute autre erreur.

    python -m scripts.transactions_contract_ddl            # lit la base
    python -m scripts.transactions_contract_ddl --print    # le DDL entier, sans base

Le DDL se passe dans `psql` (il porte son `BEGIN` et son `COMMIT`), puis on
relance le script : il doit sortir en 0.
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
from app.services import transactions_contract as contract

logger = logging.getLogger("transactions_contract_ddl")

# Même garde que `scripts/fund_valuation_check.py` : toute écriture dans cette
# transaction est refusée par Postgres lui-même.
SNAPSHOT_SQL = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"

_REGCLASS = f"to_regclass(quote_ident(current_schema()) || '.{contract.TABLE}')"
_PRESENT_SQL = text(
    f"SELECT conname FROM pg_constraint WHERE conrelid = {_REGCLASS} "
    "AND contype IN ('c', 'u', 'x')"
)
# Disponible = installable sur ce serveur (`pg_available_extensions`), qu'elle
# soit déjà créée ou non : le DDL rendu porte `CREATE EXTENSION IF NOT EXISTS`.
_EXTENSION_SQL = text(
    "SELECT EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = :name)"
).bindparams(name=contract.EXTENSION)


async def read_state(conn: Any) -> dict[str, Any]:
    """Les huit faits que `check_state` juge, lus sur une connexion ouverte."""
    version = int(
        (await conn.execute(text("SELECT current_setting('server_version_num')"))).scalar_one()
    )
    extension = bool((await conn.execute(_EXTENSION_SQL)).scalar_one())
    exists = bool((await conn.execute(text(f"SELECT {_REGCLASS} IS NOT NULL"))).scalar_one())
    if not exists:
        return {
            "server_version_num": version,
            "table_exists": False,
            "present": set(),
            "violations": {},
            "duplicates": [],
            "extension_available": extension,
            "several_isins": [],
            "several_tickers": [],
        }
    present = {row[0] for row in (await conn.execute(_PRESENT_SQL)).all()}
    violations = {
        name: [row[0] for row in (await conn.execute(text(contract.violations_sql(name)))).all()]
        for name in contract.CHECK_NAMES
        if name not in present
    }
    duplicates = (
        []
        if contract.UNIQUE_NAME in present
        else [list(row[0]) for row in (await conn.execute(text(contract.DUPLICATES_SQL))).all()]
    )
    several_isins = (
        []
        if contract.EXCLUDE_NAME in present
        else [
            (row[0], list(row[1]))
            for row in (await conn.execute(text(contract.SEVERAL_ISINS_SQL))).all()
        ]
    )
    several_tickers = (
        []
        if contract.EXCLUDE_TICKER_NAME in present
        else [
            (row[0], list(row[1]))
            for row in (await conn.execute(text(contract.SEVERAL_TICKERS_SQL))).all()
        ]
    )
    return {
        "server_version_num": version,
        "table_exists": True,
        "present": present,
        "violations": violations,
        "duplicates": duplicates,
        "extension_available": extension,
        "several_isins": several_isins,
        "several_tickers": several_tickers,
    }


def report(state: str, reasons: list[str], to_add: list[str]) -> int:
    """Affiche le verdict de `check_state` et rend le code de sortie."""
    if state == "ok":
        print(f"Garde-fous posés : {len(contract.CONSTRAINT_NAMES)} contraintes sur transactions.")
        return 0
    for reason in reasons:
        print(f"  - {reason}")
    if state == "refused":
        print("\nAucun DDL à passer dans cet état. Rien n'a été écrit.")
        return 2
    print(
        f"\n{len(to_add)} contrainte(s) à poser. Le DDL ci-dessous est à passer "
        "À LA MAIN, une fois, dans psql (une seule transaction). Rien n'a été "
        "écrit.\n"
    )
    print(contract.required_ddl(to_add))
    return 2


async def _run() -> int:
    if db_module.engine is None:
        logger.error("DATABASE_URL absente : impossible de lire la base.")
        return 3
    try:
        async with db_module.engine.connect() as conn:
            await conn.execute(text(SNAPSHOT_SQL))
            facts = await read_state(conn)
    finally:
        await db_module.engine.dispose()
    return report(*contract.check_state(**facts))


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Garde-fous de transactions : vérifie la base, rend le DDL, n'écrit rien"
    )
    parser.add_argument(
        "--print", action="store_true", dest="print_only", help="rend le DDL sans lire la base"
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if args.print_only:
        print(contract.required_ddl())
        return 0
    try:
        return asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC lecture : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
