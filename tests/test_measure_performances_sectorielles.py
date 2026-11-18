"""F12-0 : la Phase 0 des performances sectorielles se rejoue sur le gel."""

from __future__ import annotations

import copy
import json
from datetime import date

from scripts import measure_performances_sectorielles as m


def _gel() -> dict:
    return json.loads(m.FROZEN.read_text(encoding="utf-8"))


def test_rejoue_les_verdicts():
    res = m.measure(_gel())
    assert res["c1"]["verdict"] == "passe"
    # La fenêtre `1y` de Yahoo commence le 2025-11-19 : la borne d'un an
    # (2025-11-17) manque aux onze, d'où `period="2y"` dans F12-1.
    assert res["c2"] == {"passing": 0, "of": 11, "verdict": "echoue", "missing_days": [2]}
    assert res["c3"]["label"] == "rendement, distributions reinvesties"
    assert res["c3"]["splits_adjusted"] is True
    assert res["c4"]["verdict"] == "passe"
    assert res["c5"]["verdict"] == "passe"


def test_la_bougie_en_cours_n_est_jamais_d():
    xlk = m.measure(_gel())["etfs"]["XLK"]
    assert xlk["partial_last"] == "2026-11-18"
    assert xlk["d"] == "2026-11-17"
    assert xlk["perf"]["week"]["ref_date"] == "2026-11-10"
    assert xlk["perf"]["year"]["value"] is None


def test_un_etf_absent_de_top_etfs_casse_la_bijection():
    gel = _gel()
    gel["sectors"]["real-estate"]["top_etfs"] = ["VNQ", "SCHH"]
    c4 = m.measure(gel)["c4"]
    assert c4["verdict"] == "echoue"
    assert c4["unmatched_etfs"] == ["XLRE"]
    assert c4["unmatched_sectors"] == ["real-estate"]


def test_un_split_non_ajuste_se_voit():
    gel = copy.deepcopy(_gel())
    rows = gel["etfs"]["XLK"]["rows"]
    i = next(k for k, r in enumerate(rows) if r[0] == "2025-12-05")
    for r in rows[:i]:
        r[1] *= 2
    checks = m.measure(gel)["c3"]["split_checks"]
    assert next(c for c in checks if c["symbol"] == "XLK")["adjusted"] is False


def test_mois_calendaire_borne_a_la_fin_du_mois():
    assert m.minus_months(date(2026, 3, 31), 1) == date(2026, 2, 28)
    assert m.minus_months(date(2026, 1, 15), 1) == date(2025, 12, 15)
    assert m.minus_months(date(2024, 2, 29), 12) == date(2023, 2, 28)


def test_gel_absent_sort_en_3_sans_rien_ecrire(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    out = tmp_path / "out.json"
    assert m.main(["--json", str(out)]) == 3
    assert not out.exists()
