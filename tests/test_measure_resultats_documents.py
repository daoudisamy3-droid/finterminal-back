"""La sonde du lot 13-0 : quel dépôt porte les résultats, et quand.

Hors réseau, hors base, sans aléa : relit l'index figé et retrouve les nombres
de `docs/phase0/resultats-documents.md` §5 à l'identique.
"""

from __future__ import annotations

import json

from scripts import measure_resultats_documents as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def _row(form, filing, report="", items="", acc=None, size=1):
    return {"form": form, "filingDate": filing, "reportDate": report, "items": items,
            "accessionNumber": acc or f"{form}-{filing}", "size": size}


def _entry(rows):
    return {"http_status": 200, "oldest_filing_date": "2020-01-01", "rows": rows}


def test_the_latest_release_in_the_window_is_the_one_paired():
    # Un 8-K 2.02 de début de trimestre (annonce préliminaire) ne doit pas
    # voler l'appariement au communiqué du jour du 10-Q : le plus tardif gagne.
    out = m.measure_symbol(_entry([
        _row("8-K", "2025-04-10", items="2.02,7.01"),
        _row("8-K", "2025-05-01", items="2.02,9.01"),
        _row("10-Q", "2025-05-01", report="2025-03-31"),
    ]))
    assert out["matched"] == 1
    assert out["pairs"][0]["release_filing_date"] == "2025-05-01"
    assert out["pairs"][0]["gap_days"] == 0
    assert out["unmatched_releases"] == ["2025-04-10"]


def test_a_release_before_the_period_end_never_pairs():
    out = m.measure_symbol(_entry([
        _row("8-K", "2025-03-30", items="2.02"),
        _row("10-Q", "2025-05-08", report="2025-03-31"),
    ]))
    assert out["matched"] == 0
    assert out["orphans"][0]["release_filing_date"] is None


def test_amendments_count_in_forms_but_are_not_paired():
    out = m.measure_symbol(_entry([
        _row("10-K", "2025-03-01", report="2024-12-31"),
        _row("10-K/A", "2025-04-01", report="2024-12-31"),
    ]))
    assert out["forms"]["10-K"] == 2
    assert out["reports"] == 1


def test_a_foreign_filer_with_item_less_6k_is_not_identifiable():
    out = m.measure_symbol(_entry([_row("6-K", "2025-02-19"), _row("20-F", "2025-02-20")]))
    assert out["profile"] == "étranger"
    assert out["six_k_with_items_share"] == 0


def test_panel_numbers_match_the_page():
    r = _result()
    p = r["panel"]
    assert p["domestic"] == ["EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX"]
    assert p["foreign"] == ["RIO"]
    assert p["out_of_coverage"] == ["AIXA", "AIXA.DE", "6525.T"]
    assert (p["reports"], p["matched"]) == (56, 56)
    assert p["gap_days"]["10-Q"] == {"n": 42, "median": 2.5, "min": 0, "max": 12}
    assert p["gap_days"]["10-K"] == {"n": 14, "median": 8.0, "min": 0, "max": 25}
    assert p["gap_days_all_median"] == 4.0
    assert all(not s["truncated"] for s in r["symbols"].values() if "truncated" in s)


def test_same_day_filers_and_extra_releases_are_named():
    s = _result()["symbols"]
    same_day = [k for k, v in s.items() if v["profile"] == "domestique"
                and v["gap_days"]["10-Q"]["max"] == 0 and v["gap_days"]["10-K"]["max"] == 0]
    assert same_day == ["EOG", "TMDX", "ARDX"]
    assert len(s["EOG"]["unmatched_releases"]) == 7
    assert s["RIO"]["forms"]["6-K"] == 52 and s["RIO"]["six_k_with_items"] == 0
    # AIXA rend « introuvable », pas `out_of_coverage` : écart au §1, nommé.
    assert s["AIXA"]["error"] is None and s["AIXA.DE"]["error"] == "out_of_coverage"


def test_verdict():
    v = _result()["verdict"]
    assert v == {"C1_release_key_is_8k_202": True, "C1_failing": [],
                 "C2_two_documents": True, "C3_not_identifiable": ["RIO"]}
