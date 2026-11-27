"""R14-1 — présence d'un titre dans les fonds islamiques US, lue sur leur N-PORT.

Hors réseau. Le gel de la Phase 0 (`docs/phase0/fonds-islamiques-brut.json`,
lu le 2026-11-23) rejoue le tableau du §4 : c'est lui qui dit que la route sert
ce que la mesure a vu.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services import islamic_funds as m

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "fonds-islamiques-brut.json"
TODAY = date(2026, 11, 23)

NPORT = b"""<?xml version="1.0"?>
<edgarSubmission xmlns="http://www.sec.gov/edgar/nport">
 <formData>
  <genInfo><seriesId>S000065986</seriesId><repPdEnd>2027-05-31</repPdEnd><repPdDate>2026-08-31</repPdDate></genInfo>
  <fundInfo><netAssets>1000000.5</netAssets></fundInfo>
  <invstOrSecs>
   <invstOrSec><name>EOG Resources</name><cusip>26875P101</cusip>
    <identifiers><isin value="US26875P1012"/><ticker value="EOG"/></identifiers>
    <balance>100</balance><units>NS</units><curCd>USD</curCd><valUSD>14860</valUSD><pctVal>0.1966</pctVal>
    <assetCat>EC</assetCat></invstOrSec>
   <invstOrSec><name>Sans ISIN</name><cusip>000000000</cusip><identifiers><ticker value="ZZZ"/></identifiers>
    <balance>1</balance><units>NS</units><valUSD>1</valUSD><pctVal>0.01</pctVal><assetCat>EC</assetCat></invstOrSec>
   <invstOrSec><name>Sukuk</name><identifiers><isin value="XS0000000001"/></identifiers>
    <balance>1</balance><units>PA</units><valUSD>1</valUSD><pctVal>0.5</pctVal><assetCat>DBT</assetCat></invstOrSec>
  </invstOrSecs>
 </formData>
</edgarSubmission>"""

def _nport(series_id: str) -> bytes:
    return NPORT.replace(b"S000065986", series_id.encode())


def _search(cik, *rows, total=None) -> dict:
    """Une page `efts.sec.gov` : (forme, accession, date de dépôt), dans l'ordre donné."""
    hits = [{"_id": f"{a}:primary_doc.xml",
             "_source": {"form": f, "adsh": a, "file_date": d, "ciks": [f"{cik:010d}"]}}
            for f, a, d in rows]
    return {"hits": {"total": {"value": len(hits) if total is None else total}, "hits": hits}}


#: HLAL a un amendement plus récent que son dépôt d'origine ; la page n'est pas
#: triée par date (efts trie par pertinence). AMAGX : aucun dépôt trouvé.
SEARCHES = {
    "S000067283": _search(1, ("NPORT-P", "0001-26-000005", "2026-10-25")),
    "S000065986": _search(2, ("NPORT-P", "0002-26-000001", "2026-07-20"),
                          ("NPORT-P/A", "0002-26-000009", "2026-10-21")),
    "S000074340": _search(2, ("NPORT-P", "0002-26-000008", "2026-10-20")),
    "S000022508": _search(3),
}
#: La série que porte chaque document, par accession sans tirets.
DOCS = {"000126000005": "S000067283", "000226000001": "S000065986", "000226000009": "S000065986",
        "000226000008": "S000074340"}

MF = {"fields": ["cik", "seriesId", "classId", "symbol"], "data": [
    [1, "S000067283", "C1", "SPUS"], [2, "S000065986", "C2", "HLAL"], [2, "S000074340", "C3", "UMMA"],
    [3, "S000022508", "C4", "AMAGX"], [3, "S000022508", "C5", "AMIGX"],
]}


# ------------------------------------------------------------------ lecture pure


def test_reduce_nport_keeps_equities_by_isin_and_counts_those_without():
    r = m.reduce_nport(NPORT)
    assert r["series_id"] == "S000065986"
    # La date du rapport est `repPdDate` ; `repPdEnd` est la fin d'exercice.
    assert r["report_date"] == "2026-08-31"
    assert r["fiscal_year_end"] == "2027-05-31"
    assert r["equities"] == 2  # l'action sans ISIN compte, le sukuk non
    assert set(r["holdings"]) == {"US26875P1012"}
    assert r["holdings"]["US26875P1012"]["percent_of_net_assets"] == pytest.approx(0.1966)


def test_reduce_nport_refuses_a_document_without_header():
    with pytest.raises(m.ShapeError):
        m.reduce_nport(b"<x><invstOrSecs/></x>")
    with pytest.raises(m.ShapeError):
        m.reduce_nport(b"pas du xml")


def test_latest_filing_takes_the_most_recent_nport_of_the_trust():
    assert m.latest_filing(SEARCHES["S000065986"], 2) == {
        "form": "NPORT-P/A", "accession_number": "0002-26-000009", "filing_date": "2026-10-21"}
    assert m.latest_filing(SEARCHES["S000022508"], 3) is None
    # Un autre déclarant qui cite la série n'est pas son dépôt.
    assert m.latest_filing(SEARCHES["S000065986"], 9) is None
    # Plus de dépôts que la page n'en montre : le plus récent n'est pas sûr.
    with pytest.raises(m.ShapeError):
        m.latest_filing(_search(2, ("NPORT-P", "0002-26-000001", "2026-07-20"), total=101), 2)
    with pytest.raises(m.ShapeError):
        m.latest_filing({"message": "Internal server error"}, 2)


def test_resolve_series_groups_share_classes_and_names_the_unresolved():
    series, unresolved = m.resolve_series(MF)
    assert series["S000022508"]["symbols"] == ["AMAGX", "AMIGX"]
    assert series["S000065986"]["family"] == "Wahed"
    # Jamais remplacés de mémoire : sortis tels quels.
    assert unresolved == ["AMANX", "AMINX", "AMDWX", "AMIDX", "AMAPX", "AMIPX"]
    with pytest.raises(m.ShapeError):
        m.resolve_series({"fields": ["cik"], "data": []})


# ------------------------------------------------------------------ l'ISIN


def test_choose_isin_prefers_fmp_falls_back_on_the_portfolio_and_refuses_a_conflict():
    assert m.choose_isin("US26875P1012", {"US26875P1012"}) == ("US26875P1012", "fmp_profile", None)
    # AIXA.DE : yfinance ne porte aucun ISIN, seule la saisie le donne.
    assert m.choose_isin(None, {"DE000A0WMPJ6"}) == ("DE000A0WMPJ6", "portfolio_entry", None)
    assert m.choose_isin("US26875P1012", {"US7672041008"}) == (None, None, "isin_conflict")
    assert m.choose_isin(None, {"US26875P1012", "US7672041008"}) == (None, None, "isin_conflict")
    assert m.choose_isin(None, set()) == (None, None, "isin_unknown")
    # Clé de contrôle fausse (deux chiffres intervertis) : ignorée, jamais rapprochée.
    assert m.choose_isin("US26875P1021", set()) == (None, None, "isin_unknown")


# ------------------------------------------------------------------ le bloc servi


def _snapshot_from_frozen() -> dict:
    """Le résultat réduit, reconstruit depuis le gel de la Phase 0."""
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    rows = []
    for family, rec in frozen["families"].items():
        for ser, s in rec["series"].items():
            p = s["document"]["parsed"]
            eq = [x for x in p["positions"] if x["asset_cat"] == "EC"]
            rows.append({
                "family": family, "series_id": ser, "fund_symbols": s["symbols"],
                "form": s["filing"]["form"], "filing_date": s["filing"]["filing_date"],
                "accession_number": s["filing"]["accession"], "url": None,
                "report_date": p["rep_pd_date"], "fiscal_year_end": p["rep_pd_end"],
                "net_assets_usd": p["net_assets"], "equities": len(eq),
                "holdings": {x["isin"]: {"percent_of_net_assets": x["pct_val"], "value_usd": x["val_usd"],
                                         "balance": x["balance"], "units": x["units"]}
                             for x in eq if x["isin"]},
                "unavailable_reason": None,
            })
    return {"series": rows, "unresolved_symbols": []}


def _held(payload: dict) -> dict:
    return {f["fund_symbols"][0]: f["held"] for f in payload["funds"]}


def test_the_frozen_phase0_replays_the_table_of_section_4():
    snap = _snapshot_from_frozen()
    eog = m.build_payload("EOG", "US26875P1012", "fmp_profile", None, snap, TODAY)
    assert _held(eog) == {"SPUS": True, "HLAL": True, "UMMA": False, "AMAGX": False,
                          "AMANX": False, "AMDWX": False, "AMAPX": None}
    assert eog["funds_answered"] == 6 and eog["funds_holding"] == 2
    rio = m.build_payload("RIO", "US7672041008", "fmp_profile", None, snap, TODAY)
    amdwx = next(f for f in rio["funds"] if f["fund_symbols"][0] == "AMDWX")
    assert amdwx["held"] is True
    assert amdwx["percent_of_net_assets"] == pytest.approx(3.69, abs=0.005)
    crwd = m.build_payload("CRWD", "US22788C1053", "fmp_profile", None, snap, TODAY)
    assert crwd["funds_holding"] == 1
    for sym, isin in (("NVO", "US6701002056"), ("AIXA.DE", "DE000A0WMPJ6"), ("VOXR", "CA92919F1036")):
        p = m.build_payload(sym, isin, "portfolio_entry", None, snap, TODAY)
        assert p["funds_holding"] == 0 and p["funds_answered"] == 6


def test_a_sukuk_fund_is_null_never_not_held_and_age_reads_the_report_date():
    snap = _snapshot_from_frozen()
    p = m.build_payload("EOG", "US26875P1012", "fmp_profile", None, snap, TODAY)
    sukuk = next(f for f in p["funds"] if f["fund_symbols"][0] == "AMAPX")
    assert sukuk["held"] is None and sukuk["held_unavailable_reason"] == "no_equities"
    hlal = next(f for f in p["funds"] if f["fund_symbols"][0] == "HLAL")
    assert hlal["report_date"] == "2026-08-31" and hlal["fiscal_year_end"] == "2027-05-31"
    assert hlal["age_days"] == 84 and hlal["stale"] is False


def test_without_a_safe_isin_every_fund_is_null_with_the_reason_never_false():
    snap = _snapshot_from_frozen()
    p = m.build_payload("ZZZ", None, None, "isin_unknown", snap, TODAY)
    assert {f["held"] for f in p["funds"]} == {None}
    assert {f["held_unavailable_reason"] for f in p["funds"]} == {"isin_unknown", "no_equities"}
    assert p["isin_unavailable_reason"] == "isin_unknown"
    assert p["funds_answered"] == 0 and p["funds_holding"] == 0


def test_the_payload_carries_no_verdict_word():
    snap = _snapshot_from_frozen()
    text = json.dumps(m.build_payload("EOG", "US26875P1012", "fmp_profile", None, snap, TODAY)).lower()
    for word in ("compliant", "conforme", "halal", "haram", "verdict\":"):
        assert word not in text


# ------------------------------------------------------------------ la lecture SEC


class _Cache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value


class _Edgar:
    """Sert le MF, la recherche de chaque série et les N-PORT ; jamais `browse-edgar`."""

    def __init__(self):
        self.cache = _Cache()
        self.urls = []

    async def get_raw(self, url):
        self.urls.append(url)
        assert "browse-edgar" not in url  # D26 : la page qui dépassait les 15 s
        if url == m.MF_URL:
            return json.dumps(MF).encode()
        if "efts.sec.gov" in url:
            return json.dumps(SEARCHES[url.split("%22")[1]]).encode()
        return _nport(DOCS[url.split("/")[-2]])


def test_read_snapshot_reads_each_series_by_its_own_search_and_caches_the_reduction():
    edgar = _Edgar()
    snap = asyncio.run(m.read_snapshot(edgar))
    by_ser = {r["series_id"]: r for r in snap["series"]}
    # L'ordre servi reste celui des familles.
    assert list(by_ser) == ["S000067283", "S000065986", "S000074340", "S000022508"]
    hlal = by_ser["S000065986"]
    assert hlal["unavailable_reason"] is None
    assert (hlal["form"], hlal["accession_number"]) == ("NPORT-P/A", "0002-26-000009")
    assert hlal["url"].endswith("/2/000226000009/")
    assert "US26875P1012" in hlal["holdings"]
    assert by_ser["S000074340"]["accession_number"] == "0002-26-000008"
    # Aucun dépôt trouvé -> « aucun rapport public », pas « non détenu ».
    assert by_ser["S000022508"]["unavailable_reason"] == "no_public_nport"
    assert by_ser["S000022508"]["holdings"] == {}
    # D48 : MF, quatre recherches, trois documents ; aucun N-PORT d'une autre série.
    assert len(edgar.urls) == 8
    asyncio.run(m.read_snapshot(edgar))
    assert len(edgar.urls) == 8  # un jour de cache : aucun appel de plus


@pytest.mark.parametrize("body", [b"<html>maintenance</html", _nport("S000099999")])
def test_an_unreadable_or_foreign_document_drops_its_series_only(body):
    class _Broken(_Edgar):
        async def get_raw(self, url):
            served = await super().get_raw(url)
            return body if "000226000009" in url else served

    edgar = _Broken()
    snap = asyncio.run(m.read_snapshot(edgar))
    reasons = {r["series_id"]: r["unavailable_reason"] for r in snap["series"]}
    assert reasons["S000065986"] == "document_unreadable"
    assert reasons["S000074340"] is None and reasons["S000067283"] is None
    # Le dépôt plus ancien de HLAL ne remplace pas le dernier.
    assert not any("000226000001" in u for u in edgar.urls)


# ------------------------------------------------------------------ la route


@pytest.fixture
def client():
    import app.main as main_module

    with TestClient(main_module.app) as test_client:
        yield test_client


class _Fmp:
    def __init__(self, isin):
        self.isin = isin

    async def get_profile(self, symbol):
        if self.isin is None:
            raise RuntimeError("hors couverture FMP")
        return [{"symbol": symbol, "isin": self.isin}]

    async def close(self):
        pass


def test_the_route_serves_the_block_with_the_fmp_isin(client):
    import app.main as main_module

    edgar = _Edgar()
    edgar.close = lambda: asyncio.sleep(0)
    main_module.app.state.edgar = edgar
    main_module.app.state.fmp = _Fmp("US26875P1012")
    r = client.get("/api/v1/ticker/eog/islamic-funds")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "sec_nport" and body["family"] == "islamic_funds" and body["symbol"] == "EOG"
    data = body["data"]
    assert data["isin"] == "US26875P1012" and data["isin_source"] == "fmp_profile"
    hlal = next(f for f in data["funds"] if f["series_id"] == "S000065986")
    assert hlal["held"] is True and hlal["percent_of_net_assets"] == pytest.approx(0.1966)


def test_the_route_says_when_the_portfolio_could_not_be_read(client):
    import app.main as main_module

    edgar = _Edgar()
    edgar.close = lambda: asyncio.sleep(0)
    main_module.app.state.edgar = edgar
    main_module.app.state.fmp = _Fmp(None)
    data = client.get("/api/v1/ticker/AIXA.DE/islamic-funds").json()["data"]
    # Tests : aucune base. « Je n'ai pas pu regarder » n'est pas « aucun ISIN ».
    assert data["isin"] is None
    assert data["isin_unavailable_reason"] == "portfolio_store_unreachable"


def test_a_silent_sec_is_503_never_not_held(client):
    import app.main as main_module
    from app.exceptions import SourceUnavailableError

    class _Down(_Edgar):
        async def get_raw(self, url):
            raise SourceUnavailableError("edgar", "HTTP 403")

        async def close(self):
            pass

    main_module.app.state.edgar = _Down()
    main_module.app.state.fmp = _Fmp("US26875P1012")
    r = client.get("/api/v1/ticker/EOG/islamic-funds")
    assert r.status_code == 503
