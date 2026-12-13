"""Phase 0 de la dette D162 — la règle de D161, jugée sur les rapports trimestriels.

Protocole : `docs/phase0/actions-emises-trimestres.md` (commité avant la lecture).

    python -m scripts.measure_actions_emises_trimestres --archive mesures/companyfacts.zip

Hors réseau. Sort en 3 sans rien écrire si l'archive manque ou n'en est pas une.
Les règles et leurs seuils sont ceux de D161, importés et non recopiés.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from app.services import xbrl_facts as xf
from scripts.measure_actions_emises import (
    COVER, ISSUED, K_SHARE, MIN_ENTITIES, MIN_PAIRS, TAG, TREASURY, WEIGHTED, classify,
)
from scripts.measure_actions_emises import read_entity as read_d160
from scripts.measure_actions_emises_sans_tag import KNOWN, closer, right, rule1, rule2, usable
from scripts.measure_actions_emises_sans_tag import next_weighted
from scripts.measure_actions_emises_sans_tag import read_entity as read_annual
from scripts.measure_chaines_bulk import ArchiveError, iter_archive

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "actions-emises-trimestres.json"
EVEREST = "0001095073"
EXCLUDED = KNOWN | {EVEREST}
QUARTER_DAYS = (75, 120)
COVER_MAX_DAYS = 75


def _rows(facts: dict[str, Any], taxonomy: str, tag: str) -> list[dict[str, Any]]:
    node = ((facts.get("facts") or {}).get(taxonomy) or {}).get(tag) or {}
    return [r for r in (node.get("units") or {}).get("shares") or ()
            if r.get("val") is not None and r.get("accn") and r.get("end")]


def _quarterly(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in rows if str(r.get("form") or "").strip().upper().startswith("10-Q")]


def _instants(facts: dict[str, Any], tag: str, closings: frozenset[str]) -> dict[tuple[str, str], float]:
    """Hors clôtures d'exercice : un 10-Q reprend aussi le bilan annuel précédent."""
    return {(r["accn"], r["end"]): float(r["val"]) for r in _quarterly(_rows(facts, xf.USGAAP, tag))
            if not r.get("start") and r["end"] not in closings}


def _is_quarter(r: dict[str, Any]) -> bool:
    if not r.get("start"):
        return False
    days = (date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days
    return QUARTER_DAYS[0] <= days <= QUARTER_DAYS[1]


def read_entity(facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Un trimestre par ligne, là où T, N et une page de garde unique sont du même 10-Q."""
    closings = xf.fiscal_year_ends(facts)
    tag = _instants(facts, TAG, closings)
    treasury: dict[tuple[str, str], float] = {}
    for name in TREASURY:
        for key, value in _instants(facts, name, closings).items():
            treasury.setdefault(key, abs(value))
    keys = tag.keys() & treasury.keys()
    if not keys:
        return []
    issued = _instants(facts, ISSUED, closings)
    averages = [r for r in _rows(facts, xf.USGAAP, WEIGHTED) if _is_quarter(r)]
    weighted = {(r["accn"], r["end"]): float(r["val"]) for r in averages}
    cover: dict[str, tuple[str, float] | None] = {}
    for r in _quarterly(_rows(facts, "dei", COVER)):
        point = (r["end"], float(r["val"]))
        cover[r["accn"]] = point if cover.get(r["accn"], point) == point else None
    out = []
    for key in sorted(keys, key=lambda k: (k[1], k[0])):
        accn, end = key
        point = cover.get(accn)
        if treasury[key] <= 0 or tag[key] <= 0 or not point or not point[1]:
            continue
        if not 0 < (date.fromisoformat(point[0]) - date.fromisoformat(end)).days <= COVER_MAX_DAYS:
            continue
        out.append({"accn": accn, "end": end, "T": tag[key], "N": treasury[key], "C": point[1],
                    "I": issued.get(key), "W": weighted.get(key), "W1": next_weighted(averages, end)})
    return out


def _share(rows: list[dict[str, Any]], good) -> dict[str, Any]:
    """Deux parts : par rapport, et par émetteur (bon si plus de la moitié des siens le sont)."""
    by_issuer: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by_issuer[r["cik"]].append(bool(good(r)))
    hits = sum(sum(v) for v in by_issuer.values())
    good_issuers = sum(1 for v in by_issuer.values() if 2 * sum(v) > len(v))
    n, m = len(rows), len(by_issuer)
    return {
        "reports": n, "hits": hits, "share": round(hits / n, 4) if n else None,
        "issuers": m, "issuer_hits": good_issuers, "issuer_share": round(good_issuers / m, 4) if m else None,
        "held": n >= MIN_PAIRS and m >= MIN_ENTITIES and hits / n >= K_SHARE and good_issuers / m >= K_SHARE,
    }


def judge(rows: list[dict[str, Any]], d160: set[str], rule) -> dict[str, Any]:
    picked = [r for r in rows if r["cik"] not in EXCLUDED and rule(r)]
    target = [r for r in picked if not r["I"] and r["cik"] not in d160]
    issuers = {r["cik"] for r in target}
    return {
        "K0": {"reports": len(target), "issuers": len(issuers),
               "held": len(target) >= MIN_PAIRS and len(issuers) >= MIN_ENTITIES},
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
    annual: list[dict[str, Any]] = []
    d160: set[str] = set()
    seen: set[str] = set()
    try:
        for cik, facts in iter_archive(args.archive):
            counts["members"] += 1
            if facts is None:
                counts["unreadable"] += 1
                continue
            mine = read_entity(facts)
            if not mine:
                continue
            # Un rapport déposé pour deux codes SEC (société et filiale) ne compte qu'une fois.
            fresh = [r for r in mine if r["accn"] not in seen]
            counts["shared_reports"] += len(mine) - len(fresh)
            seen |= {r["accn"] for r in mine}
            name = facts.get("entityName")
            rows += [{"cik": cik, "name": name, **r} for r in fresh]
            if any(classify(r) == "contradicted" for r in read_d160(facts)):
                d160.add(cik)
            if any(rule1(r) for r in fresh):
                annual += [{"cik": cik, "name": name, **r} for r in read_annual(facts) if not r["I"]]
    except ArchiveError as exc:
        sys.stdout.write(f"{exc}\n".encode("ascii", "replace").decode("ascii"))
        return 3
    counts["rows"] = len(rows)
    counts["rows_without_issued"] = sum(1 for r in rows if not r["I"])
    counts["d160_issuers"] = len(d160)
    r1, r2 = judge(rows, d160, rule1), judge(rows, d160, rule2)
    target = [r for r in rows if rule1(r) and not r["I"]]
    issuers = {r["cik"] for r in target}
    result = {
        "protocol": "docs/phase0/actions-emises-trimestres.md",
        "counts": dict(counts),
        "R1": r1, "R2": r2, "verdict": verdict(r1, r2),
        "target_issuers": [
            {"cik": cik, "name": next(r["name"] for r in target if r["cik"] == cik),
             "quarters": sum(1 for r in target if r["cik"] == cik),
             "annual_rule1": [r["end"] for r in annual if r["cik"] == cik and rule1(r)],
             "annual_not_rule1": [r["end"] for r in annual if r["cik"] == cik and not rule1(r)],
             "excluded": cik in EXCLUDED or cik in d160}
            for cik in sorted(issuers)],
        "target": target,
        "false_positives": [r for r in rows if rule1(r) and r["I"] and not right(r)],
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: result[k] for k in ("counts", "R1", "R2", "verdict")}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
