"""Sonde de la Phase 0 de R12 (`docs/phase0/auditeur.md`).

Le fichier figé n'existe pas encore : la lecture de la SEC se lance sur le
poste de Daoudi. Ces tests épinglent la mesure sur des rapports synthétiques,
le rejeu d'`AuditorInfo` sur le vrai code d'edgartools, et le refus franc
(code 3) quand la SEC ne peut pas être lue.
"""

from types import SimpleNamespace

from scripts import measure_auditeur as m


def _fact(element, value, ctx="c0"):
    return {"element": element, "value": value, "context": ctx, "period": "2025-12-31"}


def _report(date, name="KPMG LLP", firm="185", loc="Houston, Texas", icfr="true", seconds=3.0):
    facts = []
    for el, v in ((m.NAME, name), (m.FIRM_ID, firm), (m.LOCATION, loc), (m.ICFR, icfr)):
        if v is not None:
            facts.append(_fact(el, v))
    return {"form": "10-K", "filing_date": date, "accession": f"a-{date}", "period": date,
            "xbrl": True, "seconds": seconds, "facts": facts}


def _issuer(*reports, role="table", cik=1):
    return [{"cik": cik, "role": role, "amended_not_read": 0, "reports": list(reports)}]


def test_hard_timeout_is_the_services():
    from app.services.edgar import OWNERSHIP_HARD_TIMEOUT_SECONDS

    assert m.C5_MAX_S == OWNERSHIP_HARD_TIMEOUT_SECONDS == 18.0


def test_local_name_accepts_both_separators_and_only_dei():
    assert m._local("dei:AuditorName") == "AuditorName"
    assert m._local("dei_IcfrAuditorAttestationFlag") == "IcfrAuditorAttestationFlag"
    assert m._local("us-gaap_Revenues") == ""


def test_replay_matches_edgartools_extract_auditor_info():
    # Le rejeu est comparé au VRAI code d'edgartools sur la même entrée.
    from edgar.company_reports.auditor import extract_auditor_info

    rep = _report("2026-02-24", firm="x12", loc=None, icfr=None)

    class _Xbrl:
        def _find_facts_for_element(self, element):
            local = element.split("_", 1)[1]
            return {f["context"]: {"fact": SimpleNamespace(value=f["value"])}
                    for f in rep["facts"] if f["element"] == local}

    real = extract_auditor_info(_Xbrl())
    assert m.auditor_info_replay(rep) == {
        "name": real.name, "location": real.location, "firm_id": real.firm_id,
        "icfr_attestation": real.icfr_attestation}
    # Les trois absences deviennent des valeurs chez edgartools.
    assert (real.location, real.firm_id, real.icfr_attestation) == ("", 0, False)
    assert m.fabricated(rep) == ["icfr_attestation=False", "firm_id=0", 'location=""']


def test_a_filed_false_is_not_fabricated():
    # Le non-accéléré qui DÉPOSE « false » : une vraie valeur, pas un défaut.
    assert m.fabricated(_report("2026-03-11", icfr="false")) == []


def test_no_name_means_no_block_and_nothing_fabricated():
    assert m.auditor_info_replay(_report("2026-02-24", name=None)) is None
    assert m.fabricated(_report("2026-02-24", name=None, icfr=None)) == []


def test_select_reports_keeps_three_originals_and_counts_amendments():
    rows = [{"form": "10-K", "filing_date": d} for d in
            ("2022-02-20", "2023-02-20", "2024-02-20", "2025-02-20", "2026-12-01")]
    rows.append({"form": "10-K/A", "filing_date": "2025-04-30"})
    picked, amended = m.select_reports(rows)
    # 2026-12-01 est après la date de coupe du protocole.
    assert [r["filing_date"] for r in picked] == ["2025-02-20", "2024-02-20", "2023-02-20"]
    assert amended == 1


def test_declaring_cik_is_read_when_the_table_cik_has_no_annual():
    per_cik = [{"cik": 2119322, "role": "table", "amended_not_read": 0, "reports": []},
               {"cik": 1438231, "role": "declaring", "amended_not_read": 1,
                "reports": [_report("2026-03-11", icfr="false")]}]
    out = m.measure_issuer(per_cik)
    assert out["cik_read"] == {"cik": 1438231, "role": "declaring"}
    assert out["latest"]["values"][m.ICFR] == ["false"]


def test_plural_values_and_spelling_variation_are_counted_apart():
    joint = _report("2026-02-20")
    joint["facts"].append(_fact(m.NAME, "PricewaterhouseCoopers LLP", "c1"))
    out = m.measure_issuer(_issuer(joint, _report("2025-02-20", name="KPMG, LLP")))
    assert out["plural"] == [{"filing_date": "2026-02-20", "elements": [m.NAME]}]
    assert out["stability"]["name_changes"] is True
    # Même identifiant de cabinet, deux écritures : compté à part.
    assert out["stability"]["firm_id_changes"] is False


def test_verdict_on_a_panel():
    issuers = {s: _issuer(_report("2026-02-20")) for s in m.PANEL}
    issuers["RS"] = _issuer(_report("2026-02-20", icfr=None, seconds=30.0))
    issuers["KEX"] = [{"cik": 56047, "role": "table", "error": "HTTPError: 403"}]
    out = m.measure({"edgartools": "5.49.0", "filed_by": m.FILED_BY, "issuers": issuers})
    p, v = out["panel"], out["verdict"]
    assert p["latest_covered"][m.ICFR] == 9 and p["latest_missing"][m.ICFR] == ["RS", "KEX"]
    assert v["C1_passes"] is False
    assert v["C2_auditor_info_fabricates"] is True
    assert p["fabricated"] == [{"symbol": "RS", "filing_date": "2026-02-20",
                                "fields": ["icfr_attestation=False"]}]
    assert v["C5_synchronous"] is False  # 30 s > 18 s


def test_fetch_without_agent_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    assert m.main(["--fetch", "--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "brut.json").exists()
    assert not (tmp_path / "out.json").exists()


def test_fetch_when_sec_refuses_exits_3(monkeypatch, tmp_path):
    import edgar

    def _refused(cik):
        raise RuntimeError("403 Forbidden")

    monkeypatch.setattr(edgar, "set_identity", lambda agent: None)
    monkeypatch.setattr(m, "_list_filings", _refused)
    assert m.fetch("x") == (3, None)


def test_measure_without_frozen_file_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3
