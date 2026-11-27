"""D57 — les achats groupés d'initiés : un job à eux, et un jeu qui se remplace entier.

Mesure : `docs/phase0/inities-planifies.md` (738 émetteurs acheteurs de
`2026q1` sans achat dans `2026q3` gardaient leur ancien compte).
"""

from __future__ import annotations

import asyncio
import io
import zipfile
from datetime import date

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db.models import DiscoveryMetrics
from app.services.scheduled_refresh import JOBS, job_for_dataset
from scripts import refresh_discovery_metrics as rdm

TODAY = date(2026, 11, 29)


def _session() -> Session:
    engine = create_engine("sqlite://")
    DiscoveryMetrics.__table__.create(engine)
    return Session(engine)


def _row(symbol: str, dataset: str | None, snapshot: date | None, buyers: int | None):
    return DiscoveryMetrics(
        symbol=symbol,
        cik=1,
        price=10.0,
        piotroski=5,
        insider_buyers=buyers,
        insider_buy_transactions=buyers,
        insider_buy_value=1000.0 if buyers else None,
        insider_window_start=date(2026, 1, 2) if dataset else None,
        insider_window_end=date(2026, 3, 31) if dataset else None,
        insider_dataset=dataset,
        insider_snapshot_date=snapshot,
    )


def test_a_row_of_an_older_set_loses_its_insider_columns_and_keeps_the_rest():
    with _session() as session:
        session.add_all(
            [
                _row("OLD", "2026q1", date(2026, 9, 18), 29),
                _row("NEW", "2026q3", TODAY, 2),
                _row("NONE", None, None, None),
            ]
        )
        session.commit()
        cleared = session.execute(rdm.build_clear_insiders("2026q3", TODAY))
        session.commit()
        assert cleared.rowcount == 1
        rows = {r.symbol: r for r in session.scalars(select(DiscoveryMetrics))}

    old = rows["OLD"]
    assert all(getattr(old, name) is None for name in rdm.INSIDER_COLUMNS)
    # null, pas 0 : pas d'achat dans le jeu lu n'est pas une mesure de zéro.
    assert old.insider_buyers is None
    assert old.price == 10.0 and old.piotroski == 5
    assert rows["NEW"].insider_buyers == 2 and rows["NEW"].insider_dataset == "2026q3"


def test_a_row_of_the_same_set_left_by_an_earlier_pass_is_cleared_too():
    """Un émetteur sorti du périmètre garde la date d'un passage d'avant."""
    with _session() as session:
        session.add(_row("GONE", "2026q3", date(2026, 11, 22), 3))
        session.commit()
        session.execute(rdm.build_clear_insiders("2026q3", TODAY))
        session.commit()
        gone = session.scalars(select(DiscoveryMetrics)).one()
    assert gone.insider_dataset is None and gone.insider_buyers is None


def _form345_with_one_buy() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr(
            "SUBMISSION.tsv",
            "ACCESSION_NUMBER\tFILING_DATE\tISSUERCIK\tDOCUMENT_TYPE\n"
            "A1\t01-AUG-2026\t42\t4\n",
        )
        zf.writestr("REPORTINGOWNER.tsv", "ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNERNAME\nA1\t7\tDOE JOHN\n")
        zf.writestr(
            "NONDERIV_TRANS.tsv",
            "ACCESSION_NUMBER\tTRANS_CODE\tTRANS_SHARES\tTRANS_PRICEPERSHARE\tTRANS_DATE\n"
            "A1\tP\t100\t10\t30-JUL-2026\n",
        )
    return buffer.getvalue()


def test_the_stage_clears_in_the_same_write(monkeypatch):
    seen: dict[str, object] = {}

    async def fake_get(url: str, timeout: float = 300.0) -> httpx.Response:
        if "2026q4" in url:
            return httpx.Response(404)
        return httpx.Response(200, content=_form345_with_one_buy())

    async def fake_upsert(rows, after=None) -> int:
        seen["rows"], seen["after"] = rows, after
        return len(rows)

    monkeypatch.setattr(rdm, "_sec_get", fake_get)
    monkeypatch.setattr(rdm, "upsert", fake_upsert)
    asyncio.run(rdm.stage_insiders([("ACME", 42)], TODAY, {}))

    assert [r["insider_dataset"] for r in seen["rows"]] == ["2026q3"]
    assert seen["after"] is not None
    sql = str(seen["after"].compile(compile_kwargs={"literal_binds": True}))
    assert "2026q3" in sql and "2026-11-29" in sql


def test_upsert_without_rows_never_clears(monkeypatch):
    """Un jeu sans émetteur du périmètre n'efface pas celui d'avant."""
    monkeypatch.setattr(rdm, "engine", None)
    assert asyncio.run(rdm.upsert([], after=rdm.build_clear_insiders("2026q3", TODAY))) == 0


def test_the_insiders_have_their_own_weekly_job_without_the_archive():
    job = JOBS["discovery_insiders"]
    assert job_for_dataset("discovery_metrics_insiders") is job
    assert job.scheduled and job.cron == "0 5 * * 0"
    assert job.steps == (("scripts.refresh_discovery_metrics", "--stage", "insiders"),)
    assert job.min_interval_days < 7 < FRESHNESS_MAX_AGE_DAYS["discovery_metrics_insiders"]


def test_the_quarterly_bulk_no_longer_writes_the_insiders():
    """Un seul écrivain pour ces colonnes, sinon deux âges pour un jeu."""
    steps = [arg for step in JOBS["quarterly_bulk"].steps for arg in step]
    assert "insiders" not in steps
    writers = [
        name
        for name, job in JOBS.items()
        if any("insiders" in step for step in job.steps)
    ]
    assert writers == ["discovery_insiders"]
