"""Sonde de la Phase 0 de R18 (`docs/phase0/resultats-guidance.md`).

Ces tests épinglent les relevés texte et la règle de confirmation sur des
documents synthétiques, le panel sur le figé réel de 13-1, le verdict du §5
sur le figé réel de R18-0, et le refus franc (code 3) sans contact SEC.
"""

import json

from scripts import measure_resultats_guidance as m


def _table(stype, title=None, columns=("2026", "2025"), labels=("Revenue",), nbytes=1_000):
    return {"raw_index": 0, "statement_type": stype, "title": title, "shape": [len(labels), len(columns)],
            "columns": list(columns), "labels": list(labels), "numeric_share": 1.0, "bytes": nbytes}


def _rec(date, tables=(), guidance_lines=(), sentences=0, recon_lines=(), symbol="EOG"):
    ex = {"document": "ex99.htm", "document_type": "EX-99.1", "description": "PRESS RELEASE",
          "tables": list(tables),
          "guidance_headings": [{"line": g, "after": ""} for g in guidance_lines],
          "forward_sentences_n": sentences, "forward_sentences": ["x"] * min(sentences, 8),
          "reconciliation_headings": list(recon_lines), "non_gaap_mentions": len(recon_lines)}
    return {"symbol": symbol, "form": "8-K", "filingDate": date, "accessionNumber": f"a-{date}",
            "chosen": "ex99.htm", "exhibits": [ex]}


def test_payload_limit_is_the_servers():
    from app.mcp_server import PAYLOAD_LIMIT_BYTES

    assert m.PAYLOAD_LIMIT_BYTES == PAYLOAD_LIMIT_BYTES == 204_800


def test_text_markers_skip_boilerplate_and_normalize_dashes():
    t = ("Full Year 2026 Outlook\nWe expect revenue of $90 million.\n"
         "This release contains forward-looking statements, and we expect 10% growth.\n"
         "Reconciliation of GAAP to Non‑GAAP Net Income\n"
         "Guidance regarding forward-looking statements\n")
    r = m.text_markers(t)
    assert [h["line"] for h in r["guidance_headings"]] == ["Full Year 2026 Outlook"]
    assert r["forward_sentences_n"] == 1
    assert r["reconciliation_headings"] == ["Reconciliation of GAAP to Non-GAAP Net Income"]
    assert r["non_gaap_mentions"] == 1


def test_text_markers_need_a_quantity():
    r = m.text_markers("We expect strong demand next year.\n")
    assert r["forward_sentences_n"] == 0 and r["guidance_headings"] == []


def test_confirmation_rule():
    assert m.confirmed(_table("guidance", title="2027 Outlook"), 2026)
    assert m.confirmed(_table("guidance", columns=("2027",)), 2026)
    # le mot-clé « first quarter » suffit à edgartools, pas à la confirmation
    assert not m.confirmed(_table("guidance", columns=("2026", "2025"), labels=("First quarter",)), 2026)
    assert m.confirmed(_table("gaap_reconciliation", labels=("Adjusted net income",)), 2026)
    assert not m.confirmed(_table("eps_reconciliation", labels=("Diluted EPS",)), 2026)
    assert not m.confirmed(_table("income_statement", title="Outlook"), 2026)


def test_verdict_by_symbol():
    g = _table("guidance", title="Outlook")
    rc = _table("gaap_reconciliation", labels=("Non-GAAP net income",))
    recs = [_rec(f"2026-0{i}-01", tables=[g, rc], guidance_lines=["Outlook"], recon_lines=["Reconciliation of non-GAAP"])
            for i in range(1, 5)]
    out = m.measure_symbol(recs)
    assert out["KG"] == "edgartools_table" and out["KN"] == "edgartools_table"
    # guidance en prose sous un titre, sans table : l'extrait du texte
    recs = [_rec(f"2026-0{i}-01", guidance_lines=["Business Outlook"], sentences=2) for i in range(1, 5)]
    out = m.measure_symbol(recs)
    assert out["KG"] == "text_section" and out["KN"] == "null_no_reconciliation_in_release"
    assert out["disagreements"]["guidance"][0]["text"] is True
    # prose sans titre : ni table ni section, null nommé
    recs = [_rec(f"2026-0{i}-01", sentences=1) for i in range(1, 5)]
    assert m.measure_symbol(recs)["KG"] == "null_not_located"
    # moins de la moitié des communiqués : pas de guidance chiffrée
    recs = [_rec("2026-01-01", sentences=1)] + [_rec(f"2026-0{i}-01") for i in range(2, 5)]
    assert m.measure_symbol(recs)["KG"] == "null_no_guidance_in_release"


def test_unconfirmed_tables_are_named():
    bad = _table("guidance", labels=("First quarter",))
    out = m.measure_symbol([_rec("2026-03-01", tables=[bad])])
    assert out["tables_classified"] == {"guidance": 1, "guidance_confirmed": 0, "recon": 0, "recon_confirmed": 0}
    assert out["unconfirmed"][0]["labels"] == ["First quarter"]


def test_panel_is_the_57_releases_of_13_1():
    src = json.loads(m.SOURCE.read_text(encoding="utf-8"))
    docs = m.panel(src)
    assert len(docs) == 57
    assert {s: sum(d["symbol"] == s for d in docs) for s in m.PANEL} == {
        "EOG": 8, "TMDX": 9, "TTAN": 8, "RS": 8, "MPWR": 8, "KEX": 8, "ARDX": 8}


def test_fetch_refuses_without_contact(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    out = tmp_path / "r.json"
    assert m.main(["--fetch", "--json", str(out)]) == 3
    assert not out.exists()


def test_verdict_of_the_frozen_reading():
    """§5 — la lecture du 2026-11-24 (13:2x UTC), `edgartools` 5.49.0."""
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    assert len(frozen["documents"]) == 57
    r = m.measure(frozen)
    assert r["verdict"]["KG"] == {
        "EOG": "null_no_guidance_in_release", "TMDX": "text_section", "TTAN": "text_section",
        "RS": "null_not_located", "MPWR": "text_section", "KEX": "text_section",
        "ARDX": "null_not_located"}
    assert set(r["verdict"]["KN"].values()) == {"null_not_located", "null_no_reconciliation_in_release"}
    assert r["verdict"]["KN"]["ARDX"] == "null_no_reconciliation_in_release"
    # M0 : la règle d'edgartools ne trouve pas la pièce de 20 communiqués sur 57
    assert r["panel"]["chosen_none"] == 20
    assert {s: len(r["symbols"][s]["chosen_none"]) for s in m.PANEL} == {
        "EOG": 6, "TMDX": 0, "TTAN": 0, "RS": 8, "MPWR": 6, "KEX": 0, "ARDX": 0}
    # aucune des 665 tables n'est classée guidance ni réconciliation
    assert r["panel"]["tables_classified"] == {"guidance": 0, "guidance_confirmed": 0,
                                               "recon": 0, "recon_confirmed": 0}
    tables = [t for d in frozen["documents"] for e in d["exhibits"] for t in e.get("tables", [])]
    assert len(tables) == 665
    # la réconciliation est pourtant dans le texte de 44 communiqués
    assert sum(r["symbols"][s]["recon_cross"]["text_only"] for s in m.PANEL) == 44
