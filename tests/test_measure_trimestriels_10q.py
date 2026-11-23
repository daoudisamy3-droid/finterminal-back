"""Sonde de R2-0 : les règles du protocole (`docs/phase0/trimestriels-10q.md` §2-§4)."""

from __future__ import annotations

import json

import pytest

from scripts import measure_trimestriels_10q as m


def _row(start, end, val, form="10-Q", filed="2026-01-01", accn="a"):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed, "accn": accn}


Q1 = _row("2025-01-01", "2025-03-31", 100)
Q2 = _row("2025-04-01", "2025-06-30", 200)
Q3 = _row("2025-07-01", "2025-09-30", 300)
H1 = _row("2025-01-01", "2025-06-30", 300)
N9 = _row("2025-01-01", "2025-09-30", 600)
FY = _row("2025-01-01", "2025-12-31", 1000, form="10-K", filed="2026-02-20")


def test_concordance_relative_et_absolue():
    assert m.concordant(100.0, 100.9)
    assert not m.concordant(100.0, 102.0)
    assert m.concordant(0.0, 1.0)


def test_echelle_dans_les_deux_sens():
    assert m.scale(1_000_000.0, 1_000.0)
    assert m.scale(1_000.0, 1_000_000.0)
    assert not m.scale(500.0, 1.0)
    assert not m.scale(0.0, 1.0)


def test_filtre_strict_ecarte_le_def14a():
    rows = [Q1, _row("2025-01-01", "2025-03-31", 100, form="DEF 14A")]
    assert m.strict(rows, m.QUARTER) == [Q1]


def test_dedoublonnage_garde_le_depot_le_plus_recent():
    old = _row("2025-01-01", "2025-03-31", 90, filed="2025-05-01")
    kept = m.dedupe([old, Q1])
    assert kept[("2025-01-01", "2025-03-31")]["val"] == 100


def test_triplet_concordant():
    (t,) = m.triplets([Q1, Q2, Q3, N9])
    assert t["status"] == "concordant"


def test_triplet_a_l_echelle_sur_un_seul_trimestre():
    q2_mille = _row("2025-04-01", "2025-06-30", 200_000)
    (t,) = m.triplets([Q1, q2_mille, Q3, N9])
    assert t["status"] == "scale"


def test_triplet_divergent_sans_echelle():
    (t,) = m.triplets([Q1, _row("2025-04-01", "2025-06-30", 250), Q3, N9])
    assert t["status"] == "divergent"


def test_pas_de_triplet_sans_neuf_mois():
    assert m.triplets([Q1, Q2, Q3]) == []


def test_quatrieme_trimestre_calcule_et_son_temoin():
    wit = _row("2025-10-01", "2025-12-31", 400, form="10-K", filed="2026-02-20")
    (q4,) = m.fourth_quarters([N9, FY, wit])
    assert q4["q4"] == 400 and q4["status"] == "concordant"


def test_quatrieme_trimestre_sans_neuf_mois_est_nomme():
    (q4,) = m.fourth_quarters([FY])
    assert q4["status"] == "no_nine_months"


def test_trimestres_calcules_par_cumuls():
    # Un tableau de flux 10-Q : 3 mois, 6 mois, 9 mois, tous de même début.
    qv = m.quarter_values([Q1, H1, N9, FY])
    assert qv["2025-03-31"] == {"value": 100.0, "mode": "reported"}
    assert qv["2025-06-30"] == {"value": 200.0, "mode": "derived_ytd"}
    assert qv["2025-09-30"] == {"value": 300.0, "mode": "derived_ytd"}
    assert qv["2025-12-31"] == {"value": 400.0, "mode": "derived_q4"}


def test_le_direct_passe_avant_le_calcule():
    qv = m.quarter_values([Q1, Q2, H1])
    assert qv["2025-06-30"]["mode"] == "reported"


def test_comparaison_yahoo_avec_signe_et_date_proche():
    panel = {"X": {
        "tenq": {"capex": {"2025-09-30": {"value": 50.0, "mode": "derived_ytd"}}},
        "yahoo": {"Capital Expenditure": {"2025-09-28": -50.0}},
    }}
    comp = m.compare_panel(panel)
    assert len(comp["pairs"]) == 1 and comp["pairs"][0]["concordant"]


def test_hors_univers_sans_trimestre_recent():
    facts = {"facts": {"us-gaap": {"NetIncomeLoss": {"units": {"USD": [
        _row("2015-01-01", "2015-03-31", 1, filed="2015-05-01"),
        _row("2014-01-01", "2014-12-31", 4, form="10-K", filed="2015-02-01"),
    ]}}}}}
    assert m.measure_entity(facts) is None


def test_archive_absente_sort_en_3_sans_rien_ecrire(tmp_path):
    out = tmp_path / "gel.json"
    assert m.main(["--archive", str(tmp_path / "absente.zip"), "--json", str(out)]) == 3
    assert not out.exists()


def test_gel_absent_sort_en_3(tmp_path):
    assert m.main(["--json", str(tmp_path / "absent.json")]) == 3
