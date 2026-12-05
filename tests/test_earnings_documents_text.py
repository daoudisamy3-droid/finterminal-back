"""13-2b : le texte d'un document de résultats, la route et l'outil MCP.

Hors réseau. `edgartools` est remplacé par un faux module `edgar` : ce qui est
épinglé, c'est CE QUE l'on demande à edgartools (la Partie I rubrique 2, jamais
« Item 2 » ; la pièce `press_releases`) et ce qu'on sert de sa réponse. Les
tailles des communiqués et MD&A de la Phase 0 13-1
(`docs/phase0/resultats-texte-brut.json`) sont rejouées sur la règle du
plafond.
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
from fastapi.testclient import TestClient

from app.exceptions import SourceUnavailableError
from app.services import earnings_documents as ed
from app.services import governance
from app.services.edgar import EDGARService, SubmissionNotServedError, _fetch_earnings_document_sync
from tests.conftest import FakeCache

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
BRUT = json.loads((PHASE0 / "resultats-texte-brut.json").read_text(encoding="utf-8"))
INDEX = json.loads((PHASE0 / "resultats-index.json").read_text(encoding="utf-8"))

TENQ = {
    "form": "10-Q", "report_date": "2026-09-30", "filing_date": "2026-11-05",
    "accession_number": "0000821189-26-000227", "cik": None,
    "release": {
        "form": "8-K", "filing_date": "2026-11-05",
        "accession_number": "0000821189-26-000226", "cik": None,
        "items": ["2.02", "7.01", "9.01"], "has_item_901": True,
    },
    "release_unavailable_reason": None,
}
TENK = {**TENQ, "form": "10-K", "report_date": "2025-12-31"}


# ---------------------------------------------------------------- module pur


def test_the_payload_limit_is_the_mcp_relay_one():
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    assert ed.PAYLOAD_LIMIT_BYTES == PAYLOAD_LIMIT_BYTES


def test_a_text_is_served_whole_with_its_size():
    out = ed.document_payload(TENQ, "mdna", source_document={"form": "10-Q"}, text="é" * 5_000)
    assert out["text"] == "é" * 5_000
    assert out["chars"] == 5_000
    assert out["unavailable_reason"] is None
    # Mesuré avant d'écrire son propre nombre : quelques octets de moins.
    assert 0 <= ed.served_bytes(out) - out["served_bytes"] <= 8
    assert out["report"] == {k: TENQ[k] for k in ("form", "report_date", "filing_date", "accession_number")}


def test_a_short_or_missing_mdna_is_a_named_null_never_the_text():
    # K4 : 766 caractères, c'est la Partie II de TTAN, pas le MD&A.
    short = ed.document_payload(TENQ, "mdna", source_document={}, text="x" * 766)
    assert short["text"] is None
    assert short["chars"] == 766
    assert short["unavailable_reason"] == ed.REASON_MDNA_NOT_EXTRACTED
    missing = ed.document_payload(TENQ, "mdna", source_document={}, text=None)
    assert missing["chars"] is None
    assert missing["unavailable_reason"] == ed.REASON_MDNA_NOT_EXTRACTED
    assert ed.document_payload(TENQ, "mdna", source_document={}, text="x" * 2_000)["text"]


def test_an_empty_release_is_no_exhibit():
    out = ed.document_payload(TENQ, "release", source_document={}, text="")
    assert out["text"] is None
    assert out["unavailable_reason"] == ed.REASON_NO_RELEASE_EXHIBIT


def test_a_reason_from_the_reader_wins_and_keeps_its_error_class():
    out = ed.document_payload(
        TENQ, "mdna", source_document={}, text=None,
        unavailable_reason=ed.REASON_DOCUMENT_UNREADABLE, error_class="AttributeError",
    )
    assert out["unavailable_reason"] == ed.REASON_DOCUMENT_UNREADABLE
    assert out["error_class"] == "AttributeError"
    assert ed.REASON_DOCUMENT_UNREADABLE not in ed.CACHEABLE_REASONS


def _brut_releases():
    for doc in BRUT["documents"]:
        for ex in doc.get("release_exhibits") or []:
            if ex.get("bytes"):
                yield doc["symbol"], ex["bytes"]


def _lines_text(size: int, line: int = 300) -> str:
    """Un texte ASCII de `size` octets servis, en lignes de `line` caractères
    séparées par des lignes vides (la forme des communiqués d'EOG, 13-2c)."""
    body = ("a" * (line - 2) + "\n\n") * ((size - 2) // line + 1)
    return body[: size - 2 - body[: size - 2].count("\n")]


def test_k3_replayed_eog_releases_are_cut_every_other_is_whole():
    """13-1 K3, rejoué après 13-2c. Épinglé en 13-2b comme « EOG refusé »
    (`exceeds_payload_limit`) ; 13-2c (`resultats-coupe.md`, règle écrite
    avant lecture) sert ces 8 communiqués EN PARTIES — l'épingle change parce
    que la décision a changé, pas pour faire passer un test. Ceux des six
    autres titres restent en UNE partie (le plus lourd, RS, à 96 484 octets)."""
    seen: dict[str, set] = {"cut": set(), "whole": set()}
    for symbol, size in _brut_releases():
        text = _lines_text(size)
        out = ed.document_payload(TENQ, "release", source_document={}, text=text)
        assert out["unavailable_reason"] is None
        assert out["served_bytes"] <= ed.PAYLOAD_LIMIT_BYTES - ed.ENVELOPE_RESERVE_BYTES
        seen["cut" if out["parts"] > 1 else "whole"].add(symbol)
        if out["parts"] > 1:
            assert out["parts"] <= 3
            parts = [ed.document_payload(TENQ, "release", source_document={}, text=text, part=p)
                     for p in range(1, out["parts"] + 1)]
            assert "".join(p["text"] for p in parts) == text
            assert all(p["served_bytes"] <= ed.PAYLOAD_LIMIT_BYTES - ed.ENVELOPE_RESERVE_BYTES for p in parts)
    assert seen["cut"] == {"EOG"}
    assert seen["whole"] == {"TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX"}


COUPE = json.loads((PHASE0 / "resultats-coupe-brut.json").read_text(encoding="utf-8"))


def test_13_2c_the_cut_replays_the_phase0_profile_line_for_line():
    """Les 8 communiqués lus en 13-2c, rejoués par leur profil ligne à ligne
    (octets de chaque ligne, lignes vides) : `split_parts` doit couper aux
    MÊMES lignes que la sonde — 2 parties, 3 pour le 10-K du 2026-02-24, 9
    coupes sur 9 à une ligne vide."""
    from scripts.measure_resultats_coupe import cut_points

    assert len(COUPE["documents"]) == 8
    for doc in COUPE["documents"]:
        # Une ligne vide garde ses octets en espaces (vide au sens de `strip`),
        # une ligne pleine les prend en « a » : mêmes octets servis.
        lines = [(" " if blank else "a") * size for size, blank, _ in doc["profile"]]
        text = "\n".join(lines)
        assert ed.served_bytes(text) == doc["served_bytes"]
        parts = ed.split_parts(text)
        expected = cut_points(doc["profile"])
        assert [p.count("\n") for p in parts[:-1]] == [e["end"] - e["start"] for e in expected[:-1]]
        assert len(parts) == len(expected) == (3 if doc["filing_date"] == "2026-02-24" else 2)
        assert "".join(parts) == text


def test_split_parts_is_lossless_and_never_cuts_mid_line_when_lines_fit():
    text = "\n".join(("ligne é " * 40) if i % 7 else "" for i in range(3_000))
    parts = ed.split_parts(text, budget=10_000)
    assert "".join(parts) == text
    assert all(ed.served_bytes(p) <= 10_000 for p in parts)
    assert all(p.endswith("\n") for p in parts[:-1])
    assert all(p.endswith("\n\n") for p in parts[:-1])  # une ligne vide tient toujours ici


def test_split_parts_cuts_a_single_oversized_line_and_stays_lossless():
    text = "début\n" + "é" * 50_000 + "\nfin"
    parts = ed.split_parts(text, budget=10_000)
    assert "".join(parts) == text
    assert all(ed.served_bytes(p) <= 10_000 for p in parts)
    assert len(parts) >= 10


def test_a_short_text_is_one_part():
    assert ed.split_parts("court") == ["court"]
    out = ed.document_payload(TENQ, "mdna", source_document={}, text="m" * 3_000)
    assert (out["part"], out["parts"]) == (1, 1)


def test_a_part_beyond_the_last_is_named():
    out = ed.document_payload(TENQ, "mdna", source_document={}, text="m" * 3_000, part=2)
    assert out["text"] is None
    assert out["unavailable_reason"] == ed.REASON_PART_OUT_OF_RANGE
    assert out["parts"] == 1
    assert ed.REASON_PART_OUT_OF_RANGE not in ed.CACHEABLE_REASONS


def test_k3_replayed_every_extracted_mdna_is_served():
    sizes = [d["mdna"]["bytes"] for d in BRUT["documents"] if (d.get("mdna") or {}).get("chars", 0) >= 2_000]
    assert len(sizes) == 45
    for size in sizes:
        out = ed.document_payload(TENQ, "mdna", source_document={}, text="a" * (size - 2))
        assert out["unavailable_reason"] is None


def test_find_report_only_knows_served_reports():
    rows = INDEX["symbols"]["KEX"]["rows"]
    cols = ("form", "filingDate", "reportDate", "items", "accessionNumber")
    pairs = ed.pair_reports({c: [r.get(c, "") for r in rows] for c in cols})
    first = pairs["reports"][0]
    assert ed.find_report(pairs, " " + first["accession_number"] + " ") is first
    assert ed.find_report(pairs, first["release"]["accession_number"]) is None


# ------------------------------------------------ la lecture (faux edgartools)


class _Limiter:
    def __init__(self):
        self.calls = 0

    def acquire_sync(self):
        self.calls += 1


class _Exhibit:
    def __init__(self, text, document="ex99-1.htm", document_type="EX-99.1"):
        self._text = text
        self.document = document
        self.attachment = types.SimpleNamespace(document_type=document_type)

    def text(self):
        return self._text


class _Obj:
    def __init__(self, sections=None, mdna=None, releases=None):
        self.sections = sections or {}
        self.management_discussion = mdna
        self.press_releases = releases
        self.asked: list[str] = []

    def __getitem__(self, key):
        self.asked.append(key)
        return self.sections.get(key)


@pytest.fixture
def fake_edgar(monkeypatch):
    # `headers` : l'en-tête SGML rendu à chaque `Filing` neuf, dans l'ordre ;
    # vide = la soumission `.txt` n'est pas venue, edgartools s'est rabattu
    # sur la page d'index (D92). Par défaut, la soumission est lue.
    state: dict[str, Any] = {"obj": None, "filings": [], "raise": None, "headers": []}

    class Filing:
        def __init__(self, **kwargs):
            state["filings"].append(kwargs)

        def sgml(self):
            text = state["headers"].pop(0) if state["headers"] else "<SEC-HEADER>"
            return types.SimpleNamespace(header=types.SimpleNamespace(text=text))

        def obj(self):
            if state["raise"] is not None:
                raise state["raise"]
            return state["obj"]

    monkeypatch.setitem(sys.modules, "edgar", types.SimpleNamespace(Filing=Filing))
    return state


def test_a_10q_mdna_is_part_i_item_2_never_item_2(fake_edgar):
    fake_edgar["obj"] = _Obj(sections={"Item 2": "partie II", "Part I, Item 2": None})
    out = _fetch_earnings_document_sync("TTAN", TENQ, "mdna", "0001638826", _Limiter())
    assert fake_edgar["obj"].asked == ["Part I, Item 2"]
    assert out["text"] is None
    assert fake_edgar["filings"][0]["accession_no"] == TENQ["accession_number"]
    assert fake_edgar["filings"][0]["cik"] == 1638826  # repli sur le CIK de l'en-tête
    assert out["source_document"]["edgar_url"] == governance.edgar_index_url(
        "0001638826", TENQ["accession_number"]
    )
    assert out["source_document"]["edgar_url"]


def test_a_10k_mdna_is_management_discussion(fake_edgar):
    fake_edgar["obj"] = _Obj(mdna="m" * 3_000)
    out = _fetch_earnings_document_sync("EOG", {**TENK, "cik": "0000821189"}, "mdna", None, _Limiter())
    assert out["text"] == "m" * 3_000
    assert fake_edgar["obj"].asked == []
    assert out["source_document"]["form"] == "10-K"


def test_the_release_is_the_first_press_release_of_the_paired_8k(fake_edgar):
    fake_edgar["obj"] = _Obj(releases=[_Exhibit("EOG Reports Third Quarter 2026 Results")])
    limiter = _Limiter()
    out = _fetch_earnings_document_sync("EOG", TENQ, "release", "0000821189", limiter)
    assert out["text"] == "EOG Reports Third Quarter 2026 Results"
    assert out["source_document"]["accession_number"] == TENQ["release"]["accession_number"]
    assert out["source_document"]["exhibit"] == "ex99-1.htm"
    assert out["source_document"]["document_type"] == "EX-99.1"
    assert fake_edgar["filings"][0]["form"] == "8-K"
    assert limiter.calls == 3  # Filing, obj, pièce : chaque appel sous le budget SEC


def test_an_8k_without_press_release_is_named(fake_edgar):
    fake_edgar["obj"] = _Obj(releases=[])
    out = _fetch_earnings_document_sync("EOG", TENQ, "release", "0000821189", _Limiter())
    assert out["unavailable_reason"] == ed.REASON_NO_RELEASE_EXHIBIT


def test_an_unpaired_report_reads_nothing(fake_edgar):
    report = {**TENQ, "release": None, "release_unavailable_reason": ed.REASON_NO_RELEASE_IN_WINDOW}
    out = _fetch_earnings_document_sync("EOG", report, "release", "0000821189", _Limiter())
    assert out == {"source_document": None, "text": None, "unavailable_reason": ed.REASON_NO_RELEASE_IN_WINDOW}
    assert fake_edgar["filings"] == []


def test_an_edgartools_failure_is_named_a_network_failure_is_raised(fake_edgar):
    # 13-1 : le 10-Q d'EOG du 2025-08-07 sort cette exception d'edgartools.
    fake_edgar["raise"] = AttributeError("'NoneType' object has no attribute 'download'")
    out = _fetch_earnings_document_sync("EOG", TENQ, "mdna", "0000821189", _Limiter())
    assert out["unavailable_reason"] == ed.REASON_DOCUMENT_UNREADABLE
    assert out["error_class"] == "AttributeError"
    for exc in (httpx.ConnectError("getaddrinfo failed"), OSError("dns")):
        fake_edgar["raise"] = exc
        with pytest.raises(type(exc)):
            _fetch_earnings_document_sync("EOG", TENQ, "mdna", "0000821189", _Limiter())


def test_d92_a_submission_not_served_is_reread_once_on_a_fresh_filing(fake_edgar):
    # D92 : la soumission `.txt` refusée, edgartools se rabat sur la page
    # d'index (en-tête vide) ; la relecture sur un `Filing` neuf la retrouve.
    fake_edgar["headers"] = ["", "<SEC-HEADER>"]
    fake_edgar["obj"] = _Obj(sections={"Part I, Item 2": "m" * 3_000})
    out = _fetch_earnings_document_sync("TMDX", TENQ, "mdna", "0001756262", _Limiter())
    assert out["text"] == "m" * 3_000
    assert len(fake_edgar["filings"]) == 2


def test_d92_a_submission_still_not_served_is_passing_never_a_cached_reason(fake_edgar):
    # Deux fois sans soumission : rien n'est découpé (une section « absente »
    # d'une page non venue se serait cachée 30 jours en `mdna_not_extracted`).
    fake_edgar["headers"] = ["", ""]
    fake_edgar["obj"] = _Obj(sections={})
    with pytest.raises(SubmissionNotServedError):
        _fetch_earnings_document_sync("TTAN", TENQ, "mdna", "0001638826", _Limiter())
    assert fake_edgar["obj"].asked == []


def test_d92_the_homepage_fallback_of_edgartools_has_an_empty_header():
    # Le signal que lit la lecture, sur le VRAI edgartools 5.49 (épinglé) :
    # `Filing.sgml()` se rabat sur `FilingSGML.from_homepage` quand la
    # soumission `.txt` ne vient pas, et cet objet porte un en-tête vide.
    from edgar.sgml.sgml_common import FilingSGML

    fallback = FilingSGML.from_homepage(types.SimpleNamespace(attachments=None))
    assert fallback.header.text == ""


def test_d92_a_section_not_cut_on_a_served_submission_stays_mdna_not_extracted(fake_edgar):
    # 13-1 et D92 : le 10-Q TTAN 0001638826-26-000094 se lit, sa Partie I
    # rubrique 2 n'est pas découpée — stable, un seul `Filing`.
    fake_edgar["obj"] = _Obj(sections={"Part I, Item 2": None})
    out = _fetch_earnings_document_sync("TTAN", TENQ, "mdna", "0001638826", _Limiter())
    assert out["text"] is None and "unavailable_reason" not in out
    assert len(fake_edgar["filings"]) == 1


# ------------------------------------------------------------- le service


def _service(monkeypatch):
    monkeypatch.setenv("EDGAR_IDENTITY", "test test@example.invalid")
    return EDGARService("test-agent", FakeCache(), limiter=_Limiter())


def test_a_document_result_is_cached_an_unreadable_one_is_not(monkeypatch):
    service = _service(monkeypatch)
    stored: dict[str, Any] = {}

    async def fake_get(key):
        return None

    async def fake_set(key, value, ttl):
        stored[key] = ttl

    monkeypatch.setattr(service.cache, "get", fake_get)
    monkeypatch.setattr(service.cache, "set", fake_set)
    reads = iter([
        {"source_document": {}, "text": "m" * 3_000},
        {"source_document": {}, "text": None,
         "unavailable_reason": ed.REASON_DOCUMENT_UNREADABLE, "error_class": "AttributeError"},
    ])
    monkeypatch.setattr("app.services.edgar._fetch_earnings_document_sync",
                        lambda *a: next(reads))

    ok = asyncio.run(service.get_earnings_document("EOG", TENQ, "mdna", "0000821189"))
    assert ok["chars"] == 3_000
    # v2 (13-2c) : c'est la lecture qui se cache, plus le payload.
    assert list(stored) == ["edgar:EARNINGS_DOCUMENT:0000821189-26-000227:MDNA:V2"]
    assert stored[next(iter(stored))] == 2592000
    bad = asyncio.run(service.get_earnings_document("EOG", TENQ, "mdna", "0000821189"))
    assert bad["unavailable_reason"] == ed.REASON_DOCUMENT_UNREADABLE
    assert len(stored) == 1


def test_every_part_is_served_from_one_cached_read(monkeypatch):
    """13-2c : la SEC n'est lue qu'une fois ; les parties suivantes se
    découpent dans le texte caché."""
    service = _service(monkeypatch)
    store: dict[str, Any] = {}

    async def fake_get(key):
        return store.get(key)

    async def fake_set(key, value, ttl):
        store[key] = json.loads(json.dumps(value))  # aller-retour comme Redis

    monkeypatch.setattr(service.cache, "get", fake_get)
    monkeypatch.setattr(service.cache, "set", fake_set)
    text = _lines_text(370_014)
    reads = []

    def fake_read(*a):
        reads.append(a)
        return {"source_document": {"form": "8-K"}, "text": text}

    monkeypatch.setattr("app.services.edgar._fetch_earnings_document_sync", fake_read)
    first = asyncio.run(service.get_earnings_document("EOG", TENQ, "release", "0000821189"))
    assert first["parts"] == 2 and first["part"] == 1
    rest = [asyncio.run(service.get_earnings_document("EOG", TENQ, "release", "0000821189", p))
            for p in range(2, first["parts"] + 1)]
    assert len(reads) == 1
    assert first["text"] + "".join(r["text"] for r in rest) == text
    assert all(r["source_document"] == {"form": "8-K"} for r in rest)


def test_a_network_failure_is_a_503_not_a_document(monkeypatch):
    service = _service(monkeypatch)

    def boom(*a):
        raise httpx.ConnectError("getaddrinfo failed")

    monkeypatch.setattr("app.services.edgar._fetch_earnings_document_sync", boom)
    with pytest.raises(SourceUnavailableError):
        asyncio.run(service.get_earnings_document("EOG", TENQ, "mdna", "0000821189"))


def test_d92_a_submission_not_served_is_a_503_and_nothing_is_cached(monkeypatch):
    service = _service(monkeypatch)
    stored: list[str] = []

    async def fake_get(key):
        return None

    async def fake_set(key, value, ttl):
        stored.append(key)

    monkeypatch.setattr(service.cache, "get", fake_get)
    monkeypatch.setattr(service.cache, "set", fake_set)

    def not_served(*a):
        raise SubmissionNotServedError("0001638826-26-000094")

    monkeypatch.setattr("app.services.edgar._fetch_earnings_document_sync", not_served)
    with pytest.raises(SourceUnavailableError, match="submission not served"):
        asyncio.run(service.get_earnings_document("TTAN", TENQ, "mdna", "0001638826"))
    assert stored == []


# ---------------------------------------------------------------- la route


@pytest.fixture
def client():
    import app.main as main_module

    with TestClient(main_module.app) as test_client:
        yield test_client


def _submissions(symbol):
    rows = INDEX["symbols"][symbol]["rows"]
    cols = ("form", "filingDate", "reportDate", "items", "accessionNumber")
    return {"cik": "0000056047", "filings": {"recent": {c: [r.get(c, "") for r in rows] for c in cols}}}


class _EdgarStub:
    def __init__(self, symbol="KEX"):
        self._index = _submissions(symbol)
        self.read: list[tuple] = []
        self.parts: list[int] = []
        self.text = "m" * 3_000

    async def get_submissions_resolved(self, symbol):
        return self._index, {"merged": False}

    async def get_earnings_document(self, symbol, report, document, fallback_cik, part=1):
        self.read.append((symbol, report["accession_number"], document, fallback_cik))
        self.parts.append(part)
        return ed.document_payload(report, document, source_document={}, text=self.text, part=part)

    async def close(self):
        pass


def test_without_accession_the_route_serves_the_pairs_and_reads_nothing(client):
    import app.main as main_module

    stub = _EdgarStub()
    main_module.app.state.edgar = stub
    response = client.get("/api/v1/ticker/KEX/earnings-documents")
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "edgar" and body["family"] == "earnings_documents"
    assert body["data"]["profile"] == "domestic"
    assert len(body["data"]["reports"]) == 8
    assert body["data"]["cik_source"] == {"merged": False}
    assert stub.read == []


def test_with_accession_the_route_reads_one_document(client):
    import app.main as main_module

    stub = _EdgarStub()
    main_module.app.state.edgar = stub
    acc = ed.pair_reports(_submissions("KEX")["filings"]["recent"])["reports"][0]["accession_number"]
    response = client.get(f"/api/v1/ticker/KEX/earnings-documents?accession={acc}&document=mdna")
    assert response.status_code == 200
    assert response.json()["data"]["chars"] == 3_000
    assert stub.read == [("KEX", acc, "mdna", "0000056047")]


def test_the_route_serves_the_part_asked_and_404s_beyond_the_last(client):
    import app.main as main_module

    stub = _EdgarStub()
    stub.text = _lines_text(300_000)
    main_module.app.state.edgar = stub
    acc = ed.pair_reports(_submissions("KEX")["filings"]["recent"])["reports"][0]["accession_number"]
    base = f"/api/v1/ticker/KEX/earnings-documents?accession={acc}&document=release"
    one = client.get(base).json()["data"]
    two = client.get(base + "&part=2").json()["data"]
    assert (one["part"], one["parts"], two["part"]) == (1, 2, 2)
    assert one["text"] + two["text"] == stub.text
    assert stub.parts == [1, 2]
    assert client.get(base + "&part=3").status_code == 404
    assert client.get(base + "&part=0").status_code == 422


def test_an_accession_outside_the_served_reports_is_404(client):
    import app.main as main_module

    main_module.app.state.edgar = _EdgarStub()
    response = client.get("/api/v1/ticker/KEX/earnings-documents?accession=0000000000-00-000000&document=release")
    assert response.status_code == 404


def _with_a_pending_202():
    """L'index de KEX, plus un 2.02 déposé après le dernier rapport (D88)."""
    stub = _EdgarStub()
    recent = stub._index["filings"]["recent"]
    for column, value in (("form", "8-K"), ("filingDate", "2026-12-03"), ("reportDate", ""),
                          ("items", "2.02,9.01"), ("accessionNumber", "0000056047-26-999999")):
        recent[column] = [value, *recent[column]]
    return stub


def test_the_route_reads_the_release_filed_after_the_latest_report(client):
    import app.main as main_module

    stub = _with_a_pending_202()
    main_module.app.state.edgar = stub
    listed = client.get("/api/v1/ticker/KEX/earnings-documents").json()["data"]
    acc = listed["item_202_after_last_report"][0]["accession_number"]
    assert acc == "0000056047-26-999999"
    response = client.get(f"/api/v1/ticker/KEX/earnings-documents?accession={acc}&document=release")
    assert response.status_code == 200
    assert response.json()["data"]["report"] is None
    assert response.json()["data"]["text"] == "m" * 3_000
    assert stub.read == [("KEX", acc, "release", "0000056047")]


def test_a_pending_202_has_no_mdna(client):
    import app.main as main_module

    stub = _with_a_pending_202()
    main_module.app.state.edgar = stub
    response = client.get(
        "/api/v1/ticker/KEX/earnings-documents?accession=0000056047-26-999999&document=mdna"
    )
    assert response.status_code == 422
    assert stub.read == []


@pytest.mark.parametrize("query", ["accession=x", "document=mdna", "accession=x&document=pdf", "part=2"])
def test_half_a_document_request_is_422(client, query):
    import app.main as main_module

    main_module.app.state.edgar = _EdgarStub()
    assert client.get(f"/api/v1/ticker/KEX/earnings-documents?{query}").status_code == 422


def test_non_us_ticker_is_gated_404(client):
    response = client.get("/api/v1/ticker/AIXA.DE/earnings-documents")
    assert response.status_code == 404
    assert response.json()["error"] == "out_of_coverage"


def test_the_family_is_declared_in_both_routing_plans_and_reads_only_the_cik():
    from app.routing import _INTL_ROUTING, _US_ROUTING, SEC_CIK_ONLY_FAMILIES

    assert _US_ROUTING["earnings_documents"] == ["edgar"]
    assert _INTL_ROUTING["earnings_documents"] == []
    assert "earnings_documents" in SEC_CIK_ONLY_FAMILIES


# ------------------------------------------------------------- l'outil MCP


def test_the_tool_relays_only_the_parameters_given(monkeypatch):
    from app import mcp_tools_ticker
    from app.mcp_server import build_server

    calls = []

    async def fake_relay(path, params=None, **kw):
        calls.append((path, params))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(mcp_tools_ticker, "relay_get", fake_relay)
    server = build_server()
    asyncio.run(server.call_tool("ticker_earnings_documents", {"symbol": "KEX"}))
    asyncio.run(server.call_tool(
        "ticker_earnings_documents", {"symbol": "KEX", "accession": "a", "document": "mdna"}
    ))
    asyncio.run(server.call_tool(
        "ticker_earnings_documents", {"symbol": "EOG", "accession": "a", "document": "release", "part": 2}
    ))
    assert calls == [
        ("/api/v1/ticker/KEX/earnings-documents", None),
        ("/api/v1/ticker/KEX/earnings-documents", {"accession": "a", "document": "mdna"}),
        ("/api/v1/ticker/EOG/earnings-documents", {"accession": "a", "document": "release", "part": 2}),
    ]
