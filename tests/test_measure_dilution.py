"""La sonde de R13-0 : étagère S-3 et programme ATM, sans lire un document.

Hors réseau, hors base, sans aléa : relit le gel et retrouve les nombres de
`docs/phase0/dilution.md` §5 à l'identique.
"""

from __future__ import annotations

import json

from scripts import measure_dilution as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def _row(form, day, acc=None, file_number="333-1"):
    return {"form": form, "filingDate": day, "accessionNumber": acc or f"{form}-{day}",
            "fileNumber": file_number}


def _index(rows, oldest="2020-01-01"):
    return {"http_status": 200, "oldest_filing_date": oldest, "rows": rows}


def _search(q1=(), q2=(), q1_total=None):
    def one(hits, total=None):
        n = len(hits) if total is None else total
        return {"total": n, "relation": "eq", "returned": len(hits), "hits": list(hits)}
    return {m.QUERIES[0]: one(q1, q1_total), m.QUERIES[1]: one(q2)}


def test_union_counts_one_document_per_filing():
    # Le plein texte rend un résultat par PIÈCE : le corps et son EX-1.1 du même
    # dépôt ne font qu'un document, et Q2 ne le recompte pas.
    hit = ["0001-25-1", "8-K", "8-K", "2025-12-31"]
    out = m.measure_symbol(_index([]), _search(q1=[hit, hit], q2=[hit]))
    assert out["M3_documents"] == 1


def test_a_registration_hit_without_424b_is_a_mention_not_a_program():
    # Le cas ARDX : la phrase n'est que dans un S-3ASR et des rapports. La règle
    # du protocole n'en fait PAS un programme — le §5 dit ce que ça coûte.
    out = m.measure_symbol(
        _index([_row("S-3ASR", "2025-11-03", acc="a1")]),
        _search(q1=[["a1", "S-3ASR", "S-3ASR", "2025-11-03"], ["a2", "10-Q", "10-Q", "2026-11-03"]]),
    )
    assert out["M3_prospectus_documents"] == []
    assert out["M4_mention_without_prospectus"] is False  # un S-3ASR n'est ni 10-K, 10-Q, 8-K
    assert out["M4_roots_without_prospectus"] == ["10-Q", "S-3ASR"]


def test_a_cut_search_is_named_incomplete():
    out = m.measure_symbol(_index([]), _search(q1=[["a", "424B5", "424B5", "2025-01-01"]], q1_total=275))
    assert out["C3_complete"][m.QUERIES[0]] is False
    assert out["C3_complete"][m.QUERIES[1]] is True


def test_truncated_index_is_named():
    out = m.measure_symbol(_index([], oldest="2024-01-01"), _search())
    assert out["truncated"] is True


def test_panel_numbers_match_the_page():
    r = _result()
    p = r["panel"]
    assert p["out_of_coverage"] == ["AIXA", "AIXA.DE", "6525.T"]
    assert p["with_registration"] == ["ARDX", "EOG", "RIO"]
    assert p["with_prospectus_hit"] == []
    assert p["M4_mention_without_prospectus"] == ["ARDX", "RIO"]
    s = r["symbols"]
    assert s["EOG"]["M2_prospectus_forms"] == {"424B2": 3, "424B5": 4}
    assert s["TTAN"]["M2_prospectus_forms"] == {"424B4": 1}
    assert s["ARDX"]["M3_by_root_form"] == {"10-K": 3, "10-Q": 9, "DEF 14A": 1, "S-3ASR": 1}
    assert s["RIO"]["M3_by_root_form"] == {"SC 13D": 1}
    assert s["MSTR"]["M2_prospectus_forms"]["424B5"] == 31
    assert len(s["MSTR"]["M3_prospectus_documents"]) == 9
    assert len(s["RIOT"]["M3_prospectus_documents"]) == 4
    assert all(not v["M3_prospectus_missing_from_index"] for v in s.values() if v["covered"])
    # AIXA rend « introuvable », pas `out_of_coverage` : écart au §1, nommé.
    assert s["AIXA"]["error"] is None and s["AIXA.DE"]["error"] == "out_of_coverage"


def test_verdict():
    v = _result()["verdict"]
    assert v == {
        "C1_shelf_readable_from_index": True, "C1_failing": [],
        "C2_atm_found_by_full_text": True, "C2_failing": [],
        "C3_search_complete": False, "C3_failing": ["MSTR"],
    }
