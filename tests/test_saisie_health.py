"""Lot 26-1 : la saisie dans `/health` (`docs/phase0/saisie-fraicheur.md` §4).

Tout passe par un moteur SQLite réel : ce sont les deux `max()` qui sont testés,
pas seulement la mise en forme.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app import config

UTC = timezone.utc
NOW = datetime(2026, 11, 30, 18, 0, tzinfo=UTC)


def _read(rows: list[dict[str, Any]]) -> dict[str, Any]:
    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.routes.health as health_module
    from app.db.models import Base, Transaction

    async def scenario() -> dict[str, Any]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for row in rows:
                await conn.execute(insert(Transaction).values(**row))
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness(now=NOW)
        finally:
            health_module.engine = original
            await engine.dispose()

    return asyncio.run(scenario())


def _deposit(operation: date, written: datetime | None) -> dict[str, Any]:
    """Un dépôt : la ligne la plus courte qui passe les contraintes de la table."""
    return {
        "date": operation,
        "transaction_type": "DEPOSIT",
        "ticker": "CASH",
        "currency": "EUR",
        "fees": 0.0,
        "net_cash_flow": 100.0,
        "fx_rate_to_eur": 1.0,
        "created_at": written,
    }


def _days_ago(n: int) -> date:
    return NOW.date() - timedelta(days=n)


def test_the_two_ages_are_served_side_by_side_and_the_OPERATION_decides():
    """Le cas mesuré : dernière opération le 09/09, dernière écriture le 13/09.
    La ligne écrite en dernier n'est pas la plus récente en date : une écriture
    tardive ne doit rien rajeunir."""
    entry = _read(
        [
            _deposit(date(2026, 9, 9), datetime(2026, 9, 11, 9, 0, tzinfo=UTC)),
            _deposit(date(2026, 3, 2), datetime(2026, 9, 13, 9, 0, tzinfo=UTC)),
        ]
    )["transactions_entry"]

    assert entry["last_operation_on"] == "2026-09-09"
    assert entry["last_operation_age_days"] == 82
    assert entry["last_written_on"] == "2026-09-13"
    assert entry["last_written_age_days"] == 78
    # La forme commune du bloc, que le surveillant lit : l'âge est celui de
    # l'OPÉRATION.
    assert entry["snapshot_date"] == "2026-09-09"
    assert entry["age_days"] == 82
    assert entry["max_age_days"] == 21
    assert entry["stale"] is True
    assert entry["unavailable_reason"] is None


def test_a_recent_entry_of_an_old_operation_stays_stale():
    entry = _read([_deposit(_days_ago(60), NOW - timedelta(hours=1))])[
        "transactions_entry"
    ]
    assert entry["last_written_age_days"] == 0
    assert entry["stale"] is True


def test_the_threshold_is_the_one_of_the_block_age_ABOVE_it():
    """`stale = age > max_age_days`, comme les autres lignes : 21 j passe,
    22 j sonne. Rejoué : aucune fausse alerte sur 18 jours à jour."""
    assert config.FRESHNESS_MAX_AGE_DAYS["transactions_entry"] == 21
    for age, stale in ((21, False), (22, True)):
        entry = _read([_deposit(_days_ago(age), NOW)])["transactions_entry"]
        assert entry["stale"] is stale, age


def test_a_row_without_created_at_gives_NULL_and_never_a_date():
    entry = _read([_deposit(_days_ago(3), None)])["transactions_entry"]
    assert entry["age_days"] == 3
    # Le défaut du modèle ne s'applique pas à un `None` explicite.
    assert entry["last_written_on"] is None
    assert entry["last_written_age_days"] is None


def test_an_empty_table_is_NULL_not_zero():
    entry = _read([])["transactions_entry"]
    assert entry["stale"] is None
    assert entry["age_days"] is None
    assert entry["unavailable_reason"] == "no_rows"
    assert entry["last_operation_on"] is None
    assert entry["last_written_on"] is None


def test_it_is_entered_by_HAND_no_job_and_no_cron():
    schedule = _read([])["transactions_entry"]["schedule"]
    assert schedule["mode"] == "manual"
    assert schedule["job"] is None
    assert schedule["cron"] is None
    assert schedule["expected_run_observed"] is None


def test_the_watchdog_reads_it_without_any_change():
    from scripts.check_schedules import _verdict

    payload = _read([_deposit(_days_ago(82), NOW)])
    alerts, _, _, _ = _verdict(
        {"transactions_entry": payload["transactions_entry"]}
    )
    assert alerts == [
        "transactions_entry | JEU PÉRIMÉ | âge 82 j >= seuil 21 j"
    ]


def test_no_amount_and_no_ticker_leaks_into_a_route_open_without_a_key():
    """`/health` répond sans clé : des dates et des âges, rien d'autre."""
    entry = _read([_deposit(_days_ago(1), NOW)])["transactions_entry"]
    assert set(entry) == {
        "snapshot_date",
        "age_days",
        "max_age_days",
        "stale",
        "unavailable_reason",
        "last_operation_on",
        "last_operation_age_days",
        "last_written_on",
        "last_written_age_days",
        "schedule",
    }
