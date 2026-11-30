"""Lot 20-1 — le recalcul de `fund_valuation`, sur un VRAI Postgres.

Réveillé par `TEST_DATABASE_URL` (le Postgres jetable de la CI), skippé sans
elle. Ce qui est vérifié : la jointure lit chaque valorisation avec les termes
de SA position, une ligne faussée est nommée et pas sa voisine, et la lecture
se fait dans une transaction où toute écriture est refusée par Postgres.
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import DBAPIError

from app.db.database import Base
from app.db.models import FundPosition, FundProposal, FundValuation
from scripts.fund_valuation_check import SNAPSHOT_SQL, check_rows, read_rows
from tests.db_guard import make_engine

SCHEMA = "fund_valuation_check_test"
_TABLES = [FundProposal.__table__, FundPosition.__table__, FundValuation.__table__]


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def engine():
    eng = make_engine(SCHEMA)

    async def _setup() -> None:
        async with eng.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
            await conn.execute(text(f'CREATE SCHEMA "{SCHEMA}"'))
            await conn.run_sync(Base.metadata.create_all, tables=_TABLES)

    async def _teardown() -> None:
        async with eng.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await eng.dispose()

    run(_setup())
    try:
        yield eng
    finally:
        run(_teardown())


async def _position(conn, symbol: str, quantity: float, price: float, fx: float) -> int:
    proposal = (
        await conn.execute(
            insert(FundProposal)
            .values(
                symbol=symbol,
                role="analyste",
                action="BUY",
                conviction=0.6,
                horizon_days=90,
                notional_eur=1000.0,
                thesis="thèse",
            )
            .returning(FundProposal.id)
        )
    ).scalar_one()
    return (
        await conn.execute(
            insert(FundPosition)
            .values(
                proposal_id=proposal,
                symbol=symbol,
                quote_symbol=symbol,
                currency="USD",
                entry_date=date(2026, 11, 20),
                entry_price=price,
                entry_fx_rate_to_eur=fx,
                quantity=quantity,
            )
            .returning(FundPosition.id)
        )
    ).scalar_one()


def test_le_recalcul_nomme_la_ligne_faussee_et_seulement_elle(engine):
    async def _go():
        async with engine.begin() as conn:
            eog = await _position(conn, "EOG", 8.0, 120.0, 0.9)
            crwd = await _position(conn, "CRWD", 2.0, 400.0, 0.9)
            for pos, q, close, cost in ((eog, 8.0, 125.0, 864.0), (crwd, 2.0, 410.0, 720.0)):
                value = q * close * 0.95
                await conn.execute(
                    insert(FundValuation).values(
                        position_id=pos,
                        session_date=date(2026, 11, 27),
                        close_native=close,
                        currency="USD",
                        fx_rate_to_eur=0.95,
                        value_eur=value,
                        cost_eur=cost,
                        # CRWD : un P&L faussé de 0,02 EUR, rien d'autre.
                        pnl_eur=value - cost + (0.02 if pos == crwd else 0.0),
                    )
                )
        async with engine.connect() as conn:
            await conn.execute(text(SNAPSHOT_SQL))
            rows = await read_rows(conn)
        return rows, crwd

    rows, crwd = run(_go())
    assert len(rows) == 2
    findings = check_rows(rows)
    assert [(f["symbol"], f["field"], f["reason"]) for f in findings] == [
        ("CRWD", "pnl_eur", "differs")
    ]
    assert findings[0]["position_id"] == crwd


def test_la_lecture_se_fait_dans_une_transaction_qui_refuse_l_ecriture(engine):
    async def _go():
        async with engine.connect() as conn:
            await conn.execute(text(SNAPSHOT_SQL))
            await read_rows(conn)
            await conn.execute(text(f'DELETE FROM "{SCHEMA}".fund_valuation'))

    with pytest.raises(DBAPIError) as excinfo:
        run(_go())
    assert "read-only" in str(excinfo.value)
