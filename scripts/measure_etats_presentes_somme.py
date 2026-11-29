"""Phase 0 de D78 - une somme d'edgartools servie comme un chiffre publie, puis comme retraite.

Protocole : `docs/phase0/etats-presentes-somme.md`.

    python -m scripts.measure_etats_presentes_somme

Relit les deux gels de D76, sans reseau. Sortie 3 si un gel manque.
"""

from __future__ import annotations

import json
import sys

from app.services.presented_statements import _differs, assemble
from scripts.measure_etats_presentes_faits import (
    PANEL,
    PANEL_NEW,
    RAW,
    RAW_NEW,
    ROOT,
    _as_read,
    _filtered,
    _readable,
    classify,
    keep_columns,
)

OUT = ROOT / "etats-presentes-somme.json"
K1 = ("EOG", "IncomeStatement", "us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax", "2021")
K3_TOTAL = ("EOG", "IncomeStatement", "us-gaap_Revenues", "2021")


def _holders(filings: list[dict], statement: str, concept: str, period: str) -> list[tuple[str, float, bool]]:
    """Les depots qui portent la valeur, du plus recent au plus ancien : (acces, valeur, publiee)."""
    out = []
    for f in filings:
        row = next((r for r in f["statements"].get(statement) or []
                    if r.get("concept") == concept and not r.get("dimension")), None)
        if row is None or period not in (row.get("values") or {}):
            continue
        v = row["values"][period]
        out.append((f["accession_no"], v, classify(v, f["plain"].get(concept, {}).get(period)) == "plain"))
    return out


def candidate(holders: list[tuple[str, float, bool]]) -> dict | None:
    """Regle du §3 : servie publiee, comparee au plus ancien depot publie."""
    if not holders or not holders[0][2]:
        return None
    plain = [h for h in holders if h[2]]
    if len(plain) < 2 or not _differs(holders[0][1], plain[-1][1]):
        return None
    return {"first_reported": plain[-1][1], "first_reported_in": plain[-1][0]}


def analyse() -> dict:
    res: dict = {"titles": {}, "removed_one_plain": [], "appeared": [], "first_changed": [],
                 "values_changed": 0, "K1": None, "K3_total": None}
    for panel, path in ((PANEL, RAW), (PANEL_NEW, RAW_NEW)):
        titles = json.loads(path.read_text(encoding="utf-8"))["titles"]
        for sym in panel:
            filings = _as_read(_filtered(_readable(titles.get(sym, {}).get("filings", [])), keep_columns))
            table = assemble(filings)
            t = {"restated": 0, "both_plain": 0, "served_computed": 0, "first_computed": 0,
                 "both_computed": 0, "kept": 0, "removed": 0, "appeared": 0, "first_changed": 0,
                 "served_computed_cells": 0}
            for st, data in table.items():
                for row in data["rows"]:
                    if row["abstract"]:
                        continue
                    current = {r["column"]: r for r in row["restated"]}
                    for i, col in enumerate(data["columns"]):
                        if row["values"][i] is None:
                            continue
                        holders = _holders(filings, st, row["concept"], col["period"])
                        # La regle ne touche aucune valeur : la servie reste holders[0].
                        if holders[0][1] != row["values"][i]:
                            res["values_changed"] += 1
                        t["served_computed_cells"] += not holders[0][2]
                        key = (sym, st, row["concept"], col["fiscal_year_end"][:4])
                        case = {"symbol": sym, "statement": st, "concept": row["concept"],
                                "fiscal_year_end": col["fiscal_year_end"], "value": row["values"][i]}
                        new = candidate(holders)
                        if key == K3_TOTAL:
                            res["K3_total"] = {**case, "restated_after": new}
                        old = current.get(i)
                        if old is None:
                            if new is not None:
                                t["appeared"] += 1
                                res["appeared"].append({**case, **new})
                            continue
                        t["restated"] += 1
                        first_plain = next(h[2] for h in holders if h[0] == old["first_reported_in"])
                        cls = {(True, True): "both_plain", (False, True): "served_computed",
                               (True, False): "first_computed", (False, False): "both_computed"}[
                            (holders[0][2], first_plain)]
                        t[cls] += 1
                        if key == K1:
                            res["K1"] = {**case, "class": cls, "first_reported": old["first_reported"],
                                         "restated_after": new}
                        if new is None:
                            t["removed"] += 1
                            if cls in ("served_computed", "first_computed"):
                                res["removed_one_plain"].append(
                                    {**case, "class": cls, "first_reported": old["first_reported"]})
                        else:
                            t["kept"] += 1
                            if new["first_reported_in"] != old["first_reported_in"]:
                                t["first_changed"] += 1
                                res["first_changed"].append({**case, "before": old["first_reported"],
                                                             "after": new["first_reported"]})
            res["titles"][sym] = t
    k1 = res["K1"]
    k3 = res["K3_total"]
    res["K1_passes"] = bool(k1) and k1["class"] == "both_computed"
    res["K3_passes"] = (res["values_changed"] == 0 and bool(k1) and k1["restated_after"] is None
                        and (k3 is None or k3["restated_after"] is None))
    return res


def main() -> int:
    if not (RAW.exists() and RAW_NEW.exists()):
        sys.stderr.write("gel de D76 absent\n")
        return 3
    res = analyse()
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    w = sys.stdout.write
    w(f"K1 {res['K1_passes']} {res['K1']}\n")
    w(f"K3 {res['K3_passes']} valeurs_changees={res['values_changed']} total={res['K3_total']}\n")
    for sym, t in res["titles"].items():
        w(f"{sym:5} {t}\n")
    for key in ("removed_one_plain", "appeared", "first_changed"):
        w(f"--- {key} ({len(res[key])})\n")
        for c in res[key]:
            w(f"  {c}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
