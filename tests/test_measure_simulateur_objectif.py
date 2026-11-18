"""La sonde de R64-0 se rejoue hors réseau et garde ce qu'elle a mesuré."""

from fractions import Fraction

from scripts import measure_simulateur_objectif as m


def test_the_probe_replays_on_the_frozen_file(tmp_path):
    out = tmp_path / "trace.md"
    assert m.main(["--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    # C2 tombe À LA LETTRE (4 PMT réinjectés) : le verdict reste écrit.
    assert "C2 à la lettre False, formule juste True" in text
    assert "C3 True (expm1)" in text
    assert "annuel effectif, taux/12 en témoin" in text


def test_exceljet_headline_examples():
    assert round(m.pmt(0.05 / 12, 60, 10000, -60000, 0), 2) == 693.56
    assert round(m.nper_excel(0.05 / 12, 500, 10000, -60000, 0), 2) == 78.26
    assert round(m.fv(0.07, 25, -5000, 0, 1), 2) == 338382.35
    assert m.nper_excel(0.05 / 12, 0, 0, -60000, 0) is None  # #NUM!


def test_already_reached_is_read_before_the_formula_under_a_negative_rate():
    # Premier passage : le signe d'Excel inversait les deux raisons ici.
    r = -0.05 / 12
    assert m.nper_served(r, -50.0, -50000.0, 10000.0, 0) == (None, m.REASON_ALREADY)
    assert m.nper_served(r, -50.0, -50000.0, 1000000.0, 0) == (None, m.REASON_UNREACHABLE)


def test_naive_growth_loses_the_payments_at_a_tiny_rate():
    r = 1e-16
    ref = m.simulate(r, 1200, -500.0, -50000.0, 0)[-1]
    assert abs(m.fv(r, 1200, -500.0, -50000.0, 0, "naive") - ref) / ref > 0.5
    assert abs(m.fv(r, 1200, -500.0, -50000.0, 0, "expm1") - ref) / ref < 1e-12


def test_exact_pmt_matches_the_rational_closed_form():
    r, n = 0.15 / 12, 1200
    exact = m.exact_pmt(r, n, -50000.0, 0.0, 0)
    rr = Fraction(r)
    closed = Fraction(50000) * (1 + rr) ** n * rr / ((1 + rr) ** n - 1)
    assert exact == closed
