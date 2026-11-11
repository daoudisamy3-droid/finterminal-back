"""Lot 11c-2b — le passage qui tranche et fige les affirmations du comité.

Pas de mock de base : un moteur `sqlite+aiosqlite` en mémoire, les vraies
tables, la vraie contrainte d'unicité. La source est un double à deux méthodes
(`get_history`, `get_info`), comme dans `test_fund_book.py`.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import Base, CommitteeClaim, CommitteeVerdict
from app.services.committee_pass import (
    CURRENCY_UNKNOWN,
    SERIES_UNAVAILABLE,
    run_pass,
)
from app.services.committee_resolution import PENDING_MATURITY
from app.services.total_return import SOURCE_ADJUSTED_RULE, TOTAL_RETURN_RULE

# Le cas de la Phase 0 du lot 11a : RIO, inscription le 31 juillet 2026 avant la
# clôture, 91 jours, base 94,769 et fin 81,89 → −13,59 % ; le « ≤ −15 % » est faux.
RECORDED = datetime(2026, 7, 31, 13, 0, tzinfo=timezone.utc)
CLOSES = {date(2026, 7, 31): 94.769, date(2026, 10, 30): 81.89}
NOW = datetime(2026, 11, 6, 22, 0, tzinfo=timezone.utc)  # 17:00 à New York


class FakeYF:
    def __init__(
        self,
        closes: dict[date, float] | None = None,
        currency: str | None = "USD",
        tz_name: str = "America/New_York",
        fail: bool = False,
    ) -> None:
        self.closes = CLOSES if closes is None else closes
        self.currency = currency
        self.tz_name = tz_name
        self.fail = fail
        self.symbols: list[str] = []

    async def get_history(
        self, symbol: str, period: str = "max", interval: str = "1d", *, auto_adjust: bool = True
    ) -> list[dict[str, Any]]:
        # Le passage lit la série de RENDEMENT TOTAL, celle que sert la route :
        # le contraire exact du livre fictif, qui lit le prix coté.
        assert auto_adjust is True and interval == "1d"
        self.symbols.append(symbol)
        if self.fail:
            raise RuntimeError("source muette")
        return [{"Date": d.isoformat(), "Close": c} for d, c in sorted(self.closes.items())]

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return {"currency": self.currency, "exchangeTimezoneName": self.tz_name}


async def _db() -> Any:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def _claim(factory: Any, **over: Any) -> int:
    values = dict(
        recorded_at=RECORDED,
        symbol="RIO",
        agent="comité · baissier",
        side="BEAR",
        variable="total_return",
        comparator="<=",
        threshold=-15.0,
        unit="percent",
        return_basis="total",
        horizon_days=91,
        resolution_tool="ticker_ohlcv:1day",
        argument="Le minerai recule.",
    )
    values.update(over)
    async with factory() as session:
        result = await session.execute(insert(CommitteeClaim).values(**values))
        await session.commit()
        return result.inserted_primary_key[0]


async def _verdicts(factory: Any) -> list[dict[str, Any]]:
    async with factory() as session:
        rows = (await session.execute(select(CommitteeVerdict))).scalars().all()
    return [r.to_dict() for r in rows]


def _run(yf: FakeYF, claims: list[dict[str, Any]], *, passes: int = 1) -> tuple[list, list]:
    async def go() -> tuple[list, list]:
        engine, factory = await _db()
        try:
            for over in claims:
                await _claim(factory, **over)
            reports = [await run_pass(factory, yf, now=NOW) for _ in range(passes)]
            return reports, await _verdicts(factory)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def test_une_affirmation_echue_est_tranchee_et_figee():
    reports, verdicts = _run(FakeYF(), [{}])
    assert reports[0]["verdicts_written"] == 1
    (v,) = verdicts
    assert v["base_session"] == "2026-07-31" and v["end_session"] == "2026-10-30"
    assert v["total_return_pct"] == -13.589887  # 81,89 / 94,769 − 1
    assert v["claim_holds"] is False
    assert v["series_source"] == "yfinance"
    assert v["adjustment_rule"] == SOURCE_ADJUSTED_RULE


def test_une_relance_ne_change_rien():
    reports, verdicts = _run(FakeYF(), [{}], passes=2)
    assert len(verdicts) == 1
    assert reports[1]["claims_open"] == 0 and reports[1]["verdicts_written"] == 0


def test_une_ligne_en_pence_est_figee_sous_la_regle_reconstruite():
    # Londres n'est pas tabulée : le jour local de l'inscription est sauté en
    # entier (`fund_journal.entry_session`), la base est donc le 3 août.
    closes = {date(2026, 7, 31): 6900.0, date(2026, 8, 3): 6941.0, date(2026, 11, 2): 6196.0}
    yf = FakeYF(closes=closes, currency="GBp", tz_name="Europe/London")
    _, verdicts = _run(yf, [{"symbol": "RIO.L"}])
    (v,) = verdicts
    assert v["base_session"] == "2026-08-03" and v["end_session"] == "2026-11-02"
    assert v["adjustment_rule"] == TOTAL_RETURN_RULE


def test_une_devise_absente_n_ecrit_rien():
    """La règle par défaut nommerait `source_adj_close` une série reconstruite."""
    reports, verdicts = _run(FakeYF(currency=None), [{}])
    assert verdicts == []
    assert reports[0]["waiting"] == {CURRENCY_UNKNOWN: 1}


def test_une_affirmation_non_echue_attend_sans_rien_ecrire():
    reports, verdicts = _run(FakeYF(), [{"horizon_days": 200}])
    assert verdicts == []
    assert reports[0]["waiting"] == {PENDING_MATURITY: 1}


def test_une_serie_coupee_ne_s_ecrit_pas():
    closes = {date(2026, 7, 31): 94.769}
    reports, verdicts = _run(FakeYF(closes=closes), [{"horizon_days": 30}])
    assert verdicts == []
    assert reports[0]["waiting"] == {"no_session_after_maturity": 1}


def test_une_source_muette_n_ecrit_rien_et_le_dit():
    reports, verdicts = _run(FakeYF(fail=True), [{}, {"agent": "autre"}])
    assert verdicts == []
    assert reports[0]["waiting"] == {SERIES_UNAVAILABLE: 2}
    assert reports[0]["symbols_without_series"] == ["RIO"]


def test_une_serie_est_lue_une_fois_par_symbole_et_sur_son_ticker_de_cotation():
    yf = FakeYF()
    reports, verdicts = _run(yf, [{}, {"agent": "haussier", "side": "BULL",
                                       "comparator": ">=", "threshold": 10.0},
                                  {"symbol": "AIXA"}])
    assert yf.symbols == ["RIO", "AIXA.DE"]
    assert reports[0]["verdicts_written"] == 3
    assert sorted(v["claim_holds"] for v in verdicts) == [False, False, False]


def test_une_bougie_posterieure_a_la_derniere_seance_close_ne_tranche_pas():
    # À 12:00 à New York le 30/10, la séance du jour n'est pas close.
    closes = {**CLOSES}
    yf = FakeYF(closes=closes)

    async def go() -> list:
        engine, factory = await _db()
        try:
            await _claim(factory)
            report = await run_pass(
                factory, yf, now=datetime(2026, 10, 30, 16, 0, tzinfo=timezone.utc)
            )
            assert report["waiting"] == {PENDING_MATURITY: 1}
            return await _verdicts(factory)
        finally:
            await engine.dispose()

    assert asyncio.run(go()) == []


def test_sans_base_le_passage_leve():
    import pytest

    with pytest.raises(RuntimeError):
        asyncio.run(run_pass(None, FakeYF(), now=NOW))
