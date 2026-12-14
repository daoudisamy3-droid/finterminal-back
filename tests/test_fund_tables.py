"""Les trois tables du portefeuille fictif — ajout seul, horloge de la base, idempotence.

Ces tests montent un VRAI moteur SQLAlchemy asynchrone
(`sqlite+aiosqlite:///:memory:`) plutôt que de simuler une base : ce qui est
vérifié ici est le SCHÉMA lui-même — un défaut par défaut côté serveur, une
contrainte d'unicité, une colonne absente — et aucun de ces trois faits ne
survit à un mock.

Ce qu'ils ne prétendent PAS vérifier : l'application des clés étrangères.
SQLite ne les applique pas sans `PRAGMA foreign_keys=ON`, c'est Postgres qui
les tient en production, et un test qui affirmerait le contraire ici serait un
faux vert.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.database import _RECREATED_WHEN_EMPTY
from app.db.models import Base, FundPosition, FundProposal, FundRefusal, FundValuation

FUND_TABLES = ("fund_proposal", "fund_refusal", "fund_position", "fund_valuation")


def run(coro: Any) -> Any:
    return asyncio.run(coro)


async def _engine() -> Any:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


# --- Ce que le schéma doit dire de lui-même ---------------------------------


@pytest.mark.parametrize("table", FUND_TABLES)
def test_aucune_table_du_fonds_n_est_recreee_au_boot(table: str):
    """Le vide y est l'état du PREMIER JOUR, pas l'état de régime.

    La seconde condition de `_RECREATED_WHEN_EMPTY` (`docs/no-nominal-ddl.md`)
    est celle qu'on oublie : une table dont le vide est normal déclenche le
    `DROP`/`CREATE` à chaque démarrage, et transforme un rattrapage ponctuel en
    DDL permanent. Un journal qu'on efface au boot ne mesure rien non plus.
    """
    assert table not in _RECREATED_WHEN_EMPTY


def test_l_horodatage_d_une_proposition_a_un_defaut_SERVEUR_et_aucun_defaut_python():
    """LE test du lot. Un `default` Python rendrait l'horodatage choisissable.

    `server_default` fait écrire l'heure par Postgres ; un `default=` côté
    Python la ferait calculer par le processus qui propose, c'est-à-dire par
    celui que le journal est censé juger. La différence ne se voit pas dans le
    payload servi : elle se voit ici, ou nulle part.
    """
    column = FundProposal.__table__.c.recorded_at
    assert column.server_default is not None
    assert column.default is None
    assert column.nullable is False


def test_la_valorisation_prend_aussi_son_horodatage_sur_la_base():
    column = FundValuation.__table__.c.recorded_at
    assert column.server_default is not None
    assert column.default is None


def test_une_proposition_n_a_PAS_de_colonne_de_modification():
    """Une ligne d'ajout seul n'a pas de date de modification.

    L'absence d'`updated_at` est un fait de conception : solder une position
    n'altère pas la proposition qui l'a ouverte, c'est une proposition `EXIT`
    de plus. Le jour où quelqu'un ajoute cette colonne « pour la cohérence »
    avec les autres tables, il ouvre un chemin de réécriture du journal.
    """
    assert "updated_at" not in FundProposal.__table__.c


@pytest.mark.parametrize(
    "model", [FundProposal, FundPosition, FundRefusal, FundValuation]
)
def test_to_dict_couvre_TOUTES_les_colonnes_de_sa_table(model: Any):
    """Sauf `status`, qui n'est pas une colonne — et c'est le point.

    Un champ oublié dans `to_dict` est un champ écrit en base que personne ne
    lit : il n'y a aucun signal, la ligne existe et le payload est muet.
    """
    colonnes = {c.name for c in model.__table__.c}
    rendu = set(model().to_dict())
    assert colonnes == rendu, f"écart sur {model.__name__} : {colonnes ^ rendu}"


def test_aucune_table_du_fonds_ne_porte_de_colonne_status():
    """L'état se DÉRIVE (`fund_journal.position_status`), il ne se stocke pas."""
    for model in (FundProposal, FundPosition, FundValuation):
        assert "status" not in model.__table__.c


# --- Ce que la base fait vraiment ------------------------------------------


def test_une_proposition_ecrite_SANS_horodatage_en_recoit_un_de_la_base():
    async def scenario() -> Any:
        engine = await _engine()
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    insert(FundProposal).values(
                        symbol="MPWR",
                        role="FO · analyste actions",
                        action="BUY",
                        conviction=4.0,
                        horizon_days=180,
                        notional_eur=1000.0,
                        thesis="marge brute en hausse",
                    )
                )
                return (
                    await conn.execute(select(FundProposal.recorded_at))
                ).scalar_one()
        finally:
            await engine.dispose()

    recorded_at = run(scenario())
    assert recorded_at is not None
    assert isinstance(recorded_at, datetime)


def test_le_meme_soir_ne_peut_pas_valoriser_DEUX_FOIS_la_meme_position():
    """L'idempotence du job du soir est portée par le SCHÉMA, pas par le job.

    C'est ce qui permet au script de ne pas avoir à savoir s'il a déjà tourné :
    une relance le même soir heurte la contrainte, et une relance est une
    chose normale (un conteneur redémarré, un lancement à la main).
    """

    async def scenario() -> Any:
        engine = await _engine()
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    insert(FundProposal).values(
                        symbol="MPWR",
                        role="FO",
                        action="BUY",
                        conviction=4.0,
                        horizon_days=180,
                        notional_eur=1000.0,
                        thesis="t",
                    )
                )
                await conn.execute(
                    insert(FundPosition).values(
                        proposal_id=1, symbol="MPWR", quote_symbol="MPWR"
                    )
                )
                ligne = {
                    "position_id": 1,
                    "session_date": date(2026, 10, 20),
                    "close_native": 737.0,
                    "currency": "USD",
                }
                await conn.execute(insert(FundValuation).values(**ligne))
                with pytest.raises(IntegrityError):
                    await conn.execute(insert(FundValuation).values(**ligne))
        finally:
            await engine.dispose()

    run(scenario())


def test_une_proposition_ne_peut_ouvrir_qu_UNE_position():
    """`proposal_id` est unique : deux lignes fictives pour une revendication
    doubleraient son poids dans la notation du poste sans que personne l'ait
    décidé."""

    async def scenario() -> Any:
        engine = await _engine()
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    insert(FundProposal).values(
                        symbol="MPWR",
                        role="FO",
                        action="BUY",
                        conviction=4.0,
                        horizon_days=180,
                        notional_eur=1000.0,
                        thesis="t",
                    )
                )
                await conn.execute(
                    insert(FundPosition).values(
                        proposal_id=1, symbol="MPWR", quote_symbol="MPWR"
                    )
                )
                with pytest.raises(IntegrityError):
                    await conn.execute(
                        insert(FundPosition).values(
                            proposal_id=1, symbol="MPWR", quote_symbol="MPWR"
                        )
                    )
        finally:
            await engine.dispose()

    run(scenario())


def test_une_position_neuve_n_a_ni_entree_ni_sortie_et_c_est_son_etat_normal():
    """Elle naît EN ATTENTE : l'entrée est résolue par le job du soir, après.

    C'est la traduction en schéma de « prix d'entrée = première clôture APRÈS
    la proposition » : au moment où la proposition est écrite, le prix
    d'entrée n'existe pas encore, et une colonne NOT NULL ici aurait obligé à
    en inventer un.
    """
    for nom in ("entry_date", "entry_price", "quantity", "exit_price"):
        assert FundPosition.__table__.c[nom].nullable is True


# ---------------------------------------------------------------------------
# Dette D2-b : `/health` sert ce qu'il y avait à valoriser
# ---------------------------------------------------------------------------


def _fund_freshness(positions: list[dict]) -> dict:
    import app.routes.health as health_module

    now = datetime(2026, 11, 8, 19, 0, tzinfo=timezone.utc)

    async def scenario() -> dict:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for i, extra in enumerate(positions, start=1):
                await conn.execute(
                    insert(FundProposal).values(
                        id=i, recorded_at=now, symbol=f"S{i}", role="r", action="BUY",
                        conviction=0.5, horizon_days=90, notional_eur=1000.0, thesis="t",
                    )
                )
                await conn.execute(
                    insert(FundPosition).values(
                        proposal_id=i, symbol=f"S{i}", quote_symbol=f"S{i}", **extra
                    )
                )
        original = health_module.engine
        health_module.engine = engine
        try:
            return (await health_module._freshness(now=now))["fund_valuation"]
        finally:
            health_module.engine = original
            await engine.dispose()

    return run(scenario())


def test_an_empty_book_serves_zero_lines_to_value():
    """L'état de production du 2026-11-08 : `no_rows` ET 0 attendu, donc légitime."""
    entry = _fund_freshness([])
    assert entry["unavailable_reason"] == "no_rows"
    assert entry["rows_expected"]["count"] == 0
    assert entry["rows_expected"]["criterion"], "le critère est servi, pas seulement appliqué"


def test_an_entered_line_is_counted_sold_or_not():
    """Une ligne entrée a au moins sa séance d'entrée à valoriser, soldée ou
    non. Une ligne dont l'entrée n'est pas posée ne l'est pas : le job n'a pas
    encore de prix à écrire."""
    entry = _fund_freshness(
        [
            {"entry_date": date(2026, 11, 6), "entry_price": 10.0},
            {"entry_date": date(2026, 11, 2), "entry_price": 5.0, "exit_date": date(2026, 11, 5)},
            {"entry_price": None, "pending_reason": "no_close"},
        ]
    )
    assert entry["unavailable_reason"] == "no_rows"
    assert entry["rows_expected"]["count"] == 2
