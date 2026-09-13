"""Le démarrage n'émet AUCUN DDL destructeur sur un schéma déjà conforme.

C'est la propriété que la PR `fix/no-nominal-ddl` établit, et ce module est ce
qui l'empêche de se reperdre.

## Ce qui est vraiment exercé

Pas une doublure : un **vrai Postgres**, un vrai `init_db`, et le SQL réellement
envoyé au serveur, capté par l'écouteur `before_cursor_execute` de SQLAlchemy.
Un test qui se contenterait de lire `_RECREATED_WHEN_EMPTY` vérifierait la
liste ; celui-ci vérifie ce que la liste PRODUIT.

Le schéma de test est posé par `search_path` et non par `schema_translate_map`,
contrairement aux autres modules du dépôt. La raison est dans le code testé :
`_migrate_empty` exécute `text(f"SELECT COUNT(*) FROM {name}")`, du SQL BRUT que
`schema_translate_map` ne traduit pas. Sous une traduction de schéma, ce
comptage irait lire `public`, donc une autre table que celle qu'on croit
tester — et le test passerait en ne mesurant rien.

## L'état reproduit

Celui de la production le 2026-09-13, mesuré dans
`docs/phase0/lifespan-ddl-guard.md` §2.4 :

| table | lignes | ce que ça déclenche |
|---|---:|---|
| `transactions` | peuplée | rien — une table non vide n'est jamais supprimée |
| `oauth_tokens` | peuplée | rien, même raison |
| `oauth_authorization_codes` | **vide** | **un `DROP TABLE` avant cette PR** |

## Ce module ÉCRIT et SUPPRIME. Il lui faut sa propre base.

`CREATE SCHEMA` puis `DROP SCHEMA … CASCADE`, dans un schéma dédié
(`no_nominal_ddl_test`). Le garde-fou qui empêche ce DDL de partir sur la
production est `tests/db_guard.py`, partagé avec les autres modules du même
genre. Variable attendue : `TEST_DATABASE_URL`, un Postgres jetable.

    docker run --rm -d -p 5433:5432 -e POSTGRES_PASSWORD=test \\
        --name ft-test postgres:16
    export TEST_DATABASE_URL="postgresql://postgres:test@localhost:5433/postgres"
    python -m pytest tests/test_no_nominal_ddl.py
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import database as db_module
from app.db.database import Base
from app.db.models import OAuthAuthorizationCode, OAuthToken, Transaction
from tests.db_guard import make_engine

SCHEMA = "no_nominal_ddl_test"

# Les trois mots qui ouvrent un ordre destructeur. On les cherche en TÊTE de
# requête : `DROP` apparaît légitimement au milieu d'un `SELECT` du catalogue
# (`relkind`, `pg_get_expr`…), et chercher la sous-chaîne ferait échouer le test
# sur de l'introspection parfaitement inoffensive.
DESTRUCTIVE = ("drop", "truncate", "alter")


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


@pytest.fixture
def prod_shaped_schema():
    """Un schéma DÉJÀ CONFORME, dans l'état de la production.

    « Déjà conforme » est le cœur du test : les onze tables existent et leur
    définition est celle du code. C'est l'état de tous les démarrages sauf le
    tout premier, et c'est donc celui où un DDL est de trop.
    """
    base = make_engine(SCHEMA)
    url = base.url
    run(base.dispose())

    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    # `search_path` posé au niveau de la CONNEXION : le SQL brut de
    # `_migrate_empty` le suit, là où `schema_translate_map` ne l'aurait pas
    # touché.
    engine = create_async_engine(
        url,
        poolclass=NullPool,
        connect_args={"server_settings": {"search_path": SCHEMA}},
    )

    async def _setup() -> None:
        # Le `CREATE SCHEMA` ne peut pas passer par la connexion dont le
        # `search_path` désigne un schéma qui n'existe pas encore.
        async with base_engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
            await conn.execute(text(f'CREATE SCHEMA "{SCHEMA}"'))
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            # L'état de la prod : deux tables peuplées, la troisième vide.
            session.add(
                Transaction(
                    date=date(2026, 3, 3),
                    transaction_type="BUY",
                    ticker="EOG",
                    quantity=1.0,
                    unit_price=100.0,
                    currency="USD",
                    fees=0.0,
                )
            )
            session.add(
                OAuthToken(
                    token="jeton-de-test",
                    kind="access",
                    client_id="client-de-test",
                    scopes="",
                    expires_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()

    async def _teardown() -> None:
        await engine.dispose()
        async with base_engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await base_engine.dispose()

    base_engine = create_async_engine(url, poolclass=NullPool)
    run(_setup())
    try:
        yield engine
    finally:
        run(_teardown())


def statements_of_init_db(engine, monkeypatch) -> list[str]:
    """Lance `init_db` sur `engine` et rend TOUT le SQL réellement émis.

    `init_db` lit le global `db_module.engine` à l'appel (`database.py`), donc
    le monkeypatch suffit à le détourner — c'est aussi ce qui rend le vrai
    chemin testable sans démarrer l'application.
    """
    captured: list[str] = []

    def _record(conn, cursor, statement, parameters, context, executemany):
        captured.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _record)
    monkeypatch.setattr(db_module, "engine", engine)
    try:
        run(db_module.init_db())
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _record)
    return captured


def destructive(statements: list[str]) -> list[str]:
    """Les ordres destructeurs, repérés sur leur PREMIER mot."""
    out = []
    for statement in statements:
        head = statement.strip().lower()
        if head.startswith(DESTRUCTIVE):
            out.append(" ".join(statement.split())[:120])
    return out


def counted_tables(statements: list[str]) -> set[str]:
    """Les tables sur lesquelles `_migrate_empty` a compté."""
    found = set()
    for statement in statements:
        flat = " ".join(statement.split()).upper()
        if flat.startswith("SELECT COUNT(*) FROM "):
            found.add(flat.removeprefix("SELECT COUNT(*) FROM ").strip().lower())
    return found


# ---------------------------------------------------------------------------
# La propriété
# ---------------------------------------------------------------------------


def test_a_conformant_schema_gets_no_destructive_ddl(prod_shaped_schema, monkeypatch):
    """Le démarrage nominal n'émet NI DROP, NI TRUNCATE, NI ALTER.

    C'est le test qui échoue si quelqu'un remet `oauth_authorization_codes`
    dans `_RECREATED_WHEN_EMPTY` : la table est vide, donc `_migrate_empty`
    émettrait de nouveau `DROP TABLE`, et cette liste cesserait d'être vide.
    """
    statements = statements_of_init_db(prod_shaped_schema, monkeypatch)

    assert destructive(statements) == []


def test_no_create_table_either_on_a_conformant_schema(prod_shaped_schema, monkeypatch):
    """Et aucun `CREATE TABLE` non plus — il n'y a rien à créer.

    `create_all` a un `checkfirst` par défaut : sur un schéma complet, il
    n'émet que de l'introspection. Un `CREATE` ici signalerait soit une table
    supprimée juste avant, soit un modèle que le schéma de test ne porte pas.
    """
    statements = statements_of_init_db(prod_shaped_schema, monkeypatch)

    creates = [
        " ".join(s.split())[:80]
        for s in statements
        if s.strip().lower().startswith(("create table", "create index"))
    ]
    assert creates == []


def test_the_empty_oauth_codes_table_is_left_alone(prod_shaped_schema, monkeypatch):
    """La table VIDE traverse le démarrage intacte.

    Contrôle positif du test précédent : il ne suffit pas qu'aucun `DROP` ne
    parte, encore faut-il que ce soit parce que la table n'est plus candidate.
    On vérifie donc qu'elle est bien vide — donc qu'elle AURAIT déclenché la
    recréation — et qu'elle existe toujours après.
    """

    async def _count() -> int:
        async with prod_shaped_schema.begin() as conn:
            return await conn.scalar(
                text("select count(*) from oauth_authorization_codes")
            )

    assert run(_count()) == 0

    statements_of_init_db(prod_shaped_schema, monkeypatch)

    async def _still_there() -> bool:
        async with prod_shaped_schema.begin() as conn:
            return bool(
                await conn.scalar(
                    text(
                        "select exists(select 1 from information_schema.tables "
                        "where table_schema = :s and table_name = "
                        "'oauth_authorization_codes')"
                    ),
                    {"s": SCHEMA},
                )
            )

    assert run(_still_there()) is True


def test_the_table_is_not_even_counted_anymore(prod_shaped_schema, monkeypatch):
    """`_migrate_empty` ne compte plus que les deux tables restantes.

    Le `SELECT COUNT(*)` est la trace la plus directe de l'appartenance à la
    liste : il n'est émis que pour ses membres.
    """
    statements = statements_of_init_db(prod_shaped_schema, monkeypatch)

    assert counted_tables(statements) == {"transactions", "oauth_tokens"}
    assert "oauth_authorization_codes" not in counted_tables(statements)


# ---------------------------------------------------------------------------
# Le test peut-il échouer ? Contrôle négatif.
# ---------------------------------------------------------------------------


def test_putting_the_table_back_makes_the_drop_reappear(
    prod_shaped_schema, monkeypatch
):
    """Preuve que les tests ci-dessus MESURENT quelque chose.

    On réintègre `oauth_authorization_codes` dans la liste, le temps de ce
    test, et le `DROP TABLE` revient. Sans ce contrôle, les quatre tests
    précédents pourraient passer pour une raison étrangère — un `search_path`
    mal posé, un écouteur qui ne capte rien — et personne ne le saurait.

    C'est aussi la démonstration littérale de ce que la PR corrige.
    """
    monkeypatch.setattr(
        db_module,
        "_RECREATED_WHEN_EMPTY",
        ("transactions", "oauth_authorization_codes", "oauth_tokens"),
    )

    statements = statements_of_init_db(prod_shaped_schema, monkeypatch)
    dropped = destructive(statements)

    assert dropped, "le contrôle négatif n'a rien capté : le test ne mesure rien"
    assert any("oauth_authorization_codes" in s.lower() for s in dropped)
    # Et la table est bien recréée derrière, indexes compris — le DDL de régime
    # nominal que la PR supprime, montré en entier.
    assert any(
        s.strip().lower().startswith("create table") for s in statements
    )


# ---------------------------------------------------------------------------
# Le contenu de la liste, en clair
# ---------------------------------------------------------------------------


def test_the_list_no_longer_holds_the_oauth_codes_table():
    """Garde bon marché, lisible dans un diff, et qui tourne sans base.

    Elle fait doublon avec le test SQL, à dessein : celui-ci se skippe sans
    Postgres jetable, celle-là non. Un garde-fou qui disparaît avec sa base
    n'en est pas un.
    """
    assert "oauth_authorization_codes" not in db_module._RECREATED_WHEN_EMPTY
    assert db_module._RECREATED_WHEN_EMPTY == ("transactions", "oauth_tokens")


def test_a_table_whose_steady_state_is_empty_must_stay_out():
    """Les tables dont le vide est l'état NORMAL ne sont pas dans la liste.

    C'est la condition 2 du commentaire de `_RECREATED_WHEN_EMPTY`, celle dont
    l'oubli a coûté un DDL permanent. `watchlist` et `halal_status` sont vides
    en production et le resteront tant que rien n'y est saisi ;
    `oauth_authorization_codes` l'est par construction.
    """
    for name in ("oauth_authorization_codes", "watchlist", "halal_status"):
        assert name not in db_module._RECREATED_WHEN_EMPTY, name
