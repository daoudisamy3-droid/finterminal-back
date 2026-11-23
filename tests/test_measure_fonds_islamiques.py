"""La sonde de R14-0, hors réseau : résolution, choix du dépôt, lecture N-PORT, critères."""

from __future__ import annotations

from datetime import date

import pytest

from scripts import measure_fonds_islamiques as m

NPORT = b"""<?xml version="1.0"?>
<edgarSubmission xmlns="http://www.sec.gov/edgar/nport">
 <formData>
  <genInfo><seriesId>S000001</seriesId><repPdEnd>2026-09-30</repPdEnd><repPdDate>2026-09-30</repPdDate></genInfo>
  <fundInfo><netAssets>1000000.00</netAssets></fundInfo>
  <invstOrSecs>
   <invstOrSec><name>EOG Resources Inc</name><title>EOG</title><cusip>26875P101</cusip>
    <identifiers><isin value="US26875P1012"/></identifiers>
    <balance>100</balance><units>NS</units><curCd>USD</curCd><valUSD>15600.5</valUSD><pctVal>1.56</pctVal>
    <assetCat>EC</assetCat></invstOrSec>
   <invstOrSec><name>Rio Tinto plc ADR</name><title>RIO</title><cusip>767204100</cusip>
    <identifiers><other otherDesc="none" value="x"/></identifiers>
    <balance>10</balance><units>NS</units><curCd>USD</curCd><valUSD>800</valUSD><pctVal>0.08</pctVal>
    <assetCat>EC</assetCat></invstOrSec>
  </invstOrSecs>
 </formData>
</edgarSubmission>"""

ATOM = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
 <entry><content><filing-type>NPORT-P</filing-type><accession-number>0001-26-000001</accession-number>
  <filing-date>2026-05-28</filing-date></content></entry>
 <entry><content><filing-type>NPORT-P/A</filing-type><accession-number>0001-26-000009</accession-number>
  <filing-date>2026-11-20</filing-date></content></entry>
 <entry><content><filing-type>N-CSR</filing-type><accession-number>0001-26-000010</accession-number>
  <filing-date>2026-12-01</filing-date></content></entry>
</feed>"""


def test_resolution_groups_share_classes_and_names_the_unresolved():
    mf = {"fields": ["cik", "seriesId", "classId", "symbol"],
          "data": [[11, "S1", "C1", "AMAGX"], [11, "S1", "C2", "AMIGX"], [22, "S2", "C3", "SPUS"]]}
    out = m.resolve_series(mf)
    assert out["Amana"]["series"] == {"S1": {"cik": 11, "symbols": ["AMAGX", "AMIGX"]}}
    assert "AMANX" in out["Amana"]["unresolved"]
    assert out["Wahed HLAL"] == {"series": {}, "unresolved": ["HLAL"]}


def test_resolution_refuses_an_unexpected_shape():
    with pytest.raises(m.ShapeError):
        m.resolve_series({"fields": ["cik", "ticker"], "data": []})


def test_latest_filing_takes_the_most_recent_nport_only():
    assert m.latest_filing(ATOM) == {"form": "NPORT-P/A", "accession": "0001-26-000009", "filing_date": "2026-11-20"}


def test_parse_nport_reads_by_local_name():
    p = m.parse_nport(NPORT)
    assert p["series_id"] == "S000001" and p["rep_pd_end"] == "2026-09-30" and p["net_assets"] == 1_000_000.0
    assert [x["isin"] for x in p["positions"]] == ["US26875P1012", None]
    assert p["positions"][0]["pct_val"] == 1.56


def test_isin_key_falls_back_to_cusip_and_never_to_the_name():
    pos = m.parse_nport(NPORT)["positions"]
    keys = m.key_shares(pos)
    # 1 ISIN sur 2 actions : sous 95 %, mais ISIN ou CUSIP 2 sur 2
    assert keys["isin_share"] == 0.5 and keys["isin_or_cusip_share"] == 1.0 and keys["key"] == "isin_then_cusip"
    panel = m.match_panel(pos, keys["key"])
    assert panel["EOG"] == {"held": True, "via": "isin", "pct_val": 1.56, "val_usd": 15600.5, "balance": 100.0}
    assert panel["RIO"]["held"] is True and panel["RIO"]["via"] == "cusip"
    # AIXA est allemande : pas de CUSIP, donc jamais rapprochée par un autre champ
    assert panel["AIXA"] == {"held": False}
    assert m.match_panel(pos, None)["EOG"] == {"held": None, "reason": "no_identifier_key"}


def _frozen(series_id="S000001", end_ok=True):
    parsed = m.parse_nport(NPORT if end_ok else NPORT.replace(b"2026-09-30", b"2026-03-31"))
    parsed["series_id"] = series_id
    one = {"series": {"S000001": {"cik": 1, "symbols": ["X"], "filing": {"form": "NPORT-P", "filing_date": "2026-11-20"},
                                  "document": {"bytes": 1000, "seconds": 0.5, "parsed": parsed}}}, "unresolved": []}
    return {"read_at": "2026-11-21", "families": {f: one for f in m.FAMILIES}}


def test_criteria_on_a_clean_reading():
    r = m.measure(_frozen(), date(2026, 11, 21))
    assert (r["C1"], r["C2"], r["C3"], r["C4"]) == ("passe", "passe", "passe", "passe")
    row = r["families"]["SP Funds"]["series"][0]
    assert row["age_days"] == 52 and row["filing_lag_days"] == 51
    assert r["C5"] == {"bytes": 4000, "seconds": 2.0, "decision": "request_time"}


def test_a_document_of_another_series_is_refused_and_serves_no_presence():
    r = m.measure(_frozen(series_id="S999"), date(2026, 11, 21))
    assert r["C2"] == "refuse" and r["families"]["Amana"]["series"][0]["panel"] is None


def test_an_old_report_is_named_stale():
    r = m.measure(_frozen(end_ok=False), date(2026, 11, 21))
    assert r["C4"] == "tombe" and r["families"]["Amana"]["series"][0]["stale"] is True


def test_age_is_read_on_the_report_date_not_on_the_fiscal_year_end():
    # Mesuré le 2026-11-23 : HLAL dépose le 2026-10-21 un rapport au 2026-08-31 (`repPdDate`)
    # dont `repPdEnd` est la fin d'EXERCICE, 2027-05-31 ; lu sur `repPdEnd`, l'âge sortait à -189 j.
    frozen = _frozen()
    for rec in frozen["families"].values():
        for s in rec["series"].values():
            s["document"]["parsed"].update(rep_pd_end="2027-05-31", rep_pd_date="2026-08-31")
            s["filing"]["filing_date"] = "2026-10-21"
    r = m.measure(frozen, date(2026, 11, 23))
    row = r["families"]["Wahed HLAL"]["series"][0]
    assert row["rep_pd_date"] == "2026-08-31" and row["fiscal_year_end"] == "2027-05-31"
    assert row["age_days"] == 84 and row["filing_lag_days"] == 51 and row["stale"] is False


def test_a_series_without_equities_is_out_of_c3_scope_and_serves_no_presence():
    # Mesuré le 2026-11-23 : Amana Participation (S000050991) ne porte que 104 sukuk (`DBT`).
    frozen = _frozen()
    sukuk = {"series_id": "S000002", "rep_pd_end": "2027-05-31", "rep_pd_date": "2026-09-30", "net_assets": 1.0,
             "positions": [{"name": "EI SUKUK", "title": None, "cusip": None, "isin": "XS3030374030", "ticker": None,
                            "balance": 1.0, "units": "PA", "cur": "USD", "val_usd": 1.0, "pct_val": 1.0,
                            "asset_cat": "DBT"}]}
    frozen["families"]["Amana"] = {"unresolved": [], "series": dict(frozen["families"]["Amana"]["series"], S000002={
        "cik": 1, "symbols": ["AMAPX"], "filing": {"form": "NPORT-P", "filing_date": "2026-11-20"},
        "document": {"bytes": 10, "seconds": 0.1, "parsed": sukuk}})}
    r = m.measure(frozen, date(2026, 11, 21))
    assert r["C3"] == "passe" and r["C3_out_of_scope"] == ["S000002"]
    row = r["families"]["Amana"]["series"][1]
    assert row["panel"]["EOG"] == {"held": None, "reason": "no_equities"}


def test_without_agent_or_frozen_reading_the_probe_exits_3(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--fetch"]) == 3
    assert m.main([]) == 3
    assert not (tmp_path / "absent.json").exists()
