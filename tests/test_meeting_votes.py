"""R43-1 — les votes en assemblée (8-K 5.07) servis dans `/governance`.

Tout se joue sur les douze documents de la Phase 0 R43-0, relus en HTML par
l'adresse que la route construit (`tests/fixtures/meeting_votes/`,
`python -m scripts.measure_votes_assemblee --freeze-html`) : les onze dernières
assemblées des titres US du panel, plus l'assemblée disputée de PSX (2025).
"""

from __future__ import annotations

import asyncio
import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from app.services import meeting_votes as mv
from app.services.edgar import EDGARService
from scripts.measure_votes_assemblee import RAW, vote_results
from tests.conftest import FakeCache

FIXTURE = Path(__file__).parent / "fixtures" / "meeting_votes" / "documents.json.gz"
DOCS = json.load(gzip.open(FIXTURE, "rt", encoding="utf-8"))["documents"]
LATEST = {k.split(":")[0]: d for k, d in DOCS.items() if k.endswith(":latest")}

# Résultats lus par la Phase 0 (§6), titre par titre : 102 en tout.
PHASE0_COUNTS = {"EOG": 11, "CRWD": 5, "TMDX": 11, "RS": 9, "MPWR": 4, "KEX": 7,
                 "ARDX": 6, "AAPL": 12, "JNJ": 15, "PSX": 6, "DIS": 16}


def parsed(key: str) -> dict[str, Any]:
    return mv.parse_document(DOCS[key]["html"])


def run(coro: Any) -> Any:
    return asyncio.run(coro)


# ------------------------------------------------------------ la lecture


def test_every_result_of_phase0_is_read_and_complete():
    counts = {s: len(mv.parse_document(d["html"])["results"]) for s, d in LATEST.items()}
    assert counts == PHASE0_COUNTS
    for sym, doc in LATEST.items():
        for r in mv.parse_document(doc["html"])["results"]:
            assert isinstance(r["for"], int), sym
            assert isinstance(r["against"], int) or isinstance(r["withheld"], int), sym


def test_numbers_are_those_of_the_phase0_reader_on_the_frozen_tables():
    """La route lit le HTML, la Phase 0 lisait ses tableaux figés : mêmes nombres."""
    raw = json.loads(RAW.read_text(encoding="utf-8"))["symbols"]
    keys = ("for", "against", "withheld", "abstain", "broker_non_votes")
    for sym, doc in LATEST.items():
        frozen = [tuple(r[k] for k in keys)
                  for t in raw[sym]["latest"]["tables"]
                  for p in [vote_results(t)] if p and p["kind"] == "votes"
                  for r in p["results"]]
        served = [tuple(r[k] for k in keys) for r in mv.parse_document(doc["html"])["results"]]
        assert served == frozen, sym


def test_hand_control_eog_and_psx_number_for_number():
    """§6 de la Phase 0, recopié du texte de l'item."""
    chandler = parsed("EOG:latest")["results"][0]
    assert chandler["label"] == "John D. Chandler"
    assert (chandler["for"], chandler["against"], chandler["abstain"],
            chandler["broker_non_votes"], chandler["pct_published"]) == (
        463782715, 2696345, 202456, 23613040, 99.42)
    auditor = [r for r in parsed("PSX:latest")["results"] if r["for"] == 347828980]
    assert len(auditor) == 1
    assert (auditor[0]["against"], auditor[0]["abstain"]) == (3118895, 912709)
    # Pas de colonne de non-votes chez PSX : absence, jamais zéro.
    assert auditor[0]["broker_non_votes"] is None


def test_a_published_zero_stays_zero():
    """KEX, commissaire aux comptes : « Broker Non-Votes 0 » est une mesure."""
    kpmg = [r for r in parsed("KEX:latest")["results"] if r["for"] == 49138056]
    assert kpmg[0]["broker_non_votes"] == 0


def test_a_percentage_is_served_only_when_published():
    assert all(r["pct_published"] is not None for r in parsed("EOG:latest")["results"])
    assert all(r["pct_published"] is None for r in parsed("DIS:latest")["results"])


# ------------------------------------------------------------ les libellés


def test_an_unlabelled_table_takes_its_name_from_the_text_before_it():
    """26 résultats sur 102 n'ont pas de libellé dans leur tableau : 23 le
    retrouvent dans le texte qui précède, sans l'issue."""
    results = [r for d in LATEST.values() for r in mv.parse_document(d["html"])["results"]]
    assert sum(r["label_source"] == "table" for r in results) == 76
    assert sum(r["label_source"] == "text_before_table" for r in results) == 23
    assert sum(r["label"] is None for r in results) == 3
    kex = [r["label"] for r in parsed("KEX:latest")["results"]]
    assert kex[3] == "The Audit Committee's selection of KPMG LLP as Kirby's independent registered public accounting firm for 2026"
    jnj = [r["label"] for r in parsed("JNJ:latest")["results"]]
    assert jnj[13] == "3. Ratification of appointment of PricewaterhouseCoopers LLP as the Company's independent registered public accounting firm for 2026"


def test_no_served_label_carries_the_outcome():
    """Le texte dit « was ratified », « The shareholders approved » : la route
    ne le recopie pas. Un libellé qui ne se détache pas de son issue reste null."""
    for key in DOCS:
        for r in parsed(key)["results"]:
            if r["label_source"] == "text_before_table":
                assert not mv._ACTIVE_OUTCOME.search(r["label"]), (key, r["label"])
                assert not mv._PASSIVE_OUTCOME.search(r["label"]), (key, r["label"])
    # AAPL : « … was not approved . » — le sujet seul est gardé.
    aapl = parsed("AAPL:latest")["results"]
    assert aapl[-1]["label"] == 'A shareholder proposal entitled "China Entanglement Audit"'


def test_an_active_outcome_sentence_names_nothing():
    """TMDX : « Proposal Two : The shareholders approved, … » — libellé null."""
    tmdx = parsed("TMDX:latest")["results"]
    assert [r["label"] for r in tmdx[-3:]] == [None, None, None]
    assert all(r["label_source"] is None for r in tmdx[-3:])


# ------------------------------------------------------------ les formes


def test_contested_ballot_keeps_the_two_lists_as_groups():
    """PSX 2025 (Elliott) : la ligne de liste devient le groupe des candidats."""
    res = parsed("PSX:contested")["results"]
    groups = [r["group"] for r in res[:8]]
    assert groups == ["Company's Nominees"] * 4 + ["Elliott's Nominees"] * 4
    assert res[4]["label"] == "Brian S. Coffman"
    assert (res[4]["for"], res[4]["withheld"]) == (157195388, 145664633)
    assert all(r["group"] is None for r in res[8:])


def test_three_year_in_the_singular_is_a_frequency_vote():
    freq = parsed("PSX:contested")["frequency"]
    assert len(freq) == 1
    assert (freq[0]["one_year"], freq[0]["two_years"], freq[0]["three_years"],
            freq[0]["abstain"]) == (290926976, 1950577, 5148366, 6468418)
    assert freq[0]["broker_non_votes"] is None


def test_one_year_in_words_is_a_frequency_vote_apart_from_results():
    p = parsed("ARDX:latest")
    assert len(p["frequency"]) == 1 and p["frequency"][0]["one_year"] == 141539889
    assert p["frequency"][0]["label"].startswith("Proposal No. 3")
    assert len(p["results"]) == 6


def test_the_transposed_tables_of_kex_are_read():
    assert len(parsed("KEX:latest")["results"]) == 7


def test_rs_prose_resolutions_are_not_served_and_the_block_says_tables_only():
    p = parsed("RS:latest")
    assert len(p["results"]) == 9
    block, reason = mv.build_block({"accession_number": "x"}, p)
    assert block["tables_only"] is True and reason is None
    assert "phrases" in block["note"]


def test_the_block_stays_small():
    """C4 de la Phase 0 : 3 023 octets au pire (DIS) ; plafond 20 000."""
    for sym, doc in LATEST.items():
        block, _ = mv.build_block({"accession_number": "0" * 20, "document_url": "u" * 120,
                                   "edgar_url": "u" * 90, "form": "8-K",
                                   "filing_date": "2026-01-01", "items": ["5.07"]},
                                  mv.parse_document(doc["html"]))
        assert len(json.dumps(block, separators=(",", ":")).encode()) < 20_000, sym


def upper_bound_bytes() -> int:
    """Le bloc le plus lourd que les plafonds permettent, au format servi
    (JSON compact, UTF-8 non échappé, le caractère de 3 octets)."""
    big = 9_999_999_999_999
    row = {"label": "€" * mv.LABEL_MAX_CHARS, "label_source": "text_before_table",
           "group": "€" * mv.GROUP_MAX_CHARS, "for": big, "against": big, "withheld": big,
           "abstain": big, "broker_non_votes": big, "pct_published": 99.99}
    freq = {"label": "€" * mv.LABEL_MAX_CHARS, **{k: big for k in mv._FREQUENCY_KINDS}}
    selection = {"form": "8-K/A", "filing_date": "2026-01-01",
                 "accession_number": "0000000000-00-000000", "items": ["5.07"] * 10,
                 "edgar_url": "u" * 120, "document_url": "u" * 200}
    block, _ = mv.build_block(selection, {"results": [row] * 100, "frequency": [freq] * 10,
                                          "rows_not_read": 999, "tables_not_read": 99})
    wrapper = {"meeting_votes": block,
               "meeting_votes_unavailable_reason": mv.REASON_NOT_IN_RECENT}
    return len(json.dumps(wrapper, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def test_the_block_upper_bound():
    """Borne déclarée dans `ticker_governance` et `WORST_KB_DOCUMENTED`."""
    assert upper_bound_bytes() <= 24 * 1024


def test_a_document_without_vote_table_is_said():
    block, reason = mv.build_block({"accession_number": "x"},
                                   mv.parse_document("<html><p>Item 5.07</p></html>"))
    assert reason == mv.REASON_NO_TABLE
    assert block["results"] == [] and block["results_total"] == 0


# ------------------------------------------------------------ l'index


def _subs(rows: list[tuple[str, str, str, str, str]], files: bool = False, cik: int = 821189) -> dict:
    return {"cik": cik, "filings": {
        "recent": {"form": [r[0] for r in rows], "filingDate": [r[1] for r in rows],
                   "accessionNumber": [r[2] for r in rows], "items": [r[3] for r in rows],
                   "primaryDocument": [r[4] for r in rows]},
        "files": [{"name": "x"}] if files else []}}


def test_the_route_builds_the_address_the_fixture_was_read_from():
    """12 sur 12 : `primaryDocument` de l'index est la pièce que R43-0 a lue."""
    for doc in DOCS.values():
        assert doc["primary_document"] == doc["attachment_document"]
        sel, reason = mv.select_filing(_subs(
            [("8-K", doc["filing_date"], doc["accession_no"], doc["items"], doc["primary_document"])],
            cik=doc["cik"]))
        assert reason is None and sel["document_url"] == doc["url"]


def test_the_newest_507_wins_and_other_items_are_skipped():
    sel, _ = mv.select_filing(_subs([
        ("8-K", "2026-08-01", "A-26-3", "2.02,9.01", "a.htm"),
        ("8-K/A", "2026-05-25", "A-26-2", "5.07", "b.htm"),
        ("8-K", "2026-05-21", "A-26-1", "5.07,9.01", "c.htm"),
    ]))
    assert sel["accession_number"] == "A-26-2" and sel["form"] == "8-K/A"
    assert sel["items"] == ["5.07"]


def test_three_absences_are_three_reasons():
    assert mv.select_filing(_subs([("6-K", "2026-05-01", "R-1", "", "r.htm")], files=True)) == (
        None, mv.REASON_NO_8K)
    assert mv.select_filing(_subs([("8-K", "2026-05-01", "A-1", "2.02", "a.htm")])) == (
        None, mv.REASON_NO_ITEM)
    assert mv.select_filing(_subs([("8-K", "2026-05-01", "A-1", "2.02", "a.htm")], files=True)) == (
        None, mv.REASON_NOT_IN_RECENT)


def test_merged_index_uses_the_cik_of_the_row():
    subs = _subs([("8-K", "2026-05-21", "0000034088-26-000078", "5.07", "x.htm")], cik=2115436)
    subs["filings"]["recent"]["cik"] = ["0000034088"]
    sel, _ = mv.select_filing(subs)
    assert sel["document_url"].startswith("https://www.sec.gov/Archives/edgar/data/34088/")


# ------------------------------------------------------------ le service


class _Resp:
    def __init__(self, status: int, text: str) -> None:
        self.status_code, self.text = status, text


class _Client:
    def __init__(self, resp: Any) -> None:
        self.resp, self.urls = resp, []

    async def get(self, url: str, **kwargs: Any) -> Any:
        self.urls.append(url)
        if isinstance(self.resp, Exception):
            raise self.resp
        return self.resp


class _Limiter:
    async def acquire(self) -> None:
        return None


class _DictCache(FakeCache):
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value


def _service(monkeypatch, resp: Any, proxy: dict | None = None) -> tuple[EDGARService, _Client]:
    monkeypatch.setenv("EDGAR_IDENTITY", "test test@example.invalid")
    service = EDGARService("test-agent", _DictCache(), limiter=_Limiter())
    client = _Client(resp)
    service.client = client  # type: ignore[assignment]
    doc = LATEST["EOG"]
    subs = _subs([("8-K", doc["filing_date"], doc["accession_no"], doc["items"],
                   doc["primary_document"])], cik=doc["cik"])

    async def resolved(symbol: str) -> Any:
        return subs, None

    async def from_index(*args: Any) -> dict:
        return dict(proxy or {"symbol": "EOG", "proxy": {"form": "DEF 14A"}})

    monkeypatch.setattr(service, "get_submissions_resolved", resolved)
    monkeypatch.setattr(service, "_governance_from_index", from_index)
    return service, client


def test_governance_serves_the_votes_beside_the_circular(monkeypatch):
    service, client = _service(monkeypatch, _Resp(200, LATEST["EOG"]["html"]))
    payload = run(service.get_governance("EOG"))
    assert payload["proxy"] == {"form": "DEF 14A"}
    assert payload["meeting_votes_unavailable_reason"] is None
    block = payload["meeting_votes"]
    assert block["filing_date"] == "2026-05-21" and block["results_total"] == 11
    assert block["tables_only"] is True
    assert client.urls == [LATEST["EOG"]["url"]]


def test_the_votes_are_cached_by_accession_and_not_reread(monkeypatch):
    service, client = _service(monkeypatch, _Resp(200, LATEST["EOG"]["html"]))
    run(service.get_governance("EOG"))
    run(service.get_governance("EOG"))
    assert len(client.urls) == 1


def test_a_sec_outage_costs_the_block_not_the_governance_and_is_not_cached(monkeypatch):
    service, client = _service(monkeypatch, _Resp(503, ""))
    payload = run(service.get_governance("EOG"))
    assert payload["proxy"] == {"form": "DEF 14A"}
    assert payload["meeting_votes"] is None
    assert payload["meeting_votes_unavailable_reason"] == mv.REASON_SOURCE
    client.resp = _Resp(200, LATEST["EOG"]["html"])
    assert run(service.get_governance("EOG"))["meeting_votes"]["results_total"] == 11


def test_a_network_error_is_an_outage(monkeypatch):
    import httpx

    service, _ = _service(monkeypatch, httpx.ConnectError("getaddrinfo failed"))
    payload = run(service.get_governance("EOG"))
    assert payload["meeting_votes_unavailable_reason"] == mv.REASON_SOURCE


def test_the_cached_governance_payload_is_not_mutated(monkeypatch):
    service, _ = _service(monkeypatch, _Resp(200, LATEST["EOG"]["html"]))
    stored = {"symbol": "EOG", "proxy": None}

    async def get(key: str) -> Any:
        return stored if "GOVERNANCE" in key else None

    monkeypatch.setattr(service.cache, "get", get)
    payload = run(service.get_governance("EOG"))
    assert payload["meeting_votes"]["results_total"] == 11
    assert "meeting_votes" not in stored


@pytest.mark.parametrize("sym", ["EOG", "DIS"])
def test_the_served_block_is_json(monkeypatch, sym):
    block, _ = mv.build_block({"accession_number": "x"}, mv.parse_document(LATEST[sym]["html"]))
    json.dumps(block)
