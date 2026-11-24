"""Sonde de la Phase 0 de R10-1a (`docs/phase0/dividende-jamais-declare.md`).

Épinglent la règle du §3 (précédence, l'amendement de la négation), la coupe
des phrases du §2, les quatre critères du §4 et le refus franc (code 3) quand
un gel ou le contact SEC manque.
"""

from scripts import measure_dividende_jamais_declare as m


def test_never_declared_or_paid_is_not_read_as_a_payment():
    # L'amendement : sans lui, « paid cash dividends » sortait `paid`.
    s = ["We have never declared or paid cash dividends on our common stock."]
    assert m.classify(s) == "never"


def test_a_payment_wins_over_a_negation_elsewhere():
    s = ["We paid quarterly cash dividends of $0.25 per share in 2025.",
         "We have not paid special dividends."]
    assert m.classify(s) == "paid"


def test_amount_without_negation_is_a_payment():
    assert m.classify(["Dividends per share were $1.10 in 2025."]) == "paid"


def test_not_now_and_silent():
    assert m.classify(["We did not pay any dividends during 2025."]) == "not_now"
    assert m.classify(["We do not currently pay cash dividends."]) == "not_now"
    assert m.classify(["Our board may consider dividends in the future."]) == "silent"
    assert m.classify([]) == "silent"


def test_history_clause_makes_never():
    s = ["The Company has not declared any dividends since inception."]
    # « has not declared any dividends since inception » : le motif exige
    # « declared » puis « dividends » puis « since inception ».
    assert m.classify(s) == "never"


def test_sentences_keep_only_dividend_and_split_on_semicolons():
    text = "Item 5. Market.\nWe have never paid dividends; we intend to retain earnings. Holders: 12."
    assert m.sentences(text) == ["We have never paid dividends;"]


def _raw(*rows):
    return {"rows": [dict(group=g, cik=c, name=str(c), item5_chars=chars,
                          sentences=s) for g, c, chars, s in rows]}


NEVER = ["We have never declared or paid any cash dividends."]
PAID = ["We paid a quarterly cash dividend of $0.30 per share."]


def test_a_single_false_zero_fails_z1():
    raw = _raw(("B", 1, 900, NEVER), ("B", 2, 900, NEVER), ("C", 3, 900, PAID))
    truth = {"1": "never", "2": "paid", "3": "paid"}
    out = m.analyse(raw, truth)
    assert out["verdicts"]["Z1"] is False
    assert out["false_zero"] == ["2"]
    assert out["servable"] is False


def test_all_criteria_hold():
    raw = _raw(("A", 1, 900, NEVER), ("B", 2, 900, NEVER), ("C", 3, 900, PAID),
               ("RS", 4, 900, PAID))
    truth = {"1": "never", "2": "never", "3": "paid", "4": "paid"}
    out = m.analyse(raw, truth)
    assert out["verdicts"] == {"Z1": True, "Z2": True, "Z3": True, "Z4": True}
    assert out["servable"] is True


def test_unreadable_item5_counts_against_z4():
    raw = _raw(("B", 1, None, []), ("B", 2, 900, NEVER), ("C", 3, 900, PAID))
    out = m.analyse(raw, {"1": "unclear", "2": "never", "3": "paid"})
    assert out["z4"] == {"read": 3, "readable": 2, "share": 2 / 3}
    assert out["verdicts"]["Z4"] is False


def test_missing_freeze_exits_3(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "RAW", tmp_path / "absent.json")
    assert m.main([]) == 3


def test_fetch_without_sec_contact_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    panel = tmp_path / "panel.json"
    panel.write_text('{"A": [], "B": [], "C": [], "RS": []}', encoding="utf-8")
    raw = tmp_path / "raw.json"
    monkeypatch.setattr(m, "PANEL_FILE", panel)
    monkeypatch.setattr(m, "RAW", raw)
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    assert m.main(["--fetch"]) == 3
    assert not raw.exists()


def test_missing_archive_exits_3(tmp_path):
    assert m.main(["--panel", str(tmp_path / "absent.zip")]) == 3
