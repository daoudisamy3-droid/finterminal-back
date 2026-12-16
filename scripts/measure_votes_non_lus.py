"""D214 : des tableaux de votes entiers ne sont pas lus (C, SBUX, SHOP, PFE, DE).

    python -m scripts.measure_votes_non_lus --fetch        # lit la SEC, fige les deux panels neufs
    python -m scripts.measure_votes_non_lus                # analyse les gels, ecrit le resume
    python -m scripts.measure_votes_non_lus --panel neuf   # n'affiche que ce panel, en detail

Chaque tableau gele est lu par `meeting_votes` d'avant le lot (`BEFORE`) et par le courant.
Protocole et criteres : docs/phase0/votes-non-lus.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import types
from pathlib import Path
from typing import Any

from app.services import meeting_votes
from scripts import measure_voix_pourcentages as d212

ROOT = Path(__file__).resolve().parents[1]
SEEN = d212.RAW
RAWS = {"neuf": ROOT / "docs" / "phase0" / "votes-non-lus-brut.json",
        "neuf2": ROOT / "docs" / "phase0" / "votes-non-lus-brut-2.json"}
OUT = ROOT / "docs" / "phase0" / "votes-non-lus.json"
BEFORE = "5eb37bf6"
PANELS = {"neuf": slice(1, 2500, 5), "neuf2": slice(3, 2500, 5)}
KINDS = meeting_votes._VOTE_KINDS
NUMBERS = d212.NUMBERS


def _rows(module: types.ModuleType, table: list[list[str]]) -> tuple[str, list[dict]]:
    read = module.read_table(table)
    if read is None:
        return "none", []
    return read["kind"], read.get("results", read.get("rows", []))


def _numbers(table: list[list[str]]) -> set[float]:
    """Tout nombre ecrit dans le tableau, lu sans aucune regle du module."""
    text = " ".join(c for r in table for c in r)
    return {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def _share_holds(row: dict[str, Any]) -> bool | None:
    """C3 : le pourcentage publie retombe-t-il sur les voix servies ?"""
    if row["pct_published"] is None or not row["for"]:
        return None
    cast = row["for"] + sum(row[k] or 0 for k in ("against", "withheld"))
    bases = (cast, cast + (row["abstain"] or 0),
             cast + (row["abstain"] or 0) + (row["broker_non_votes"] or 0))
    return any(abs(100 * row["for"] / b - row["pct_published"]) <= 0.1 for b in bases)


def _total_holds(table: list[list[str]], rows: list[dict]) -> list[bool]:
    """C3 : sous un intitule « Total », la derniere case vaut la somme des voix."""
    head = next((r for r in table if r and re.match(r"^total$", r[-1], re.I)), None)
    if head is None:
        return []
    last = [n[1] for r in table if (n := meeting_votes._value(r[-1])) and n[0] == "n"]
    return [sum(r[k] or 0 for k in KINDS) == t for r, t in zip(rows, last)] if len(last) == len(rows) else [False]


def analyse(panel: dict[str, dict], before: types.ModuleType) -> dict[str, Any]:
    out: dict[str, Any] = {k: [] for k in ("C1_lost", "C1_changed", "C2_not_written", "C3_share", "C3_total",
                                           "labels_changed", "gained", "still_unread")}
    count = dict.fromkeys(("filings", "tables", "unread_before", "unread_after", "results_before",
                           "results_after", "share_checked", "total_checked"), 0)
    for symbol, row in panel.items():
        count["filings"] += "tables" in row
        for table in row.get("tables", []):
            count["tables"] += 1
            (_, old), (kind, new) = _rows(before, table), _rows(meeting_votes, table)
            count["unread_before"] += not old
            count["unread_after"] += not new
            if not new:
                out["still_unread"].append([symbol, table[:4]])
            if kind != "votes":
                if old != new:
                    out["C1_lost"].append([symbol, old, new])
                continue
            count["results_before"] += len(old)
            count["results_after"] += len(new)
            served = [tuple(r[k] for k in NUMBERS) for r in new]
            for r in old:
                key = tuple(r[k] for k in NUMBERS)
                if key not in served:
                    same = [s for s in new if s["for"] == r["for"]]
                    out["C1_changed" if same else "C1_lost"].append(
                        [symbol, r["label"], key, [tuple(s[k] for k in NUMBERS) for s in same]])
            if len(old) == len(new):
                out["labels_changed"] += [[symbol, a["label"], b["label"]] for a, b in zip(old, new)
                                          if a["label"] != b["label"]]
            elif not old:
                out["gained"].append([symbol, table[:3], [[r["label"], *(r[k] for k in NUMBERS)] for r in new[:3]]])
            written = _numbers(table)
            for r in new:
                out["C2_not_written"] += [[symbol, r["label"], r[k]] for k in NUMBERS
                                          if r[k] is not None and float(r[k]) not in written]
                holds = _share_holds(r)
                count["share_checked"] += holds is not None
                if holds is False:
                    out["C3_share"].append([symbol, r["label"], *(r[k] for k in NUMBERS)])
            totals = _total_holds(table, new)
            count["total_checked"] += len(totals)
            if not all(totals):
                out["C3_total"].append([symbol, table[:3]])
    return {**count, **out}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--panel", choices=("travail", *RAWS))
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        if not (os.environ.get("SEC_EDGAR_USER_AGENT") or os.environ.get("EDGAR_IDENTITY")):
            sys.stdout.write("aucune identite SEC : rien ecrit\n")
            return 3
        for name, path in RAWS.items():
            if path.exists():  # un gel ne se relit pas
                continue
            d212.PANELS, d212.EXTRA = {name: PANELS[name]}, {name: ()}
            d212.PAGES = ROOT / "mesures" / "d214"
            raw = d212.fetch()
            rows = raw["panels"][name]
            if sum("_error" in r for r in rows.values()) > len(rows) // 10:
                sys.stdout.write("panel illisible : rien ecrit\n")
                return 3
            path.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    d212.BEFORE = BEFORE
    before = d212._before()
    seen = json.loads(SEEN.read_text(encoding="utf-8"))["panels"]
    panels = {"travail": {s: r for p in seen.values() for s, r in p.items()}}
    for name, path in RAWS.items():
        if args.panel in (None, name):
            if not path.exists():
                sys.stdout.write("gel absent\n")
                return 3
            panels[name] = json.loads(path.read_text(encoding="utf-8"))["panels"][name]
    if args.panel:
        sys.stdout.write(json.dumps(analyse(panels[args.panel], before), ensure_ascii=False) + "\n")
        return 0
    result = {name: analyse(rows, before) for name, rows in panels.items()}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write("ecrit\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
