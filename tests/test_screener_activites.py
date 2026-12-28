"""Lot 3-3b — la clause `exclude_activities` de `/screener`.

Deux moitiés, comme `test_screener_bresil.py` :

1. sans base : les listes de libellés, le SQL de la clause, le refus 422 ;
2. sur un VRAI Postgres (schéma `activites_test`, sauté sans
   `TEST_DATABASE_URL`) : ce qui ne se vérifie pas en compilant du SQL — une
   ligne sans industrie RESTE (`NULL NOT IN (…)` vaut `UNKNOWN`), une industrie
   mixte reste et est comptée, et les comptes portent sur le périmètre servi.
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.database import Base, get_db
from app.db.models import (
    CvmFinancialMetrics,
    DiscoveryMetrics,
    FinancialMetrics,
    Universe,
)
from app.models.universe import PROVENANCE_FINANCEDATABASE, SNAPSHOT_SOURCE_RUN
from app.routes import screener as route
from tests.db_guard import make_engine as _make_engine

SCHEMA = "activites_test"
SNAPSHOT = date(2026, 12, 28)


def sql(element) -> str:
    return str(
        element.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )


# --- Sans base ---------------------------------------------------------------


def test_msci_removes_the_whole_financial_and_tobacco_industries_and_hotel_reits():
    whole, part = route.activity_labels("msci")
    for label in ("Banks", "Insurance", "Capital Markets", "Consumer Lending",
                  "Mortgage REITs", "Mortgage Finance", "Tobacco", "Hotel REITs"):
        assert label in whole, label
    # Une industrie MIXTE n'est jamais retirée : elle est gardée et comptée.
    for label in ("Beverages", "Hospitality & Leisure", "Aerospace & Defense",
                  "Payments & Specialty Finance"):
        assert label in part, label
        assert label not in whole, label


def test_sp_keeps_hotels_and_defense_because_sp_does_not_list_them():
    """S&P (p. 6-7) ne cite ni les hôtels ni la défense : `Hotel REITs` reste."""
    whole, part = route.activity_labels("sp")
    assert "Hotel REITs" not in whole
    assert "Aerospace & Defense" not in whole + part
    assert "Banks" in whole and "Tobacco" in whole


def test_the_two_lists_never_overlap():
    for methodology in route.ACTIVITY_METHODOLOGIES:
        whole, part = route.activity_labels(methodology)
        assert not set(whole) & set(part)


def test_the_clause_keeps_a_row_without_industry():
    """Sans `IS NULL`, `NULL NOT IN (…)` vaut `UNKNOWN` et la ligne tombe :
    une absence de classement deviendrait une exclusion."""
    rendered = sql(route.activity_exclusion_clause("msci"))
    assert "universe.industry IS NULL OR" in rendered
    assert "universe.industry NOT IN" in rendered
    assert "'Banks'" in rendered and "'Beverages'" not in rendered


def test_the_block_names_its_source_and_what_it_does_not_serve():
    block = route.activity_exclusion_block(
        "sp", removed=3, kept_part=2, kept_without_industry=1,
        kept_label_not_in_vocabulary=0,
    )
    assert block["source"]["title"] == "S&P Shariah Indices Methodology"
    assert block["revenue_tolerance"]["served"] is False
    assert "overall_status" in block["not_served"]
    assert "published_exceptions" in block["not_served"]
    assert block["rows_removed"] == 3 and block["rows_kept_part"] == 2


class _SessionThatMustNotBeUsed:
    def __getattr__(self, name):  # noqa: ANN001, ANN204
        raise AssertionError(f"session utilisée ({name}) avant le refus")


def test_an_unknown_methodology_is_refused_before_any_query():
    """`both` refusé en 422 : les deux listes ne se mêlent jamais."""
    from app.main import app

    async def _fake_db():
        yield _SessionThatMustNotBeUsed()

    app.dependency_overrides[get_db] = _fake_db
    try:
        with TestClient(app) as client:
            for value in ("both", "MSCI", "aaoifi"):
                response = client.get(
                    "/api/v1/screener", params={"exclude_activities": value}
                )
                assert response.status_code == 422, value
    finally:
        app.dependency_overrides.pop(get_db, None)


# --- Sur un vrai Postgres ------------------------------------------------------

# Chaque ligne porte un cas. Toutes au périmètre US par défaut sauf la radiée.
UNIVERSE_ROWS = [
    dict(symbol="BANK", industry="Banks"),                    # retirée, les deux
    dict(symbol="INSR", industry="Insurance"),                # retirée, les deux
    dict(symbol="HREIT", industry="Hotel REITs"),             # retirée MSCI seul
    dict(symbol="DRNK", industry="Beverages"),                # mixte : gardée
    dict(symbol="NOIND", industry=None),                      # sans industrie
    dict(symbol="ODD", industry="Widgets & Gadgets"),         # hors vocabulaire
    dict(symbol="SOFT", industry="Software"),                 # rien de nommé
    dict(symbol="OLDB", industry="Banks", delisted=True),     # radiée
]

SEC_ROWS = [
    dict(symbol="BANK", cik=1, roe=20.0),
    dict(symbol="SOFT", cik=2, roe=25.0),
    dict(symbol="DRNK", cik=3, roe=5.0),
]


def _universe_rows() -> list[dict]:
    base = {c.name: None for c in Universe.__table__.columns}
    return [
        {
            **base,
            "delisted": False,
            "provenance": PROVENANCE_FINANCEDATABASE,
            "name": row["symbol"],
            "country": "United States",
            "mic": "XNYS",
            "exchange": "NYQ",
            **row,
            "snapshot_date": SNAPSHOT,
            "snapshot_date_source": SNAPSHOT_SOURCE_RUN,
        }
        for row in UNIVERSE_ROWS
    ]


def _sec_rows() -> list[dict]:
    base = {c.name: None for c in FinancialMetrics.__table__.columns}
    return [
        {**base, **row, "taxonomy": "us-gaap", "fiscal_year": 2025,
         "fiscal_period_end": date(2025, 12, 31), "snapshot_date": SNAPSHOT}
        for row in SEC_ROWS
    ]


@pytest.fixture(scope="module")
def client():
    import app.main as main_module

    engine = _make_engine(SCHEMA)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _setup() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[
                    Universe.__table__,
                    FinancialMetrics.__table__,
                    CvmFinancialMetrics.__table__,
                    DiscoveryMetrics.__table__,
                ],
            )
            await conn.execute(Universe.__table__.insert(), _universe_rows())
            await conn.execute(FinancialMetrics.__table__.insert(), _sec_rows())

    async def _teardown() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await engine.dispose()

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    asyncio.run(_setup())
    main_module.app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(main_module.app) as test_client:
            yield test_client
    finally:
        main_module.app.dependency_overrides.pop(get_db, None)
        asyncio.run(_teardown())


def get(client, **params) -> dict:
    response = client.get("/api/v1/screener", params={"limit": 200, **params})
    assert response.status_code == 200, response.text
    return response.json()


def symbols(body: dict) -> set[str]:
    return {item["symbol"] for item in body["items"]}


def test_without_the_parameter_nothing_changes(client):
    body = get(client)
    assert body["total"] == 7
    assert body["activity_exclusion"] is None


def test_msci_removes_the_whole_industries_and_counts_what_it_kept(client):
    body = get(client, exclude_activities="msci")
    assert symbols(body) == {"DRNK", "NOIND", "ODD", "SOFT"}
    assert body["total"] == 4
    block = body["activity_exclusion"]
    assert block["methodology"] == "msci"
    assert block["rows_removed"] == 3           # BANK, INSR, HREIT ; pas OLDB
    assert block["rows_kept_part"] == 1         # DRNK
    assert block["rows_kept_without_industry"] == 1
    assert block["rows_kept_label_not_in_vocabulary"] == 1


def test_sp_keeps_the_hotel_reit(client):
    body = get(client, exclude_activities="sp")
    assert symbols(body) == {"HREIT", "DRNK", "NOIND", "ODD", "SOFT"}
    assert body["activity_exclusion"]["rows_removed"] == 2


def test_the_counts_follow_the_other_filters(client):
    """Avec une borne, le compte porte sur le périmètre de la borne : BANK
    franchit `min_roe=10` et est retirée, DRNK ne la franchit pas."""
    body = get(client, exclude_activities="msci", min_roe=10)
    assert symbols(body) == {"SOFT"}
    block = body["activity_exclusion"]
    assert block["rows_removed"] == 1
    assert block["rows_kept_part"] == 0
    assert block["rows_kept_without_industry"] == 0


def test_a_delisted_bank_is_removed_only_when_delisted_rows_are_asked(client):
    body = get(client, exclude_activities="msci", include_delisted="true")
    assert "OLDB" not in symbols(body)
    assert body["activity_exclusion"]["rows_removed"] == 4
