"""R129 — la BRI : lire le fichier complet, écrire sans rien inventer, servir la table.

Hors réseau. Les fixtures `tests/fixtures/bis/*_reduit.csv` sont des extraits
des VRAIES archives `data.bis.org/static/bulk/WS_*_csv_col.zip` téléchargées le
2026-12-28 (Last-Modified 2026-12-22) : quelques séries, quelques colonnes,
octets d'origine. Elles sont rezippées ici, comme le serveur les sert.
"""

import asyncio
import io
import itertools
import math
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import Base
from app.db.models import BisObservation, BisSeries
from app.routes.macro_bis import router
from app.services import bis
from app.services.scheduled_refresh import JOBS
from scripts import refresh_bis as job

FIXTURES = Path(__file__).parent / "fixtures" / "bis"
NOW = datetime(2026, 12, 28, 7, 20, tzinfo=UTC)
TODAY = NOW.date()
LAST_MODIFIED = datetime(2026, 12, 22, 16, 12, 41, tzinfo=UTC)


def _zip(dataset: str, text: str | None = None) -> bytes:
    text = text if text is not None else (FIXTURES / f"{dataset}_reduit.csv").read_text(encoding="utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{dataset}_csv_col.csv", text)
    return buf.getvalue()


def _bulk(dataset: str, text: str | None = None, last_modified=LAST_MODIFIED) -> bis.BulkFile:
    return bis.BulkFile(
        dataset=dataset,
        url=bis.BULK_URL.format(dataset=dataset),
        content=_zip(dataset, text),
        last_modified=last_modified,
        etag=None,
    )


def _by_key(series: list[bis.Series]) -> dict[str, bis.Series]:
    return {s.series_key: s for s in series}


# --- 1. Le parseur, sur les octets réels ------------------------------------


def test_policy_rates_keep_the_DAILY_series_only_and_their_real_last_values():
    series = _by_key(bis.parse_policy_rates(_bulk("WS_CBPOL").content))
    # M:US est la série mensuelle : déduite de la quotidienne, jamais lue.
    assert set(series) == {"D:US", "D:XM", "D:BR", "D:AR", "D:IN", "D:FR"}
    # FR s'arrête au 1998-12-31 : l'extrait n'en a que juin 1986.
    assert series["D:FR"].last_value_date < date(1986, 7, 1)
    us = series["D:US"]
    assert (us.last_period, us.points[-1][2]) == ("2026-12-21", 4.125)
    assert "mid-point of the Federal Reserve target rate" in us.method_note
    assert series["D:XM"].points[-1][2] == 2.5
    assert series["D:BR"].points[0] == ("1986-06-04", date(1986, 6, 4), 17.8)
    # Les dates de fin réelles, celles que la route doit afficher.
    assert series["D:AR"].last_value_date == date(2025, 7, 10)
    assert series["D:IN"].last_value_date == date(2026, 10, 19)
    assert us.unit == "percent_per_year" and us.frequency == "daily" and us.compacted


def test_policy_rates_store_CHANGES_only_never_a_repeated_value_nor_a_NaN():
    for s in bis.parse_policy_rates(_bulk("WS_CBPOL").content):
        values = [p[2] for p in s.points]
        assert all(a != b for a, b in itertools.pairwise(values)), s.series_key
        assert not any(math.isnan(v) for v in values)  # aucun NaN
    # La dernière observation n'est pas une ligne de plus : elle vit sur la série.
    us = _by_key(bis.parse_policy_rates(_bulk("WS_CBPOL").content))["D:US"]
    assert us.points[-1][1] <= us.last_value_date == date(2026, 12, 21)


def test_credit_keeps_private_sector_in_percent_of_GDP_only():
    series = bis.parse_credit(_bulk("WS_TC").content)
    assert {s.unit for s in series} == {"percent_of_gdp", "percent_of_gdp_ppp"}
    # La ligne en milliards de dollars de l'extrait est écartée.
    assert not any("USD" in s.series_key for s in series)
    fr = _by_key(series)["Q:FR:P:A:M:770:A"]
    assert fr.measure == "credit_private_all_lenders"
    assert fr.points[-1] == ("2026-Q2", date(2026, 6, 30), 217.7)
    cn = _by_key(series)["Q:CN:P:A:M:770:A"]
    assert cn.points[-1][2] == 202.1
    # Les agrégats publient les deux unités : la PPA a sa propre mesure.
    agg = {s.measure: s.unit for s in series if s.ref_area == "5R"}
    assert agg["credit_private_all_lenders"] == "percent_of_gdp"
    assert agg["credit_private_all_lenders_ppp"] == "percent_of_gdp_ppp"


def test_credit_keeps_GOVERNMENT_at_nominal_AND_market_value_side_by_side():
    """R149-4a : les lignes `G` ajoutées à l'extrait sont celles de l'archive
    du 2026-12-22, relue le 2027-01-01. La France nominale fin 2025 (115,5)
    recoupe la dette brute du WEO (115,53) : `etats-credit-administrations.md`."""
    series = _by_key(bis.parse_credit(_bulk("WS_TC").content))
    fr_n, fr_m = series["Q:FR:G:A:N:770:A"], series["Q:FR:G:A:M:770:A"]
    assert (fr_n.measure, fr_m.measure) == ("credit_government_nominal", "credit_government_market")
    assert fr_n.unit == fr_m.unit == "percent_of_gdp"
    assert ("2025-Q4", date(2025, 12, 31), 115.5) in fr_n.points
    assert fr_n.points[-1][2] == 118.9 and fr_m.points[-1][2] == 111.0
    # Le Japon : 19,5 points entre les deux valorisations, le plus grand écart mesuré.
    assert round(series["Q:JP:G:A:N:770:A"].points[-1][2] - series["Q:JP:G:A:M:770:A"].points[-1][2], 1) == 19.5
    # La Chine n'est publiée qu'en nominal : rien n'est fabriqué pour le marché.
    assert "Q:CN:G:A:N:770:A" in series and "Q:CN:G:A:M:770:A" not in series
    # Dollars et PPA des administrations : écartés (C1).
    assert "Q:FR:G:A:N:USD:A" not in series and "Q:5R:G:A:N:799:A" not in series
    # Le privé ne change ni de clé ni de mesure.
    assert series["Q:FR:P:A:M:770:A"].measure == "credit_private_all_lenders"


def test_credit_gap_serves_ratio_trend_and_gap_as_published():
    series = bis.parse_credit_gap(_bulk("WS_CREDIT_GAP").content)
    gaps = {s.ref_area: s for s in series if s.measure == "credit_to_gdp_gap"}
    assert gaps["FR"].points[-1][2] == -12.6648
    assert gaps["XM"].points[-1][2] == -15.6996
    assert gaps["US"].points[-1][2] == -9.4095
    assert gaps["FR"].unit == "percentage_points_of_gdp"
    assert {s.measure for s in series} == {
        "credit_to_gdp_ratio", "credit_to_gdp_trend_hp", "credit_to_gdp_gap",
    }


def test_an_unexpected_shape_is_REFUSED_not_guessed():
    with pytest.raises(bis.BisFormatError):
        bis.parse_policy_rates(_zip("WS_CBPOL", "FREQ,Series,2026-12-21\nD,D:US,4.125\n"))
    with pytest.raises(bis.BisFormatError):
        bis._number("n/a")


# --- 2. Le job : idempotent, jamais de suppression, un jeu tronqué n'écrit rien --


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _fetch(texts: dict[str, str] | None = None):
    async def fetch(dataset: str) -> bis.BulkFile:
        return _bulk(dataset, (texts or {}).get(dataset))

    return fetch


def _count(factory, model) -> int:
    async def read():
        async with factory() as session:
            return len(list((await session.execute(select(model))).scalars()))

    return asyncio.run(read())


def _run(factory, fetch, monkeypatch, floors=None, now=NOW):
    monkeypatch.setattr(job, "MIN_SERIES", floors or {d: 1 for d in bis.DATASETS})
    return asyncio.run(
        job.run(session_factory=factory, fetch=fetch, today=now.date(), dry_run=False, now=now)
    )


def test_a_second_run_on_the_same_file_writes_NOTHING_new(monkeypatch):
    factory = _factory()
    assert _run(factory, _fetch(), monkeypatch) == job.EXIT_OK
    observations, series = _count(factory, BisObservation), _count(factory, BisSeries)
    # 10 séries privées + 5 des administrations (FR et JP en deux valorisations, CN en nominal).
    assert series == 6 + 15 + 9 and observations > 0
    assert _run(factory, _fetch(), monkeypatch) == job.EXIT_OK
    assert (_count(factory, BisObservation), _count(factory, BisSeries)) == (observations, series)


def test_a_REVISED_value_is_updated_and_a_vanished_one_is_kept(monkeypatch):
    factory = _factory()
    _run(factory, _fetch(), monkeypatch)
    before = _count(factory, BisObservation)
    text = (FIXTURES / "WS_CREDIT_GAP_reduit.csv").read_text(encoding="utf-8")
    lines = text.splitlines()
    # La BRI révise -12.6648 (FR, écart, 2026-Q2) ; et l'US disparaît du fichier.
    revised = [ln.replace("-12.6648", "-12.5") for ln in lines if "Q:US:" not in ln]
    later = datetime(2026, 12, 29, 7, 20, tzinfo=UTC)
    assert _run(factory, _fetch({"WS_CREDIT_GAP": "\n".join(revised) + "\n"}), monkeypatch, now=later) == 0
    assert _count(factory, BisObservation) == before  # rien supprimé, rien ajouté

    async def read():
        async with factory() as session:
            return (await session.execute(
                select(BisObservation).where(
                    BisObservation.series_key == "Q:FR:P:A:C",
                    BisObservation.value_date == date(2026, 6, 30),
                )
            )).scalar_one()

    row = asyncio.run(read())
    assert row.value == -12.5 and row.captured_at.replace(tzinfo=UTC) == later


def test_a_TRUNCATED_file_writes_nothing_for_that_dataset_and_exits_one(monkeypatch):
    factory = _factory()
    floors = {bis.DATASET_POLICY: 40, bis.DATASET_CREDIT: 1, bis.DATASET_GAP: 1}
    assert _run(factory, _fetch(), monkeypatch, floors=floors) == job.EXIT_FAILED

    async def datasets():
        async with factory() as session:
            return {d for (d,) in (await session.execute(select(BisSeries.dataset))).all()}

    assert asyncio.run(datasets()) == {bis.DATASET_CREDIT, bis.DATASET_GAP}


def test_the_job_is_declared_with_the_invariant_of_the_grid():
    from app import config

    j = JOBS["bis"]
    # R151 : les indices El Niño de la NOAA en SECONDE étape, après la BRI ;
    # R152 : l'indice FAO des prix alimentaires en troisième, après la NOAA ;
    # R154 : la production FAOSTAT en quatrième, après la FAO.
    assert j.steps == (
        ("scripts.refresh_bis",),
        ("scripts.refresh_climat_oni",),
        ("scripts.refresh_fao_food_prices",),
        ("scripts.refresh_faostat_production",),
    )
    assert j.min_interval_days <= 1 < config.FRESHNESS_MAX_AGE_DAYS["bis"]


# --- 3. Les routes : lire la table, nommer les absences ----------------------


def _loaded(monkeypatch):
    factory = _factory()
    _run(factory, _fetch(), monkeypatch)
    return factory


def _get(monkeypatch, factory, path, **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        return client.get(path, params=params)


def test_policy_rates_latest_says_where_the_REFERENCE_is_for_US_and_euro_area(monkeypatch):
    body = _get(monkeypatch, _loaded(monkeypatch), "/api/v1/macro/bis/policy-rates").json()
    assert body["source"] == "bis" and body["attribution"].startswith("Source : BRI")
    areas = {a["area"]: a for a in body["data"]["areas"]}
    assert areas["US"]["value"] == 4.125 and areas["US"]["unit"] == "percent_per_year"
    assert "FRED" in areas["US"]["reference_elsewhere"]
    assert "BCE" in areas["XM"]["reference_elsewhere"]
    assert areas["BR"]["reference_elsewhere"] is None
    assert areas["AR"]["last_value_date"] == "2025-07-10"
    assert areas["US"]["source"] == "bis" and areas["US"]["frequency"] == "daily"


def test_policy_rates_history_serves_the_point_in_force_at_the_window_start(monkeypatch):
    factory = _loaded(monkeypatch)
    body = _get(monkeypatch, factory, "/api/v1/macro/bis/policy-rates", area="br", since="2026-12-01").json()
    data = body["data"]
    assert data["area"] == "BR" and data["points_format"] == ["date_in_force", "value"]
    assert data["points"][0][0] < "2026-12-01"  # la valeur en vigueur au début
    assert data["points"][-1][1] == 13.75


def test_an_unknown_area_and_an_empty_table_are_NAMED(monkeypatch):
    factory = _loaded(monkeypatch)
    body = _get(monkeypatch, factory, "/api/v1/macro/bis/policy-rates", area="ZZ").json()
    assert body["unavailable_reason"] == "area_not_in_dataset" and "US" in body["known_areas"]
    empty = _factory()
    assert _get(monkeypatch, empty, "/api/v1/macro/bis/credit").json() == {
        "source": "none", "data": None, "unavailable_reason": "no_rows",
    }
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/api/v1/macro/bis/credit").json()["unavailable_reason"] == "store_unreachable"


def test_credit_for_one_area_serves_seven_measures_and_names_what_is_missing(monkeypatch):
    factory = _loaded(monkeypatch)
    data = _get(monkeypatch, factory, "/api/v1/macro/bis/credit", area="FR").json()["data"]
    assert set(data["measures"]) == {"credit_private_all_lenders", "credit_private_banks", "credit_to_gdp_ratio",
         "credit_to_gdp_trend_hp", "credit_to_gdp_gap", "credit_government_nominal",
         "credit_government_market"}
    assert data["measures"]["credit_government_nominal"]["points"][-1] == ["2026-Q2", 118.9]
    # La Chine n'a que le nominal : la valeur de marché absente est nommée.
    cn = _get(monkeypatch, factory, "/api/v1/macro/bis/credit", area="CN").json()["data"]
    assert "credit_government_nominal" in cn["measures"]
    assert cn["missing_measures"]["credit_government_market"] == "not_published_by_bis_for_this_area"
    assert data["measures"]["credit_to_gdp_gap"]["points"][-1] == ["2026-Q2", -12.6648]
    # XM n'a que l'écart dans l'extrait : le crédit absent est nommé, pas mis à 0.
    xm = _get(monkeypatch, factory, "/api/v1/macro/bis/credit", area="XM").json()["data"]
    assert xm["missing_measures"]["credit_private_all_lenders"] == "not_published_by_bis_for_this_area"


def test_credit_latest_flags_aggregates(monkeypatch):
    body = _get(monkeypatch, _loaded(monkeypatch), "/api/v1/macro/bis/credit").json()
    areas = {a["area"]: a for a in body["data"]["areas"]}
    assert areas["5R"]["is_aggregate"] is True and areas["FR"]["is_aggregate"] is False
    fr = areas["FR"]["measures"]["credit_private_all_lenders"]
    assert (fr["value"], fr["period"], fr["unit"], fr["source"]) == (217.7, "2026-Q2", "percent_of_gdp", "bis")
    assert body["checked_on"] == TODAY.isoformat() and isinstance(body["stale"], bool)
