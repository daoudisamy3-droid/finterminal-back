"""P30 : la capitalisation des sociétés à double cotation (Rio Tinto plc / Limited), sur de VRAIES réponses.

Fixtures de `tests/fixtures/p30_sectors/dual_listing/`, lues le 2026-12-30
vers 13:36 UTC par `refresh_sector_markets.yahoo_fetch` (une lecture par
place) : le secteur Basic Materials ENTIER de chaque place (les poids) et
quelques lignes témoins d'autres secteurs, avec `sharesOutstanding` et
`impliedSharesOutstanding` ; la table `universe` de production lue en lecture
seule, réduite aux symboles.

Le défaut mesuré : Yahoo sert à RIO.AX (Rio Tinto Limited) et à RIO.L (Rio
Tinto plc) la capitalisation du GROUPE entier. `sharesOutstanding` est celui
de l'entité cotée (371,75 M pour Limited, 1,25 Md pour plc),
`impliedSharesOutstanding` celui du groupe (1,63 Md).
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from app.services import sector_markets as M

FIX = Path(__file__).resolve().parent / "fixtures" / "p30_sectors" / "dual_listing"
SESSION = date(2026, 12, 30)


def _load(market: str) -> dict[str, Any]:
    return json.loads((FIX / f"screen_{market}_2026-12-30.json").read_text(encoding="utf-8"))


def _rows(market: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    fx = _load(market)
    pages: dict[str, list[dict[str, Any]]] = {}
    for p in fx["pages"]:
        pages.setdefault(p["sector"], []).extend(p["quotes"])
    return M.capture_rows(list(pages.items()), fx["universe"], session_date=SESSION,
                          captured_at=datetime.fromisoformat(fx["captured_at"]),
                          market=market, listings=fx["listings"])


def _by(market: str) -> dict[str, dict[str, Any]]:
    return {r["symbol"]: r for r in _rows(market)[0]}


def _weight(market: str, symbol: str) -> float:
    rows = [r for r in _rows(market)[0]
            if r["excluded_reason"] is None and r["sector_key"] == "materials"
            and r["market_cap"] is not None]
    total = sum(r["market_cap"] for r in rows)
    return next(r["market_cap"] for r in rows if r["symbol"] == symbol) / total


def test_the_fixtures_carry_the_entity_and_the_group_share_counts() -> None:
    q = {x["symbol"]: x for p in _load("au")["pages"] for x in p["quotes"]}
    assert q["RIO.AX"]["sharesOutstanding"] == 371_750_238
    assert q["RIO.AX"]["impliedSharesOutstanding"] == 1_626_497_329
    assert q["RIO.AX"]["marketCap"] / q["RIO.AX"]["regularMarketPrice"] == pytest.approx(
        1.6265e9, rel=1e-3)
    q = {x["symbol"]: x for p in _load("uk")["pages"] for x in p["quotes"]}
    assert q["RIO.L"]["sharesOutstanding"] == 1_254_747_447
    assert q["RIO.L"]["impliedSharesOutstanding"] == 1_626_497_685


def test_rio_tinto_limited_is_weighted_by_its_own_shares_in_australia() -> None:
    rio = _by("au")["RIO.AX"]
    assert rio["excluded_reason"] is None
    assert rio["market_cap"] == pytest.approx(147.59 * 371_750_238)
    assert M.market_cap_basis(rio) == M.BASIS_ENTITY_SHARES
    # 26,4 % des Matériaux australiens avec la capitalisation du groupe : ~7,6 %
    assert _weight("au", "RIO.AX") == pytest.approx(0.0764, abs=0.002)


def test_rio_tinto_plc_is_weighted_by_its_own_shares_in_london_in_pounds() -> None:
    rio = _by("uk")["RIO.L"]
    assert rio["excluded_reason"] is None and rio["price_unit"] == "GBp"
    # cours en pence, capitalisation en livres
    assert rio["market_cap"] == pytest.approx(rio["price"] / 100 * 1_254_747_447)
    assert rio["market_cap_unit"] == "GBP"
    assert M.market_cap_basis(rio) == M.BASIS_ENTITY_SHARES
    assert _weight("uk", "RIO.L") < 0.45


def test_unified_groups_and_multi_class_issuers_keep_the_cap_yahoo_serves() -> None:
    au, uk, de = _by("au"), _by("uk"), _by("de")
    q = {x["symbol"]: x for m in ("au", "uk", "de") for p in _load(m)["pages"]
         for x in p["quotes"]}
    for row in (au["BHP.AX"], uk["ULVR.L"], uk["SHEL.L"], uk["INVP.L"]):
        assert row["market_cap"] == q[row["symbol"]]["marketCap"], row["symbol"]
        assert M.market_cap_basis(row) == M.BASIS_SOURCE, row["symbol"]
    # Deux catégories d'un même émetteur : la capitalisation de la société
    # entière, gardée, mais l'écart au nombre d'actions de la ligne est NOMMÉ.
    vow = de["VOW3.DE"]
    assert vow["excluded_reason"] is None
    assert vow["market_cap"] == q["VOW3.DE"]["marketCap"]
    assert M.market_cap_basis(vow) == M.BASIS_SOURCE_ABOVE_LINE_SHARES
    assert M.market_cap_basis(de["MRK.DE"]) == M.BASIS_SOURCE_ABOVE_LINE_SHARES


def test_a_dual_listed_entity_without_its_own_share_count_is_excluded_and_counted() -> None:
    fx = _load("au")
    q = next(x for p in fx["pages"] for x in p["quotes"] if x["symbol"] == "RIO.AX")
    bare = {k: v for k, v in q.items() if k != "sharesOutstanding"}
    out, report = M.capture_rows([("Basic Materials", [bare])], fx["universe"],
                                 session_date=SESSION, captured_at=datetime(2026, 12, 30),
                                 market="au")
    assert out[0]["excluded_reason"] == M.EXCLUDED_GROUP_MARKET_CAP
    assert out[0]["market_cap"] == q["marketCap"]  # écrite, jamais servie comme poids
    assert report["excluded"] == {M.EXCLUDED_GROUP_MARKET_CAP: 1}
    assert M.EXCLUDED_GROUP_MARKET_CAP in M.COUNTRY["au"]["exclusion_reasons"]


def test_the_capture_report_counts_each_basis_and_names_the_gaps() -> None:
    _, report = _rows("au")
    basis = report["market_cap_basis"]
    assert basis[M.BASIS_ENTITY_SHARES] == 1
    assert sum(basis.values()) == report["retained"]
    assert "SGH.AX" in report["market_cap_above_line_shares"]
    assert "RIO.AX" not in report["market_cap_above_line_shares"]


def test_a_row_written_before_the_check_reads_as_unchecked() -> None:
    assert M.market_cap_basis({"source": M.SCREENER_SOURCE}) == M.BASIS_SOURCE_UNCHECKED


def test_an_old_capture_of_a_dual_listed_entity_is_not_served_as_a_weight() -> None:
    old = {"isin": "AU000000RIO1", "excluded_reason": None, "source": M.SCREENER_SOURCE,
           "market_cap": 240e9}
    assert M.read_row(old)["excluded_reason"] == M.EXCLUDED_GROUP_MARKET_CAP
    bhp = {**old, "isin": "AU000000BHP4"}
    assert M.read_row(bhp)["excluded_reason"] is None
    fixed = {**old, "source": f"{M.SCREENER_SOURCE};{M.BASIS_ENTITY_SHARES}"}
    assert M.read_row(fixed)["excluded_reason"] is None


def test_no_other_line_of_the_five_places_is_corrected() -> None:
    expected = {"au": ["RIO.AX"], "uk": ["RIO.L"], "fr": [], "jp": [],
                # Rio Tinto plc à Xetra : corrigée aussi, et écartée comme étrangère
                "de": ["RIO1.DE"]}
    for market, symbols in expected.items():
        rows = _rows(market)[0]
        fixed = [r for r in rows if M.market_cap_basis(r) == M.BASIS_ENTITY_SHARES]
        assert [r["symbol"] for r in fixed] == symbols, market
    assert _by("de")["RIO1.DE"]["excluded_reason"] == M.EXCLUDED_FOREIGN


# --- La route ----------------------------------------------------------------------


def _client(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, Any]]) -> Any:
    import asyncio

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from app.db import database as db_module
    from app.db.database import Base
    from app.routes import discovery as routes
    from scripts import refresh_sector_markets as job

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    asyncio.run(job.write_rows(rows, factory))
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


P = "/api/v1/markets/sector-performance"


def test_the_route_names_the_basis_of_each_company_and_counts_them(monkeypatch) -> None:
    c = _client(monkeypatch, _rows("au")[0])
    body = c.get(f"{P}/materials?market=au").json()
    by = {x["symbol"]: x for x in body["data"]["companies"]}
    assert by["RIO.AX"]["market_cap_basis"] == M.BASIS_ENTITY_SHARES
    assert by["RIO.AX"]["weight"] == pytest.approx(0.0764, abs=0.002)
    assert by["BHP.AX"]["market_cap_basis"] == M.BASIS_SOURCE
    assert body["data"]["sector"]["top_company"]["symbol"] == "BHP.AX"
    assert body["data"]["sector"]["top_company"]["market_cap_basis"] == M.BASIS_SOURCE
    att = c.get(f"{P}?market=au").json()["attachment"]
    assert att["market_cap_basis"][M.BASIS_ENTITY_SHARES] == 1
    assert sum(att["market_cap_basis"].values()) == att["retained"]
    assert att["excluded"][M.EXCLUDED_GROUP_MARKET_CAP] == 0
    assert {x["isin"] for x in att["dual_listed_entities"]} == set(M.DUAL_LISTED_ENTITIES)


def test_the_route_excludes_a_group_cap_written_before_the_check(monkeypatch) -> None:
    rows = [{**r, "source": M.SCREENER_SOURCE} for r in _rows("au")[0]]
    c = _client(monkeypatch, rows)
    body = c.get(f"{P}/materials?market=au").json()
    assert "RIO.AX" not in {x["symbol"] for x in body["data"]["companies"]}
    att = c.get(f"{P}?market=au").json()["attachment"]
    assert att["excluded"][M.EXCLUDED_GROUP_MARKET_CAP] == 1
    assert att["market_cap_basis"] == {M.BASIS_SOURCE_UNCHECKED: att["retained"]}
