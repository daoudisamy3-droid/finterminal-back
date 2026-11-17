"""Phase 0 de R36 : le script de mesure tient ses définitions (§2) et rejoue le gel."""

import datetime as dt

from scripts import measure_ddm_residual_income as m

L = dt.date(2026, 11, 17)


def test_gordon_inverse_rend_le_cours():
    # g* est la croissance qui, remise dans Gordon, rend exactement le cours.
    out = m.gordon(100.0, 3.0, 0.08)
    g = out["g_implied"]
    assert abs(3.0 * (1 + g) / (0.08 - g) - 100.0) < 1e-2  # g* servi arrondi à 1e-6
    assert out["swing"] is not None


def test_grille_non_calculee_si_r_sous_la_grille():
    out = m.gordon(100.0, 3.0, 0.03)
    assert out["grid"] is None and out["swing_reason"] == "cost_of_equity_at_or_below_grid"


def test_histoire_vide_n_est_pas_un_dividende_nul():
    out = m.dividends_block({"source": "yfinance", "history_empty": True, "rows": []}, L)
    assert out["status"] == "no_dividend_rows" and out["d0_ttm"] is None


def test_versement_annonce_mais_non_detache_exclu():
    rows = [["2025-12-01", 0.5], ["2026-03-13", 0.5], ["2026-06-15", 0.5],
            ["2026-09-15", 0.5], ["2026-12-01", 0.6]]
    out = m.dividends_block({"source": "fmp", "history_empty": False, "rows": rows}, L)
    assert out["future_rows_excluded"] == 1
    assert out["d0_ttm"] == 2.0 and out["n_ttm"] == 4


def test_base_reguliere_contre_ttm():
    rows = [["2025-03-28", 19], ["2025-09-29", 18], ["2026-03-30", 19], ["2026-09-29", 32]]
    out = m.dividends_block({"source": "yfinance", "history_empty": False, "rows": rows}, L)
    assert out["d0_ttm"] == 51 and out["frequency"] == 2 and out["d0_regular"] == 64
    assert round(out["ttm_over_regular_minus_1"], 6) == -0.203125


def test_le_gel_rejoue_la_decision():
    import json
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    d = m.measure(frozen)["decision"]
    assert d["c1"]["n"] == 6 and d["c1"]["of_payers"] == 9 and d["c1"]["passes"]
    assert d["c2"]["reverse_first"]
    assert d["c3"]["over_threshold"] == ["6525.T"]
    assert d["c4"]["default_stage_one"] == "dps_cagr_5y"
    assert d["c5"]["n"] == 9 and d["c5"]["passes"]
    assert not d["c6"]["split"]
