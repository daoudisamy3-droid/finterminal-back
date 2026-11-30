"""Lot 22-1 — les garde-fous de `transactions`, sur un VRAI Postgres.

Réveillé par `TEST_DATABASE_URL` (le Postgres 16 jetable de la CI), skippé
sans elle. On rejoue le chemin de la production dans un schéma jetable : une
table SANS garde-fous (l'état de la base peuplée, née avant 22-1) qui porte les
46 opérations réelles, puis ce que le script lit, refuse ou rend, puis le DDL
rendu passé instruction par instruction, puis le script qui sort en 0.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.database import Base
from app.db.models import Transaction
from app.services import transactions_contract as contract
from scripts.transactions_contract_ddl import SNAPSHOT_SQL, read_state
from tests.db_guard import make_engine

SCHEMA = "transactions_contract_test"
SERVED = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "contrat-transactions-served.json")
    .read_text(encoding="utf-8")
)
ROWS = [{**r, "date": date.fromisoformat(r["date"])} for r in SERVED["transactions"]]
_DEPOSIT = next(r for r in ROWS if r["id"] == 40)
_DIVIDEND = next(r for r in ROWS if r["transaction_type"] == "DIVIDEND")


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


@pytest.fixture
def engine():
    eng = make_engine(SCHEMA)

    async def _setup() -> None:
        async with eng.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
            await conn.execute(text(f'CREATE SCHEMA "{SCHEMA}"'))
            await conn.run_sync(Base.metadata.create_all, tables=[Transaction.__table__])

    async def _teardown() -> None:
        async with eng.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await eng.dispose()

    run(_setup())
    try:
        yield eng
    finally:
        run(_teardown())


async def _state(eng) -> tuple[str, list[str], list[str]]:
    async with eng.connect() as conn:
        await conn.execute(text(SNAPSHOT_SQL))
        await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
        return contract.check_state(**await read_state(conn))


async def _strip_guards(eng) -> None:
    """L'état de la base peuplée : la table, sans aucun des dix-sept."""
    async with eng.begin() as conn:
        await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
        for name in contract.CONSTRAINT_NAMES:
            await conn.execute(text(f"ALTER TABLE transactions DROP CONSTRAINT {name}"))


def test_une_base_neuve_nait_avec_ses_dix_sept_garde_fous(engine):
    assert run(_state(engine)) == ("ok", [], [])


def test_la_base_peuplee_recoit_le_ddl_rendu_et_le_script_sort_en_0(engine):
    async def _go():
        await _strip_guards(engine)
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), ROWS)
        before = await _state(engine)
        async with engine.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            # Le DDL rendu, instruction par instruction, sans son BEGIN/COMMIT :
            # la transaction est celle du test.
            for statement in contract.required_ddl(before[2]).splitlines()[1:-1]:
                await conn.execute(text(statement))
        return before, await _state(engine)

    before, after = run(_go())
    assert before[0] == "ddl" and before[2] == list(contract.CONSTRAINT_NAMES)
    assert after == ("ok", [], [])


def test_une_ligne_fautive_et_un_doublon_sont_nommes_et_rien_n_est_rendu(engine):
    async def _go():
        await _strip_guards(engine)
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), ROWS)
            await conn.execute(insert(Transaction), [{**_DEPOSIT, "id": 900}])
            await conn.execute(insert(Transaction), [{**_DIVIDEND, "id": 901, "quantity": 1.0}])
        return await _state(engine)

    state, reasons, to_add = run(_go())
    assert (state, to_add) == ("refused", [])
    assert "ck_transactions_dividende_complet : refusée par les lignes 901" in reasons
    assert f"{contract.UNIQUE_NAME} : doublons, lignes 40, 900" in reasons


def test_un_versement_saisi_deux_fois_est_refuse_malgre_ses_null(engine):
    """Sans `NULLS NOT DISTINCT`, ce second versement passerait."""

    async def _go():
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), [_DEPOSIT])
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), [{**_DEPOSIT, "id": 900}])

    with pytest.raises(IntegrityError) as excinfo:
        run(_go())
    assert contract.violated_constraint(str(excinfo.value.orig)) == contract.UNIQUE_NAME


def test_un_refus_postgres_cite_la_regle(engine):
    async def _go():
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), [{**_DIVIDEND, "quantity": 1.0}])

    with pytest.raises(IntegrityError) as excinfo:
        run(_go())
    assert contract.violated_constraint(str(excinfo.value.orig)) == contract.check_name(
        "dividende_complet"
    )


def test_la_lecture_se_fait_dans_une_transaction_qui_refuse_l_ecriture(engine):
    async def _go():
        async with engine.connect() as conn:
            await conn.execute(text(SNAPSHOT_SQL))
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            await read_state(conn)
            await conn.execute(text("DELETE FROM transactions"))

    with pytest.raises(DBAPIError) as excinfo:
        run(_go())
    assert "read-only" in str(excinfo.value)
