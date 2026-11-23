"""Sonde de R2-0b : les règles du protocole (`docs/phase0/trimestriels-10q-apparies.md` §2-§4)."""

from __future__ import annotations

from scripts import measure_trimestriels_10q as r20
from scripts import measure_trimestriels_10q_apparies as m


def _row(start, end, val, form="10-Q", filed="2026-01-01", accn="a"):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed, "accn": accn}


Q1 = _row("2025-01-01", "2025-03-31", 100)
Q2 = _row("2025-04-01", "2025-06-30", 200)
Q3 = _row("2025-07-01", "2025-09-30", 300)
H1 = _row("2025-01-01", "2025-06-30", 300)
N9 = _row("2025-01-01", "2025-09-30", 600)
FY = _row("2025-01-01", "2025-12-31", 1000, form="10-K", filed="2026-02-20")


def test_panel_disjoint_de_r2_0():
    assert not set(m.PANEL) & set(r20.PANEL)
    assert len(m.PANEL) == 12


def test_appariement_fixe_d_avance():
    labels = {c: label for c, _, label in m.PAIRS}
    assert labels["operating_income"] == "Total Operating Income As Reported"
    assert "capex" not in labels


def test_jamais_de_quatrieme_trimestre_calcule():
    qv = m.quarter_values([Q1, H1, N9, FY])
    assert "2025-12-31" not in qv["values"]
    assert qv["q4_ends"] == ["2025-12-31"]
    assert qv["values"]["2025-06-30"] == {"value": 200.0, "mode": "derived_ytd"}


def test_triplet_a_l_echelle_refuse_ses_trois_trimestres():
    q2_mille = _row("2025-04-01", "2025-06-30", 200_000)
    qv = m.quarter_values([Q1, q2_mille, Q3, N9])
    assert qv["refused"] == ["2025-03-31", "2025-06-30", "2025-09-30"]
    assert qv["values"] == {}


def test_ligne_yahoo_absente_sans_repli():
    panel = {"X": {
        "tenq": {c: {"values": {"2025-03-31": {"value": 1.0, "mode": "reported"}},
                     "refused": [], "q4_ends": []} for c, *_ in m.PAIRS},
        "yahoo": {"Total Revenue": {"2025-03-31": 1.0}, "Operating Income": {"2025-03-31": 1.0}},
    }}
    comp = m.compare(panel)
    assert [p["concept"] for p in comp["pairs"]] == ["revenues"]
    assert comp["info"]["yahoo_line_absent"] == 4


def test_q4_exclu_est_compte():
    panel = {"X": {
        "tenq": {c: {"values": {}, "refused": [], "q4_ends": ["2025-12-31"]} for c, *_ in m.PAIRS},
        "yahoo": {"Total Revenue": {"2025-12-31": 5.0}},
    }}
    assert m.compare(panel)["info"]["q4_excluded"] == 1


def test_verdicts_non_tranches_sous_le_minimum_de_paires():
    frozen = {"read_at": "2026-11-23", "panel": {"X": {
        "tenq": {c: {"tag": "T", "values": {"2025-03-31": {"value": 1.0, "mode": "reported"}},
                     "refused": [], "q4_ends": []} for c, *_ in m.PAIRS},
        "yahoo": {"Total Revenue": {"2025-03-31": 1000.0}},
    }}}
    s = m.summarize(frozen)
    assert s["verdicts"]["A1"] is None and s["verdicts"]["A2"] is None
    assert s["verdicts"]["A3"] is False


def test_lecture_coalescee_prend_le_tag_suivant_quand_le_premier_se_tait():
    # MSFT : `Revenues` porte des trimestres jusqu'en 2010, puis le tag ASC 606.
    old = _row("2010-07-01", "2010-09-30", 16)
    new = _row("2026-07-01", "2026-09-30", 77)
    facts = {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [old]}},
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [new]}},
    }}}
    assert r20.pick_tag(facts, "revenues")[0] == "Revenues"
    co = m.coalesced(facts, "revenues")
    assert co["values"]["2026-09-30"]["value"] == 77.0
    assert co["tags"]["2026-09-30"] == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert co["tags"]["2010-09-30"] == "Revenues"


def test_archive_absente_sort_en_3_sans_rien_ecrire(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "panel_ciks", lambda: {s: "0" * 10 for s in m.PANEL})
    out = tmp_path / "gel.json"
    assert m.main(["--archive", str(tmp_path / "absente.zip"), "--yahoo", "--json", str(out)]) == 3
    assert not out.exists()


def test_gel_absent_sort_en_3(tmp_path):
    assert m.main(["--json", str(tmp_path / "absent.json")]) == 3
