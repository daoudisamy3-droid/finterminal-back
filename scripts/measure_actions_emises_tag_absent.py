"""Phase 0 de la dette D170 — émises moins propres, là où le nombre de clôture manque.

Protocole : `docs/phase0/actions-emises-tag-absent.md` (poussé avant la lecture).

    python -m scripts.measure_actions_emises_tag_absent --archive mesures/companyfacts.zip

Hors réseau. Sort en 3 sans rien écrire si l'archive manque ou n'en est pas une.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from statistics import mean
from typing import Any, Callable

from app.services import xbrl_facts as xf
from scripts.measure_actions_emises import BSX, FAR, NEAR, TAG, _by_filing, _gap, _rows, read_entity
from scripts.measure_chaines_bulk import ArchiveError, is_exact, iter_archive

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "actions-emises-tag-absent.json"
EOG = "0000821189"
KNOWN = {BSX, EOG}
EQUITY_TAG = "SharesOutstanding"
EXACT_TOL, W_TOL, W_MARGIN, W_BAND = 0.005, 0.10, 0.02, (0.5, 2.0)
K_SHARE, MIN_ISSUERS = 0.95, 30


def _all_instants(facts: dict[str, Any], tag: str) -> list[dict[str, Any]]:
    """Tous les dépôts, 10-Q compris."""
    node = ((facts.get("facts") or {}).get(xf.USGAAP) or {}).get(tag) or {}
    return [r for r in (node.get("units") or {}).get("shares") or ()
            if r.get("val") and r.get("end") and r.get("accn") and r.get("filed") and not r.get("start")]


def read_rows(facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Un exercice par ligne, au premier rapport annuel qui porte I, N et sa page de garde."""
    rows = [r for r in read_entity(facts) if r["C"] and r["I"] > r["N"]]
    if not rows:
        return []
    equity = _by_filing(_rows(facts, xf.USGAAP, EQUITY_TAG), frozenset(r["end"] for r in rows))
    elsewhere = sorted(_all_instants(facts, TAG), key=lambda r: r["filed"])
    filed = {r["accn"]: r["filed"] for r in _rows(facts, "dei", "EntityCommonStockSharesOutstanding")}
    first: dict[str, dict[str, Any]] = {}
    for r in sorted(rows, key=lambda r: filed.get(r["accn"], "9")):
        if r["end"] in first:
            continue
        judge, source = equity.get((r["accn"], r["end"])), "equity_statement"
        if not judge:
            judge, source = next(((float(o["val"]), "other_filing") for o in elsewhere
                                  if o["end"] == r["end"] and o["accn"] != r["accn"]), (None, None))
        first[r["end"]] = {**r, "S": r["I"] - r["N"], "J": judge, "J_from": source}
    return [first[end] for end in sorted(first)]


def confirmed(r: dict[str, Any], which: str = "S") -> bool:
    return bool(r[which]) and _gap(r["C"], r[which]) <= NEAR


def target(r: dict[str, Any]) -> bool:
    return r["T"] is None and confirmed(r)


def judge_usable(r: dict[str, Any]) -> bool:
    return bool(r["J"]) and _gap(r["J"], r["C"]) <= FAR


def share(rows: list[dict[str, Any]], good: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    by_issuer: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by_issuer[r["cik"]].append(good(r))
    flags = [f for fs in by_issuer.values() for f in fs]
    return {"issuers": len(by_issuer), "exercises": len(flags), "hits": sum(flags),
            "issuer_share": round(mean(mean(fs) for fs in by_issuer.values()), 4) if flags else None,
            "exercise_share": round(mean(flags), 4) if flags else None}


def same_level(r: dict[str, Any]) -> bool:
    return _gap(r["S"], r["J"]) <= EXACT_TOL


def consecutive(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deux exercices de suite, T présent et non suspect : les deux réponses Piotroski."""
    by_issuer: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_issuer[r["cik"]].append(r)
    out = []
    for cik, mine in by_issuer.items():
        mine.sort(key=lambda r: r["end"])
        for a, b in zip(mine, mine[1:]):
            days = (date.fromisoformat(b["end"]) - date.fromisoformat(a["end"])).days
            if 330 <= days <= 400 and all(
                    r["T"] and confirmed(r) and not is_exact(r["T"], r["I"]) for r in (a, b)):
                out.append({"cik": cik, "end": b["end"], "by_s": b["S"] <= a["S"], "by_t": b["T"] <= a["T"]})
    return out


def weighted_near(rows: list[dict[str, Any]], which: str) -> dict[str, Any]:
    usable = [r for r in rows if r["W"] and W_BAND[0] <= r["W"] / r[which] <= W_BAND[1]]
    return share(usable, lambda r: _gap(r["W"], r[which]) <= W_TOL)


def judge(rows: list[dict[str, Any]]) -> dict[str, Any]:
    panel = [r for r in rows if r["cik"] not in KNOWN]
    aimed = [r for r in panel if target(r)]
    judged = [r for r in aimed if judge_usable(r)]
    level = share(judged, same_level)
    sign = share(consecutive(panel), lambda p: p["by_s"] == p["by_t"])
    w_s = weighted_near(aimed, "S")
    w_t = weighted_near([r for r in panel if r["T"] and confirmed(r, "T")], "T")

    def held(k: dict[str, Any], *names: str) -> bool:
        return k["issuers"] >= MIN_ISSUERS and all(k[n] >= K_SHARE for n in names)

    out: dict[str, Any] = {
        "population": {"issuers": len({r["cik"] for r in aimed}), "exercises": len(aimed),
                       "judge_missing": sum(not r["J"] for r in aimed),
                       "judge_set_aside": sum(bool(r["J"]) and not judge_usable(r) for r in aimed),
                       "judge_from": dict(Counter(r["J_from"] for r in judged))},
        "level": level, "level_with_set_aside": share([r for r in aimed if r["J"]], same_level),
        "level_by_source": {s: share([r for r in judged if r["J_from"] == s], same_level)
                            for s in ("equity_statement", "other_filing")},
        "sign": sign, "weighted": {"S": w_s, "T": w_t},
        "K0": level["issuers"] >= MIN_ISSUERS,
        "K1": held(level, "issuer_share", "exercise_share"),
        "K2": held(sign, "issuer_share"),
        "K3": bool(w_s["issuers"] >= MIN_ISSUERS and w_t["issuers"]
                   and w_s["issuer_share"] >= w_t["issuer_share"] - W_MARGIN),
    }
    out["passes"] = all(out[k] for k in ("K0", "K1", "K2", "K3"))
    return out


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
            rows += [{"cik": cik, "name": facts.get("entityName"), **r} for r in read_rows(facts)]
    except ArchiveError as exc:
        sys.stdout.write(f"{exc}\n".encode("ascii", "replace").decode("ascii"))
        return 3
    verdict = judge(rows)
    misses = [r for r in rows if r["cik"] not in KNOWN and target(r) and judge_usable(r) and not same_level(r)]
    result = {
        "protocol": "docs/phase0/actions-emises-tag-absent.md",
        "counts": {**counts, "rows": len(rows)},
        **verdict,
        "known": [r for r in rows if r["cik"] in KNOWN],
        "level_misses": misses,
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({"counts": result["counts"], **verdict}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
