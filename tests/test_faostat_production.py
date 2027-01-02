"""R154 et R163 : la production FAOSTAT des quinze produits, servie avec le drapeau de chaque valeur et son âge.

`tests/fixtures/faostat/Production_Crops_Livestock_E_All_Data_(Normalized).zip`
est un EXTRAIT RÉEL de l'archive FAOSTAT publiée le 2026-12-31 (SHA-256
`063a7319…fa0d1`, `docs/phase0/p22-faostat.md`), écrit par
`python -m scripts.build_faostat_fixture` : les lignes `Production` des quinze
produits pour les zones du panel, la Chine composite (351), les onzième et
douzième pays de chaque produit, et les 40 premières lignes du fichier ;
aucune ligne écrite à la main. La base est un vrai SQLite en mémoire ; aucun
réseau.
"""

import asyncio
import io
import json
import shutil
import zipfile
from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.database import Base
from app.db.models import FaostatProduction, FaostatProductionFile
from app.routes import faostat_production as route
from app.services import faostat_production as fs
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import measure_p22_faostat as phase0
from scripts import measure_r163_faostat_elargi as phase0_r163
from scripts import refresh_faostat_production as job

TODAY = date(2027, 1, 2)
FIXTURE = Path(__file__).parent / "fixtures" / "faostat" / "Production_Crops_Livestock_E_All_Data_(Normalized).zip"
ETAG = '"94d1f4a71a89953c8b4ecead42eed584-5"'
LAST_MODIFIED = "Thu, 31 Dec 2026 10:26:17 GMT"
HEAD = fs.Head(ETAG, LAST_MODIFIED, 34547548)
_PHASE0 = Path(__file__).parents[1] / "docs" / "phase0"
FROZEN = json.loads((_PHASE0 / "p22-faostat-panel.json").read_text(encoding="utf-8"))
FROZEN_R163 = json.loads((_PHASE0 / "r163-faostat-elargi-panel.json").read_text(encoding="utf-8"))
MEASURE_R163 = json.loads((_PHASE0 / "r163-faostat-elargi.json").read_text(encoding="utf-8"))
#: 5 533 lignes des huit cultures (R153) + 4 685 des sept produits (R163).
PANEL_ROWS = 10218
OLD_EIGHT = "riz,ble,mais,soja,cafe,cacao,sucre,huile_de_palme"


def _panel() -> fs.Panel:
    return fs.parse_archive(FIXTURE)


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class _Source:
    """Le `HEAD` et le téléchargement, comptés. Le téléchargement copie l'extrait réel."""

    def __init__(self, head=HEAD, archive: Path = FIXTURE, fail_fetch: Exception | None = None):
        self.h, self.archive, self.fail = head, archive, fail_fetch
        self.heads = self.fetches = 0

    async def head(self):
        self.heads += 1
        return self.h

    async def fetch(self, dest: Path):
        self.fetches += 1
        if self.fail is not None:
            return self.fail
        shutil.copyfile(self.archive, dest)
        return dest.stat().st_size


def _run(factory, src: _Source, today=TODAY, **kw) -> int:
    return asyncio.run(job.run(session_factory=factory, head=src.head, fetch=src.fetch,
                               today=today, dry_run=False, **kw))


def _stored(factory):
    async def read():
        async with factory() as s:
            head = await s.get(FaostatProductionFile, fs.DATASET)
            rows = (await s.execute(select(FaostatProduction))).scalars().all()
            return head, rows

    return asyncio.run(read())


# --- La règle du panel -----------------------------------------------------------


def test_the_panel_rule_is_the_one_written_before_the_phase0_measure():
    # La règle vit à trois endroits (les mesures de R153 et de R163, gelées, et
    # le service) : ce test rougit si l'un bouge sans les autres.
    old = {k: v[0] for k, v in fs.PANEL.items() if k in phase0.PANEL}
    assert old == phase0.PANEL and list(fs.PANEL)[:8] == list(phase0.PANEL)
    # Les sept de R163 : UN nom, celui que la liste ordonnée a retenu sur l'archive.
    new = {k: v[0] for k, v in fs.PANEL.items() if k not in phase0.PANEL}
    assert new == {k: (n,) for k, n in MEASURE_R163["badges_resolus"].items()}
    assert set(new) == set(phase0_r163.NOUVEAUX) and phase0_r163.ANCIENS == phase0.PANEL
    for k, (names,) in new.items():
        assert names in phase0_r163.NOUVEAUX[k], k
    assert {str(k): tuple(str(p) for p in v) for k, v in fs.COMPOSITES.items()} == phase0.COMPOSITES
    assert set(fs.COMPOSITES) == phase0_r163.COMPOSITES
    assert (fs.TOP, str(fs.WORLD_CODE), fs.AGGREGATES_FROM, fs.URL) == (
        phase0.TOP, phase0.WORLD_CODE, phase0.AGREGATS_A_PARTIR_DE, phase0.URL)


# --- Le lecteur ----------------------------------------------------------------


def _zones_of(p: fs.Panel, crop: str) -> dict[str, list]:
    mine: dict[str, list] = {}
    for r in p.rows:
        if r.crop == crop:
            mine.setdefault(r.area, []).append([r.year, round(r.tonnes, 1), r.flag])
    return mine


def test_the_real_extract_gives_back_the_frozen_phase0_panels_exactly():
    p = _panel()
    assert (p.first_year, p.last_year, len(p.rows)) == (1961, 2025, PANEL_ROWS)
    # Les huit de R153 sont INCHANGÉS par R163 (leur dernière année est 2025).
    for crop, v in FROZEN["panel"].items():
        mine = _zones_of(p, crop)
        assert mine == v["zones"] and list(mine) == list(v["zones"]), crop
    for crop, zones in FROZEN_R163.items():
        mine = _zones_of(p, crop)
        assert mine == zones and list(mine) == list(zones), crop
    assert p.items["riz"] == "Rice" and p.items["cafe"] == "Coffee, green"
    assert p.items["coton"] == "Cotton lint, ginned"


def test_cotton_lint_and_the_two_oils_are_ranked_on_their_own_last_year_2024():
    # R163, constat 1 : ces trois produits s'arrêtent en 2024 quand le fichier va
    # jusqu'en 2025. Classés sur l'année du fichier, ils n'avaient aucun pays.
    p = _panel()
    for crop in ("coton", "huile_de_soja", "huile_de_colza"):
        rows = [r for r in p.rows if r.crop == crop]
        assert max(r.year for r in rows) == 2024, crop
        assert len({r.area_code for r in rows}) == 11, crop
    cotton = sorted(((r.tonnes, r.area) for r in p.rows if r.crop == "coton" and r.year == 2024
                     and r.area_code != fs.WORLD_CODE), reverse=True)
    assert cotton[0] == (6160000.0, "China, mainland")
    # Les viandes et l'orge vont jusqu'en 2025, comme les huit de R153.
    for crop in ("orge", "boeuf", "porc", "volaille"):
        assert max(r.year for r in p.rows if r.crop == crop) == 2025, crop


def test_the_composite_china_is_left_out_and_mainland_china_kept():
    p = _panel()
    codes = {r.area_code for r in p.rows}
    assert 351 not in codes and 41 in codes
    # Le blé 2025 : la Chine composite (140 072 000 t) est bien dans l'extrait,
    # mais seule « China, mainland » (140 070 000 t) est au classement.
    ble = {r.area: r.tonnes for r in p.rows if r.crop == "ble" and r.year == 2025}
    assert ble["China, mainland"] == 140070000.0 and "China" not in ble
    assert len({r.area_code for r in p.rows if r.crop == "ble"}) == 11


def test_the_flag_legend_is_read_in_the_archive_not_written_in_the_code():
    assert _panel().flags == {
        "A": "Official value", "E": "Estimated value", "I": "Value imputed by a receiving agency",
        "L": "Missing value; data exist but were not collected", "M": "Missing value; data cannot exist",
        "X": "Value from external organization",
    }


def test_an_empty_value_is_absent_never_a_zero():
    # Les lignes `M` sans valeur de l'extrait n'ont aucune ligne du panel.
    with zipfile.ZipFile(FIXTURE) as z:
        data, _ = fs._members(z)
        text = z.read(data).decode("utf-8-sig")
    import csv

    empty = [(int(d["Area Code"]), int(d["Year"]), fs._ITEMS[d["Item"]])
             for d in csv.DictReader(io.StringIO(text))
             if d["Item"] in fs._ITEMS and d["Element"] == fs.ELEMENT and not d["Value"].strip()]
    kept = {(r.area_code, r.year, r.crop) for r in _panel().rows}
    assert empty and not (set(empty) & kept)


def _rezip(tmp_path: Path, data: bytes | None = None, flags: bytes | None = None, drop_flags=False) -> Path:
    with zipfile.ZipFile(FIXTURE) as z:
        d, f = fs._members(z)
        raw_d, raw_f = z.read(d), z.read(f)
    out = tmp_path / "x.zip"
    with zipfile.ZipFile(out, "w") as w:
        w.writestr(d, data if data is not None else raw_d)
        if not drop_flags:
            w.writestr(f, flags if flags is not None else raw_f)
    return out


def test_a_changed_archive_is_refused_not_guessed(tmp_path):
    raw = zipfile.ZipFile(FIXTURE).read(fs._members(zipfile.ZipFile(FIXTURE))[0]).decode("utf-8-sig")
    header, *lines = raw.splitlines()
    bad = [
        _rezip(tmp_path, drop_flags=True),
        _rezip(tmp_path, flags=b"Code,Label\nA,Official\n"),
        _rezip(tmp_path, data=header.replace("Flag", "Drapeau").encode() + b"\n"),
        _rezip(tmp_path, data=(header + "\n" + "\n".join(l for l in lines if "Wheat" not in l)).encode()),
        _rezip(tmp_path, data=(header + "\n" + "\n".join(
            l.replace('"t"', '"kg"') if "Wheat" in l and "Production" in l else l for l in lines)).encode()),
    ]
    not_zip = tmp_path / "pas.zip"
    not_zip.write_bytes(b"<html>erreur</html>")
    bad.append(not_zip)
    for path in bad:
        with pytest.raises(fs.FaostatFormatError):
            fs.parse_archive(path)


def test_the_client_heads_then_streams_through_its_own_limiter(tmp_path):
    seen = []

    class Compteur:
        attentes = 0

        async def acquire(self) -> None:
            Compteur.attentes += 1

    body = FIXTURE.read_bytes()

    def handler(request):
        seen.append(request.method)
        if request.method == "HEAD":
            return httpx.Response(200, headers={"etag": ETAG, "last-modified": LAST_MODIFIED,
                                                "content-length": "34547548"})
        return httpx.Response(200, content=body)

    async def go():
        client = fs.FaostatClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)), limiter=Compteur())
        return await client.head(), await client.download(tmp_path / "a.zip")

    h, n = asyncio.run(go())
    assert h == HEAD and n == len(body) and (tmp_path / "a.zip").read_bytes() == body
    assert seen == ["HEAD", "GET"] and Compteur.attentes == 2
    from app.services.fao_food_prices import FAO_LIMITER

    defaut = fs.FaostatClient(httpx.AsyncClient()).limiter
    assert defaut is fs.FAOSTAT_LIMITER and defaut is not FAO_LIMITER


def test_a_refusal_is_raised_not_swallowed():
    async def go():
        client = fs.FaostatClient(httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(403, text="Forbidden"))))
        await client.head()

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(go())


# --- Le job ---------------------------------------------------------------------


def test_the_job_loads_the_panel_then_a_same_etag_only_checks():
    factory = _factory()
    src = _Source()
    assert _run(factory, src) == job.EXIT_OK
    head, rows = _stored(factory)
    assert len(rows) == PANEL_ROWS and src.fetches == 1
    assert (head.etag, head.last_modified, head.rows_read, head.first_year, head.last_year) == (
        ETAG, LAST_MODIFIED, _panel().rows_read, 1961, 2025)
    assert (head.loaded_on, head.checked_on, json.loads(head.flags)["I"]) == (
        TODAY, TODAY, "Value imputed by a receiving agency")
    # Même ETag le lendemain : aucun téléchargement, seul `checked_on` avance.
    assert _run(factory, src, today=date(2027, 1, 3)) == job.EXIT_OK
    head, again = _stored(factory)
    assert src.fetches == 1 and len(again) == PANEL_ROWS
    assert (head.loaded_on, head.checked_on) == (TODAY, date(2027, 1, 3))


def test_a_new_etag_reloads_and_replaces_the_panel_whole():
    factory = _factory()
    assert _run(factory, _Source()) == job.EXIT_OK
    src = _Source(head=fs.Head('"autre"', "Fri, 30 Apr 2027 10:00:00 GMT", 1))
    assert _run(factory, src, today=date(2027, 5, 1)) == job.EXIT_OK
    head, rows = _stored(factory)
    assert src.fetches == 1 and len(rows) == PANEL_ROWS and head.etag == '"autre"'
    assert head.loaded_on == date(2027, 5, 1)
    assert _run(factory, _Source(), today=date(2027, 5, 2), force=True) == job.EXIT_OK


def test_a_refused_or_changed_archive_writes_nothing_and_exits_1(tmp_path):
    factory = _factory()
    refused = httpx.HTTPStatusError("403", request=httpx.Request("HEAD", fs.URL), response=httpx.Response(403))
    assert _run(factory, _Source(head=refused)) == job.EXIT_FAILED
    assert _run(factory, _Source(fail_fetch=httpx.ReadTimeout("lent"))) == job.EXIT_FAILED
    assert _run(factory, _Source(archive=_rezip(tmp_path, drop_flags=True))) == job.EXIT_FAILED
    assert _stored(factory) == (None, [])
    # Chargé une fois, puis une archive d'une autre forme : l'ancien panel et
    # son `checked_on` restent, l'âge montera.
    assert _run(factory, _Source()) == job.EXIT_OK
    bad = _Source(head=fs.Head('"neuf"', None, None), archive=_rezip(tmp_path, drop_flags=True))
    assert _run(factory, bad, today=date(2027, 1, 9)) == job.EXIT_FAILED
    head, rows = _stored(factory)
    assert len(rows) == PANEL_ROWS and head.checked_on == TODAY and head.etag == ETAG


def test_a_panel_stored_under_another_crop_list_reloads_at_the_same_etag(monkeypatch):
    # R163 : la table chargée sous les huit de R154 garde son ETag ; sans ce
    # rechargement, les sept produits ajoutés attendraient la prochaine
    # republication de la FAO (des mois).
    factory = _factory()
    eight = {k: v for k, v in fs.PANEL.items() if k in phase0.PANEL}
    monkeypatch.setattr(fs, "PANEL", eight)
    monkeypatch.setattr(fs, "_ITEMS", {n: c for c, (ns, _) in eight.items() for n in ns})
    monkeypatch.setattr(job, "MIN_PANEL_ROWS", 5000)
    assert _run(factory, _Source()) == job.EXIT_OK
    assert len(_stored(factory)[1]) == 5533
    monkeypatch.undo()
    src = _Source()
    assert _run(factory, src, today=date(2027, 1, 3)) == job.EXIT_OK
    head, rows = _stored(factory)
    assert src.fetches == 1 and len(rows) == PANEL_ROWS and head.etag == ETAG
    assert {r.crop for r in rows} == set(fs.PANEL)
    # Puis, même ETag et même liste : plus aucun téléchargement.
    assert _run(factory, src, today=date(2027, 1, 4)) == job.EXIT_OK and src.fetches == 1


def test_a_truncated_panel_is_refused(monkeypatch):
    factory = _factory()
    monkeypatch.setattr(job, "MIN_PANEL_ROWS", PANEL_ROWS + 1)
    assert _run(factory, _Source()) == job.EXIT_FAILED
    assert _stored(factory) == (None, [])


def test_no_database_is_exit_3():
    src = _Source()
    assert asyncio.run(job.run(session_factory=None, head=src.head, fetch=src.fetch,
                               today=TODAY, dry_run=False)) == 3


def test_it_is_the_fourth_step_of_the_daily_bis_job_after_the_fao_index():
    j = JOBS["bis"]
    assert j.steps == (("scripts.refresh_bis",), ("scripts.refresh_climat_oni",),
                       ("scripts.refresh_fao_food_prices",), ("scripts.refresh_faostat_production",))
    widest = max_interval_between_runs(j.cron).days
    assert j.min_interval_days <= widest < FRESHNESS_MAX_AGE_DAYS["faostat_production"]


# --- La route -------------------------------------------------------------------


def _loaded():
    factory = _factory()
    assert _run(factory, _Source()) == job.EXIT_OK
    return factory


def _get(monkeypatch, factory, **params):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    monkeypatch.setattr(route, "today_utc", lambda: TODAY)
    app = FastAPI()
    app.include_router(route.router)
    with TestClient(app) as client:
        return client.get("/api/v1/macro/commodities/faostat-production", params=params)


def test_the_eight_crops_are_served_with_their_dated_ranking_and_flags(monkeypatch):
    r = _get(monkeypatch, _loaded(), crop=OLD_EIGHT)
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "faostat"
    data = body["data"]
    assert (data["stale"], data["checked_on"], data["source_last_modified"], data["last_year"]) == (
        False, "2027-01-02", LAST_MODIFIED, 2025)
    assert data["points_format"] == ["year", "tonnes", "flag"] and data["flags"]["E"] == "Estimated value"
    assert list(data["crops"]) == list(phase0.PANEL)
    ble = data["crops"]["ble"]
    assert ble["ranking_year"] == 2025 and len(ble["ranking"]) == 10
    first = ble["ranking"][0]
    assert (first["rank"], first["area_code"], first["area"], first["tonnes"]) == (
        1, 41, "China, mainland", 140070000.0)
    assert [z["area"] for z in ble["zones"]] == list(FROZEN["panel"]["ble"]["zones"])
    assert ble["zones"][-1]["is_world"] and ble["world"]["tonnes"] == ble["zones"][-1]["points"][-1][1]
    assert sum(ble["ranking_flags"].values()) == 10
    assert ble["estimated_or_imputed"] == sum(n for f, n in ble["ranking_flags"].items() if f in ("E", "I"))
    # Les huit, au format servi, tiennent sous le plafond MCP de 200 Ko.
    assert len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()) < 200 * 1024


def _size(body) -> int:
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())


def test_the_seven_r163_products_are_served_with_their_own_ranking_year(monkeypatch):
    factory = _loaded()
    data = _get(monkeypatch, factory, crop="orge,coton,huile_de_soja,huile_de_colza,boeuf,porc,volaille"
                ).json()["data"]
    assert list(data["crops"]) == list(FROZEN_R163)
    years = {k: v["ranking_year"] for k, v in data["crops"].items()}
    assert years == {"orge": 2025, "coton": 2024, "huile_de_soja": 2024, "huile_de_colza": 2024,
                     "boeuf": 2025, "porc": 2025, "volaille": 2025}
    for key, block in data["crops"].items():
        assert len(block["ranking"]) == 10 and block["world"] is not None, key
        assert [z["area"] for z in block["zones"]] == list(FROZEN_R163[key]), key
        assert block["name"] == fs.PANEL[key][1]
    # La Phase 0 l'a lu dans l'archive : Canada premier producteur d'huile de colza
    # brute en 2024 (4 838 324 t, officiel), la Chine à 4 497 400 t (`X`).
    colza = data["crops"]["huile_de_colza"]["ranking"]
    assert (colza[0]["area"], colza[0]["tonnes"], colza[0]["flag"]) == ("Canada", 4838324.0, "A")
    assert (colza[1]["area"], colza[1]["flag"]) == ("China, mainland", "X")


def test_without_crop_or_beyond_eight_the_route_refuses_by_name(monkeypatch):
    # R163, C4 : les quinze au format servi pèsent 250 220 octets, au-dessus du
    # plafond MCP. La conséquence était fixée avant la mesure : un refus nommé,
    # jamais une réponse que le relais ne porterait pas.
    factory = _loaded()
    r = _get(monkeypatch, factory)
    assert r.status_code == 422 and r.json()["detail"]["error"] == "crop_required"
    assert r.json()["detail"]["known"] == list(fs.PANEL)
    assert _get(monkeypatch, factory, crop=" , ").json()["detail"]["error"] == "crop_required"
    r = _get(monkeypatch, factory, crop=",".join(list(fs.PANEL)[:9]))
    assert r.status_code == 422 and r.json()["detail"]["error"] == "too_many_crops"
    # Les quinze, par deux appels de huit et sept : chacun sous le plafond.
    first, second = list(fs.PANEL)[:8], list(fs.PANEL)[8:]
    both = [_get(monkeypatch, factory, crop=",".join(k)).json() for k in (first, second)]
    assert [list(b["data"]["crops"]) for b in both] == [first, second]
    assert all(_size(b) < 200 * 1024 for b in both)


def test_the_eight_heaviest_products_together_stay_under_the_mcp_cap(monkeypatch):
    # La borne de huit par appel tient sur le pire cas : les huit plus lourds.
    factory = _loaded()
    each = {k: _size(_get(monkeypatch, factory, crop=k).json()) for k in fs.PANEL}
    heaviest = sorted(each, key=lambda k: -each[k])[:route.MAX_CROPS]
    body = _get(monkeypatch, factory, crop=",".join(heaviest)).json()
    assert len(body["data"]["crops"]) == route.MAX_CROPS
    assert _size(body) < 0.8 * 200 * 1024


def test_the_central_african_coffee_is_served_as_published_with_its_flag(monkeypatch):
    # R153, constat 2 : 309 999 t en 2025 (drapeau `I`), dixième producteur. Ni
    # corrigé ni retiré : la valeur et son drapeau, tels que la source les publie.
    cafe = _get(monkeypatch, _loaded(), crop="cafe").json()["data"]["crops"]["cafe"]
    car = [z for z in cafe["ranking"] if z["area"] == "Central African Republic"]
    assert car and car[0]["flag"] == "I"


def test_crop_and_since_shorten_the_answer(monkeypatch):
    data = _get(monkeypatch, _loaded(), crop="cacao,riz", since=2024).json()["data"]
    assert list(data["crops"]) == ["riz", "cacao"]
    zone = data["crops"]["cacao"]["zones"][0]
    assert [p[0] for p in zone["points"]] == [2024, 2025]
    # `since` ne raccourcit que les points : le compte et le classement restent.
    assert zone["observations"] > 2 and len(data["crops"]["cacao"]["ranking"]) == 10


def test_empty_unreachable_and_bad_parameters_are_named(monkeypatch):
    assert _get(monkeypatch, _factory(), crop="ble").json()["unavailable_reason"] == "no_rows"
    assert _get(monkeypatch, None, crop="ble").json()["unavailable_reason"] == "store_unreachable"
    assert _get(monkeypatch, _loaded(), crop="avoine").status_code == 422
    assert _get(monkeypatch, _loaded(), crop="ble", since=1900).status_code == 422


# --- L'outil MCP ----------------------------------------------------------------


def test_the_mcp_tool_relays_to_the_route(monkeypatch):
    from app import mcp_tools_data
    from app.mcp_server import build_server

    seen = []

    async def fake_relay(path, params=None, **kwargs):
        seen.append((path, params))
        return {"source": "faostat", "data": {}}

    monkeypatch.setattr(mcp_tools_data, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("commodities_faostat_production", {}))
    asyncio.run(server.call_tool("commodities_faostat_production", {"crop": "ble,cafe", "since": 2000}))
    assert seen == [
        ("/api/v1/macro/commodities/faostat-production", {}),
        ("/api/v1/macro/commodities/faostat-production", {"crop": "ble,cafe", "since": 2000}),
    ]
