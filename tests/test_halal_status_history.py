"""Lot 16-1a — l'historique des statuts halal, en ajout seul.

`halal_status` est écrasée par conception (Phase 0
`docs/phase0/piste-audit.md` §2) : chaque saisie de
`scripts.set_halal_status` laisse donc sa trace dans `halal_status_history`,
dans la MÊME transaction. Base : SQLite en mémoire, comme les autres scripts
de saisie (`test_committee_risks.py`).
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import Base, _RECREATED_WHEN_EMPTY
from app.db.models import HalalStatus, HalalStatusHistory
from app.services.halal_status import validate_entry
from scripts import set_halal_status

ARGS = [
    "--symbol", "aixa",
    "--verdict", "compliant",
    "--source", "Musaffa, écran stock-overview",
    "--verified-at", "2026-11-02",
    "--isin", "DE000A0WMPJ6",
]


class _Engine:
    def __init__(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.factory = async_sessionmaker(
            self.engine, expire_on_commit=False, class_=AsyncSession
        )

    def __enter__(self) -> Any:
        asyncio.run(self._create())
        self._original = db_module.AsyncSessionLocal
        db_module.AsyncSessionLocal = self.factory
        return self

    def __exit__(self, *exc: Any) -> None:
        db_module.AsyncSessionLocal = self._original
        asyncio.run(self.engine.dispose())

    async def _create(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    def rows(self, model: Any) -> list[dict[str, Any]]:
        async def _read() -> list[dict[str, Any]]:
            order = model.id if hasattr(model, "id") else model.symbol
            async with self.factory() as session:
                found = (await session.execute(select(model).order_by(order))).scalars().all()
                return [row.to_dict() for row in found]

        return asyncio.run(_read())


def test_une_premiere_saisie_laisse_une_trace_identique_a_la_ligne():
    with _Engine() as db:
        assert set_halal_status.main(ARGS) == 0
        status = db.rows(HalalStatus)
        history = db.rows(HalalStatusHistory)
    assert len(status) == 1 and len(history) == 1
    trace, row = history[0], status[0]
    assert trace["recorded_at"] is not None
    for key in ("symbol", "verdict", "verified_source", "valid_for_days", "isin", "company", "notes"):
        assert trace[key] == row[key], key
    assert trace["verified_at"] == row["verified_at"].isoformat()
    assert (trace["symbol"], trace["verdict"]) == ("AIXA", "COMPLIANT")


def test_une_re_verification_ecrase_la_ligne_mais_pas_l_historique():
    """Le défaut que le lot ferme : le verdict précédent n'était plus nulle part."""
    second = [
        "--symbol", "AIXA", "--verdict", "QUESTIONABLE",
        "--source", "Musaffa, écran stock-overview", "--verified-at", "2026-11-20",
    ]
    with _Engine() as db:
        assert set_halal_status.main(ARGS) == 0
        assert set_halal_status.main(second) == 0
        status = db.rows(HalalStatus)
        history = db.rows(HalalStatusHistory)
    assert [r["verdict"] for r in status] == ["QUESTIONABLE"]
    assert [h["verdict"] for h in history] == ["COMPLIANT", "QUESTIONABLE"]
    assert [h["verified_at"] for h in history] == ["2026-11-02", "2026-11-20"]
    # La re-saisie sans `--isin` remet la colonne à null dans `halal_status` :
    # la trace dit ce qui a été écrit, pas ce qu'on aurait voulu garder.
    assert status[0]["isin"] is None
    assert [h["isin"] for h in history] == ["DE000A0WMPJ6", None]


def test_une_re_saisie_identique_est_une_re_verification_et_se_trace():
    with _Engine() as db:
        assert set_halal_status.main(ARGS) == 0
        assert set_halal_status.main(ARGS) == 0
        assert len(db.rows(HalalStatus)) == 1
        assert len(db.rows(HalalStatusHistory)) == 2


def test_un_dry_run_ne_trace_rien():
    with _Engine() as db:
        assert set_halal_status.main([*ARGS, "--dry-run"]) == 0
        assert db.rows(HalalStatusHistory) == []


def test_une_saisie_refusee_ne_trace_rien():
    with _Engine() as db:
        assert set_halal_status.main([*ARGS[:4], "--source", "   ", "--verified-at", "2026-11-02"]) == 2
        assert db.rows(HalalStatusHistory) == []


def test_ligne_et_trace_partent_dans_la_meme_transaction(monkeypatch):
    """Si la trace ne peut pas s'écrire, la ligne non plus."""

    def _refuse(**_fields: Any) -> Any:
        raise RuntimeError("trace refusée")

    monkeypatch.setattr(set_halal_status, "HalalStatusHistory", _refuse)
    with _Engine() as db:
        assert set_halal_status.main(ARGS) == 1
        assert db.rows(HalalStatus) == []
        assert db.rows(HalalStatusHistory) == []


def test_la_trace_porte_exactement_les_colonnes_de_la_saisie():
    """Un champ ajouté à `validate_entry` sans colonne ici casserait l'écriture."""
    fields = validate_entry(
        symbol="RIO", verdict="COMPLIANT", verified_source="x",
        verified_at=__import__("datetime").date(2026, 11, 2),
    )
    columns = set(HalalStatusHistory.__table__.c.keys())
    assert set(fields) <= columns
    assert columns - set(fields) == {"id", "recorded_at"}


def test_l_historique_est_en_ajout_seul_par_son_schema():
    assert "updated_at" not in HalalStatusHistory.__table__.c
    assert "halal_status_history" not in _RECREATED_WHEN_EMPTY


@pytest.mark.parametrize("flag", ["--delete", "--purge", "--history-id"])
def test_le_script_n_a_aucun_drapeau_pour_retoucher_l_historique(flag: str):
    with pytest.raises(SystemExit):
        set_halal_status.main([*ARGS, flag, "x"])
