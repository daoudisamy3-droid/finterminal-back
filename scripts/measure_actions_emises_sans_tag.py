"""Phase 0 de la dette D161 — actions émises, chez qui ne dépose pas leur tag.

Protocole : `docs/phase0/actions-emises-sans-tag.md` (commité avant la lecture).

    python -m scripts.measure_actions_emises_sans_tag --archive mesures/companyfacts.zip

Hors réseau. Sort en 3 sans rien écrire si l'archive manque ou n'en est pas une.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from app.services import xbrl_facts as xf
from scripts.measure_actions_emises import (
    BOEING, COVER_MAX_DAYS, FAR, ISSUED, K_SHARE, MIN_ENTITIES, MIN_PAIRS, NEAR, TAG, TREASURY, WEIGHTED,
    _by_filing, _gap, _rows, classify, covers,
)
from scripts.measure_actions_emises import read_entity as read_d160
from scripts.measure_chaines_bulk import ArchiveError, iter_archive

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "actions-emises-sans-tag.json"
KNOWN = {BOEING, "0000051434"}  # International Paper
LABEL_TOL = 0.005
W_BAND = (0.5, 2.0)
NEXT_START_DAYS = 7


def next_weighted(rows: list[dict[str, Any]], end: str) -> float | None:
    """La moyenne de l'exercice qui commence à cette clôture, premier rapport."""
    closing = date.fromisoformat(end)
    found = [r for r in rows
             if 0 <= (date.fromisoformat(r["start"]) - closing).days <= NEXT_START_DAYS]
    return float(min(found, key=lambda r: r["filed"])["val"]) if found else None


def read_entity(facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Un exercice par ligne, là où T, N et une page de garde unique sont du même dépôt."""
    closings = xf.fiscal_year_ends(facts)
    tag = _by_filing(_rows(facts, xf.USGAAP, TAG), closings)
    treasury: dict[tuple[str, str], float] = {}
    for name in TREASURY:
        for key, value in _by_filing(_rows(facts, xf.USGAAP, name), closings).items():
            treasury.setdefault(key, abs(value))
    keys = tag.keys() & treasury.keys()
    if not keys:
        return []
    issued = _by_filing(_rows(facts, xf.USGAAP, ISSUED), closings)
    weighted_rows = [r for r in _rows(facts, xf.USGAAP, WEIGHTED) if xf._is_annual_duration(r)]
    weighted = {(r["accn"], r["end"]): float(r["val"]) for r in weighted_rows}
    cover = covers(facts)
    out = []
    for key in sorted(keys, key=lambda k: (k[1], k[0])):
        accn, end = key
        point = cover.get(accn)
        if treasury[key] <= 0 or tag[key] <= 0 or not point or not point[1]:
            continue
        if not 0 < (date.fromisoformat(point[0]) - date.fromisoformat(end)).days <= COVER_MAX_DAYS:
            continue
        out.append({"accn": accn, "end": end, "T": tag[key], "N": treasury[key], "C": point[1],
                    "I": issued.get(key), "W": weighted.get(key), "W1": next_weighted(weighted_rows, end)})
    return out


def rule1(r: dict[str, Any]) -> bool:
    return _gap(r["C"], r["T"]) > FAR and _gap(r["C"], r["T"] - r["N"]) <= NEAR


def usable(r: dict[str, Any], which: str) -> bool:
    return r[which] is not None and W_BAND[0] <= r[which] / r["T"] <= W_BAND[1]


def closer(r: dict[str, Any], which: str) -> bool:
    return abs(r[which] - (r["T"] - r["N"])) < abs(r[which] - r["T"])


def rule2(r: dict[str, Any]) -> bool:
    return rule1(r) and usable(r, "W") and closer(r, "W")


def right(r: dict[str, Any]) -> bool:
    return _gap(r["T"], r["I"]) <= LABEL_TOL


def _share(rows: list[dict[str, Any]], good) -> dict[str, Any]:
    hits = sum(1 for r in rows if good(r))
    entities = len({r["cik"] for r in rows})
    share = hits / len(rows) if rows else None
    return {"pairs": len(rows), "entities": entities, "hits": hits,
            "share": round(share, 4) if rows else None,
            "held": bool(rows) and share >= K_SHARE and len(rows) >= MIN_PAIRS and entities >= MIN_ENTITIES}


def judge(rows: list[dict[str, Any]], d160: set[str], rule) -> dict[str, Any]:
    """`rows` : toutes les lignes lues ; `d160` : émetteurs déjà contredits."""
    picked = [r for r in rows if r["cik"] not in KNOWN and rule(r)]
    target = [r for r in picked if not r["I"] and r["cik"] not in d160]
    entities = len({r["cik"] for r in target})
    return {
        "K0": {"pairs": len(target), "entities": entities,
               "held": len(target) >= MIN_PAIRS and entities >= MIN_ENTITIES},
        "K1": _share([r for r in picked if r["I"]], right),
        "K2": _share([r for r in target if usable(r, "W")], lambda r: closer(r, "W")),
        "K3": _share([r for r in target if usable(r, "W1")], lambda r: closer(r, "W1")),
        "unusable": {w: sum(1 for r in target if r[w] is not None and not usable(r, w)) for w in ("W", "W1")},
        "missing": {w: sum(1 for r in target if r[w] is None) for w in ("W", "W1")},
        "target_at_d160_issuers": sum(1 for r in picked if not r["I"] and r["cik"] in d160),
    }


def verdict(r1: dict[str, Any], r2: dict[str, Any]) -> str:
    if all(r1[k]["held"] for k in ("K0", "K1", "K2", "K3")):
        return "R1"
    if all(r2[k]["held"] for k in ("K0", "K1", "K3")):
        return "R2"
    return "none"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    counts: Counter[str] = Counter()
    rows: list[dict[str, Any]] = []
    d160: set[str] = set()
    try:
        for cik, facts in iter_archive(args.archive):
            counts["members"] += 1
            if facts is None:
                counts["unreadable"] += 1
                continue
            mine = read_entity(facts)
            if not mine:
                continue
            rows += [{"cik": cik, "name": facts.get("entityName"), **r} for r in mine]
            if any(classify(r) == "contradicted" for r in read_d160(facts)):
                d160.add(cik)
    except ArchiveError as exc:
        sys.stdout.write(f"{exc}\n".encode("ascii", "replace").decode("ascii"))
        return 3
    counts["rows"] = len(rows)
    counts["rows_without_issued"] = sum(1 for r in rows if not r["I"])
    counts["d160_issuers"] = len(d160)
    r1, r2 = judge(rows, d160, rule1), judge(rows, d160, rule2)
    result = {
        "protocol": "docs/phase0/actions-emises-sans-tag.md",
        "counts": dict(counts),
        "R1": r1, "R2": r2, "verdict": verdict(r1, r2),
        "target": [r for r in rows if rule1(r) and not r["I"]],
        "false_positives": [r for r in rows if rule1(r) and r["I"] and not right(r)],
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: result[k] for k in ("counts", "R1", "R2", "verdict")}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
