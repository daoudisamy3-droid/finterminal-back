"""Sonde de R18-0c (`docs/phase0/resultats-guidance-regles.md`).

Ces tests épinglent FD et RF sur des lignes et des tables synthétiques — dont
les échecs nommés de R18-0b §5.2, qu'elles ont été écrites pour couper — et le
refus franc (code 3) sans contact SEC ni lecture.
"""

import json

from scripts import measure_resultats_guidance_regles as m


def test_fd_cuts_the_failures_of_r18_0b():
    # MPWR : numéro de page, « For further information », phrase de rachat sans titre
    assert m.is_end_fd("6")
    assert m.is_end_fd("Page 3 of 12")
    assert m.is_end_fd("For further information, contact:")
    assert m.is_end_fd("Contact: Investor Relations")
    assert m.is_end_fd("During the quarter, the Company repurchased 250,000 shares of its common "
                       "stock for a total of $180 million under its program.")
    assert m.is_end_fd("The Board of Directors approved a 25% increase in the quarterly cash "
                       "dividend to $1.95 per share, payable on April 15.")
    # FC reste dedans
    assert m.is_end_fd("Conference Call Information")


def test_fd_keeps_the_forecast():
    assert not m.is_end_fd("Revenue in the range of $730 million to $750 million.")
    assert not m.is_end_fd("2,027")  # quatre chiffres : pas un numéro de page
    # une phrase de capital qui énonce une prévision reste dans la section
    assert not m.is_end_fd("We expect to return at least 70% of free cash flow through dividends "
                           "and share repurchases in 2027.")
    window = [{"rank": 3, "line": "Business Outlook"},
              {"rank": 4, "line": "Revenue in the range of $730 million to $750 million."},
              {"rank": 5, "line": "7"}, {"rank": 6, "line": "Tony Balow"}]
    assert m.cut(window, "FD") == 5
    assert m.cut(window, "FC") == 6


def test_rf_is_a_form_not_a_word():
    recon = ["Net income (GAAP)", "Add: Stock-based compensation", "Amortization of intangibles",
             "Income tax effect", "Non-GAAP net income"]
    assert m.rule_rf(recon)
    fcf = ["Net cash provided by operating activities", "Less: Capital expenditures",
           "Free cash flow"]
    assert m.rule_rf(fcf)
    forecast_recon = ["GAAP gross margin", "Stock-based compensation", "Non-GAAP gross margin"]
    assert m.rule_rf(forecast_recon)
    # faits saillants : publié et ajusté côte à côte, sans ligne d'ajustement
    highlights = ["Revenue", "Net income", "Adjusted net income", "Diluted EPS", "Adjusted EPS"]
    assert not m.rule_rf(highlights)
    # prévision en table (TTAN) : pas de ligne comptable avant la ligne non-GAAP
    assert not m.rule_rf(["Total revenue", "Non-GAAP income from operations"])
    # passage du BPA ajusté au BPA ajusté : pas de ligne comptable
    assert not m.rule_rf(["Adjusted net income per share Q3", "Realized prices",
                          "Adjusted net income per share Q4"])
    # l'ajustement doit venir APRÈS la ligne comptable et AVANT la ligne ajustée
    assert not m.rule_rf(["Stock-based compensation", "Net income", "Adjusted EBITDA"])


def test_verdict_on_the_new_panel():
    """§5.1, sur le figé et la lecture à l'œil commités avant les règles (`502b925`)."""
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    reading = json.loads(m.READING.read_text(encoding="utf-8"))
    r = m.measure(frozen, reading)
    sec, tab = r["sections"], r["tables"]
    assert len(frozen["documents"]) == 36
    assert (sec["windows"], sec["start_ok"]) == (28, 18) and not sec["KD"]
    for rule in ("FD", "FC"):
        got = sec["rules"][rule]
        assert (got["exact"], got["courte"], got["longue"], got["passes"]) == (13, 4, 1, False)
    rf, rt2 = tab["rules"]["RF"], tab["rules"]["RT2"]
    assert (rf["true"], rf["false"], rf["release_coverage"], rf["passes"]) == (80, 8, 1.0, False)
    assert (rt2["true"], rt2["false"]) == (69, 13)
    assert (tab["recon_tables"], tab["releases_with_recon"]) == (90, 29)
    assert r["verdict"]["KF"] is None and r["verdict"]["KR"] is None
    assert set(r["verdict"]["KN"].values()) == {"null_not_located"}
    assert r["KT"]["whole"] and r["KT"]["heaviest"]["bytes"] == 11625


def test_refuses_without_contact(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "brut.json").exists()


def test_refuses_without_frozen_or_reading(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    assert m.main([]) == 3
    (tmp_path / "brut.json").write_text('{"documents": []}', encoding="utf-8")
    monkeypatch.setattr(m, "READING", tmp_path / "lecture.json")
    assert m.main([]) == 3
