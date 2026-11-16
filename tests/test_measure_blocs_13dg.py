"""La sonde de R16-0 : un bloc 13D/G comparé au dépôt précédent du même détenteur.

Hors réseau, hors base, sans aléa : relit le gel et retrouve les nombres de
`docs/phase0/blocs-13dg.md` §5 à l'identique.
"""

from __future__ import annotations

import json

from scripts import measure_blocs_13dg as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def _row(day, holder, cik, pct, shares, acc, form="SCHEDULE 13G/A", reason=None):
    meta = m.classify_form(form)
    return {"filed_date": day, "form": form, "holder": holder, "holder_cik": cik,
            "percent_of_class": pct, "aggregate_shares": shares, "degraded_reason": reason,
            "accession_number": acc, "schedule": meta["schedule"], "era": meta["era"],
            "is_amendment": meta["is_amendment"], "degraded": reason is not None}


def _sym(rows):
    return {"http_status": 200, "counts": {"blocks_available": len(rows), "parse_skipped_budget": 0},
            "blocks": rows}


def test_the_previous_is_the_latest_strictly_earlier_filing_of_the_same_key():
    rows = [_row("2026-03-01", "A", "1", 7.0, 70, "c"), _row("2026-02-01", "A", "001", 6.0, 60, "b"),
            _row("2026-01-01", "A", "1", 5.0, 50, "a")]
    out = m.measure_symbol(_sym(rows), None)
    assert out["_pairs"]["K1"] == {"c": "b", "b": "a"}  # zéros de tête retirés


def test_an_unreadable_previous_is_counted_not_compared():
    rows = [_row("2026-03-01", "A", "1", 7.0, 70, "c"),
            _row("2024-01-01", "A", "1", None, None, "a", form="SC 13G/A", reason="legacy_unstructured")]
    out = m.measure_symbol(_sym(rows), None)
    assert out["M2_K1"] == {"readable_rows_with_key": 1, "with_previous": 1, "comparable": 0,
                            "previous_unreadable": 1}


def test_a_moving_denominator_is_a_sign_disagreement():
    rows = [_row("2026-11-06", "A", "1", 64.1, 100, "b"), _row("2026-11-03", "A", "1", 70.8, 100, "a")]
    out = m.measure_symbol(_sym(rows), None)
    assert out["M5_K1"]["sign_disagree"][0]["percent"] == [70.8, 64.1]


def test_the_frozen_reading_gives_the_published_numbers():
    r = _result()
    p = r["panel"]
    assert p["out_of_coverage"] == ["AIXA", "AIXA.DE", "6525.T"]
    assert (p["rows_served"], p["rows_readable"], p["rows_readable_with_holder_cik"]) == (160, 64, 2)
    assert (p["K1_comparable"], p["K2_comparable"], p["K2_previous_unreadable"]) == (1, 25, 6)
    v = r["verdict"]
    assert v["C1_failing"] == ["AAPL"]
    assert v["C2_counts"] == {"K1_only": 0, "K2_only": 31, "both": 7, "both_same_previous": 7}
    assert v["C3_failing"] == ["RIO"]
    s = r["symbols"]
    assert s["CVI"]["M2_K1"]["comparable"] == 5
    assert s["EOG"]["M1"]["readable"] == 0 and s["EOG"]["M1"]["parse_skipped_budget"] == 20
    assert s["RIO"]["observed_holder_is_issuer"] == 2
