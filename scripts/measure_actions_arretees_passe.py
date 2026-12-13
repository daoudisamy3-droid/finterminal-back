"""Phase 0 de la dette D166 — le repli de D165 rejugé aux exercices précédents.

Protocole : `docs/phase0/actions-cloture-arretees-passe.md` (commité avant la lecture).

    python -m scripts.measure_actions_arretees_passe --archive mesures/companyfacts.zip

Réseau : SEC (`company_tickers.json`) seulement, sous le User-Agent du poste, jamais
imprimé. Erreur réseau persistante : sortie 3, rien d'écrit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean, stdev
from typing import Any

from app.services import xbrl_facts as xf
from scripts import measure_actions_arretees as d165
from scripts import measure_capitalisation_sans_actions as d31

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "actions-cloture-arretees-passe.json"
ORIGINAL_FORMS = ("10-K", "10-KT")
RULES = ("R2", "R3")
MIN_ISSUERS, MARGIN, FLOOR, HISTORY, Z95 = 30, 0.05, 0.85, 0.90, 1.645


def _units(raw: dict[str, Any]):
    for concepts in (raw.get("facts") or {}).values():
        for node in concepts.values():
            yield from ((node or {}).get("units") or {}).values()


def filing_dates(raw: dict[str, Any]) -> list[str]:
    return sorted({r["filed"] for rows in _units(raw) for r in rows
                   if r.get("filed") and r.get("form") in ORIGINAL_FORMS})


def as_filed(raw: dict[str, Any], day: str) -> dict[str, Any]:
    """L'archive telle qu'elle se lisait le jour `day`, ordre des lignes gardé."""
    return {**raw, "facts": {
        taxonomy: {tag: {"units": {unit: [r for r in rows if (r.get("filed") or "9") <= day]
                                   for unit, rows in ((node or {}).get("units") or {}).items()}}
                   for tag, node in concepts.items()}
        for taxonomy, concepts in (raw.get("facts") or {}).items()}}


def latest_year(fundamentals: dict[str, Any]) -> int | None:
    years = [r["year"] for name in ("net_income", "stockholders_equity")
             for r in fundamentals["concepts"][name]["series"]]
    return max(years) if years else None


def read_past(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Une ligne par exercice passé, au premier rapport annuel qui le porte."""
    last = latest_year(xf.extract_fundamentals(raw))
    seen: set[int] = set()
    out = []
    for day in filing_dates(raw):
        past = as_filed(raw, day)
        year = latest_year(xf.extract_fundamentals(past))
        if year is None or last is None or year >= last or year in seen:
            continue
        seen.add(year)
        row = d165.read_issuer(past, judge_raw=raw)
        if row is not None:
            out.append({**row, "year": year, "filed": day})
    return out


def _work(job: tuple[str, list[tuple[str, int]]]) -> list[tuple[str, Any]]:
    archive, scope = job
    out: list[tuple[str, Any]] = []
    with zipfile.ZipFile(archive) as zf:
        for symbol, cik in scope:
            try:
                out.append((symbol, read_past(json.loads(zf.read(f"CIK{cik:010d}.json")))))
            except Exception as exc:  # noqa: BLE001 - compté et nommé
                out.append((symbol, type(exc).__name__))
    return out


def control_by_year(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    counts: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        if r["kind"] == "served" and r["right"] is not None:
            counts[r["year"]][0] += r["right"]
            counts[r["year"]][1] += 1
    return {y: {"right": a, "judged": n, "share": a / n} for y, (a, n) in sorted(counts.items())}


def judge_rule(rows: list[dict[str, Any]], rule: str, control: dict[int, dict[str, Any]]) -> dict[str, Any]:
    covered: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if r["kind"] == "stopped" and rule in r["rules"]:
            covered[r["symbol"]].append(r)
    judged = {s: [r for r in rs if r["right"] is not None and r["year"] in control] for s, rs in covered.items()}
    judged = {s: rs for s, rs in judged.items() if rs}
    right = [mean(float(r["right"]) for r in rs) for rs in judged.values()]
    gaps = [mean(r["right"] - control[r["year"]]["share"] for r in rs) for rs in judged.values()]
    ends = [max(rs, key=lambda r: r["year"]) for rs in covered.values()]
    pairs, close = sum(r["common_years"] for r in ends), sum(r["common_near"] for r in ends)
    bsx = max(judged.get("BSX") or [], key=lambda r: r["year"], default=None)
    n = len(judged)
    low = mean(gaps) - Z95 * stdev(gaps) / math.sqrt(n) if n > 1 else None
    out: dict[str, Any] = {
        "issuers_covered": len(covered), "issuers_judged": n, "exercises_judged": sum(map(len, judged.values())),
        "right_share": round(mean(right), 4) if n else None,
        "control_share": round(mean(right) - mean(gaps), 4) if n else None,
        "gap": round(mean(gaps), 4) if n else None, "gap_low95": round(low, 4) if low is not None else None,
        "pairs": pairs, "pairs_near": close, "history_share": round(close / pairs, 4) if pairs else None,
        "BSX": bsx and {"year": bsx["year"], "right": bsx["right"]},
    }
    out["K0"] = n >= MIN_ISSUERS
    out["K1a"] = low is not None and low > -MARGIN
    out["K1b"] = bool(n) and mean(right) >= FLOOR
    out["K2"] = bool(pairs) and close / pairs >= HISTORY
    out["K3"] = bool(bsx and bsx["right"])
    out["passes"] = all(out[k] for k in ("K0", "K1a", "K1b", "K2", "K3"))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)
    with zipfile.ZipFile(args.archive) as zf:
        available = set(zf.namelist())
    try:
        scope = asyncio.run(d31.read_scope(available))
    except d31.NetworkDown as exc:
        sys.stdout.write(f"reseau: {exc} -- sortie 3, rien d'ecrit\n")
        return 3
    counts: Counter[str] = Counter(scope=len(scope))
    rows: list[dict[str, Any]] = []
    jobs = [(str(args.archive), scope[i:i + 50]) for i in range(0, len(scope), 50)]
    with ProcessPoolExecutor(args.workers) as pool:
        for part in pool.map(_work, jobs):
            for symbol, found in part:
                if isinstance(found, str):
                    counts[f"unreadable_{found}"] += 1
                    continue
                rows.extend({"symbol": symbol, **r} for r in found)
    stopped = [r for r in rows if r["kind"] == "stopped"]
    control = control_by_year(rows)
    read_in_d165 = {r["symbol"] for r in json.loads(d165.OUT.read_text(encoding="utf-8"))["lines"]}
    fresh = [r for r in rows if r["symbol"] not in read_in_d165]
    rules = {rule: judge_rule(rows, rule, control) for rule in RULES}
    result = {
        "protocol": "docs/phase0/actions-cloture-arretees-passe.md",
        "counts": {**counts, "exercises_served": len(rows) - len(stopped), "exercises_stopped": len(stopped),
                   "issuers_stopped": len({r["symbol"] for r in stopped})},
        "control": {str(y): {**c, "share": round(c["share"], 4)} for y, c in control.items()},
        "rules": rules, "retained": next((r for r in RULES if rules[r]["passes"]), None),
        "without_d165_issuers": {rule: judge_rule(fresh, rule, control) for rule in RULES},
        "lines": sorted((r for r in stopped if "R2" in r["rules"]), key=lambda r: (r["symbol"], r["year"])),
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({k: v for k, v in result.items() if k != "lines"}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
