"""R12-1 — le bloc `auditor` de `/quality`, rejoué sur les faits réels de R12-0.

Entrées : le gel de la Phase 0 (`docs/phase0/auditeur-brut.json`, 32 rapports
annuels de 11 émetteurs lus à la SEC le 2026-11-23) et les index `submissions`
ENTIERS de `tests/fixtures/cik_cinq_familles/` (XOM, CLBK, DMRC, dont les
rapports annuels vivent sous le CIK déclarant). Les cas limites écrits à la
main sont nommés comme tels. Hors réseau : edgartools est remplacé par un faux
module `edgar`.
"""

from __future__ import annotations

import asyncio
import json
import sys
import types
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.exceptions import (
    DataIncompleteError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.routes.ticker import get_services, router
from app.services import auditor, cik_resolution
from app.services.edgar import EDGARService, _fetch_auditor_facts_sync
from tests.conftest import FakeCache

ROOT = Path(__file__).resolve().parent.parent
GEL = json.loads((ROOT / "docs" / "phase0" / "auditeur-brut.json").read_text(encoding="utf-8"))
FIXTURES = ROOT / "tests" / "fixtures" / "cik_cinq_familles"


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"submissions_{name}.json").read_text(encoding="utf-8"))


def _compact(obj: Any) -> int:
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _gel_report(symbol: str, rank: int = 0) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    """Le rapport `rank` du CIK qui dépose (le déclarant s'il y en a un)."""
    ciks = GEL["issuers"][symbol]
    reporting = ciks[-1]
    r = reporting["reports"][rank]
    report = {
        "form": r["form"], "filing_date": r["filing_date"], "report_date": None,
        "accession_number": r["accession"], "cik": str(reporting["cik"]).zfill(10),
    }
    return report, r["facts"], ciks[0]["cik"]


def _block(symbol: str, rank: int = 0) -> dict[str, Any]:
    return auditor.build_auditor(*_gel_report(symbol, rank))


# ---------------------------------------------------------------------------
# le gel de R12-0, rejoué


@pytest.mark.parametrize(
    "symbol, firms",
    [
        ("EOG", [("DELOITTE & TOUCHE LLP", "34", "Houston, Texas")]),
        ("TMDX", [("PricewaterhouseCoopers LLP", "238", "Boston, Massachusetts")]),
        ("TTAN", [("PricewaterhouseCoopers LLP", "238", "Los Angeles, California")]),
        ("RS", [("KPMG\xa0LLP", "185", "Los Angeles, California")]),
        ("MPWR", [("Ernst & Young LLP", "42", "San Jose, California")]),
        ("KEX", [("KPMG LLP", "185", "Houston, TX")]),
        ("ARDX", [("Ernst & Young LLP", "42", "Boston, Massachusetts")]),
        ("XOM", [("PricewaterhouseCoopers LLP", "238", "Houston, Texas")]),
        ("CLBK", [("KPMG LLP", "185", "New York, New York")]),
        ("DMRC", [("KPMG LLP", "185", "Portland, Oregon")]),
        # C4 : deux auditeurs, chacun dans son contexte XBRL
        ("RIO", [("KPMG LLP", "1118", "London, United Kingdom"),
                 ("KPMG", "1020", "Perth, Australia")]),
    ],
)
def test_the_phase0_auditors_are_served_as_filed(symbol: str, firms: list[tuple[str, str, str]]):
    block = _block(symbol)
    assert [(a["name"], a["firm_id"], a["location"]) for a in block["auditors"]] == firms
    assert block["auditors_unavailable_reason"] is None


def test_c1_the_attestation_is_read_on_eleven_issuers_out_of_eleven():
    served = {s: _block(s)["icfr_auditor_attestation"] for s in GEL["issuers"]}
    assert None not in served.values()
    # DMRC, non accéléré : un `false` DÉPOSÉ, pas une absence
    assert [s for s, v in served.items() if v is False] == ["DMRC"]


def test_a_filed_false_is_a_value_not_a_reason():
    """TTAN, rapport du 2025-04-02 : attestation déposée à `false`."""
    reports = GEL["issuers"]["TTAN"][0]["reports"]
    rank = next(i for i, r in enumerate(reports) if r["filing_date"] == "2025-04-02")
    block = _block("TTAN", rank)
    assert block["icfr_auditor_attestation"] is False
    assert block["icfr_auditor_attestation_unavailable_reason"] is None


def test_c3_xom_clbk_dmrc_are_read_on_the_reporting_cik():
    for symbol in GEL["issuers"]:
        expected = auditor.CIK_BASIS_REPORTING if symbol in ("XOM", "CLBK", "DMRC") \
            else auditor.CIK_BASIS_TABLE
        assert _block(symbol)["cik_basis"] == expected, symbol


def test_the_block_names_its_report_and_its_link():
    block = _block("XOM")
    assert block["source"] == "sec_xbrl_dei"
    assert block["report"]["form"] == "10-K"
    assert block["report"]["cik"] == "0000034088"
    assert block["report"]["edgar_url"] == (
        "https://www.sec.gov/Archives/edgar/data/34088/0000034088-26-000045-index.html")


def test_the_block_is_small():
    assert max(_compact(_block(s)) for s in GEL["issuers"]) < 1_000


# ---------------------------------------------------------------------------
# ce qu'`AuditorInfo` aurait fabriqué, et que le bloc ne fabrique pas (cas écrits)


def test_an_attestation_not_filed_is_null_with_its_reason_never_false():
    report, facts, mapped = _gel_report("EOG")
    facts = [f for f in facts if f["element"] != auditor.ICFR]
    block = auditor.build_auditor(report, facts, mapped)
    assert block["icfr_auditor_attestation"] is None
    assert block["icfr_auditor_attestation_unavailable_reason"] == auditor.REASON_NOT_FILED


def test_a_missing_firm_id_or_location_is_null_never_zero_or_empty():
    report, facts, mapped = _gel_report("EOG")
    facts = [f for f in facts if f["element"] == auditor.NAME]
    block = auditor.build_auditor(report, facts, mapped)
    assert block["auditors"] == [{"name": "DELOITTE & TOUCHE LLP", "firm_id": None, "location": None}]


def test_no_auditor_fact_serves_an_empty_list_with_its_reason():
    report, _, mapped = _gel_report("EOG")
    block = auditor.build_auditor(report, [], mapped)
    assert block["auditors"] == []
    assert block["auditors_unavailable_reason"] == auditor.REASON_NOT_FILED
    assert block["icfr_auditor_attestation"] is None


@pytest.mark.parametrize(
    "values, expected",
    [
        (["true"], (True, None)),
        (["1"], (True, None)),
        (["FALSE"], (False, None)),
        (["true", "false"], (None, auditor.REASON_CONFLICTING)),
        (["oui"], (None, auditor.REASON_UNREADABLE_VALUE)),
    ],
)
def test_the_attestation_is_read_never_guessed(values: list[str], expected: tuple[Any, Any]):
    report, _, mapped = _gel_report("EOG")
    facts = [{"element": auditor.ICFR, "value": v, "context": f"c{i}"} for i, v in enumerate(values)]
    block = auditor.build_auditor(report, facts, mapped)
    assert (block["icfr_auditor_attestation"],
            block["icfr_auditor_attestation_unavailable_reason"]) == expected


def test_the_same_auditor_in_two_contexts_is_served_once():
    report, facts, mapped = _gel_report("EOG")
    twice = facts + [{**f, "context": "autre"} for f in facts]
    assert len(auditor.build_auditor(report, twice, mapped)["auditors"]) == 1


# ---------------------------------------------------------------------------
# le choix du rapport, sur les index réels


@pytest.mark.parametrize("symbol, reporting_cik", [
    ("XOM", "0000034088"), ("CLBK", "0001723596"), ("DMRC", "0001438231"),
])
def test_the_report_is_chosen_on_the_merged_index_with_the_cik_of_its_line(
    symbol: str, reporting_cik: str,
):
    table = _fixture(f"{symbol}_table")
    assert auditor.select_annual_report(table) is None  # C3 : rien sous le CIK de la table
    merged, _ = cik_resolution.merge_submissions(table, _fixture(f"{symbol}_reporting"))
    report = auditor.select_annual_report(merged)
    assert report["form"] == "10-K"
    assert report["cik"] == reporting_cik
    assert report["report_date"] is not None


def test_the_report_is_the_latest_original_never_an_amendment():
    """Cas écrit à la main : un `10-K/A` plus récent ne remplace pas l'original."""
    index = {"cik": "821189", "filings": {"recent": {
        "form": ["10-K/A", "8-K", "10-K", "10-K"],
        "filingDate": ["2026-04-01", "2026-03-01", "2026-02-20", "2025-02-20"],
        "reportDate": ["2025-12-31", "", "2025-12-31", "2024-12-31"],
        "accessionNumber": ["a-4", "a-3", "a-2", "a-1"],
    }}}
    report = auditor.select_annual_report(index)
    assert (report["accession_number"], report["cik"]) == ("a-2", "0000821189")


# ---------------------------------------------------------------------------
# la lecture du bloc


class _Edgar:
    def __init__(self, index: Any = None, read: Any = None):
        self.index = index
        self.read = read
        self.calls: list[str] = []

    async def get_submissions_resolved(self, symbol: str) -> Any:
        self.calls.append("index")
        if isinstance(self.index, Exception):
            raise self.index
        return self.index, {"merged": False}

    async def get_auditor_facts(self, symbol: str, report: dict[str, Any]) -> Any:
        self.calls.append(report["accession_number"])
        if isinstance(self.read, Exception):
            raise self.read
        return self.read


def _eog_index() -> dict[str, Any]:
    return _fixture("EOG_witness")


def test_out_of_us_coverage_costs_no_call():
    edgar = _Edgar()
    assert asyncio.run(auditor.read_auditor("AIXA.DE", edgar)) == (None, "out_of_coverage")
    assert edgar.calls == []


@pytest.mark.parametrize("error, reason", [
    (TickerNotFoundError(), "not_in_sec_ticker_table"),
    (SourceUnavailableError("edgar", "boom"), "source_unavailable"),
    (DataIncompleteError(), "empty_submissions"),
])
def test_each_known_index_refusal_has_its_own_reason(error: Exception, reason: str):
    assert asyncio.run(auditor.read_auditor("EOG", _Edgar(index=error))) == (None, reason)


def test_an_index_without_annual_report_says_so():
    index = {"cik": "1", "filings": {"recent": {"form": ["8-K"], "accessionNumber": ["x"]}, "files": []}}
    assert asyncio.run(auditor.read_auditor("EOG", _Edgar(index=index))) == (
        None, auditor.REASON_NO_ANNUAL_REPORT)
    index["filings"]["files"] = [{"name": "CIK0000000001-submissions-001.json"}]
    assert asyncio.run(auditor.read_auditor("EOG", _Edgar(index=index))) == (
        None, auditor.REASON_OUTSIDE_RECENT)


def test_a_covered_title_reads_its_latest_annual_report():
    report, facts, _ = _gel_report("EOG")
    edgar = _Edgar(index=_eog_index(), read={"facts": facts})
    block, reason = asyncio.run(auditor.read_auditor("EOG", edgar))
    assert reason is None
    assert edgar.calls[1] == block["report"]["accession_number"]
    assert block["report"]["form"] == "10-K"
    assert block["auditors"][0]["firm_id"] == "34"


def test_a_report_reason_is_served_and_a_read_failure_is_source_unavailable():
    edgar = _Edgar(index=_eog_index(), read={"unavailable_reason": auditor.REASON_NO_XBRL})
    assert asyncio.run(auditor.read_auditor("EOG", edgar)) == (None, auditor.REASON_NO_XBRL)
    edgar = _Edgar(index=_eog_index(), read=SourceUnavailableError("edgar", "auditor timeout"))
    assert asyncio.run(auditor.read_auditor("EOG", edgar)) == (None, "source_unavailable")


def test_an_unknown_defect_is_not_disguised_as_an_absence():
    with pytest.raises(RuntimeError):
        asyncio.run(auditor.read_auditor("EOG", _Edgar(index=RuntimeError("bug"))))


# ---------------------------------------------------------------------------
# la lecture XBRL (faux edgartools) et son cache


class _Limiter:
    def acquire_sync(self):
        pass


class _Fact:
    def __init__(self, element_id: str, value: str, context: str):
        self.element_id, self.value, self.context_ref = element_id, value, context


@pytest.fixture
def fake_edgar(monkeypatch):
    state: dict[str, Any] = {"xbrl": None, "filings": [], "raise": None}

    class Filing:
        def __init__(self, **kwargs):
            state["filings"].append(kwargs)

        def xbrl(self):
            if state["raise"] is not None:
                raise state["raise"]
            return state["xbrl"]

    monkeypatch.setitem(sys.modules, "edgar", types.SimpleNamespace(Filing=Filing))
    return state


def test_the_reader_keeps_every_dei_auditor_fact_and_nothing_else(fake_edgar):
    report, _, _ = _gel_report("RIO")
    facts = {
        1: _Fact("dei:AuditorName", "KPMG LLP", "c-1"),
        2: _Fact("dei_AuditorFirmId", "1118", "c-1"),
        3: _Fact("dei:AuditorName", "KPMG", "c-23"),
        4: _Fact("us-gaap:Revenues", "1", "c-1"),
        5: _Fact("dei:EntityRegistrantName", "Rio Tinto", "c-1"),
    }
    fake_edgar["xbrl"] = types.SimpleNamespace(parser=types.SimpleNamespace(facts=facts))
    out = _fetch_auditor_facts_sync("RIO", report, _Limiter())
    assert out == {"facts": [
        {"element": "AuditorName", "value": "KPMG LLP", "context": "c-1"},
        {"element": "AuditorFirmId", "value": "1118", "context": "c-1"},
        {"element": "AuditorName", "value": "KPMG", "context": "c-23"},
    ]}
    assert fake_edgar["filings"][0]["cik"] == 863064
    assert fake_edgar["filings"][0]["accession_no"] == report["accession_number"]


def test_a_report_without_xbrl_or_unreadable_is_named_a_network_failure_is_raised(fake_edgar):
    report, _, _ = _gel_report("EOG")
    assert _fetch_auditor_facts_sync("EOG", report, _Limiter()) == {
        "unavailable_reason": auditor.REASON_NO_XBRL}
    fake_edgar["raise"] = AttributeError("parser")
    out = _fetch_auditor_facts_sync("EOG", report, _Limiter())
    assert out == {"unavailable_reason": auditor.REASON_UNREADABLE, "error_class": "AttributeError"}
    fake_edgar["raise"] = httpx.ConnectError("getaddrinfo failed")
    with pytest.raises(httpx.ConnectError):
        _fetch_auditor_facts_sync("EOG", report, _Limiter())


def _service(monkeypatch):
    monkeypatch.setenv("EDGAR_IDENTITY", "test test@example.invalid")
    return EDGARService("test-agent", FakeCache(), limiter=_Limiter())


def test_a_read_is_cached_by_accession_an_unreadable_one_is_not(monkeypatch):
    service = _service(monkeypatch)
    stored: dict[str, int] = {}

    async def fake_get(key):
        return None

    async def fake_set(key, value, ttl):
        stored[key] = ttl

    monkeypatch.setattr(service.cache, "get", fake_get)
    monkeypatch.setattr(service.cache, "set", fake_set)
    reads = iter([
        {"facts": []},
        {"unavailable_reason": auditor.REASON_UNREADABLE, "error_class": "AttributeError"},
    ])
    monkeypatch.setattr("app.services.edgar._fetch_auditor_facts_sync", lambda *a: next(reads))
    report, _, _ = _gel_report("EOG")
    assert asyncio.run(service.get_auditor_facts("EOG", report)) == {"facts": []}
    assert stored == {f"edgar:AUDITOR_FACTS:{report['accession_number']}:V1": 2592000}
    asyncio.run(service.get_auditor_facts("EOG", report))
    assert len(stored) == 1


def test_without_identity_or_on_network_failure_it_is_source_unavailable(monkeypatch):
    service = _service(monkeypatch)

    def boom(*a):
        raise httpx.ConnectError("getaddrinfo failed")

    monkeypatch.setattr("app.services.edgar._fetch_auditor_facts_sync", boom)
    report, _, _ = _gel_report("EOG")
    with pytest.raises(SourceUnavailableError):
        asyncio.run(service.get_auditor_facts("EOG", report))
    monkeypatch.delenv("EDGAR_IDENTITY")
    with pytest.raises(SourceUnavailableError):
        asyncio.run(service.get_auditor_facts("EOG", report))


# ---------------------------------------------------------------------------
# la route


class _RouteEdgar(_Edgar):
    async def get_fundamentals_long(self, symbol: str) -> Any:
        raise SourceUnavailableError("edgar", "scores hors sujet ici")

    async def search_filings_bounded(self, *_: Any) -> Any:
        # R13-1b : la route lit aussi le plein texte pour `atm_program`, hors sujet ici
        raise SourceUnavailableError("edgar", "plein texte hors sujet ici")


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_route_serves_the_block_beside_data(client: TestClient, monkeypatch):
    report, facts, _ = _gel_report("EOG")
    edgar = _RouteEdgar(index=_eog_index(), read={"facts": facts})

    async def fake_quality(symbol, edgar, yfsvc, years):
        return {"years": []}

    monkeypatch.setattr("app.services.quality.get_quality", fake_quality)
    client.app.dependency_overrides[get_services] = lambda: (None, edgar, None)
    body = client.get("/api/v1/ticker/EOG/quality").json()
    assert body["auditor"]["auditors"][0]["name"] == "DELOITTE & TOUCHE LLP"
    assert body["auditor_unavailable_reason"] is None
    assert "shelf_registration" in body


def test_route_names_the_absence_out_of_the_us(client: TestClient, monkeypatch):
    edgar = _RouteEdgar()

    async def fake_quality_without_sec(symbol, yfsvc, years):
        return {"years": []}

    monkeypatch.setattr("app.services.quality.get_quality_without_sec", fake_quality_without_sec)
    client.app.dependency_overrides[get_services] = lambda: (None, edgar, object())
    body = client.get("/api/v1/ticker/AIXA.DE/quality").json()
    assert body["auditor"] is None
    assert body["auditor_unavailable_reason"] == "out_of_coverage"
