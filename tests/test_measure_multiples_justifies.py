"""Phase 0 de R38 : le script tient ses définitions (§2) et rejoue le gel."""

import json

from scripts import measure_multiples_justifies as m


def test_pb_justifie_a_croissance_nulle_vaut_roe_sur_r():
    # À g = 0, (ROE − g) / (r − g) = ROE / r : le V_RI / B0 de R36.
    assert abs(m.justified_pb(0.18, 0.09, 0.0) - 2.0) < 1e-12


def test_croissance_implicite_du_pb_rend_le_multiple():
    g = m.implied_growth_pb(3.0, 0.20, 0.09)
    assert abs(m.justified_pb(0.20, 0.09, g) - 3.0) < 1e-12


def test_multiples_non_definis_si_g_atteint_r():
    assert m.justified_pb(0.2, 0.05, 0.05) is None
    assert m.justified_pe(2.0, 5.0, 0.05, 0.06) is None
    assert m.implied_growth_pb(1.0, 0.1, 0.08) is None


def test_pe_justifie_est_gordon_sur_bpa():
    d0, eps1, r, g = 2.0, 5.0, 0.08, 0.02
    gordon = d0 * (1 + g) / (r - g)
    assert abs(m.justified_pe(d0, eps1, r, g) * eps1 - gordon) < 1e-12


def test_titre_hors_couverture_n_est_jamais_rempli():
    out = m.row({"http_status": 404, "error": "out_of_coverage"},
                {"http_status": 404, "error": "out_of_coverage"})
    assert out["pb_servable"] is False and out["not_servable"] == "out_of_coverage"
    assert "pb_grid" not in out


def test_le_gel_rejoue_la_decision_ecrite():
    frozen = json.loads(m.FROZEN.read_text(encoding="utf-8"))
    d = m.measure(frozen)["decision"]
    assert d["c1"]["pb_n"] == 10 and d["c1"]["pb_passes"]
    assert d["c1"]["pe_n"] == 6 and d["c1"]["pe_passes"]
    assert d["c2"]["implied_first"] and d["c2"]["median_pe_swing"] == 0.3455
    assert d["c3"]["n"] == 0 and d["c3"]["default"] is False
    assert d["c4"]["inside_equity_valuation"]
    assert d["c5"]["same_basis_only"]
    assert d["c6"]["split"] is False
