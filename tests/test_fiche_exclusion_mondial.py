"""Lot 3-3c — la vérification sur la fiche, pour le screener mondial.

Hors réseau, sur des réponses FIGÉES : la page `exchange=PAR` et la fiche de
chacune de ses 25 lignes, lues chez Yahoo le 2026-12-28
(`python -m scripts.measure_fiche_screener_mondial --fixture`), et le gel de
la Phase 0 (`docs/phase0/filtre-sectoriel-mondial.json`, cinq régions).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import screener_global as route
from app.services import shariah_activities as sa
from app.services import yahoo_global_screener as svc

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = json.loads((ROOT / "tests/fixtures/global_screener/par_page_fiches.json").read_text(encoding="utf-8"))
GEL = json.loads((ROOT / "docs/phase0/filtre-sectoriel-mondial.json").read_text(encoding="utf-8"))


class NullCache:
    """L'absence de cache, l'état réel du poste sans `REDIS_URL`."""

    async def get(self, key: str) -> Any | None:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        return None


class PageReplayer:
    """Rejoue la page figée pour SA requête exacte ; toute autre fait échouer le test."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, query, size, offset, sort_field, sort_desc):
        self.calls += 1
        if json.dumps(query, sort_keys=True) != json.dumps(FIXTURE["query"], sort_keys=True):
            raise AssertionError(f"aucune fixture pour {query}")
        resp = FIXTURE["response"]
        return {"kind": "ok", "total": resp["total"], "quotes": resp["quotes"][:size] if size else []}


class FicheReplayer:
    """Rend la fiche figée de chaque symbole ; `broken` lève comme Yahoo muet."""

    def __init__(self, broken: frozenset[str] = frozenset(), override: dict[str, dict] | None = None) -> None:
        self.broken = broken
        self.override = override or {}
        self.read: list[str] = []

    async def get_info(self, symbol: str) -> dict[str, Any]:
        self.read.append(symbol)
        if symbol in self.broken:
            raise ConnectionError("Yahoo muet")
        if symbol in self.override:
            return self.override[symbol]
        return FIXTURE["fiches"][symbol]


def client(fiches: FicheReplayer | None) -> tuple[TestClient, PageReplayer]:
    app = FastAPI()
    page = PageReplayer()
    app.state.yahoo_global_screener = svc.YahooGlobalScreener(cache=NullCache(), fetcher=page)
    if fiches is not None:
        app.state.yfinance = fiches
    app.include_router(route.router)
    return TestClient(app), page


def _fiches_of(region: str) -> list[dict[str, Any]]:
    return [{"symbol": r["symbol"], "name": r["name"], "industry_key": r["industryKey"],
             "unreadable_reason": None} for r in GEL["rows"] if r["region"] == region]


# --- Le module pur, sur le gel de la Phase 0 ---------------------------------


def test_the_saudi_banks_are_removed_and_NAMED_islamic_ones_included():
    """8 des 25 premières lignes de `region=sa` sont des `Banks Regional`.
    Al Rajhi, Alinma et Albilad sont des banques islamiques : l'exception
    publiée existe, mais un libellé ne la distingue pas — d'où la liste."""
    removed, block = sa.fiche_exclusion("msci", _fiches_of("sa"))
    assert block["rows_checked"] == 25
    assert block["rows_removed"] == 8
    assert {"1120.SR", "1150.SR", "1140.SR"} <= removed
    assert all(r["label"] == "Banks Regional" for r in block["removed"])
    exceptions = block["activities"]["conventional_financial_services"]["exceptions"]
    assert any("Islamic Financial Institutions" in e for e in exceptions)
    assert "2222.SR" not in removed  # pétrole : aucune activité nommée, gardé


def test_the_whole_five_regions_match_the_phase0_counts():
    """Le tableau C3 de la Phase 0 : 22 lignes retirées par méthodologie, et
    la défense (`part`) n'est que chez MSCI."""
    fiches = [f for region in GEL["regions"] for f in _fiches_of(region)]
    for methodology in ("msci", "sp"):
        removed, block = sa.fiche_exclusion(methodology, fiches)
        assert len(removed) == 22, methodology
        assert block["rows_kept_without_industry"] == 6  # obligations Crédit Agricole
        assert block["rows_kept_label_not_in_vocabulary"] == 0
    _r, msci = sa.fiche_exclusion("msci", fiches)
    _r, sp = sa.fiche_exclusion("sp", fiches)
    assert "AIR.PA" in {k["symbol"] for k in msci["kept_part"]}
    assert "AIR.PA" not in {k["symbol"] for k in sp["kept_part"]}


def test_a_missing_or_unknown_fiche_is_KEPT_and_named_never_removed():
    fiches = [
        {"symbol": "A", "name": None, "industry_key": None, "unreadable_reason": "fiche_illisible:ConnectionError"},
        {"symbol": "B", "name": None, "industry_key": None, "unreadable_reason": None},
        {"symbol": "C", "name": None, "industry_key": "not-a-yahoo-industry", "unreadable_reason": None},
        {"symbol": "D", "name": None, "industry_key": "banks-diversified", "unreadable_reason": None},
    ]
    removed, block = sa.fiche_exclusion("sp", fiches)
    assert removed == {"D"}
    assert block["kept_fiche_unreadable"] == [{"symbol": "A", "reason": "fiche_illisible:ConnectionError"}]
    assert block["kept_without_industry"] == ["B"]
    assert block["kept_label_not_in_vocabulary"] == [{"symbol": "C", "industry_key": "not-a-yahoo-industry"}]
    assert block["rows_checked"] == 4


# --- La route, sur la page `exchange=PAR` figée --------------------------------


def test_the_route_removes_the_paris_banks_and_insurer_and_lists_them():
    fiches = FicheReplayer()
    c, _page = client(fiches)
    r = c.get("/api/v1/screener/global", params={"exchange": "PAR", "limit": 25, "exclude_activities": "msci"})
    assert r.status_code == 200, r.text
    body = r.json()
    block = body["activity_exclusion"]
    removed = {x["symbol"] for x in block["removed"]}
    assert {"BNP.PA", "CS.PA", "GLE.PA", "ACA.PA"} <= removed
    served = {i["symbol"] for i in body["items"]}
    assert not (served & removed)
    assert len(body["items"]) + block["rows_removed"] == 25
    assert sorted(fiches.read) == sorted(q["symbol"] for q in FIXTURE["response"]["quotes"])
    assert body["total"] == FIXTURE["response"]["total"]  # le compte de la source, avant vérification
    assert "AIR.PA" in {k["symbol"] for k in block["kept_part"]}


def test_without_the_parameter_no_fiche_is_read_and_no_block_is_served():
    fiches = FicheReplayer()
    c, _page = client(fiches)
    r = c.get("/api/v1/screener/global", params={"exchange": "PAR", "limit": 25})
    assert r.status_code == 200
    assert r.json()["activity_exclusion"] is None
    assert len(r.json()["items"]) == 25
    assert fiches.read == []


def test_an_unreadable_fiche_keeps_its_row():
    fiches = FicheReplayer(broken=frozenset({"BNP.PA"}))
    c, _page = client(fiches)
    body = c.get("/api/v1/screener/global",
                 params={"exchange": "PAR", "limit": 25, "exclude_activities": "sp"}).json()
    assert "BNP.PA" in {i["symbol"] for i in body["items"]}
    assert {"symbol": "BNP.PA", "reason": "fiche_illisible:ConnectionError"} in \
        body["activity_exclusion"]["kept_fiche_unreadable"]


def test_more_than_100_rows_or_both_methodologies_are_refused_before_any_call():
    c, page = client(FicheReplayer())
    r = c.get("/api/v1/screener/global", params={"exchange": "PAR", "limit": 101, "exclude_activities": "msci"})
    assert r.status_code == 422
    r = c.get("/api/v1/screener/global", params={"exchange": "PAR", "exclude_activities": "msci,sp"})
    assert r.status_code == 422
    assert page.calls == 0
