"""D299-2a — les lignes d'initiés de tout le marché, gardées depuis les jeux SEC.

Mesures : `docs/phase0/d299-1-jeux-trimestriels-inities.md` (les 57 achats hors
de portée du plafond de 50 Form 4 sont dans ces jeux, prix au centime) ;
passage à blanc du 2026-12-29 sur les huit jeux du poste : 228 801 lignes,
autant de clés distinctes.
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from datetime import date

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db.models import InsiderForm345Line
from app.services.scheduled_refresh import JOBS, job_for_dataset
from scripts import refresh_insider_lines as ril

TODAY = date(2026, 12, 29)

_SUBMISSION = (
    "ACCESSION_NUMBER\tFILING_DATE\tDOCUMENT_TYPE\tISSUERCIK\tISSUERNAME\t"
    "ISSUERTRADINGSYMBOL\tAFF10B5ONE\n"
    "A1\t27-OCT-2025\t4\t821189\tEOG RESOURCES INC\teog\t0\n"
    "A2\t03-NOV-2025\t4/A\t42\tACME\tNONE\t\n"
)
_OWNERS = (
    "ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNERNAME\n"
    "A1\t7\tLeitzell Jeffrey R.\n"
    "A2\t8\tDOE JOHN\n"
    "A2\t9\tDOE FAMILY TRUST\n"
)
_TRADES = (
    "ACCESSION_NUMBER\tNONDERIV_TRANS_SK\tSECURITY_TITLE\tTRANS_DATE\tTRANS_CODE\t"
    "TRANS_SHARES\tTRANS_PRICEPERSHARE\tTRANS_ACQUIRED_DISP_CD\t"
    "DIRECT_INDIRECT_OWNERSHIP\tNATURE_OF_OWNERSHIP\tTRANS_CODE_FN\t"
    "NATURE_OF_OWNERSHIP_FN\n"
    "A1\t11\tCommon Stock\t14-APR-2025\tP\t3.0\t107.64\tA\tD\t\t\t\n"
    "A1\t12\tCommon Stock\t07-MAY-2025\tP\t4.0\t107.97\tA\tD\t\t\t\n"
    "A1\t13\tCommon Stock\t07-MAY-2025\tF\t9.0\t107.97\tD\tD\t\t\t\n"
    "A2\t21\tCommon Stock\t01-NOV-2025\tS\t0.0\t\tD\tI\tBy trust\tF1\tF2\n"
    "A2\t22\tCommon Stock\t01-NOV-2025\tP\t\t12.5\tA\tD\t\t\t\n"
)
_NOTES = (
    "ACCESSION_NUMBER\tFOOTNOTE_ID\tFOOTNOTE_TXT\n"
    "A2\tF1\tShares acquired under the Employee Stock Purchase Plan.\n"
    "A2\tF2\tHeld by the Doe Family Trust.\n"
    "ZZ\tF1\tNote of a filing without any P/S line.\n"
)


def _zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("SUBMISSION.tsv", _SUBMISSION)
        zf.writestr("REPORTINGOWNER.tsv", _OWNERS)
        zf.writestr("NONDERIV_TRANS.tsv", _TRADES)
        zf.writestr("FOOTNOTES.tsv", _NOTES)
    return buffer.getvalue()


def test_only_purchases_and_sales_are_kept_and_none_is_filtered():
    rows = ril.read_lines(_zip(), "2025q4", TODAY)
    # La retenue fiscale (F) n'est pas servie par la route ; la vente à zéro
    # titre et l'achat sans quantité SONT gardés : la route les écarte à la
    # lecture, et les compte.
    assert [(r["accession_number"], r["line_key"]) for r in rows] == [
        ("A1", "11"), ("A1", "12"), ("A2", "21"), ("A2", "22")
    ]


def test_the_eog_purchase_of_reference_is_written_as_the_set_serves_it():
    """L'achat que le plafond cachait (D299), au prix du jeu."""
    first = ril.read_lines(_zip(), "2025q4", TODAY)[0]
    assert first == {
        "dataset": "2025q4",
        "accession_number": "A1",
        "line_key": "11",
        "document_type": "4",
        "filing_date": date(2025, 10, 27),
        "issuer_cik": 821189,
        "issuer_symbol": "EOG",
        "filing_10b5_1_plan": False,
        "owner_ciks": '["7"]',
        "owner_names": '["Leitzell Jeffrey R."]',
        "security_title": "Common Stock",
        "trans_date": date(2025, 4, 14),
        "trans_code": "P",
        "acquired_disposed": "A",
        "shares": 3.0,
        "price": 107.64,
        "direct_indirect": "D",
        "nature_of_ownership": None,
        "notes": "[]",
        "trade_notes": "[]",
        "snapshot_date": TODAY,
    }


def test_an_absence_stays_null_and_a_declared_zero_stays_zero():
    by_key = {r["line_key"]: r for r in ril.read_lines(_zip(), "2025q4", TODAY)}
    sale, buy = by_key["21"], by_key["22"]
    assert sale["shares"] == 0.0 and sale["price"] is None
    assert buy["shares"] is None and buy["price"] == 12.5
    # « NONE » n'est pas un symbole, une case 10b5-1 vide n'est pas un « non ».
    assert sale["issuer_symbol"] is None and sale["filing_10b5_1_plan"] is None


def test_notes_keep_the_holding_apart_as_the_route_does():
    sale = ril.read_lines(_zip(), "2025q4", TODAY)[2]
    assert json.loads(sale["owner_ciks"]) == ["8", "9"]
    assert json.loads(sale["notes"]) == [
        "Shares acquired under the Employee Stock Purchase Plan.",
        "Held by the Doe Family Trust.",
    ]
    # La note de la nature de détention n'est pas une note de la transaction
    # (`HOLDING_NOTE_COLUMNS`) : un plan ne s'y lit pas.
    assert json.loads(sale["trade_notes"]) == [
        "Shares acquired under the Employee Stock Purchase Plan."
    ]


def _factory():
    engine = create_async_engine("sqlite+aiosqlite://")

    async def create() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(InsiderForm345Line.__table__.create)

    asyncio.run(create())
    return async_sessionmaker(engine)


async def _count(factory, dataset: str | None = None) -> int:
    query = select(func.count()).select_from(InsiderForm345Line)
    if dataset is not None:
        query = query.where(InsiderForm345Line.dataset == dataset)
    async with factory() as session:
        return (await session.execute(query)).scalar_one()


def test_a_set_read_again_replaces_itself_entirely():
    """Un trimestre reconstruit par la SEC ne laisse aucune ligne d'avant."""
    factory = _factory()
    rows = ril.read_lines(_zip(), "2025q4", TODAY)
    asyncio.run(ril.replace_dataset("2025q4", rows, session_factory=factory))
    asyncio.run(ril.replace_dataset("2025q4", rows[:1], session_factory=factory))
    assert asyncio.run(_count(factory)) == 1


def test_a_set_outside_the_window_is_dropped_and_the_others_kept():
    factory = _factory()
    rows = ril.read_lines(_zip(), "2025q4", TODAY)
    asyncio.run(ril.replace_dataset("2025q4", rows, session_factory=factory))
    old = [{**r, "dataset": "2024q3"} for r in rows]
    asyncio.run(ril.replace_dataset("2024q3", old, session_factory=factory))
    window = ril.calendar_quarters(TODAY, ril.WINDOW_QUARTERS)
    assert window[0] == "2026q4" and window[-1] == "2024q4"
    assert asyncio.run(ril.drop_outside(window, session_factory=factory)) == 4
    assert asyncio.run(_count(factory, "2024q3")) == 0
    assert asyncio.run(_count(factory, "2025q4")) == 4


def test_nine_quarters_cover_730_days_from_any_day():
    for today in (date(2026, 12, 29), date(2027, 1, 1), date(2027, 3, 31), date(2027, 7, 1)):
        oldest = ril.calendar_quarters(today, ril.WINDOW_QUARTERS)[-1]
        year, quarter = int(oldest[:4]), int(oldest[-1])
        start = date(year, 3 * quarter - 2, 1)
        assert (today - start).days >= 730, today


def test_an_unpublished_set_is_left_untouched(monkeypatch):
    seen: list[str] = []

    async def fake_get(url: str, timeout: float = 300.0) -> httpx.Response:
        if "2026q4" in url:
            return httpx.Response(404)
        return httpx.Response(200, content=_zip())

    async def fake_replace(dataset, rows, session_factory=None) -> None:
        seen.append(dataset)

    async def fake_drop(window, session_factory=None) -> int:
        return 0

    from scripts import refresh_discovery_metrics as rdm

    monkeypatch.setattr(rdm, "_sec_get", fake_get)
    monkeypatch.setattr(ril, "engine", object())
    monkeypatch.setattr(ril, "replace_dataset", fake_replace)
    monkeypatch.setattr(ril, "drop_outside", fake_drop)
    report = asyncio.run(ril.run(today=TODAY, dry_run=False))
    assert report["absents"] == ["2026q4"]
    assert "2026q4" not in seen and len(seen) == 8


def test_no_published_set_at_all_fails_loudly(monkeypatch):
    async def fake_get(url: str, timeout: float = 300.0) -> httpx.Response:
        return httpx.Response(404)

    from scripts import refresh_discovery_metrics as rdm

    monkeypatch.setattr(rdm, "_sec_get", fake_get)
    assert ril.main(["--dry-run", "--date", "2026-12-29"]) == ril.EXIT_FAILED


def test_the_lines_have_their_own_weekly_job_and_threshold():
    job = JOBS["insider_lines"]
    assert job_for_dataset("insider_form345_lines") is job
    assert job.scheduled and job.cron == "30 5 * * 0"
    assert job.steps == (("scripts.refresh_insider_lines",),)
    assert job.min_interval_days < 7 < FRESHNESS_MAX_AGE_DAYS["insider_form345_lines"]
