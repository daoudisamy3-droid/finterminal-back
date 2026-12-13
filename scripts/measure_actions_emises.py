"""Phase 0 de la dette D160 — actions émises déposées comme actions en circulation.

Protocole : `docs/phase0/actions-emises.md` (commité avant la lecture).

    python -m scripts.measure_actions_emises --archive mesures/companyfacts.zip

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
from scripts.measure_chaines_bulk import ArchiveError, is_exact, iter_archive

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "actions-emises.json"
BOEING, BSX = "0000012927", "0000885725"

TAG = "CommonStockSharesOutstanding"
ISSUED = "CommonStockSharesIssued"
TREASURY = ("TreasuryStockCommonShares", "TreasuryStockShares", "TreasuryStockNumberOfSharesHeld")
WEIGHTED = "WeightedAverageNumberOfSharesOutstandingBasic"
COVER = "EntityCommonStockSharesOutstanding"

NEAR, FAR = 0.02, 0.05
COVER_MAX_DAYS = 150
K_SHARE, MIN_PAIRS, MIN_ENTITIES = 0.95, 30, 10
K3_TOL = 0.005


def _rows(facts: dict[str, Any], taxonomy: str, tag: str) -> list[dict[str, Any]]:
    node = ((facts.get("facts") or {}).get(taxonomy) or {}).get(tag) or {}
    return [r for r in (node.get("units") or {}).get("shares") or ()
            if xf._is_annual_report(r) and r.get("val") is not None and r.get("accn") and r.get("end")]


def _by_filing(rows: list[dict[str, Any]], closings: frozenset[str]) -> dict[tuple[str, str], float]:
    return {(r["accn"], r["end"]): float(r["val"]) for r in rows
            if not r.get("start") and r["end"] in closings}


def covers(facts: dict[str, Any]) -> dict[str, tuple[str, float] | None]:
    """{dépôt: (date, nombre)} ; `None` quand le dépôt porte plusieurs nombres."""
    out: dict[str, tuple[str, float] | None] = {}
    for r in _rows(facts, "dei", COVER):
        point = (r["end"], float(r["val"]))
        out[r["accn"]] = point if out.get(r["accn"], point) == point else None
    return out


def read_entity(facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Un exercice par ligne, là où I, N et la page de garde sont du même dépôt."""
    closings = xf.fiscal_year_ends(facts)
    issued = _by_filing(_rows(facts, xf.USGAAP, ISSUED), closings)
    if not issued:
        return []
    tag = _by_filing(_rows(facts, xf.USGAAP, TAG), closings)
    treasury: dict[tuple[str, str], float] = {}
    for name in TREASURY:
        for key, value in _by_filing(_rows(facts, xf.USGAAP, name), closings).items():
            treasury.setdefault(key, abs(value))
    weighted = {(r["accn"], r["end"]): float(r["val"]) for r in _rows(facts, xf.USGAAP, WEIGHTED)
                if xf._is_annual_duration(r)}
    cover = covers(facts)
    out = []
    for key in sorted(issued.keys() & treasury.keys(), key=lambda k: k[1]):
        accn, end = key
        if treasury[key] <= 0:
            continue
        point = cover.get(accn)
        if point and not 0 < (date.fromisoformat(point[0]) - date.fromisoformat(end)).days <= COVER_MAX_DAYS:
            # Un comparatif : la page de garde parle d'un autre exercice.
            continue
        out.append({"accn": accn, "end": end, "T": tag.get(key), "I": issued[key], "N": treasury[key],
                    "C": point[1] if point else None, "W": weighted.get(key)})
    return out


def _gap(a: float, b: float) -> float:
    return abs(a / b - 1) if b > 0 else float("inf")


def classify(r: dict[str, Any]) -> str:
    """Protocole §2."""
    if r["T"] is None or not is_exact(r["T"], r["I"]):
        return "not_suspect"
    if not r["C"]:
        return "no_cover"
    a, b = _gap(r["C"], r["T"]), _gap(r["C"], r["I"] - r["N"])
    if a > FAR and b <= NEAR:
        return "contradicted"
    if a <= NEAR and b > FAR:
        return "confirmed"
    return "undecided"


def _share(rows: list[dict[str, Any]], good) -> dict[str, Any]:
    hits = sum(1 for r in rows if good(r))
    return {"pairs": len(rows), "entities": len({r["cik"] for r in rows}), "hits": hits,
            "share": round(hits / len(rows), 4) if rows else None}


def closer_to_subtraction(r: dict[str, Any]) -> bool:
    return abs(r["W"] - (r["I"] - r["N"])) < abs(r["W"] - r["T"])


def judge(rows: list[dict[str, Any]]) -> dict[str, Any]:
    panel = [r for r in rows if r["cik"] != BOEING]
    contradicted = [r for r in panel if r["class"] == "contradicted"]
    confirmed = [r for r in panel if r["class"] == "confirmed"]
    k0 = {"pairs": len(contradicted), "entities": len({r["cik"] for r in contradicted})}
    k1 = _share([r for r in contradicted if r["W"]], closer_to_subtraction)
    k2 = _share([r for r in confirmed if r["W"]], lambda r: not closer_to_subtraction(r))
    fill = [r for r in rows if r["cik"] != BSX and r["class"] != "contradicted" and r["T"] and r["C"]
            and _gap(r["C"], r["I"] - r["N"]) <= NEAR]
    k3 = _share(fill, lambda r: _gap(r["I"] - r["N"], r["T"]) <= K3_TOL)

    def held(k: dict[str, Any]) -> bool:
        return k["share"] is not None and k["share"] >= K_SHARE

    enough = k0["pairs"] >= MIN_PAIRS and k0["entities"] >= MIN_ENTITIES
    bad = {r["cik"] for r in rows if r["class"] == "contradicted"}
    beside = [r for r in rows if r["cik"] in bad and r["class"] in ("undecided", "no_cover", "confirmed")]
    return {
        "K0": k0, "K1": k1, "K2": k2, "K3": k3,
        "verdict": "none" if not enough else "serve" if held(k1) and held(k2) else "remove",
        "fill_allowed": held(k3) and k3["pairs"] >= MIN_PAIRS and k3["entities"] >= MIN_ENTITIES,
        "beside_contradicted": dict(Counter(r["class"] for r in beside)),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    counts: Counter[str] = Counter()
    rows: list[dict[str, Any]] = []
    try:
        for cik, facts in iter_archive(args.archive):
            counts["members"] += 1
            if facts is None:
                counts["unreadable"] += 1
                continue
            for r in read_entity(facts):
                rows.append({"cik": cik, "name": facts.get("entityName"), **r, "class": classify(r)})
    except ArchiveError as exc:
        sys.stdout.write(f"{exc}\n".encode("ascii", "replace").decode("ascii"))
        return 3
    verdict = judge(rows)
    result = {
        "protocol": "docs/phase0/actions-emises.md",
        "counts": dict(counts),
        "classes": dict(Counter(r["class"] for r in rows)),
        **verdict,
        "bsx": [r for r in rows if r["cik"] == BSX],
        "contradicted": [r for r in rows if r["class"] == "contradicted"],
        "k2_misses": [r for r in rows if r["class"] == "confirmed" and r["W"] and closer_to_subtraction(r)][:100],
        "k3_misses": [r for r in rows if r["cik"] != BSX and r["class"] != "contradicted" and r["T"] and r["C"]
                      and _gap(r["C"], r["I"] - r["N"]) <= NEAR
                      and _gap(r["I"] - r["N"], r["T"]) > K3_TOL][:100],
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: v for k, v in verdict.items()}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
