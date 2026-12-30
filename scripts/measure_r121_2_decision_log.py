"""R121-2 — ce que les registres du fonds gardent d'un verdict, et ce que pèse le journal.

Rejouable, hors réseau, sans base de production : un moteur SQLite en mémoire,
les tables du dépôt (`create_all`), puis `scripts.record_proposal.main` appelé
comme en ligne de commande sur trois saisies — un achat qui passe en REVIEW,
un achat BLOQUÉ par la limite de ligne, un EXIT. On cherche ensuite, table par
table, les codes des règles déclenchées que la porte a rendus.

    python -m scripts.measure_r121_2_decision_log

Sort un JSON sur la sortie standard (ASCII seul, la console du poste est en
cp1252). Code 0. Le résultat est recopié dans `docs/phase0/r121-2-decision-log.md`.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import sys
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.models import (
    Base,
    DecisionLog,
    ExclusionEntry,
    FundPosition,
    FundProposal,
    FundRefusal,
    HalalStatus,
    Universe,
)
from app.services import decision_log as dl
from app.services.exclusion_sources import SOURCE_KEYS
from app.services.fund_book import DECISIONS_MAX_ROWS, build_decisions_payload
from app.services.ticker_mapping import resolve_quote_ticker
from scripts import record_proposal

_BUY = [
    "--symbol", "MPWR", "--role", "FO", "--action", "BUY",
    "--conviction", "4", "--horizon-days", "180", "--thesis", "mesure R121-2",
]
_EXIT = [
    "--symbol", "MPWR", "--role", "FO", "--action", "EXIT",
    "--conviction", "2", "--horizon-days", "1", "--thesis", "mesure R121-2",
]
# Les codes que la porte peut rendre (`fund_limits.check_proposal`).
_CODES = (
    "insufficient_cash", "line_limit", "line_over_limit_by_drift", "sector_limit",
    "sector_over_limit_by_drift", "sector_unknown", "stop_loss_hit", "fee_unknown",
    "fee_over_limit", "fund_value_unknown",
)
_TABLES = (FundProposal, FundPosition, FundRefusal, DecisionLog)


async def _seed(factory: Any) -> None:
    today = date.today()
    async with factory() as session:
        for key in SOURCE_KEYS:
            session.add(
                ExclusionEntry(
                    source=key, snapshot_date=today, company_name="Temoin",
                    name_clean="temoin", evidence_url="https://example.org",
                )
            )
        session.add(
            Universe(
                symbol=resolve_quote_ticker("MPWR"), snapshot_date=today,
                snapshot_date_source="mesure",
            )
        )
        session.add(
            HalalStatus(
                symbol="MPWR", verdict="COMPLIANT", verified_source="mesure",
                verified_at=today, valid_for_days=90,
            )
        )
        await session.commit()


async def _dump(factory: Any) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    async with factory() as session:
        for model in _TABLES:
            rows = (await session.execute(select(model))).scalars().all()
            out[model.__tablename__] = [
                json.dumps(r.to_dict(), ensure_ascii=False, default=str) for r in rows
            ]
    return out


def _retained(dump: dict[str, list[str]]) -> dict[str, Any]:
    return {
        table: {
            "rows": len(rows),
            "rule_codes_found": sorted(c for c in _CODES if any(f'"{c}"' in r for r in rows)),
        }
        for table, rows in dump.items()
    }


def measure_writes() -> dict[str, Any]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def _create() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed(factory)

    asyncio.run(_create())
    original = db_module.AsyncSessionLocal
    db_module.AsyncSessionLocal = factory
    printed = io.StringIO()
    try:
        with contextlib.redirect_stdout(printed):
            codes = {
                "buy_review": record_proposal.main(_BUY),
                "buy_blocked": record_proposal.main([*_BUY, "--notional-eur", "5000"]),
                "exit": record_proposal.main(_EXIT),
            }
        dump = asyncio.run(_dump(factory))
    finally:
        db_module.AsyncSessionLocal = original
        asyncio.run(engine.dispose())
    shown = sorted(c for c in _CODES if c in printed.getvalue())
    return {
        "exit_codes": codes,
        "rule_codes_printed_to_operator": shown,
        "retained_by_table": _retained(dump),
    }


def _worst_page(rows: int) -> int:
    """Octets SERVIS (JSON compact) d'une page de `rows` verdicts au pire cas."""
    reasons = [
        {"code": code, "verdict": "BLOCK", "detail": "x" * 120}
        for code in (
            "insufficient_cash", "line_over_limit_by_drift", "sector_over_limit_by_drift",
            "stop_loss_hit", "fee_over_limit", "fund_value_unknown",
        )
    ]
    gate = {
        "verdict": "BLOCK", "reasons": reasons, "state": "REDUCING",
        "weights": {
            "value_before_eur": 10_123.456789, "value_after_eur": 10_113.456789,
            "cash_after_eur": -1234.56789, "line_before": 0.212345678,
            "line_after": 0.312345678, "sector": "Information Technology",
            "sector_before": 0.41234567, "sector_after": 0.51234567,
        },
        "cash": {
            "capital_eur": 10_000.0, "cash_flows_total_eur": -8765.4321,
            "cash_eur": 1234.5679, "reconciles": True,
        },
    }
    fields = {
        "symbol": "MPWR", "role": "FO · analyste actions secteur technologie",
        "action": "BUY", "horizon_days": 180, "notional_eur": 1000.0,
    }
    forecast = dl.validate_forecast(
        probability=0.123456, fan=(-12.345678, 4.567891, 18.912345),
        prompt_version="comite-v12", model="claude-opus-5-5",
    )
    served = []
    for i in range(rows):
        row = dl.decision_row(
            fields, gate, outcome=dl.OUTCOME_BLOCKED, proposal_id=None, forecast=forecast
        )
        served.append(
            DecisionLog(id=i + 1, **row).to_dict()
            | {"recorded_at": "2026-12-30T15:00:00.123456+00:00"}
        )
    page = {"rows": served, "rows_available": rows, "rows_served": rows, "truncated": False}
    return len(json.dumps(page, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def main() -> int:
    result = {
        "writes": measure_writes(),
        "payload_bytes_worst_case": {
            "rows_100": _worst_page(100),
            f"rows_{DECISIONS_MAX_ROWS}": _worst_page(DECISIONS_MAX_ROWS),
            "mcp_cap": 200_000,
        },
        "rules_version": dl.RULES_VERSION,
    }
    # Garde-fou : la page servie ne dépasse jamais DECISIONS_MAX_ROWS.
    assert build_decisions_payload([], limit=500)["max_rows"] == DECISIONS_MAX_ROWS
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
