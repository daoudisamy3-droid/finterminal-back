"""Sonde de R18-0b (`docs/phase0/resultats-guidance-coupe.md`).

Ces tests épinglent les règles D, FA, FB, FC et RT1 à RT3 sur des lignes et des
tables synthétiques, le verdict du §5 sur le figé et la lecture à l'œil réels,
et le refus franc (code 3) sans contact SEC ni lecture.
"""

import json

from scripts import measure_resultats_guidance_coupe as m


def _t(labels, title=None, columns=("2026", "2025")):
    return {"raw_index": 0, "statement_type": "unknown", "title": title, "columns": list(columns),
            "labels": list(labels), "broad_net": True, "bytes": 100}


def test_start_rule():
    assert m.is_start("2026 Financial Outlook")
    assert m.is_start("Fiscal Third Quarter and Fiscal Year 2027 Financial Outlook:")
    # une ligne de tableau rendu en texte, une phrase, un avertissement
    assert not m.is_start("Prior Guidance         Updated Guidance")
    assert not m.is_start("TransMedics raises its revenue guidance.")
    assert not m.is_start("Outlook and forward-looking statements")
    assert not m.is_start("the outlook for 2026")


def test_end_rules():
    assert m.is_title_fa("Webcast and Conference Call Details")
    assert m.is_title_fa("Tony Balow")  # un nom propre a la forme d'un titre : l'échec de FA
    assert not m.is_title_fa("For further information, contact:")
    assert not m.is_title_fa("FY 2026 Revenue               $737-$757 million")
    assert m.is_marker_fb("Forward Looking Statements")
    assert m.is_marker_fb("About Kirby Corporation")
    assert not m.is_marker_fb("For further information, contact:")
    window = [{"rank": 10, "line": "2026 Outlook"}, {"rank": 11, "line": "We expect $5 million."},
              {"rank": 12, "line": "Pipeline Updates"}, {"rank": 13, "line": "Conference Call"}]
    assert m.cut(window, "FA") == 12
    assert m.cut(window, "FB") == 13
    assert m.cut(window, "FC") == 12
    assert m.cut(window[:2], "FC") is None


def test_table_rules():
    bridge = _t(["Net income", "Stock-based compensation", "Non-GAAP net income"])
    assert m.rule_hits(bridge) == {"RT1": True, "RT2": True, "RT3": True}
    deep = _t(["a", "b", "c", "d", "e", "f", "Adjusted EBITDA"])
    assert m.rule_hits(deep) == {"RT1": False, "RT2": True, "RT3": False}
    fcf = _t(["Net cash provided by operating activities", "Less: Capital expenditures", "Free cash flow"])
    assert m.rule_hits(fcf) == {"RT1": False, "RT2": False, "RT3": False}
    # « non-GAAP » ne compte pas comme ancrage comptable (« net income » en est un,
    # même dans « Non-GAAP net income » : le protocole cherche le mot, pas le sens)
    assert not m.rule_hits(_t(["Non-GAAP EBITDA", "Shares"]))["RT3"]
    assert m.rule_hits(_t(["GAAP EBITDA", "Non-GAAP EBITDA"]))["RT3"]


def test_signature_masks_digits():
    a = _t(["3Q 2026 Net Income (GAAP)"])
    b = _t(["2Q 2025 Net Income (GAAP)"])
    assert m.signature("EOG", a) == m.signature("EOG", b) != m.signature("RS", a)


def test_verdict_on_the_real_frozen_reading():
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    reading = json.loads(m.READING.read_text(encoding="utf-8"))
    r = m.measure(frozen, reading)
    s, t = r["sections"], r["tables"]
    assert (s["windows"], s["start_ok"], s["KD"]) == (40, 39, True)
    assert {k: (v["exact"], v["courte"], v["longue"]) for k, v in s["rules"].items()} == {
        "FB": (24, 0, 15), "FC": (31, 0, 8), "FA": (23, 0, 16)}
    assert s["KF_retained"] is None
    assert (t["tables_total"], t["tables_read"], t["recon_tables"], t["releases_with_recon"]) == (665, 422, 318, 44)
    assert {k: (v["true"], v["false"]) for k, v in t["rules"].items()} == {
        "RT1": (196, 52), "RT2": (306, 69), "RT3": (249, 59)}
    assert t["KR_retained"] is None
    assert set(t["KN"].values()) == {"null_not_located"}
    assert r["KT"]["whole"] and r["KT"]["heaviest"]["bytes"] == 2052


def test_refuses_without_contact_or_reading(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    assert m.main(["--fetch"]) == 3
    monkeypatch.setattr(m, "READING", tmp_path / "absente.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "out.json").exists()
