"""Lot 23-1 — le journal des appels MCP sur un VRAI Postgres.

Réveillé par `TEST_DATABASE_URL` (le Postgres 16 jetable de la CI), skippé
sans elle. Ce que la Phase 0 (`docs/phase0/journal-mcp.md` §4) demande :

- `sha256(convert_to(body, 'UTF8'))` redonne la colonne `sha256` ;
- UPDATE, DELETE, TRUNCATE refusés une fois le DDL de `audit_trail_ddl` passé ;
- `relay_get` écrit sa ligne et rend la même réponse qu'avant ;
- la taille réellement stockée (`pg_column_size`, compression `pglz` de
  TOAST) sur deux vraies réponses servies, comparée à zlib (23-0 : ×4,79).

Les deux corps sont des réponses `ticker_quality` (EOG, AAPL) relues au MCP le
2026-11-30 et figées en JSON compact (`tests/fixtures/mcp_call_log/`) : du
texte réel, pas un remplissage qui se comprimerait à l'infini.
"""

from __future__ import annotations

import asyncio
import hashlib
import pathlib
import warnings
import zlib
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.responses import Response

from app.db.models import McpCallLog
from app.mcp_server import relay_get
from app.services import audit_trail as at
from app.services import mcp_call_log as log
from app.services.canonical_json import canonical_sha256
from scripts.find_dossier_calls import match, read_rows
from tests.db_guard import make_engine

SCHEMA = "mcp_call_log_test"
FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "mcp_call_log"
# Médiane des réponses servies mesurée en 23-0.
P50_BYTES = 6_461


def run(coro):
    return asyncio.run(coro)


def _ddl_for_the_log() -> list[str]:
    """Les instructions de `audit_trail_ddl` qui concernent ce registre, telles quelles."""
    return [
        s
        for s in at.ddl_statements()
        if s.startswith("CREATE OR REPLACE FUNCTION") or s.rstrip().endswith("mcp_call_log")
        or " ON mcp_call_log\n" in s
    ]


@pytest.fixture(scope="module")
def engine():
    eng = make_engine(SCHEMA)

    async def _setup() -> None:
        async with eng.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
            await conn.execute(text(f'CREATE SCHEMA "{SCHEMA}"'))
            await conn.run_sync(McpCallLog.metadata.create_all, tables=[McpCallLog.__table__])
        async with eng.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
            raw = (await conn.get_raw_connection()).driver_connection
            for statement in _ddl_for_the_log():
                await raw.execute(statement)

    async def _teardown() -> None:
        async with eng.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await eng.dispose()

    run(_setup())
    try:
        yield eng
    finally:
        run(_teardown())


@pytest.fixture(scope="module")
def factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


def test_le_ddl_pose_les_deux_refus_et_aucun_maillon():
    statements = _ddl_for_the_log()
    triggers = [s for s in statements if s.startswith("CREATE TRIGGER")]
    assert len(triggers) == 2
    assert all(at.FN_CHAIN_APPEND not in s for s in triggers)


def _bodies() -> dict[str, bytes]:
    eog = (FIXTURES / "quality_EOG.json").read_bytes()
    aapl = (FIXTURES / "quality_AAPL.json").read_bytes()
    p50 = eog[:P50_BYTES]
    while True:  # un coupe-octet ne doit pas tomber dans un caractère multi-octets
        try:
            p50.decode("utf-8")
            break
        except UnicodeDecodeError:
            p50 = p50[:-1]
    return {"p50": p50, "EOG": eog, "AAPL": aapl}


async def _rows(engine, where=None) -> list[Any]:
    async with engine.connect() as conn:
        query = select(McpCallLog).order_by(McpCallLog.id)
        if where is not None:
            query = query.where(where)
        return (await conn.execute(query)).all()


def test_l_empreinte_se_recalcule_en_sql_depuis_le_corps(engine, factory):
    for name, content in _bodies().items():
        run(
            log.record(
                f"/api/v1/ticker/{name}/quality",
                {"years": None} if name == "p50" else None,
                200,
                content,
                transported=True,
                session_factory=factory,
            )
        )

    async def _check():
        async with engine.connect() as conn:
            return (
                await conn.execute(
                    text(
                        f'SELECT count(*) FILTER (WHERE encode(sha256(convert_to(body, \'UTF8\')), \'hex\') = sha256), '
                        f'count(*), count(*) FILTER (WHERE called_at IS NULL) '
                        f'FROM "{SCHEMA}".mcp_call_log WHERE body IS NOT NULL'
                    )
                )
            ).one()

    matching, total, without_clock = run(_check())
    assert total >= 3 and matching == total and without_clock == 0


def test_la_taille_stockee_par_postgres_sur_de_vraies_reponses(engine, factory):
    """Mesure 23-0 §3 : `pglz` contre zlib, sur les mêmes octets. Le chiffre est
    rendu en avertissement, lisible dans le journal de la CI."""
    bodies = _bodies()
    for name, content in bodies.items():
        run(log.record(f"/mesure/{name}", None, 200, content, transported=True, session_factory=factory))

    async def _sizes():
        async with engine.connect() as conn:
            return (
                await conn.execute(
                    text(
                        f'SELECT path, octet_length(body), pg_column_size(body) '
                        f'FROM "{SCHEMA}".mcp_call_log WHERE path LIKE \'/mesure/%\' ORDER BY id'
                    )
                )
            ).all()

    lines = []
    for path, raw, stored in run(_sizes()):
        name = path.rsplit("/", 1)[1]
        assert raw == len(bodies[name])
        z = len(zlib.compress(bodies[name], 6))
        lines.append(
            f"{name}: {raw} o, stocké {stored} o (pglz x{raw / stored:.2f}), zlib x{raw / z:.2f}"
        )
        # Au-dessus de ~2 Ko, TOAST compresse : la valeur stockée est plus petite.
        assert stored < raw, name
    warnings.warn("MESURE 23-1 pg_column_size — " + " | ".join(lines), UserWarning)


def test_une_reponse_refusee_s_inscrit_sans_corps(engine, factory):
    content = b'{"d":"' + b"x" * 210_000 + b'"}'
    run(log.record("/refusee", None, 200, content, transported=False, session_factory=factory))
    (row,) = run(_rows(engine, McpCallLog.path == "/refusee"))
    assert row.body is None
    assert row.bytes == len(content)
    assert row.sha256 == hashlib.sha256(content).hexdigest()


def test_le_relais_ecrit_sa_ligne_et_rend_la_meme_reponse(engine, factory, monkeypatch):
    app = FastAPI()
    content = '{"source":"sec","symbol":"RIO","note":"société"}'.encode("utf-8")

    @app.get("/api/v1/bout-en-bout")
    async def r() -> Any:
        return Response(content=content, media_type="application/json")

    monkeypatch.setattr(log.db_module, "AsyncSessionLocal", factory)
    payload = run(relay_get("/api/v1/bout-en-bout", params={"years": 2}, app=app))
    assert payload == {
        "http_status": 200,
        "body": {"source": "sec", "symbol": "RIO", "note": "société"},
    }
    (row,) = run(_rows(engine, McpCallLog.path == "/api/v1/bout-en-bout"))
    assert row.body == content.decode("utf-8")
    assert row.params == '{"years":2}'
    assert row.sha256 == hashlib.sha256(content).hexdigest()


def test_un_appel_cite_par_un_dossier_se_retrouve_dans_la_fenetre(engine, factory):
    """Lot 24-1b : `2200.0` écrit au journal, `2200` cité par le dossier."""
    content = b'{"source":"computed","data":{"future_value_eur":2200.0}}'
    run(log.record("/api/v1/dossier", None, 200, content, transported=True, session_factory=factory))
    (row,) = run(_rows(engine, McpCallLog.path == "/api/v1/dossier"))
    cited = [{"sha256": canonical_sha256({"data": {"future_value_eur": 2200}, "source": "computed"})}]

    async def _read(start, end):
        async with engine.connect() as conn:
            return await read_rows(conn, start, end)

    margin = timedelta(minutes=5)
    rows = run(_read(row.called_at - margin, row.called_at + margin))
    assert row.id in match(cited, rows)[0]["journal_ids"]
    assert run(_read(row.called_at + margin, row.called_at + margin * 2)) == []


def _refused(engine, statement) -> str:
    async def _go():
        async with engine.begin() as conn:
            await conn.execute(statement)

    with pytest.raises(DBAPIError) as excinfo:
        run(_go())
    assert "audit_append_only:" in str(excinfo.value)
    return str(excinfo.value)


def test_le_journal_refuse_update_delete_et_truncate(engine, factory):
    run(log.record("/verrou", None, 200, b"{}", transported=True, session_factory=factory))
    assert "UPDATE" in _refused(engine, update(McpCallLog).values(body="{}"))
    assert "DELETE" in _refused(engine, McpCallLog.__table__.delete())
    assert "TRUNCATE" in _refused(engine, text(f'TRUNCATE "{SCHEMA}".mcp_call_log'))
