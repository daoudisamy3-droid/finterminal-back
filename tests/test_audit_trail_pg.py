"""Lot 16-1b — les triggers de la piste d'audit, sur un VRAI Postgres.

Réveillé par `TEST_DATABASE_URL` (le Postgres 16 jetable de la CI), skippé
sans elle : SQLite ne connaît ni `plpgsql` ni `sha256()`. Le DDL passé ici est
celui que `scripts.audit_trail_ddl` rend à Daoudi, instruction par
instruction, dans un schéma jetable — les fonctions y trouvent `audit_chain`
par `TG_TABLE_SCHEMA`, jamais par le `search_path`.

Ce qui est vérifié : l'empreinte calculée par Postgres est celle de
`audit_trail.chain_hash` (c'est la formule que le vérificateur 16-1c
rejouera), la chaîne se suit d'une table à l'autre, UPDATE / DELETE /
TRUNCATE sont refusés avec une erreur NOMMÉE, et les quatre UPDATE réels de
`fund_position` passent tandis que réécrire une colonne posée est refusé.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from app.db.database import Base
from app.db.models import (
    AuditChain,
    CommitteeClaim,
    CommitteeClaimDraw,
    CommitteeClaimRisk,
    CommitteeDraw,
    CommitteeRisk,
    CommitteeVerdict,
    ComplianceOverride,
    ComplianceOverrideApproval,
    ComplianceOverrideUse,
    DecisionLog,
    FundPosition,
    FundProposal,
    FundValuation,
    HalalStatusHistory,
    McpCallLog,
)
from app.services import audit_trail as at
from scripts import fund_position_ddl
from scripts.audit_trail_ddl import read_state
from scripts.audit_trail_verify import SNAPSHOT_SQL, read_and_verify
from tests.db_guard import make_engine

SCHEMA = "audit_trail_test"

_TABLES = [
    FundProposal.__table__,
    FundPosition.__table__,
    FundValuation.__table__,
    CommitteeClaim.__table__,
    CommitteeDraw.__table__,
    CommitteeClaimDraw.__table__,
    CommitteeVerdict.__table__,
    CommitteeRisk.__table__,
    CommitteeClaimRisk.__table__,
    HalalStatusHistory.__table__,
    ComplianceOverride.__table__,
    ComplianceOverrideApproval.__table__,
    ComplianceOverrideUse.__table__,
    AuditChain.__table__,
    McpCallLog.__table__,
    DecisionLog.__table__,
]


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


# Ce que le script a vu avant et après le DDL, rempli par la fixture.
STATES: dict[str, tuple] = {}


@pytest.fixture(scope="module")
def engine():
    eng = make_engine(SCHEMA)
    states = STATES

    async def _setup() -> None:
        async with eng.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
            await conn.execute(text(f'CREATE SCHEMA "{SCHEMA}"'))
            await conn.run_sync(Base.metadata.create_all, tables=_TABLES)
        async with eng.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            states["avant"] = at.check_state(**await read_state(conn))
            raw = (await conn.get_raw_connection()).driver_connection
            for statement in at.ddl_statements():
                await raw.execute(statement)
        async with eng.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            states["apres"] = at.check_state(**await read_state(conn))

    async def _teardown() -> None:
        async with eng.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await eng.dispose()

    run(_setup())
    try:
        yield eng
    finally:
        run(_teardown())


async def _last_link(conn):
    return (
        await conn.execute(select(AuditChain).order_by(AuditChain.id.desc()).limit(1))
    ).first()


async def _new_proposal(conn, symbol: str = "RIO") -> int:
    return (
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


def _refused(eng, statement, name: str = "audit_append_only") -> str:
    async def _go():
        async with eng.begin() as conn:
            await conn.execute(statement)

    with pytest.raises(DBAPIError) as excinfo:
        run(_go())
    assert f"{name}:" in str(excinfo.value)
    return str(excinfo.value)


def test_le_script_voit_la_base_nue_puis_la_piste_posee(engine):
    verdict, reasons = STATES["avant"]
    assert verdict == "ddl_required"
    # 32 au lot 16-1b, +6 pour les deux registres de la dérogation (16-2a).
    # +3 pour la liaison proposition ↔ dérogation (16-2b).
    # +2 pour le journal des appels MCP, en ajout seul hors chaîne (23-1).
    # +2 pour le journal des verdicts, en ajout seul hors chaîne (R121-2).
    assert len(reasons) == 3 + 45
    assert STATES["apres"] == ("ok", [])


def test_une_insertion_entre_dans_la_chaine_avec_l_empreinte_de_python(engine):
    async def _go():
        async with engine.begin() as conn:
            before = await _last_link(conn)
            proposal_id = await _new_proposal(conn)
        async with engine.begin() as conn:
            link = await _last_link(conn)
        return before, proposal_id, link

    before, proposal_id, link = run(_go())
    prev = before.hash if before else at.GENESIS_HASH
    assert link.table_name == "fund_proposal"
    assert link.row_id == proposal_id
    assert link.prev_hash == prev
    assert link.hash == at.chain_hash(prev, "fund_proposal", link.row_json)
    row = json.loads(link.row_json)
    assert row["id"] == proposal_id and row["thesis"] == "thèse"


def test_la_chaine_se_suit_d_une_table_a_l_autre_et_hache_l_utf8(engine):
    async def _go():
        async with engine.begin() as conn:
            first = await _new_proposal(conn, "EOG")
            await conn.execute(
                insert(CommitteeRisk).values(
                    symbol="EOG",
                    label="Marché du pétrole",
                    label_key="marché du pétrole",
                    comparator="nfkc_casefold_espaces",
                )
            )
        async with engine.begin() as conn:
            return first, (
                await conn.execute(select(AuditChain).order_by(AuditChain.id.desc()).limit(2))
            ).all()

    first, (risk, proposal) = run(_go())
    assert proposal.table_name == "fund_proposal" and proposal.row_id == first
    assert risk.table_name == "committee_risk"
    assert risk.prev_hash == proposal.hash
    assert risk.hash == at.chain_hash(proposal.hash, "committee_risk", risk.row_json)
    assert "Marché du pétrole" in risk.row_json


def test_une_transaction_annulee_ne_laisse_aucun_maillon(engine):
    async def _count():
        async with engine.connect() as conn:
            return (await conn.execute(select(func.count()).select_from(AuditChain))).scalar_one()

    async def _rolled_back():
        async with engine.connect() as conn:
            trans = await conn.begin()
            await _new_proposal(conn, "TMDX")
            await trans.rollback()

    before = run(_count())
    run(_rolled_back())
    assert run(_count()) == before


def test_un_registre_refuse_update_delete_et_truncate(engine):
    async def _seed():
        async with engine.begin() as conn:
            return await _new_proposal(conn, "CRWD")

    pid = run(_seed())
    message = _refused(
        engine, update(FundProposal).where(FundProposal.id == pid).values(thesis="réécrite")
    )
    assert "UPDATE" in message and "fund_proposal" in message
    assert "DELETE" in _refused(
        engine, FundProposal.__table__.delete().where(FundProposal.id == pid)
    )
    assert "TRUNCATE" in _refused(engine, text(f'TRUNCATE "{SCHEMA}".committee_risk'))


def test_la_chaine_elle_meme_refuse_update_et_delete(engine):
    run(_seed_one(engine))
    _refused(engine, update(AuditChain).values(row_json="{}"))
    _refused(engine, AuditChain.__table__.delete())


async def _seed_one(eng):
    async with eng.begin() as conn:
        await _new_proposal(conn, "NVO")


def test_l_historique_halal_est_chaine(engine):
    async def _go():
        async with engine.begin() as conn:
            await conn.execute(
                insert(HalalStatusHistory).values(
                    symbol="AIXA",
                    verdict="COMPLIANT",
                    verified_source="Musaffa",
                    verified_at=date(2026, 11, 29),
                    valid_for_days=90,
                )
            )
        async with engine.begin() as conn:
            return await _last_link(conn)

    link = run(_go())
    assert link.table_name == "halal_status_history"
    assert link.hash == at.chain_hash(link.prev_hash, "halal_status_history", link.row_json)


def test_fund_position_ses_quatre_updates_passent_une_reecriture_non(engine):
    """Les UPDATE copiés de `fund_book` et `record_proposal`, dans leur ordre de vie."""

    async def _lifecycle():
        async with engine.begin() as conn:
            buy = await _new_proposal(conn, "RIO")
            pos = (
                await conn.execute(
                    insert(FundPosition)
                    .values(
                        proposal_id=buy,
                        symbol="RIO",
                        quote_symbol="RIO",
                        pending_reason="no_session_yet",
                    )
                    .returning(FundPosition.id)
                )
            ).scalar_one()
        async with engine.begin() as conn:  # `_set_pending`
            await conn.execute(
                update(FundPosition)
                .where(FundPosition.id == pos, FundPosition.entry_price.is_(None))
                .values(pending_reason="no_close")
            )
        async with engine.begin() as conn:  # l'entrée
            await conn.execute(
                update(FundPosition)
                .where(FundPosition.id == pos, FundPosition.entry_price.is_(None))
                .values(
                    currency="USD",
                    entry_date=date(2026, 11, 27),
                    entry_price=58.9,
                    entry_fx_rate_to_eur=0.95,
                    entry_fx_source="ecb",
                    quantity=17.8,
                    entry_resolved_at=datetime.now(tz=timezone.utc),
                    pending_reason=None,
                )
            )
        async with engine.begin() as conn:  # `record_proposal` EXIT
            exit_id = await _new_proposal(conn, "RIO")
            await conn.execute(
                update(FundPosition)
                .where(FundPosition.id == pos, FundPosition.exit_proposal_id.is_(None))
                .values(exit_proposal_id=exit_id)
            )
        async with engine.begin() as conn:  # la sortie
            await conn.execute(
                update(FundPosition)
                .where(FundPosition.id == pos, FundPosition.exit_price.is_(None))
                .values(
                    exit_date=date(2026, 11, 28),
                    exit_price=60.1,
                    exit_fx_rate_to_eur=0.95,
                    exit_resolved_at=datetime.now(tz=timezone.utc),
                )
            )
        return pos

    pos = run(_lifecycle())
    where = FundPosition.id == pos
    assert "entry_price" in _refused(
        engine, update(FundPosition).where(where).values(entry_price=50.0), "audit_write_once"
    )
    assert "exit_price" in _refused(
        engine, update(FundPosition).where(where).values(exit_price=61.0), "audit_write_once"
    )
    assert "pending_reason" in _refused(
        engine,
        update(FundPosition).where(where).values(pending_reason="no_close"),
        "audit_write_once",
    )
    assert "symbol" in _refused(
        engine, update(FundPosition).where(where).values(symbol="EOG"), "audit_write_once"
    )
    _refused(engine, FundPosition.__table__.delete().where(where))


def test_le_motif_de_sortie_bouge_tant_que_la_sortie_n_est_pas_posee(engine):
    """D285-a : la colonne passée par `scripts.fund_position_ddl`, puis les
    écritures que D285-b fera — motif posé, changé, effacé avec la sortie —
    et le refus une fois la sortie posée. La colonne n'est pas mappée (l'ordre
    22-3a / 22-3b) : tout passe ici par du SQL brut."""

    async def _ddl_state():
        async with engine.connect() as conn:
            await conn.execute(text(f'SET search_path TO "{SCHEMA}"'))
            return fund_position_ddl.check_state(**await fund_position_ddl.read_state(conn))

    avant = run(_ddl_state())
    assert avant[0] == "ddl_required" and avant[2] == ["exit_pending_reason"]

    async def _alter():
        async with engine.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            raw = (await conn.get_raw_connection()).driver_connection
            # Le DDL rendu, sans son BEGIN / COMMIT : la transaction est ici.
            for statement in fund_position_ddl.required_ddl().split(";\n\n")[1:-1]:
                await raw.execute(statement)

    run(_alter())
    run(_alter())  # `IF NOT EXISTS` : rejouable sans erreur
    assert run(_ddl_state()) == ("ok", [], [])

    table = f'"{SCHEMA}".fund_position'

    async def _lifecycle():
        async with engine.begin() as conn:
            buy = await _new_proposal(conn, "EOG")
            exit_id = await _new_proposal(conn, "EOG")
            pos = (
                await conn.execute(
                    insert(FundPosition)
                    .values(
                        proposal_id=buy,
                        symbol="EOG",
                        quote_symbol="EOG",
                        currency="USD",
                        entry_date=date(2026, 11, 27),
                        entry_price=112.4,
                        entry_fx_rate_to_eur=0.95,
                        quantity=8.9,
                        exit_proposal_id=exit_id,
                    )
                    .returning(FundPosition.id)
                )
            ).scalar_one()
        for reason in ("no_session_after_proposal", "fx_rate_unavailable"):
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        f"UPDATE {table} SET exit_pending_reason = :r "
                        "WHERE id = :id AND exit_price IS NULL"
                    ),
                    {"r": reason, "id": pos},
                )
        async with engine.begin() as conn:  # la sortie efface le motif
            await conn.execute(
                text(
                    f"UPDATE {table} SET exit_date = :d, exit_price = 118.0, "
                    "exit_fx_rate_to_eur = 0.95, exit_pending_reason = NULL "
                    "WHERE id = :id AND exit_price IS NULL"
                ),
                {"d": date(2026, 11, 30), "id": pos},
            )
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text(f"SELECT exit_price, exit_pending_reason FROM {table} WHERE id = :id"),
                    {"id": pos},
                )
            ).one()
        return pos, row

    pos, row = run(_lifecycle())
    assert tuple(row) == (118.0, None)
    assert "exit_pending_reason" in _refused(
        engine,
        text(f"UPDATE {table} SET exit_pending_reason = 'price_unavailable' WHERE id = {pos}"),
        "audit_write_once",
    )


def _verified_after(eng, *statements: str) -> dict:
    """Le vérificateur (16-1c) après des écritures, le tout ANNULÉ ensuite."""

    async def _go():
        async with eng.connect() as conn:
            trans = await conn.begin()
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            for statement in statements:
                await conn.execute(text(statement))
            facts = await read_and_verify(conn)
            await trans.rollback()
            return facts

    return run(_go())


def _forced(table: str, statement: str) -> tuple[str, str, str]:
    """Ce que ferait quelqu'un qui a les droits : couper les triggers, écrire, les remettre."""
    return (
        f"ALTER TABLE {table} DISABLE TRIGGER USER",
        statement,
        f"ALTER TABLE {table} ENABLE TRIGGER USER",
    )


def test_le_verificateur_trouve_la_chaine_intacte_dans_un_autre_fuseau(engine):
    run(_seed_one(engine))
    facts = _verified_after(engine, "SET LOCAL TIME ZONE 'Asia/Tokyo'")
    assert facts["state"] == "ok"
    assert facts["links"] > 0
    assert facts["first_break"] is None and facts["unchained"] == []


@pytest.mark.parametrize(
    ("statement", "table", "reason"),
    [
        ("UPDATE {t} SET thesis = 'réécrite' WHERE id = {id}", "fund_proposal", "row_differs"),
        ("DELETE FROM {t} WHERE id = {id}", "committee_risk", "row_missing"),
    ],
)
def test_le_verificateur_nomme_la_ligne_touchee(engine, statement, table, reason):
    async def _seed():
        async with engine.begin() as conn:
            if table == "fund_proposal":
                return await _new_proposal(conn, "TTAN")
            return (
                await conn.execute(
                    insert(CommitteeRisk)
                    .values(
                        symbol="TTAN",
                        label="Dilution",
                        label_key="dilution",
                        comparator="nfkc_casefold_espaces",
                    )
                    .returning(CommitteeRisk.id)
                )
            ).scalar_one()

    row_id = run(_seed())
    facts = _verified_after(engine, *_forced(table, statement.format(t=table, id=row_id)))
    broken = facts["first_break"]
    assert (broken["table"], broken["row_id"], broken["reason"]) == (table, row_id, reason)


def test_le_verificateur_voit_un_maillon_recrit(engine):
    run(_seed_one(engine))
    facts = _verified_after(
        engine,
        *_forced(
            "audit_chain",
            "UPDATE audit_chain SET row_json = '{}' "
            "WHERE id = (SELECT max(id) FROM audit_chain)",
        ),
    )
    assert facts["first_break"]["reason"] == "hash_mismatch"


def test_le_verificateur_voit_une_ligne_entree_triggers_coupes(engine):
    facts = _verified_after(
        engine,
        *_forced(
            "committee_risk",
            "INSERT INTO committee_risk (symbol, label, label_key, comparator) "
            "VALUES ('NUE', 'Acier', 'acier', 'nfkc_casefold_espaces')",
        ),
    )
    assert facts["first_break"] is None
    assert [table for table, _ in facts["unchained"]] == ["committee_risk"]


def test_le_verificateur_lit_dans_une_transaction_en_lecture_seule(engine):
    async def _go():
        async with engine.connect() as conn:
            await conn.execute(text(SNAPSHOT_SQL))
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            return await read_and_verify(conn)

    facts = run(_go())
    assert facts["state"] == "ok" and facts["first_break"] is None


def test_la_derogation_et_son_approbation_sont_chainees_et_verrouillees(engine):
    """16-2a : deux insertions, deux maillons ; ni l'une ni l'autre ne se réécrit."""

    async def _go():
        async with engine.begin() as conn:
            override_id = (
                await conn.execute(
                    insert(ComplianceOverride)
                    .values(
                        requested_by="agent",
                        scope_ticker="RIO",
                        max_amount_eur=1500.0,
                        gate_overridden="limits",
                        reason="ligne à 21 % après l'achat",
                        expires_at=datetime(2026, 12, 31, tzinfo=timezone.utc),
                    )
                    .returning(ComplianceOverride.id)
                )
            ).scalar_one()
            await conn.execute(
                insert(ComplianceOverrideApproval).values(
                    override_id=override_id, approved_by="samy", confirmation="RIO 1500.00"
                )
            )
        async with engine.begin() as conn:
            links = (
                await conn.execute(select(AuditChain).order_by(AuditChain.id.desc()).limit(2))
            ).all()
        return override_id, links

    override_id, (approval, request) = run(_go())
    assert (request.table_name, request.row_id) == ("compliance_override", override_id)
    assert approval.table_name == "compliance_override_approval"
    assert approval.prev_hash == request.hash
    assert approval.hash == at.chain_hash(
        request.hash, "compliance_override_approval", approval.row_json
    )
    _refused(
        engine,
        update(ComplianceOverride)
        .where(ComplianceOverride.id == override_id)
        .values(max_amount_eur=99999.0),
    )
    _refused(
        engine,
        ComplianceOverrideApproval.__table__.delete().where(
            ComplianceOverrideApproval.override_id == override_id
        ),
    )


def test_la_liaison_proposition_derogation_est_chainee_et_le_verrou_de_ligne_passe(engine):
    """16-2b : la saisie lit la demande `FOR UPDATE` (cumul sous plafond),
    ce qui ne déclenche pas le refus d'UPDATE de la piste ; puis la liaison
    entre dans la chaîne et ne se réécrit plus."""

    async def _go():
        async with engine.begin() as conn:
            override_id = (
                await conn.execute(
                    insert(ComplianceOverride)
                    .values(
                        requested_by="agent",
                        scope_ticker="RIO",
                        max_amount_eur=3000.0,
                        gate_overridden="limits",
                        reason="ligne à 25 % après l'achat",
                        expires_at=datetime(2026, 12, 31, tzinfo=timezone.utc),
                    )
                    .returning(ComplianceOverride.id)
                )
            ).scalar_one()
        async with engine.begin() as conn:
            locked = (
                await conn.execute(
                    select(ComplianceOverride.id)
                    .where(ComplianceOverride.id == override_id)
                    .with_for_update()
                )
            ).scalar_one()
            proposal_id = await _new_proposal(conn)
            use_id = (
                await conn.execute(
                    insert(ComplianceOverrideUse)
                    .values(proposal_id=proposal_id, override_id=override_id)
                    .returning(ComplianceOverrideUse.id)
                )
            ).scalar_one()
            link = await _last_link(conn)
        return locked, override_id, use_id, link

    locked, override_id, use_id, link = run(_go())
    assert locked == override_id
    assert (link.table_name, link.row_id) == ("compliance_override_use", use_id)
    assert link.hash == at.chain_hash(link.prev_hash, "compliance_override_use", link.row_json)
    _refused(
        engine,
        update(ComplianceOverrideUse)
        .where(ComplianceOverrideUse.id == use_id)
        .values(override_id=override_id + 1),
    )


@pytest.mark.parametrize(
    ("model", "values"),
    [
        (ComplianceOverride, {"requested_by": "samy", "gate_overridden": "halal"}),
        (ComplianceOverride, {"requested_by": "fund_manager", "gate_overridden": "limits"}),
    ],
)
def test_la_base_refuse_une_porte_ou_un_demandeur_hors_decision(engine, model, values):
    """`#716` dans le schéma : la porte de limites seule, `agent` ou `samy`."""

    async def _go():
        async with engine.begin() as conn:
            await conn.execute(
                insert(model).values(
                    scope_ticker="RIO",
                    max_amount_eur=1500.0,
                    reason="x",
                    expires_at=datetime(2026, 12, 31, tzinfo=timezone.utc),
                    **values,
                )
            )

    with pytest.raises(DBAPIError) as excinfo:
        run(_go())
    assert "ck_compliance_override_" in str(excinfo.value)


def test_une_valorisation_du_soir_est_chainee(engine):
    async def _go():
        async with engine.begin() as conn:
            buy = await _new_proposal(conn, "AIXA")
            pos = (
                await conn.execute(
                    insert(FundPosition)
                    .values(proposal_id=buy, symbol="AIXA", quote_symbol="AIXA.DE")
                    .returning(FundPosition.id)
                )
            ).scalar_one()
            await conn.execute(
                insert(FundValuation).values(
                    position_id=pos,
                    session_date=date(2026, 11, 27),
                    close_native=21.4,
                    currency="EUR",
                )
            )
        async with engine.begin() as conn:
            return await _last_link(conn)

    link = run(_go())
    assert link.table_name == "fund_valuation"
    assert link.hash == at.chain_hash(link.prev_hash, "fund_valuation", link.row_json)


def _decision(proposal_id, **over):
    from app.services import decision_log as dl

    fields = {
        "symbol": "RIO", "role": "analyste", "action": "BUY",
        "horizon_days": 90, "notional_eur": 1000.0,
    }
    gate = {"verdict": "PASS", "reasons": [], "state": "ALLOWED", "weights": None, "cash": {}}
    row = dl.decision_row(
        fields, gate, outcome=dl.OUTCOME_WRITTEN, proposal_id=proposal_id,
        forecast=dl.validate_forecast(),
    )
    return {**row, **over}


def test_le_journal_des_verdicts_refuse_update_delete_sans_maillon(engine):
    """R121-2 : ajout seul par la base, hors de la chaîne comme `fund_refusal`."""

    async def _go():
        async with engine.begin() as conn:
            pid = await _new_proposal(conn, "RIO")
            before = await _last_link(conn)
            did = (
                await conn.execute(
                    insert(DecisionLog).values(**_decision(pid)).returning(DecisionLog.id)
                )
            ).scalar_one()
            after = await _last_link(conn)
        return did, before, after

    did, before, after = run(_go())
    assert after.id == before.id  # aucun maillon pour le journal
    assert "UPDATE" in _refused(
        engine, update(DecisionLog).where(DecisionLog.id == did).values(gate_verdict="BLOCK")
    )
    assert "DELETE" in _refused(engine, DecisionLog.__table__.delete())
    assert "TRUNCATE" in _refused(engine, text(f'TRUNCATE "{SCHEMA}".decision_log'))


@pytest.mark.parametrize(
    "over",
    [
        {"outcome": "blocked"},  # bloquée avec une proposition
        {"probability": 1.5},
        {"p10": 5.0, "p50": 1.0, "p90": 9.0},
        {"p10": 1.0},  # fourchette incomplète
    ],
)
def test_la_base_refuse_un_verdict_incoherent(engine, over):
    """Les gardes de `decision_log.decision_row`, recopiées en CHECK : un autre
    écrivain que le script les rencontre aussi."""

    async def _go():
        async with engine.begin() as conn:
            pid = await _new_proposal(conn, "EOG")
            await conn.execute(insert(DecisionLog).values(**_decision(pid, **over)))

    with pytest.raises(DBAPIError) as excinfo:
        run(_go())
    assert "ck_decision_log_" in str(excinfo.value)
