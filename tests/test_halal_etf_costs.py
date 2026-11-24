"""R52-1 — frais et rendements publiés des fonds halal US, lus sur leur N-CSR.

Hors réseau. Deux gels portent la preuve : celui de la Phase 0
(`docs/phase0/etf-halal-frais-brut.json`, faits lus le 2026-11-24) rejoue la
règle de rattachement des indices sur les vrais documents, et celui du service
(`docs/phase0/etf-halal-frais-service.json`, lu par le vrai client EDGAR le
même jour) rejoue le tableau du §4 de la Phase 0.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services import halal_etf_costs as m

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
TODAY = date(2026, 11, 24)


def _ctx(cid: str, start: str, end: str, **members: str) -> str:
    dims = "".join(f'<xbrldi:explicitMember dimension="oef:{a}">{v}</xbrldi:explicitMember>'
                   for a, v in members.items())
    seg = f"<xbrli:segment>{dims}</xbrli:segment>" if dims else ""
    return (f'<xbrli:context id="{cid}"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier>{seg}'
            f'</xbrli:entity><xbrli:period><xbrli:startDate>{start}</xbrli:startDate>'
            f'<xbrli:endDate>{end}</xbrli:endDate></xbrli:period></xbrli:context>')


def _instance(*, index_start: str = "2025-06-01", second_ratio: str | None = None) -> bytes:
    """Une classe C1 (1 an + depuis le lancement), son indice large, puis une classe C2 sans indice."""
    ctxs = [
        _ctx("c1y", "2025-06-01", "2026-05-31", ClassAxis="t:C1Member"),
        _ctx("c1l", "2020-01-02", "2026-05-31", ClassAxis="t:C1Member"),
        _ctx("i1y", index_start, "2026-05-31", BroadBasedIndexAxis="t:benchAMember"),
        _ctx("i1l", "2020-01-02", "2026-05-31", BroadBasedIndexAxis="t:benchAMember"),
        _ctx("c2y", "2025-06-01", "2026-05-31", ClassAxis="t:C2Member"),
    ]
    facts = [
        '<oef:FundName contextRef="c1y">Fonds Un</oef:FundName>',
        '<oef:ExpensesPaidAmt contextRef="c1y" unitRef="USD">61</oef:ExpensesPaidAmt>',
        '<oef:ExpenseRatioPct contextRef="c1y" unitRef="R">0.0050</oef:ExpenseRatioPct>',
        '<oef:ExpenseRatioPct contextRef="c1y" unitRef="R">0.0050</oef:ExpenseRatioPct>',  # doublon
        '<oef:AvgAnnlRtrPct contextRef="c1y" unitRef="R">0.4384</oef:AvgAnnlRtrPct>',
        '<oef:AvgAnnlRtrPct contextRef="c1l" unitRef="R">0.1500</oef:AvgAnnlRtrPct>',
        '<oef:AvgAnnlRtrPct contextRef="i1y" unitRef="R">0.3000</oef:AvgAnnlRtrPct>',
        '<oef:AvgAnnlRtrPct contextRef="i1l" unitRef="R">0.1400</oef:AvgAnnlRtrPct>',
        '<oef:ExpenseRatioPct contextRef="c2y" unitRef="R">0.0065</oef:ExpenseRatioPct>',
    ]
    if second_ratio:
        facts.append(f'<oef:ExpenseRatioPct contextRef="c2y" unitRef="R">{second_ratio}</oef:ExpenseRatioPct>')
    return ('<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
            'xmlns:xbrldi="http://xbrl.org/2006/xbrldi" '
            'xmlns:oef="http://xbrl.sec.gov/oef/2024">' + "".join(ctxs) + "".join(facts)
            + "</xbrli:xbrl>").encode()


LABELS = b"""<link:linkbase xmlns:link="http://www.xbrl.org/2003/linkbase" xmlns:xlink="http://www.w3.org/1999/xlink">
 <link:labelLink>
  <link:loc xlink:label="loc_a" xlink:href="t-20260531.xsd#t_benchAMember"/>
  <link:label xlink:label="lab_a" xlink:role="http://www.xbrl.org/2003/role/label">Broad Based Index:23C1-S&amp;P 500 TR_</link:label>
  <link:label xlink:label="lab_a" xlink:role="http://www.xbrl.org/2003/role/terseLabel">S&amp;P 500 TR [Member]</link:label>
  <link:labelArc xlink:from="loc_a" xlink:to="lab_a"/>
 </link:labelLink>
</link:linkbase>"""


# ------------------------------------------------------------------ lecture pure


def test_parse_instance_keeps_order_axes_and_drops_duplicates():
    facts = m.parse_instance(_instance())
    assert [f["concept"] for f in facts][:4] == ["FundName", "ExpensesPaidAmt", "ExpenseRatioPct", "AvgAnnlRtrPct"]
    assert sum(f["concept"] == "ExpenseRatioPct" for f in facts) == 2  # le doublon de C1 est tombé
    assert facts[2]["members"] == {"ClassAxis": "t:C1Member"}
    with pytest.raises(m.ShapeError):
        m.parse_instance(b"<html>maintenance</html")


def test_class_reduction_serves_percent_paid_returns_and_the_attached_broad_index():
    facts = m.parse_instance(_instance())
    block = m.class_reduction(facts, "C1", m.parse_labels(LABELS), m.attach_indexes(facts))
    assert block["expense_ratio_pct"] == 0.5 and block["expenses_paid_per_10k_usd"] == 61.0
    assert block["fund_name"] == "Fonds Un" and block["period_end"] == "2026-05-31"
    assert [(r["horizon"], r["return_pct"]) for r in block["returns"]] == [("1y", 43.84), ("other", 15.0)]
    [idx] = block["broad_indexes"]
    # Le libellé court passe avant le standard, sans le suffixe de convention.
    assert idx["label"] == "S&P 500 TR" and idx["member"] == "t:benchAMember"
    assert [(r["horizon"], r["return_pct"]) for r in idx["returns"]] == [("1y", 30.0), ("other", 14.0)]
    assert block["index_unavailable_reason"] is None


def test_an_index_whose_periods_differ_is_not_attributed():
    facts = m.parse_instance(_instance(index_start="2025-07-01"))
    block = m.class_reduction(facts, "C1", None, m.attach_indexes(facts))
    assert block["broad_indexes"] == []
    assert block["index_unavailable_reason"] == "index_not_attributable"
    # Les frais et rendements de la classe restent servis.
    assert block["expense_ratio_pct"] == 0.5


def test_two_distinct_ratios_for_a_class_are_ambiguous_never_one_picked():
    facts = m.parse_instance(_instance(second_ratio="0.0070"))
    block = m.class_reduction(facts, "C2", None, m.attach_indexes(facts))
    assert block["expense_ratio_pct"] is None
    assert block["expense_ratio_unavailable_reason"] == "expense_ratio_ambiguous"
    assert m.class_reduction(facts, "C9", None, {})["unavailable_reason"] == "class_not_in_report"


def test_read_headers_names_series_instance_and_labels():
    text = ("<SERIES-ID>S000065986 ... S000074340</SERIES-ID> we-efp26371_ncsr_htm.xml "
            "tsr-20260531_lab.xml we-efp26371_ncsr.htm")
    head = m.read_headers(text, {"S000065986", "S000099999"})
    assert head == {"series": {"S000065986"}, "instance": "we-efp26371_ncsr_htm.xml",
                    "labels": "tsr-20260531_lab.xml"}
    assert m.read_headers("rien", {"S1"}) == {"series": set(), "instance": None, "labels": None}


def test_ncsr_filings_keeps_annual_forms_only_most_recent_first():
    sub = {"filings": {"recent": {
        "form": ["N-CSRS", "N-CSR", "497K", "N-CSR/A"],
        "accessionNumber": ["a1", "a2", "a3", "a4"],
        "filingDate": ["2026-10-01", "2026-02-09", "2026-03-01", "2026-04-01"]}}}
    assert [r["accession_number"] for r in m.ncsr_filings(sub)] == ["a4", "a2"]
    with pytest.raises(m.ShapeError):
        m.ncsr_filings({"filings": {"recent": {"form": ["N-CSR"]}}})


# ------------------------------------------------------------------ les vrais documents


def _phase0_facts() -> dict[str, list[dict]]:
    """Les faits figés par la Phase 0, à la forme du service (concept et axes sans préfixe)."""
    frozen = json.loads((PHASE0 / "etf-halal-frais-brut.json").read_text(encoding="utf-8"))
    return {acc: [{"concept": f["concept"].split(":")[-1], "value": f["value"], "start": f["start"],
                   "end": f["end"], "members": {k.split(":")[-1]: v for k, v in f["members"].items()}}
                  for f in inst["facts"] if f["concept"].startswith("oef:")]
            for acc, inst in frozen["instances"].items()}


def test_the_order_rule_holds_on_the_eleven_real_classes():
    facts = _phase0_facts()
    amana = facts["0000766285-26-000015"]
    attached = m.attach_indexes(amana)
    sukuk = m.class_reduction(amana, "C000160666", None, attached)  # AMAPX
    assert sukuk["expense_ratio_pct"] == 0.79
    # Seul l'indice LARGE est servi : l'additionnel « Bloomberg Custom Sukuk » écrit 0 sur
    # 5 et 10 ans, une absence que le dépôt imprime en tiret.
    assert [b["member"] for b in sukuk["broad_indexes"]] == [
        "amana:BloombergGlobalAggregateBondIndex41BroadBasedIndexMember"]
    assert sukuk["index_label_unavailable_reason"] == "no_label_in_filing"
    spfunds = facts["0001999371-26-002885"]
    spus = m.class_reduction(spfunds, "C000216395", None, m.attach_indexes(spfunds))
    assert spus["expense_ratio_pct"] == 0.45 and spus["index_unavailable_reason"] is None
    assert len(spus["broad_indexes"]) == 2  # SP Funds déclare deux indices larges


def _service_snapshot() -> dict:
    return json.loads((PHASE0 / "etf-halal-frais-service.json").read_text(encoding="utf-8"))["snapshot"]


def test_the_frozen_service_replays_the_table_of_section_4():
    p = m.build_payload(_service_snapshot(), TODAY)
    by = {f["symbol"]: f for f in p["funds"]}
    assert list(by) == ["SPUS", "HLAL", "UMMA", "AMAGX", "AMIGX", "AMANX", "AMINX",
                        "AMDWX", "AMIDX", "AMAPX", "AMIPX"]  # l'ordre des familles, jamais un tri
    assert p["funds_read"] == 11 and p["unresolved_symbols"] == []
    ratios = {s: f["expense_ratio_pct"] for s, f in by.items()}
    assert ratios == {"SPUS": 0.45, "HLAL": 0.5, "UMMA": 0.65, "AMAGX": 0.85, "AMIGX": 0.6, "AMANX": 0.98,
                      "AMINX": 0.74, "AMDWX": 1.12, "AMIDX": 0.9, "AMAPX": 0.79, "AMIPX": 0.55}
    assert by["AMDWX"]["expenses_paid_per_10k_usd"] == 142.0
    umma = by["UMMA"]
    assert [r["return_pct"] for r in umma["returns"] if r["horizon"] == "1y"] == [51.4]
    assert umma["broad_indexes"][0]["label"] == "MSCI AC WORLD INDEX ex USA Net (USD)"
    assert by["HLAL"]["broad_indexes"][0]["label"] == "S&P 500 TR"
    # Âges du §4 (C4) : 359 jours pour SPUS (exercice clos fin novembre), 177 pour les autres.
    assert by["SPUS"]["age_days"] == 359 and by["HLAL"]["age_days"] == 177
    assert {f["stale"] for f in p["funds"]} == {False}


def test_the_payload_carries_no_ranking_nor_verdict_word():
    p = m.build_payload(_service_snapshot(), TODAY)
    assert p["meaning"].endswith("not_a_ranking")
    keys = {k for f in p["funds"] for k in f}
    for word in ("best", "rank", "score", "compliant", "verdict", "recommend"):
        assert not [k for k in keys if word in k]


# ------------------------------------------------------------------ la lecture SEC


class _Cache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value


MF = {"fields": ["cik", "seriesId", "classId", "symbol"], "data": [
    [1, "S1", "C1", "SPUS"], [1, "S1", "C2", "HLAL"], [2, "S2", "C3", "UMMA"]]}
#: Trust 1 : le rapport de S1 n'est que le TROISIÈME N-CSR de l'index (deux autres séries avant).
SUBS = {
    1: {"filings": {"recent": {"form": ["N-CSR", "N-CSRS", "N-CSR", "N-CSR", "N-CSR"],
                               "accessionNumber": ["0001-26-000009", "0001-26-000008", "0001-26-000007",
                                                   "0001-26-000005", "0001-25-000001"],
                               "filingDate": ["2026-11-09", "2026-10-01", "2026-10-08", "2026-08-05",
                                              "2025-08-05"]}}},
    2: {"filings": {"recent": {"form": ["N-CSR"], "accessionNumber": ["0002-26-000001"],
                               "filingDate": ["2026-08-01"]}}},
}
HEADERS = {"0001-26-000009": "S9 a_htm.xml", "0001-26-000007": "S8 b_htm.xml",
           "0001-26-000005": "S1 t_htm.xml t-20260531_lab.xml", "0001-25-000001": "S1 old_htm.xml",
           "0002-26-000001": "S7 c_htm.xml"}


class _Edgar:
    """Sert le MF, l'index `submissions`, les en-têtes, l'instance et les étiquettes ; jamais `browse-edgar`."""

    def __init__(self):
        self.cache = _Cache()
        self.urls = []

    async def get_raw(self, url):
        self.urls.append(url)
        assert "browse-edgar" not in url  # D26 : la page qui dépassait les 15 s
        if url == m.MF_URL:
            return json.dumps(MF).encode()
        if "/submissions/" in url:
            return json.dumps(SUBS[int(url.rsplit("CIK", 1)[1].split(".")[0])]).encode()
        if url.endswith("-index-headers.html"):
            return HEADERS[url.rsplit("/", 1)[1].removesuffix("-index-headers.html")].encode()
        if url.endswith("_lab.xml"):
            return LABELS
        return _instance()


def test_read_snapshot_finds_the_report_in_its_trust_and_caches_the_reduction():
    edgar = _Edgar()
    snap = asyncio.run(m.read_snapshot(edgar))
    by = {c["symbol"]: c for c in snap["classes"]}
    assert list(by) == ["SPUS", "HLAL", "UMMA"]
    spus = by["SPUS"]
    assert spus["accession_number"] == "0001-26-000005" and spus["url"].endswith("/1/000126000005/")
    assert spus["expense_ratio_pct"] == 0.5 and spus["broad_indexes"][0]["label"] == "S&P 500 TR"
    assert by["HLAL"]["expense_ratio_pct"] == 0.65 and by["HLAL"]["broad_indexes"] == []
    # Un rapport de trust lu une fois pour ses deux classes ; le plus ancien de S1 n'est pas lu.
    assert sum(u.endswith("t_htm.xml") for u in edgar.urls) == 1
    assert not any("0001-25-000001" in u for u in edgar.urls)
    # Le semestriel n'est pas un rapport annuel : son en-tête n'est jamais lu.
    assert not any("0001-26-000008" in u for u in edgar.urls)
    # UMMA : le seul N-CSR de son trust est celui d'une autre série.
    assert by["UMMA"]["unavailable_reason"] == "no_public_ncsr" and by["UMMA"]["expense_ratio_pct"] is None
    calls = len(edgar.urls)
    asyncio.run(m.read_snapshot(edgar))
    assert len(edgar.urls) == calls  # un jour de cache : aucun appel de plus


def test_the_walk_stops_at_the_cap_and_says_no_public_ncsr():
    class _Crowded(_Edgar):
        async def get_raw(self, url):
            if url.endswith("CIK0000000001.json"):
                self.urls.append(url)
                n = m.MAX_HEADERS_PER_TRUST + 5
                return json.dumps({"filings": {"recent": {
                    "form": ["N-CSR"] * n, "accessionNumber": [f"0001-26-{i:06d}" for i in range(n)],
                    "filingDate": [f"2026-{1 + i % 12:02d}-01" for i in range(n)]}}}).encode()
            if url.endswith("-index-headers.html") and "/1/" in url:
                self.urls.append(url)
                return b"S9 a_htm.xml"
            return await super().get_raw(url)

    edgar = _Crowded()
    snap = asyncio.run(m.read_snapshot(edgar))
    assert {c["unavailable_reason"] for c in snap["classes"] if c["series_id"] == "S1"} == {"no_public_ncsr"}
    assert sum(u.endswith("-index-headers.html") and "/1/" in u for u in edgar.urls) == m.MAX_HEADERS_PER_TRUST


def test_an_unreadable_instance_drops_its_classes_only():
    class _Broken(_Edgar):
        async def get_raw(self, url):
            body = await super().get_raw(url)
            return b"<html>maintenance</html" if url.endswith("t_htm.xml") else body

    snap = asyncio.run(m.read_snapshot(_Broken()))
    reasons = {c["symbol"]: c["unavailable_reason"] for c in snap["classes"]}
    assert reasons == {"SPUS": "document_unreadable", "HLAL": "document_unreadable", "UMMA": "no_public_ncsr"}


# ------------------------------------------------------------------ la route


@pytest.fixture
def client():
    import app.main as main_module

    with TestClient(main_module.app) as test_client:
        yield test_client


def test_the_route_serves_the_block(client):
    import app.main as main_module

    edgar = _Edgar()
    edgar.close = lambda: asyncio.sleep(0)
    main_module.app.state.edgar = edgar
    r = client.get("/api/v1/portfolio/halal-etf-costs")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "sec_ncsr" and body["family"] == "halal_etf_costs"
    data = body["data"]
    assert data["returns_are_past"] is True and data["funds_read"] == 2
    spus = next(f for f in data["funds"] if f["symbol"] == "SPUS")
    assert spus["expense_ratio_pct"] == 0.5 and isinstance(spus["age_days"], int)


def test_a_silent_sec_is_503_never_costs_absent(client):
    import app.main as main_module
    from app.exceptions import SourceUnavailableError

    class _Down(_Edgar):
        async def get_raw(self, url):
            raise SourceUnavailableError("edgar", "HTTP 503")

        async def close(self):
            pass

    main_module.app.state.edgar = _Down()
    assert client.get("/api/v1/portfolio/halal-etf-costs").status_code == 503
