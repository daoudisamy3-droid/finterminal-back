"""D101 : le bloc `exclusions` se date par la source la MOINS récemment vérifiée.

Mesuré le 2026-12-05 : `age_days` 0 servi par `max`, `ohchr` non revérifiée
depuis 27 jours (`docs/phase0/exclusions-fraicheur.md`).
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.routes.health as health_module
from app.db.models import Base, ExclusionEntry, ExclusionSourceState
from app.services import exclusions as X
from app.services.exclusion_sources import SOURCE_KEYS

NOW = datetime(2026, 12, 5, 17, 0, tzinfo=timezone.utc)
TODAY = NOW.date()


def _ago(days: int) -> date:
    return TODAY - timedelta(days=days)


def _states(**ages: int | None) -> dict[str, date | None]:
    """Les sept sources vérifiées du jour, sauf celles nommées (`None` = jamais)."""
    dates: dict[str, date | None] = {key: TODAY for key in SOURCE_KEYS}
    for key, age in ages.items():
        dates[key] = None if age is None else _ago(age)
    return dates


def _health(states: dict[str, date | None]) -> dict[str, Any]:
    async def scenario() -> dict[str, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for source, day in states.items():
                await conn.execute(
                    insert(ExclusionSourceState).values(source=source, last_checked_on=day)
                )
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness(now=NOW)
        finally:
            health_module.engine = original
            await engine.dispose()

    return asyncio.run(scenario())["exclusions"]


def test_le_bloc_prend_l_age_de_la_source_la_MOINS_recemment_verifiee():
    entry = _health(_states(ohchr=27))
    assert entry["snapshot_date"] == _ago(27).isoformat()
    assert entry["age_days"] == 27
    assert entry["stale"] is True
    assert entry["sources_overdue"] == [
        {"source": "ohchr", "checked_on": _ago(27).isoformat(), "age_days": 27}
    ]
    assert entry["sources_never_checked"] == []


def test_toutes_dans_le_seuil_le_bloc_est_frais_et_ne_nomme_personne():
    entry = _health(_states(ohchr=10))
    assert (entry["age_days"], entry["stale"]) == (10, False)
    assert entry["sources_overdue"] == []


def test_une_source_RETIREE_du_code_ne_date_pas_le_bloc():
    entry = _health({**_states(), "retiree": _ago(200)})
    assert (entry["age_days"], entry["stale"]) == (0, False)
    assert entry["sources_overdue"] == []


def test_une_source_jamais_verifiee_interdit_de_dire_frais():
    entry = _health(_states(klp=None))
    assert entry["stale"] is None
    assert entry["age_days"] is None
    assert entry["unavailable_reason"] == "source_never_checked"
    assert entry["sources_never_checked"] == ["klp"]


def test_une_source_en_retard_reste_dite_meme_si_une_autre_n_a_jamais_ete_lue():
    entry = _health(_states(klp=None, ohchr=27))
    assert (entry["age_days"], entry["stale"]) == (27, True)
    assert entry["sources_never_checked"] == ["klp"]


def test_aucune_verification_reste_no_rows():
    entry = _health({})
    assert (entry["stale"], entry["unavailable_reason"]) == (None, "no_rows")


def test_check_nomme_la_source_non_reverifiee_sans_changer_le_verdict(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db import database as db_module
    from app.routes.exclusions import router

    today = datetime.now(timezone.utc).date()
    old = today - timedelta(days=27)
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def prepare() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for key in SOURCE_KEYS:
                day = old if key == "ohchr" else today
                await conn.execute(
                    insert(ExclusionSourceState).values(source=key, last_checked_on=day)
                )
                await conn.execute(
                    insert(ExclusionEntry).values(
                        source=key,
                        name_clean=key,
                        company_name=key,
                        snapshot_date=old,
                        evidence_url="https://example.org/liste",
                    )
                )

    asyncio.run(prepare())
    monkeypatch.setattr(db_module, "AsyncSessionLocal", async_sessionmaker(engine))
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        coverage = client.get(
            "/api/v1/exclusions/check", params={"symbols": "RIO"}
        ).json()["data"]["coverage"]
    asyncio.run(engine.dispose())

    assert coverage["verdict_is_complete"] is True
    assert coverage["reverification_max_age_days"] == 10
    assert coverage["sources_not_reverified"] == [
        {"source": "ohchr", "checked_on": old.isoformat(), "age_days": 27}
    ]


def test_sans_dates_de_verification_la_couverture_dit_null_et_pas_aucune():
    coverage = X.build_check_payload(["RIO"], {})["coverage"]
    assert coverage["sources_not_reverified"] is None
