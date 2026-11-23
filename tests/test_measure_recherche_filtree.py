"""La sonde de R19-0, hors réseau : critères C1 à C4 sur des gels construits."""

from __future__ import annotations

from scripts import measure_recherche_filtree as m


def _q(rows, total=None, relation="eq", page_bytes=(1000,)):
    hits = [[f"{a}:d", a, "8-K", "8-K", "2025-01-01", items] for a, items in rows]
    return {"total": len(hits) if total is None else total, "relation": relation,
            "returned": len(hits), "pages": len(page_bytes), "page_bytes": list(page_bytes), "hits": hits}


def _sym(index_rows, r1, r2, r3_bytes=(5000,), oldest="2020-01-01"):
    return {"cik": "0", "index": {"oldest": oldest, "rows_8k": index_rows},
            "R1": r1, "R2": r2, "R3": _q([], page_bytes=r3_bytes)}


def _base():
    idx = [["a1", "8-K", "2025-01-02", ["5.02", "9.01"]], ["a2", "8-K", "2025-02-02", ["2.02"]]]
    r1 = _q([("a1", ["5.02", "9.01"]), ("a1", ["5.02", "9.01"]), ("a2", ["2.02"])])
    r2 = _q([("a1", ["5.02", "9.01"]), ("a1", ["5.02", "9.01"])])
    return idx, r1, r2


def test_items_of_reads_both_shapes():
    assert m.items_of("9.01,5.02") == m.items_of(["5.02", "9.01"]) == ["5.02", "9.01"]
    assert m.items_of("") == m.items_of(None) == []


def test_all_criteria_pass_when_the_sec_filters_itself():
    idx, r1, r2 = _base()
    out = m.measure({"symbols": {"EOG": _sym(idx, r1, r2)}})
    assert out["C1"] and out["C2"] and out["C3"] and out["C4"]


def test_ignored_item_parameter_fails_c3():
    # R2 rend la même chose que R1 : le paramètre est ignoré par la SEC
    idx, r1, _ = _base()
    out = m.measure({"symbols": {"EOG": _sym(idx, r1, r1)}})
    assert out["C3"] is False and out["per_symbol"]["EOG"]["r2_smaller"] is False


def test_index_filing_missing_from_r1_fails_c1():
    idx, r1, r2 = _base()
    idx.append(["a3", "8-K", "2025-03-03", ["8.01"]])
    out = m.measure({"symbols": {"EOG": _sym(idx, r1, r2)}})
    assert out["C1"] is False and out["per_symbol"]["EOG"]["missing_from_r1"] == ["a3"]


def test_cut_page_fails_c1():
    idx, _, r2 = _base()
    r1 = _q([("a1", ["5.02", "9.01"]), ("a2", ["2.02"])], total=150)
    assert m.measure({"symbols": {"EOG": _sym(idx, r1, r2)}})["C1"] is False


def test_index_older_than_its_coverage_is_not_counted():
    # le bloc `recent` de JPM ne remonte pas à la fenêtre : on ne compare que sa couverture
    idx, r1, r2 = _base()
    idx.append(["a0", "8-K", "2024-01-05", ["8.01"]])
    out = m.measure({"symbols": {"JPM": _sym(idx, r1, r2, oldest="2024-06-01")}})
    assert out["C1"] and out["per_symbol"]["JPM"]["index_from"] == "2024-06-01"


def test_items_disagreement_fails_c2():
    idx, r1, r2 = _base()
    idx[1][3] = ["2.02", "9.01"]
    out = m.measure({"symbols": {"EOG": _sym(idx, r1, r2)}})
    assert out["C2"] is False and out["per_symbol"]["EOG"]["c2_rate"] == 0.5


def test_page_over_the_ceiling_fails_c4():
    idx, r1, r2 = _base()
    out = m.measure({"symbols": {"JPM": _sym(idx, r1, r2, r3_bytes=(200_000,))}})
    assert out["C4"] is False and out["max_page_bytes"] == 200_000


def test_fetch_without_contact_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")
    out = tmp_path / "out.json"
    assert m.main(["--fetch", "--json", str(out)]) == 3
    assert not (tmp_path / "brut.json").exists() and not out.exists()


def test_refused_fetch_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "test")
    monkeypatch.setattr(m, "FROZEN", tmp_path / "brut.json")

    def refuse(_agent):
        raise m.Refused("SEC en 500 sur efts.sec.gov")

    monkeypatch.setattr(m, "fetch", refuse)
    assert m.main(["--fetch", "--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "brut.json").exists()
