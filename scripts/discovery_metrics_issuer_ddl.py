"""Les colonnes de la capitalisation d'ÉMETTEUR (D262-a) : dit ce qu'il manque, rend le DDL, n'écrit RIEN.

`discovery_metrics.market_cap` porte deux grandeurs : l'émetteur entier sur la
voie US, UNE classe d'actions sur la voie B3. Mesuré en production le
2026-12-25 : PETR3 servie à 61,0 Md $ quand Petrobras pèse 100,6 Md $, et le
tri du screener comme la bande de pairs comparent les deux sans le savoir
(`docs/phase0/d262-capitalisation-b3.md`). D'où deux colonnes :
`issuer_market_cap`, la somme des classes cotées d'un émetteur B3, et
`issuer_market_cap_status`, la raison quand cette somme n'existe pas
(`app/services/b3_market_cap.issuer_market_caps`).

`discovery_metrics` est peuplée : `create_all` ne lui ajoute pas de colonne, et
l'`ALTER TABLE` se passe À LA MAIN, une fois, par le product owner
(`docs/no-nominal-ddl.md`, go de Daoudi le 2026-12-27). Tant qu'il n'est pas
passé, les colonnes ne sont PAS mappées dans `DiscoveryMetrics` : le screener
lit la table entière, et une colonne mappée avant l'`ALTER` le ferait sortir en
« column does not exist » (même ordre que 22-3a / 22-3b et D285-a). Ce script
lit la base dans une transaction en lecture seule et :

- sort en **0** si les deux colonnes sont posées ;
- sort en **2** et rend le DDL quand l'une manque ;
- sort en **2** SANS DDL quand la table elle-même manque (elle naît du
  `create_all` du démarrage : déployer d'abord) ;
- sort en **3** sans base, en **1** sur toute autre erreur.

    python -m scripts.discovery_metrics_issuer_ddl            # lit la base
    python -m scripts.discovery_metrics_issuer_ddl --print    # le DDL, sans base

Le DDL se passe dans `psql` (il porte son `BEGIN` et son `COMMIT`), puis on
relance le script : il doit sortir en 0. Ensuite seulement, D262-b mappe les
colonnes, les écrit et y branche le tri, le filtre et la bande de pairs.

Aucun index : `market_cap` en porte un pour le tri, mais la table compte
quelques milliers de lignes, et un index se pose plus tard sans risque —
une colonne mal posée, non.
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

logger = logging.getLogger("discovery_metrics_issuer_ddl")

TABLE = "discovery_metrics"

# Nom → type SQL. `market_cap` est un `Float` SQLAlchemy, soit `double
# precision` sous Postgres : la somme se compare à lui, elle prend son type.
COLUMNS: dict[str, str] = {
    "issuer_market_cap": "DOUBLE PRECISION",
    "issuer_market_cap_status": "VARCHAR",
}

# Même garde que `scripts/transactions_contract_ddl.py` : toute écriture dans
# cette transaction est refusée par Postgres lui-même.
SNAPSHOT_SQL = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"

_EXISTS_SQL = text(
    f"SELECT to_regclass(quote_ident(current_schema()) || '.{TABLE}') IS NOT NULL"
)
_COLUMNS_SQL = text(
    "SELECT column_name FROM information_schema.columns "
    "WHERE table_schema = current_schema() AND table_name = :table"
).bindparams(table=TABLE)


def check_state(
    *, table_exists: bool, columns_present: Iterable[str]
) -> tuple[str, list[str], list[str]]:
    """`(état, raisons, colonnes à poser)`. Pur, testé sans base.

    - `refused` : la table manque, aucun `ALTER` ne s'y passe ;
    - `ddl_required` : au moins une colonne de `COLUMNS` manque ;
    - `ok` : rien à faire.
    """
    if not table_exists:
        return (
            "refused",
            [
                f"table {TABLE} absente : elle naît du create_all du démarrage, "
                "déployer d'abord"
            ],
            [],
        )
    present = set(columns_present)
    to_add = [name for name in COLUMNS if name not in present]
    reasons = [f"colonne {TABLE}.{name} absente" for name in to_add]
    return ("ddl_required", reasons, to_add) if to_add else ("ok", [], [])


def required_ddl(columns: Iterable[str] | None = None) -> str:
    """Le DDL à coller dans `psql`, en une transaction. `IF NOT EXISTS` : rejouable."""
    names = list(COLUMNS) if columns is None else list(columns)
    statements = [
        f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS {name} {COLUMNS[name]}"
        for name in names
    ]
    return "BEGIN;\n\n" + ";\n\n".join(statements) + ";\n\nCOMMIT;"


async def read_state(conn: Any) -> dict[str, Any]:
    """Les deux faits que `check_state` juge, lus sur une connexion ouverte."""
    exists = bool((await conn.execute(_EXISTS_SQL)).scalar_one())
    columns = (
        {row[0] for row in (await conn.execute(_COLUMNS_SQL)).all()} if exists else set()
    )
    return {"table_exists": exists, "columns_present": columns}


def report(state: str, reasons: list[str], to_add: list[str]) -> int:
    """Affiche le verdict de `check_state` et rend le code de sortie."""
    if state == "ok":
        print(f"Colonnes posées : {len(COLUMNS)} sur {TABLE}.")
        return 0
    for reason in reasons:
        print(f"  - {reason}")
    if state == "refused":
        print("\nAucun DDL à passer dans cet état. Rien n'a été écrit.")
        return 2
    print(
        f"\n{len(to_add)} colonne(s) à poser. Le DDL ci-dessous est à passer "
        "À LA MAIN, une fois, dans psql (une seule transaction). Rien n'a été "
        "écrit.\n"
    )
    print(required_ddl(to_add))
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
    return report(*check_state(**facts))


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Colonnes de capitalisation d'émetteur de discovery_metrics : "
            "vérifie la base, rend le DDL, n'écrit rien"
        )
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
