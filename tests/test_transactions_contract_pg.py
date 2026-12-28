"""Lots 22-1, 22-1b, 22-2, 22-3a, 22-3b — les garde-fous de `transactions`, sur un VRAI Postgres.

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
# Lot 22-2 : le renommage tranché par Daoudi au ticket `#736`, tel qu'il le
# passera. Recopié de `docs/phase0/contrat-transactions.md` §7, que
# `test_transactions_contract.py` rapproche de cette chaîne.
AIXA_RENAME_SQL = (
    "UPDATE transactions SET ticker = 'AIXA.DE' "
    "WHERE ticker = 'AIXA' AND isin = 'DE000A0WMPJ6';"
)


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
    """L'état de la base peuplée avant 22-1 : ni les vingt-cinq règles, ni les deux colonnes."""
    async with eng.begin() as conn:
        await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
        for name in (*contract.CONSTRAINT_NAMES, *contract.DIVIDEND_CHECK_NAMES):
            await conn.execute(text(f"ALTER TABLE transactions DROP CONSTRAINT {name}"))
        for column in contract.DIVIDEND_COLUMN_NAMES:
            await conn.execute(text(f"ALTER TABLE transactions DROP COLUMN {column}"))


def test_une_base_neuve_nait_avec_ses_vingt_sept_garde_fous(engine):
    """Lot 22-3b : le modèle mappe les colonnes de 22-3a et déclare leurs règles."""
    assert run(_state(engine)) == ("ok", [], [])


async def _pass_ddl(eng, to_add: list[str]) -> None:
    """Le DDL rendu, instruction par instruction, sans son BEGIN/COMMIT."""
    async with eng.begin() as conn:
        await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
        for statement in contract.required_ddl(to_add).splitlines()[1:-1]:
            await conn.execute(text(statement))


_EOG_DIVIDEND_SQL = (
    "INSERT INTO transactions (id, date, transaction_type, ticker, currency, fees, "
    "net_cash_flow, dividend_amount, dividend_gross_amount, dividend_withholding_tax) "
    "VALUES (:id, '2026-07-31', 'DIVIDEND', 'EOG', 'USD', 0, 0.32, 0.32, :gross, :wht)"
)


def test_le_brut_et_la_retenue_passent_puis_une_saisie_fautive_est_refusee(engine):
    """22-3a sur un vrai Postgres : colonnes et règles posées (DDL rendu vide depuis 22-3b)."""

    states = []

    async def _go():
        await _pass_ddl(engine, (await _state(engine))[2])
        async with engine.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            await conn.execute(text(_EOG_DIVIDEND_SQL), {"id": 900, "gross": 0.3866, "wht": 0.058})
        states.append(await _state(engine))
        async with engine.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            await conn.execute(text(_EOG_DIVIDEND_SQL), {"id": 901, "gross": 0.30, "wht": 0.0})

    with pytest.raises(IntegrityError) as excinfo:
        run(_go())
    # Le dividende EOG mesuré à 22-0 est entré, et le script sort en 0 après lui.
    assert states == [("ok", [], [])]
    assert contract.violated_constraint(str(excinfo.value.orig)) == contract.check_name(
        "net_sous_brut"
    )


def test_les_colonnes_posees_la_base_sort_en_0(engine):
    async def _go():
        await _pass_ddl(engine, (await _state(engine))[2])
        return await _state(engine)

    assert run(_go()) == ("ok", [], [])


def test_la_base_peuplee_nomme_aixa_puis_recoit_le_ddl_apres_le_renommage(engine):
    """Le chemin de la production, dans l'ordre que Daoudi suivra (`#736`).

    Les 46 lignes réelles : l'ISIN d'Aixtron porte AIXA et AIXA.DE, le script
    nomme les cinq lignes et ne rend rien. Le renommage passé (quatre lignes),
    il rend les dix-neuf contraintes, qui passent, et sort en 0.
    """

    async def _go():
        await _strip_guards(engine)
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), ROWS)
        blocked = await _state(engine)
        async with engine.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            renamed = (await conn.execute(text(AIXA_RENAME_SQL))).rowcount
        before = await _state(engine)
        await _pass_ddl(engine, before[2])
        return blocked, renamed, before, await _state(engine)

    blocked, renamed, before, after = run(_go())
    aixtron = (
        f"{contract.EXCLUDE_TICKER_NAME} : DE000A0WMPJ6 porte plusieurs tickers, "
        "lignes 7, 8, 9, 15, 30"
    )
    assert (blocked[0], blocked[2]) == ("refused", [])
    # Seule l'exclusion de 22-2 bloquait : les dix-huit autres tenaient.
    assert [r for r in blocked[1] if not r.endswith(": absente")] == [aixtron]
    assert renamed == 4
    # Les dix-neuf, les deux colonnes de 22-3a et leurs six règles : les 46
    # lignes réelles n'en heurtent aucune (brut et retenue vides).
    assert before[0] == "ddl" and before[2] == list(contract.GUARD_ORDER)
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


def test_btree_gist_est_disponible_sur_le_postgres_de_la_ci(engine):
    """La mesure de 22-1b : sans elle, l'exclusion serait « non posable »."""

    async def _go():
        async with engine.connect() as conn:
            return await read_state(conn)

    assert run(_go())["extension_available"] is True


def test_un_ticker_saisi_sous_un_second_isin_est_refuse(engine):
    """Lot 22-1b : AIXA porte DE000A0WMPJ6 ; un second ISIN sous AIXA est refusé."""
    aixa = next(r for r in ROWS if r["ticker"] == "AIXA" and r["isin"])

    async def _go():
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), [aixa])
        async with engine.begin() as conn:
            # Même titre, autre ISIN (celui de Rio Tinto plc) et autre jour :
            # aucune autre règle n'est heurtée.
            await conn.execute(
                insert(Transaction),
                [{**aixa, "id": 900, "isin": "GB0007188757", "date": date(2026, 1, 2)}],
            )

    with pytest.raises(IntegrityError) as excinfo:
        run(_go())
    assert contract.violated_constraint(str(excinfo.value.orig)) == contract.EXCLUDE_NAME


def test_un_isin_saisi_sous_un_second_ticker_est_refuse(engine):
    """Lot 22-2 : DE000A0WMPJ6 est AIXA.DE ; le saisir sous AIXA est refusé."""
    aixa_de = next(r for r in ROWS if r["ticker"] == "AIXA.DE")

    async def _go():
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), [aixa_de])
        async with engine.begin() as conn:
            await conn.execute(
                insert(Transaction),
                [{**aixa_de, "id": 900, "ticker": "AIXA", "date": date(2026, 1, 2)}],
            )

    with pytest.raises(IntegrityError) as excinfo:
        run(_go())
    assert contract.violated_constraint(str(excinfo.value.orig)) == contract.EXCLUDE_TICKER_NAME


def test_une_ligne_sans_isin_ne_contredit_pas_le_titre(engine):
    """Même règle que la sonde 22-0 : l'ISIN reste optionnel à la saisie."""
    aixa = next(r for r in ROWS if r["ticker"] == "AIXA" and r["isin"])

    async def _go():
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), [aixa])
            await conn.execute(
                insert(Transaction), [{**aixa, "id": 900, "isin": None, "date": date(2026, 1, 2)}]
            )
        async with engine.connect() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            return (await conn.execute(text("SELECT count(*) FROM transactions"))).scalar_one()

    assert run(_go()) == 2


def test_un_ticker_a_deux_isin_dans_la_base_peuplee_est_nomme(engine):
    async def _go():
        await _strip_guards(engine)
        aixa = next(r for r in ROWS if r["ticker"] == "AIXA" and r["isin"])
        async with engine.begin() as conn:
            await conn.execute(insert(Transaction), ROWS)
            await conn.execute(
                insert(Transaction),
                [{**aixa, "id": 900, "isin": "GB0007188757", "date": date(2026, 1, 2)}],
            )
        return await _state(engine)

    state, reasons, to_add = run(_go())
    assert (state, to_add) == ("refused", [])
    (reason,) = [r for r in reasons if r.startswith(contract.EXCLUDE_NAME)]
    assert "AIXA porte plusieurs ISIN" in reason and reason.endswith(", 900")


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
