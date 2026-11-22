"""Sonde de la Phase 0 de la dette D14 (`docs/phase0/dividende-rs.md`).

Ces tests épinglent les six verdicts sur des companyfacts synthétiques, la
chaîne lue dans l'application, la lecture des instances 10-K du §7, et le refus
franc (code 3) quand la SEC ne peut pas être lue.
"""

from scripts import measure_dividende_rs as m


def _row(year, val, form="10-K", days=365, filed=None):
    start = f"{year}-01-01"
    end = f"{year}-12-31" if days == 365 else f"{year}-03-31"
    return {"start": start, "end": end, "val": val, "form": form,
            "filed": filed or f"{year + 1}-02-26", "fy": year + 1}


def _facts(**tags):
    return {"entityName": "RELIANCE, INC.", "facts": {"us-gaap": {
        tag: {"label": tag, "description": "", "units": {"USD": rows}}
        for tag, rows in tags.items()}}}


def _served_chain():
    return [_row(2013, 96_900_000), _row(2014, 108_700_000)]


def _verdict(facts):
    return m.measure(m.freeze(facts))


def test_chain_is_read_from_the_application():
    assert m.chain_tags() == ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock",
                              "PaymentsOfOrdinaryDividends")


def test_only_dividend_concepts_are_frozen():
    facts = _facts(PaymentsOfDividends=_served_chain(),
                   NetIncomeLoss=[_row(2020, 1.0)])
    frozen = m.freeze(facts)
    assert [c["tag"] for c in frozen["concepts"]] == ["PaymentsOfDividends"]


def test_new_payments_tag_that_chains_on_the_served_years_is_added():
    new = [_row(y, 108_700_000 if y == 2014 else 150_000_000.0 + y) for y in range(2014, 2026)]
    r = _verdict(_facts(PaymentsOfDividends=_served_chain(),
                        PaymentsOfDividendsAndDividendEquivalents=new))
    assert r["verdict"] == "add_tag"
    assert r["tag_to_add"] == "PaymentsOfDividendsAndDividendEquivalents"


def test_candidate_off_by_more_than_half_a_percent_does_not_chain():
    new = [_row(y, 110_000_000 if y == 2014 else 150_000_000.0) for y in range(2014, 2026)]
    r = _verdict(_facts(PaymentsOfDividends=_served_chain(), PaymentsOfDividendsX=new))
    assert r["verdict"] == "candidate_does_not_chain"
    assert r["tag_to_add"] is None


def test_without_common_year_the_candidate_is_checked_against_the_declared_dividend():
    paid = [_row(y, 150_000_000.0) for y in m.WINDOW]
    declared = [_row(y, 152_000_000.0) for y in m.WINDOW]  # 1,3 % : un trimestre décalé
    r = _verdict(_facts(PaymentsOfDividends=_served_chain(), PaymentsOfDividendsX=paid,
                        DividendsCommonStockCash=declared))
    assert r["candidates"][0]["k2"]["basis"] == "declared_dividend"
    assert r["verdict"] == "add_tag"


def test_too_few_window_years_is_not_a_candidate():
    paid = [_row(y, 1.0) for y in range(2015, 2023)]  # 8 sur 11
    r = _verdict(_facts(PaymentsOfDividends=_served_chain(), PaymentsOfDividendsX=paid))
    assert r["candidates"] == []
    assert r["verdict"] == "none"


def test_a_declared_dividend_is_never_substituted():
    declared = [_row(y, 150_000_000.0) for y in m.WINDOW]
    r = _verdict(_facts(PaymentsOfDividends=_served_chain(), DividendsCommonStockCash=declared))
    assert r["verdict"] == "declared_only"
    assert r["tag_to_add"] is None


def test_chain_already_serving_the_window_changes_the_nature_of_the_debt():
    rows = _served_chain() + [_row(2016, 120_000_000)]
    r = _verdict(_facts(PaymentsOfDividendsCommonStock=rows))
    assert r["verdict"] == "chain_already_covers"


def test_chain_rows_after_2014_that_no_annual_filter_keeps_point_at_the_filter():
    rows = _served_chain() + [_row(2016, 30_000_000, form="10-Q", days=90)]
    r = _verdict(_facts(PaymentsOfDividends=rows))
    assert r["chain_raw_rows_2015_plus"] == 1
    assert r["verdict"] == "chain_rows_filtered_out"


def test_fetch_without_contact_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    assert m.main(["--fetch", "--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "brut.json").exists()
    assert not (tmp_path / "out.json").exists()


def test_replay_without_frozen_file_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3


_INSTANCE = """<xbrl>
<xbrli:context id="FY25"><xbrli:entity/><xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="FY25_RE"><xbrli:entity><xbrli:segment><xbrldi:explicitMember>us-gaap:RetainedEarningsMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity><xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="Q4"><xbrli:entity/><xbrli:period><xbrli:startDate>2025-10-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents contextRef="FY25" unitRef="USD" decimals="-5">253700000</rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents>
<rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents contextRef="Q4" unitRef="USD" decimals="-5">64000000</rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents>
<us-gaap:DividendsCommonStockCash contextRef="FY25_RE" unitRef="USD" decimals="-5">254000000</us-gaap:DividendsCommonStockCash>
<us-gaap:NetIncomeLoss contextRef="FY25" unitRef="USD">1</us-gaap:NetIncomeLoss>
</xbrl>"""


def test_instance_keeps_only_annual_undimensioned_dividend_facts():
    tags = m.instance_dividends(_INSTANCE)
    assert set(tags) == {"rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents",
                         "us-gaap:DividendsCommonStockCash"}
    ext = tags["rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents"]
    assert ext == {"facts": 2, "annual": {"2025-12-31": 253_700_000.0}}
    # Le déclaré n'existe qu'avec une dimension : compté, jamais servi comme annuel.
    assert tags["us-gaap:DividendsCommonStockCash"] == {"facts": 1, "annual": {}}


def test_fetch_10k_without_contact_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    monkeypatch.setattr(m, "FROZEN_10K", tmp_path / "10k.json")
    assert m.main(["--fetch-10k"]) == 3
    assert not (tmp_path / "10k.json").exists()


def test_fetch_10k_refusal_exits_3(monkeypatch):
    import httpx

    class _Resp:
        status_code = 403

    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Resp())
    assert m.fetch_10k("contact") == (3, None)


def test_sec_refusal_exits_3(monkeypatch):
    import httpx

    class _Resp:
        status_code = 403

    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Resp())
    assert m.fetch("contact") == (3, None)
