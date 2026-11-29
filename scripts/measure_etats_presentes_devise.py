"""Phase 0 de D79 - la devise des comptes tels que publies.

Protocole : `docs/phase0/etats-presentes-devise.md` (ecrit et committe avant la
lecture du panel).

    python -m scripts.measure_etats_presentes_devise --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_etats_presentes_devise           # relit le gel, rend U1-U5

Le gel porte, par depot et par etat, les lignes non ventilees lues par le chemin
du job (`_rows`), l'identifiant d'unite de chaque valeur tel que
`get_statement` le rend (`unit_refs`), ceux des faits sans dimension de meme
valeur (`fact_units`) et la table des unites du depot.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose, ou si aucun titre n'a repondu ; sortie 3 aussi si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from scripts.measure_etats_presentes_faits import PANEL, PANEL_NEW

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "etats-presentes-devise-brut.json"
OUT = ROOT / "etats-presentes-devise.json"
MCP_CAP = 200 * 1024


def render(info: dict | None) -> str | None:
    """Une unite de `XBRL.units` : mesure sans prefixe, quotient en `a/b`."""
    if not info:
        return None

    def short(m: str) -> str:
        return m.split(":", 1)[-1]

    if info.get("measure"):
        return short(info["measure"])
    num, den = info.get("numerator"), info.get("denominator")
    if num and den:
        num = [num] if isinstance(num, str) else num
        den = [den] if isinstance(den, str) else den
        return "*".join(map(short, num)) + "/" + "*".join(map(short, den))
    return None


def _fetch_one(sym: str) -> dict:
    from edgar.xbrl import XBRL
    from edgar.xbrl.xbrl import XBRLAttachments

    from scripts.refresh_presented_statements import (
        STATEMENTS, _annual_filings, _document_units, _plain_facts, _rows, _same,
    )

    same = _annual_filings(sym)
    out: dict = {"form": same[0].form, "filings": []}
    for f in same:
        rec: dict = {"accession_no": f.accession_no, "filing_date": str(f.filing_date)}
        try:
            x = XBRL.from_filing(f)
            plain = _plain_facts(x)
            facts = x.facts.query().to_dataframe().to_dict("records")
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rec["_error"] = f"{type(exc).__name__}: {exc}"
            out["filings"].append(rec)
            continue
        by_fact: dict[tuple[str, str], list[tuple[float, str]]] = {}
        for r in facts:
            v = r.get("numeric_value")
            if r.get("is_dimensioned") or v is None or v != v:
                continue
            key = (str(r.get("concept") or "").replace(":", "_", 1), str(r.get("period_key")))
            by_fact.setdefault(key, []).append((float(v), r.get("unit_ref")))
        rec["period_of_report"] = x.period_of_report
        rec["units"] = x.units
        rec["doc_units"] = _document_units(XBRLAttachments(f.attachments).get("instance").content)
        rec["statements"] = {}
        for st in STATEMENTS:
            try:
                items = x.get_statement(st) or []
                rows = _rows(items, plain)
            except Exception as exc:  # noqa: BLE001
                rec["statements"][st] = {"_error": f"{type(exc).__name__}: {exc}"}
                continue
            kept = []
            for it, row in zip(items, rows):
                if row["dimension"] or not row["concept"]:
                    continue
                refs = it.get("units") or {}
                row["unit_refs"] = {k: refs.get(k) for k in row["values"]}
                row["fact_units"] = {
                    k: sorted({u for fv, u in by_fact.get((row["concept"], k), []) if u and _same(v, fv)})
                    for k, v in row["values"].items()
                }
                kept.append(row)
            rec["statements"][st] = kept
        out["filings"].append(rec)
    return out


def fetch(panel: list[str]) -> dict:
    from edgar import set_identity

    from scripts.refresh_presented_statements import _identity

    set_identity(_identity())
    rows: dict[str, dict] = {}
    for sym in panel:
        try:
            rows[sym] = _fetch_one(sym)
        except Exception as exc:  # noqa: BLE001
            rows[sym] = {"_error": f"{type(exc).__name__}: {exc}"}
        n = len([f for f in rows[sym].get("filings", []) if "statements" in f])
        sys.stdout.write(f"{sym} {n} depots lus {rows[sym].get('_error', '')}\n")
        sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "titles": rows}


# --- analyse (sans reseau) ---------------------------------------------------


def with_units(filing: dict) -> dict:
    """Le depot gele, chaque ligne portant `units` par periode, comme le job le fera."""
    table = filing.get("doc_units") or {}
    statements = {}
    for st, rows in filing["statements"].items():
        if not isinstance(rows, list):
            continue
        statements[st] = [
            {**r, "units": {k: table.get(ref) for k, ref in r["unit_refs"].items()}}
            for r in rows
        ]
    return {**filing, "statements": statements}


def analyse(raw: dict) -> dict:
    from app.services.presented_statements import assemble

    res: dict = {"read_at": raw.get("read_at"), "titles": {}, "u2_cases": [], "u3_cases": [], "u6_cases": []}
    totals = {"cells": 0, "with_unit": 0, "published": 0, "disagree": 0, "unresolved_refs": 0, "declared": 0, "lib_wrong": 0}
    for sym, t in raw["titles"].items():
        filings = [with_units(f) for f in t.get("filings", []) if "statements" in f]
        if not filings:
            res["titles"][sym] = {"filings_read": 0, "error": t.get("_error")}
            continue
        for f in filings:
            for ref, info in (f.get("units") or {}).items():
                totals["declared"] += 1
                if render(info) != f["doc_units"].get(ref):
                    totals["lib_wrong"] += 1
                    res["u6_cases"].append([sym, f["accession_no"], ref, render(info), f["doc_units"].get(ref)])
            for st, rows in f["statements"].items():
                for r in rows:
                    for k, ref in r["unit_refs"].items():
                        if ref and f["doc_units"].get(ref) is None:
                            totals["unresolved_refs"] += 1
                            res["u3_cases"].append([sym, f["accession_no"], st, r["concept"], k, ref])
                        facts = {f["doc_units"].get(u) for u in r["fact_units"].get(k, [])}
                        if not facts:
                            continue
                        totals["published"] += 1
                        if r["units"][k] not in facts:
                            totals["disagree"] += 1
                            res["u2_cases"].append(
                                [sym, f["accession_no"], st, r["concept"], k, r["units"][k], sorted(map(str, facts))])
        by_acc = {f["accession_no"]: f for f in filings}
        assembled = assemble(filings)
        per_statement: dict = {}
        changes, restated_across, without = [], [], []
        size_before = len(json.dumps(assembled, separators=(",", ":"), ensure_ascii=False).encode())
        for st, table in assembled.items():
            seen: dict[str, int] = {}
            for line in table["rows"]:
                if line["abstract"]:
                    continue
                units = []
                for col, v, acc in zip(table["columns"], line["values"], line["origin"]):
                    unit = None
                    if v is not None:
                        row = next(r for r in by_acc[acc]["statements"][st] if r["concept"] == line["concept"])
                        unit = row["units"].get(col["period"])
                        totals["cells"] += 1
                        if unit is None:
                            without.append([st, line["concept"], col["fiscal_year_end"]])
                        else:
                            totals["with_unit"] += 1
                            seen[unit] = seen.get(unit, 0) + 1
                    units.append(unit)
                line["units"] = units
                if len({u for u in units if u}) > 1:
                    changes.append([st, line["concept"], units])
                for entry in line["restated"]:
                    col = table["columns"][entry["column"]]
                    first = next(r for r in by_acc[entry["first_reported_in"]]["statements"][st]
                                 if r["concept"] == line["concept"])
                    pair = [units[entry["column"]], first["units"].get(col["period"])]
                    if pair[0] != pair[1]:
                        restated_across.append([st, line["concept"], col["fiscal_year_end"], pair])
            per_statement[st] = seen
        size_after = len(json.dumps(assembled, separators=(",", ":"), ensure_ascii=False).encode())
        res["titles"][sym] = {
            "form": t.get("form"), "filings_read": len(filings), "units_by_statement": per_statement,
            "cells_without_unit": without, "rows_changing_unit": changes,
            "restated_across_units": restated_across,
            "bytes_before": size_before, "bytes_after": size_after,
        }
    read = [x for x in res["titles"].values() if x["filings_read"]]
    res["U1"] = {"cells": totals["cells"], "with_unit": totals["with_unit"]}
    res["U2"] = {"published_checked": totals["published"], "disagree": totals["disagree"]}
    res["U3"] = {"unresolved_refs": totals["unresolved_refs"]}
    res["U4"] = {
        "rows_changing_unit": sum(len(x["rows_changing_unit"]) for x in read),
        "restated_across_units": sum(len(x["restated_across_units"]) for x in read),
    }
    res["U6"] = {"declared": totals["declared"], "library_differs": totals["lib_wrong"]}
    res["U5"] = {"max_bytes": max(x["bytes_after"] for x in read), "cap": MCP_CAP}
    return res


def report(res: dict) -> None:
    w = sys.stdout.write
    w(f"lu le {res['read_at']}\n")
    for k in ("U1", "U2", "U3", "U4", "U5", "U6"):
        w(f"{k} {res[k]}\n")
    for sym, t in res["titles"].items():
        if not t["filings_read"]:
            w(f"{sym} NON LU {t.get('error')}\n")
            continue
        w(f"{sym:5} {t['form']} depots={t['filings_read']} {t['units_by_statement']}\n")
        w(f"      sans_unite={len(t['cells_without_unit'])} lignes_changeantes={len(t['rows_changing_unit'])} "
          f"retraite_entre_unites={len(t['restated_across_units'])} octets {t['bytes_before']} -> {t['bytes_after']}\n")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    if args.fetch:
        from scripts.refresh_presented_statements import _identity

        if not _identity():
            sys.stderr.write("EDGAR_IDENTITY ou SEC_EDGAR_USER_AGENT requis\n")
            return 3
        raw = fetch(PANEL + PANEL_NEW)
        if not any("statements" in f for t in raw["titles"].values() for f in t.get("filings", [])):
            sys.stderr.write("aucun titre n'a repondu : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    if not RAW.exists():
        sys.stderr.write(f"gel absent : {RAW}\n")
        return 3
    res = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    report(res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
