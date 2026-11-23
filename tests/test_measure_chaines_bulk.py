"""D14-b-2 : la sonde qui mesure un ajout de tag aux chaînes sur le bulk, hors réseau."""

from __future__ import annotations

import json
import zipfile

from scripts import measure_chaines_bulk as m


def _instant(tag_values: dict[int, float], form: str = "20-F") -> dict:
    return {"units": {"EUR": [
        {"end": f"{y}-12-31", "val": v, "form": form, "filed": f"{y + 1}-03-01", "accn": f"a{y}"}
        for y, v in tag_values.items()]}}


def _ifrs_entity(name: str, ppe: dict[int, float], ppe_rou: dict[int, float]) -> dict:
    tags = {"PropertyPlantAndEquipment": _instant(ppe)} if ppe else {}
    if ppe_rou:
        tags["PropertyPlantAndEquipmentIncludingRightofuseAssets"] = _instant(ppe_rou)
    return {"entityName": name, "facts": {"ifrs-full": tags}}


def test_freeze_reads_the_served_series_with_the_route_functions():
    # Le motif d'EQNR : le poste servi s'arrête en 2023, le candidat le prolonge à l'écart nul.
    facts = _ifrs_entity("Equinor", {2021: 100.0, 2022: 110.0, 2023: 120.0},
                         {2023: 120.0, 2024: 130.0, 2025: 140.0})
    rec = m.freeze_entity(facts)
    assert rec == {"C4": {"served": {"2023": 120.0, "2022": 110.0, "2021": 100.0},
                          "candidate": {"2023": 120.0, "2024": 130.0, "2025": 140.0}}}


def test_a_quarterly_or_other_form_fact_is_not_a_candidate_value():
    facts = _ifrs_entity("X", {2021: 100.0}, {})
    facts["facts"]["ifrs-full"]["PropertyPlantAndEquipmentIncludingRightofuseAssets"] = _instant({2022: 5.0}, "6-K")
    assert m.freeze_entity(facts) == {}


def test_measure_counts_exact_grey_tail_and_unverified_fills():
    rows = [
        # exact sur 2023, prolonge 2024-2025 en queue
        {"served": {"2022": 110.0, "2023": 120.0}, "candidate": {"2023": 120.0, "2024": 1.0, "2025": 2.0}},
        # zone grise : 0,1 % d'écart, puis divergence franche
        {"served": {"2022": 1000.0, "2023": 1000.0}, "candidate": {"2022": 1001.0, "2023": 2000.0}},
        # aucun recouvrement : son gain n'est vérifiable nulle part
        {"served": {}, "candidate": {"2020": 7.0}},
    ]
    s = m.measure_candidate(rows)
    assert (s["overlap_pairs"], s["exact_pairs"], s["grey_pairs"]) == (3, 1, 1)
    assert (s["fills"], s["fills_tail"], s["fills_other"]) == (3, 2, 1)
    assert s["fills_unverified"] == 1
    assert s["fills_under_bridge"] == 2
    # Le second émetteur commence inexact : il n'entre pas dans la stabilité.
    assert s["stability_entities"] == 0


def test_stability_is_measured_on_entities_whose_first_overlap_is_exact():
    keeps = {"served": {"2020": 1.0, "2021": 2.0}, "candidate": {"2020": 1.0, "2021": 2.0}}
    drifts = {"served": {"2020": 1.0, "2021": 2.0}, "candidate": {"2020": 1.0, "2021": 3.0}}
    s = m.measure_candidate([keeps, drifts])
    assert (s["stability_entities"], s["stability_share"]) == (2, 0.5)


def _stats(**kw):
    base = {"overlap_pairs": 100, "overlap_entities": 40, "exact_share": 0.99,
            "fills_unverified_share": 0.1, "stability_entities": 20, "stability_share": 0.95}
    return {**base, **kw}


def test_decide_follows_the_protocol_table_in_order():
    assert m.decide(_stats(overlap_pairs=29)) == "insufficient"
    assert m.decide(_stats(overlap_entities=9)) == "insufficient"
    assert m.decide(_stats()) == "append"
    assert m.decide(_stats(fills_unverified_share=None)) == "append"
    # Exact partout où c'est vérifiable, mais l'essentiel du gain ne l'est pas : pont.
    assert m.decide(_stats(fills_unverified_share=0.6)) == "bridge"
    assert m.decide(_stats(exact_share=0.80)) == "bridge"
    assert m.decide(_stats(exact_share=0.80, stability_share=0.89)) == "reject"
    assert m.decide(_stats(exact_share=0.80, stability_entities=9)) == "reject"


def test_motivating_entities_never_count_and_the_witness_gates_the_verdict():
    good = {"served": {"2020": 1.0}, "candidate": {"2020": 1.0, "2021": 2.0}}
    bad = {"served": {"2020": 1.0}, "candidate": {"2020": 2.0}}
    entities = {c[0]: [] for c in m.CANDIDATES}
    entities["C4"] = [{**good, "motivating": False} for _ in range(40)]
    entities["C5"] = [{**bad, "motivating": False} for _ in range(40)] + [{**good, "motivating": True}] * 5
    frozen = {"candidates": [{"id": c, "concept": n, "taxonomy": t, "tag": g} for c, n, t, g in m.CANDIDATES],
              "counts": {}, "unreadable": [], "entities": entities}
    r = m.measure(frozen)
    by_id = {c["id"]: c for c in r["candidates"]}
    assert by_id["C5"]["motivating_entities"] == 5 and by_id["C5"]["exact_share"] == 0.0
    assert by_id["C4"]["verdict"] == "append"
    assert (r["witness_ok"], r["verdict"], r["adopted"]) == (True, "some", ["C4"])
    # Si le témoin passait, la sonde serait suspecte : aucune conclusion.
    entities["C5"] = [{**good, "motivating": False} for _ in range(40)]
    assert m.measure(frozen)["verdict"] == "witness_failed"


def test_missing_or_broken_archive_exits_3_and_writes_nothing(tmp_path):
    out, frozen = tmp_path / "o.json", tmp_path / "f.json"
    assert m.main(["--archive", str(tmp_path / "absent.zip"), "--json", str(out), "--frozen", str(frozen)]) == 3
    (tmp_path / "bad.zip").write_text("pas un zip")
    assert m.main(["--archive", str(tmp_path / "bad.zip"), "--json", str(out), "--frozen", str(frozen)]) == 3
    empty = tmp_path / "empty.zip"
    with zipfile.ZipFile(empty, "w") as zf:
        zf.writestr("README.txt", "x")
    assert m.main(["--archive", str(empty), "--json", str(out), "--frozen", str(frozen)]) == 3
    assert not out.exists() and not frozen.exists()


def test_archive_end_to_end_names_unreadable_members(tmp_path):
    archive = tmp_path / "companyfacts.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("CIK0000000001.json", json.dumps(_ifrs_entity("A", {2023: 1.0}, {2023: 1.0, 2024: 2.0})))
        zf.writestr("CIK0000000002.json", "{tronqué")
        zf.writestr("CIK0000000003.json", json.dumps({"entityName": "sans devise", "facts": {}}))
    frozen = m.freeze(m.iter_archive(archive), motivating={"0000000001"})
    assert frozen["counts"] == {"members": 3, "read": 1, "no_currency": 1}
    assert frozen["unreadable"] == ["0000000002"]
    assert frozen["entities"]["C4"][0]["motivating"] is True
    out, fz = tmp_path / "o.json", tmp_path / "f.json"
    assert m.main(["--archive", str(archive), "--json", str(out), "--frozen", str(fz)]) in (0, 1)
    assert json.loads(out.read_text(encoding="utf-8"))["candidates"][0]["id"] == "C1"


def test_motivating_ciks_are_the_24_entities_of_d14b0_minus_the_unresolved():
    ciks = m.motivating_ciks()
    assert "0000861884" in ciks and "0001140625" in ciks  # RS, EQNR
    assert len(ciks) == 23  # AIXA n'a pas de CIK
