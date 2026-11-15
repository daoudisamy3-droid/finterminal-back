"""`record_claim --draw-id` (lot 11c-3d-2) : la correspondance et la liaison.

La garde pure se teste sans base ; le script se teste sur une base réelle
(SQLite en mémoire, schéma de `Base.metadata`), les unicités du schéma étant
celles que le lot 11c-3d-1 a verrouillées.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.models import Base, CommitteeClaim, CommitteeClaimDraw, CommitteeDraw
from app.services import committee_draws
from app.services.committee_draws import (
    CommitteeDrawError,
    check_claim_against_draw,
)
from scripts import record_claim, record_draw

JUPITER = "comité · Jupiter"
SATURNE = "comité · Saturne"

DRAW_ARGS = [
    "--symbol", "rio",
    "--agent", SATURNE,
    "--agent", JUPITER,
    "--horizon-days", "90",
]


def _claim_args(agent: str, side: str, **changes: str) -> list[str]:
    values = {
        "--symbol": "RIO",
        "--agent": agent,
        "--side": side,
        "--variable": "total_return",
        "--comparator": ">=" if side == "BULL" else "<=",
        "--threshold": "5" if side == "BULL" else "-5",
        "--horizon-days": "90",
        "--return-basis": "total",
        "--argument": "x",
    }
    values.update(changes)
    return [item for pair in values.items() for item in pair]


DRAW = {
    "symbol": "RIO",
    "agent_a": JUPITER,
    "agent_b": SATURNE,
    "bull_agent": SATURNE,
    "horizon_days": 90,
}


def _claim(**changes: Any) -> dict[str, Any]:
    base = {"symbol": "RIO", "agent": SATURNE, "side": "BULL", "horizon_days": 90}
    return {**base, **changes}


# --- La garde pure -------------------------------------------------------------


def test_le_haussier_designe_par_la_piece_a_le_cote_BULL_et_l_autre_BEAR():
    assert check_claim_against_draw(_claim(), DRAW) == "BULL"
    assert check_claim_against_draw(_claim(agent=JUPITER, side="BEAR"), DRAW) == "BEAR"


@pytest.mark.parametrize(
    "changes, mot",
    [
        ({"side": "BEAR"}, "side"),  # le côté n'est pas celui de la pièce
        ({"agent": JUPITER}, "side"),  # l'autre agent, côté haussier
        ({"agent": "comité · jupiter", "side": "BEAR"}, "agent"),  # casse non repliée
        ({"agent": "Mars"}, "agent"),  # hors paire
        ({"symbol": "EOG"}, "symbol"),
        ({"horizon_days": 91}, "horizon_days"),
    ],
)
def test_toute_divergence_avec_le_tirage_est_refusee_et_nommee(changes, mot):
    with pytest.raises(CommitteeDrawError, match=mot):
        check_claim_against_draw(_claim(**changes), DRAW)


# --- Le script, sur une base réelle --------------------------------------------


class _Engine:
    def __init__(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.factory = async_sessionmaker(
            self.engine, expire_on_commit=False, class_=AsyncSession
        )

    def __enter__(self) -> "_Engine":
        async def _create() -> None:
            async with self.engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

        asyncio.run(_create())
        self._original = db_module.AsyncSessionLocal
        db_module.AsyncSessionLocal = self.factory
        return self

    def __exit__(self, *exc: Any) -> None:
        db_module.AsyncSessionLocal = self._original
        asyncio.run(self.engine.dispose())

    def count(self, model: Any) -> int:
        async def _go() -> int:
            async with self.factory() as session:
                return (await session.execute(select(func.count()).select_from(model))).scalar_one()

        return asyncio.run(_go())

    def links(self) -> list[dict[str, Any]]:
        async def _go() -> list[dict[str, Any]]:
            async with self.factory() as session:
                found = (await session.execute(select(CommitteeClaimDraw))).scalars().all()
                return [row.to_dict() for row in found]

        return asyncio.run(_go())


def _tirage(monkeypatch, coin: int) -> None:
    """Un tirage inscrit ; la pièce désigne `agent_a` (Jupiter) sur 0, Saturne sur 1."""
    monkeypatch.setattr(committee_draws.secrets, "randbelow", lambda n: coin)
    assert record_draw.main(DRAW_ARGS) == 0


def test_l_affirmation_et_sa_liaison_s_ecrivent_ensemble(monkeypatch):
    with _Engine() as db:
        _tirage(monkeypatch, 1)  # Saturne haussier
        assert record_claim.main([*_claim_args(SATURNE, "BULL"), "--draw-id", "1"]) == 0
        assert db.count(CommitteeClaim) == 1
        assert db.links() == [{"id": 1, "claim_id": 1, "draw_id": 1, "side": "BULL"}]


def test_les_deux_cotes_d_un_tirage_se_jouent_puis_un_troisieme_est_refuse(monkeypatch):
    with _Engine() as db:
        _tirage(monkeypatch, 1)
        assert record_claim.main([*_claim_args(SATURNE, "BULL"), "--draw-id", "1"]) == 0
        # Lot 11d-2 : le baissier d'un tirage APPORTE un risque neuf, sinon
        # refus (`test_committee_claim_risk.py`). Ce test porte sur l'unicité
        # du côté, donc le baissier vient en règle.
        bear = [*_claim_args(JUPITER, "BEAR"), "--draw-id", "1", "--new-risk", "risque de change"]
        assert record_claim.main(bear) == 0
        # Le haussier est déjà pris : refus, et l'affirmation n'est PAS écrite.
        assert record_claim.main([*_claim_args(SATURNE, "BULL"), "--draw-id", "1"]) == 2
        assert db.count(CommitteeClaim) == 2
        assert len(db.links()) == 2


@pytest.mark.parametrize(
    "args",
    [
        _claim_args(JUPITER, "BULL"),  # la pièce a donné BULL à Saturne
        _claim_args(SATURNE, "BEAR"),
        _claim_args("Mars", "BULL"),
        _claim_args(SATURNE, "BULL", **{"--symbol": "EOG"}),
        _claim_args(SATURNE, "BULL", **{"--horizon-days": "60"}),
    ],
)
def test_une_affirmation_qui_ne_correspond_pas_sort_en_2_sans_rien_ecrire(monkeypatch, args):
    with _Engine() as db:
        _tirage(monkeypatch, 1)
        assert record_claim.main([*args, "--draw-id", "1"]) == 2
        assert db.count(CommitteeClaim) == 0
        assert db.links() == []


def test_un_tirage_inconnu_sort_en_2_sans_rien_ecrire(monkeypatch):
    with _Engine() as db:
        assert record_claim.main([*_claim_args(SATURNE, "BULL"), "--draw-id", "7"]) == 2
        assert db.count(CommitteeClaim) == 0


def test_sans_draw_id_l_affirmation_reste_permise_et_sans_liaison(monkeypatch):
    with _Engine() as db:
        _tirage(monkeypatch, 1)
        assert record_claim.main(_claim_args(JUPITER, "BULL")) == 0
        assert db.count(CommitteeClaim) == 1
        assert db.links() == []


def test_un_dry_run_avec_draw_id_n_ouvre_aucune_base_et_le_dit(monkeypatch, capsys):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    assert record_claim.main([*_claim_args(SATURNE, "BULL"), "--draw-id", "1", "--dry-run"]) == 0
    assert "non verifiee" in capsys.readouterr().out


def test_la_liaison_ne_survit_pas_a_une_affirmation_annulee(monkeypatch):
    """Même transaction : si la liaison échoue, l'affirmation est annulée."""
    with _Engine() as db:
        _tirage(monkeypatch, 1)

        async def prise(session: AsyncSession) -> None:
            # Une affirmation hors script occupe déjà la place du haussier.
            result = await session.execute(
                insert(CommitteeClaim).values(
                    **record_claim.validate_claim(
                        {
                            "symbol": "RIO", "agent": "x", "side": "BULL",
                            "variable": "total_return", "comparator": ">=",
                            "threshold": 5, "horizon_days": 90,
                            "return_basis": "total", "argument": "x",
                        }
                    )
                )
            )
            await session.execute(
                insert(CommitteeClaimDraw).values(
                    claim_id=result.inserted_primary_key[0], draw_id=1, side="BULL"
                )
            )
            await session.commit()

        async def _go() -> None:
            async with db.factory() as session:
                await prise(session)

        asyncio.run(_go())
        assert record_claim.main([*_claim_args(SATURNE, "BULL"), "--draw-id", "1"]) == 2
        assert db.count(CommitteeClaim) == 1  # celle du setup, pas la nouvelle
        assert db.count(CommitteeDraw) == 1
