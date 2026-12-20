"""Phase 0 de la dette D159 — créances et actions de fin d'exercice sous d'autres tags.

Protocole : `docs/phase0/creances-actions-bsx.md` (commité avant la lecture).

    python -m scripts.measure_creances_actions --archive mesures/companyfacts.zip

Hors réseau. Sort en 3 sans rien écrire si l'archive manque ou n'en est pas une.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from app.services import xbrl_facts as xf
from scripts.measure_chaines_bulk import ArchiveError, decide, is_exact, iter_archive, measure_candidate

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "creances-actions-bsx.json"
BSX = "0000885725"

NOTES = "AccountsNotesAndLoansReceivableNetCurrent"
GROSS = "AccountsReceivableGrossCurrent"
ALLOWANCE = "AllowanceForDoubtfulAccountsReceivableCurrent"
NET = "AccountsReceivableNetCurrent"
ISSUED = "CommonStockSharesIssued"
TREASURY = ("TreasuryStockCommonShares", "TreasuryStockShares", "TreasuryStockNumberOfSharesHeld")

I_EXACT_SHARE = 0.95
I1_MIN_PAIRS, I1_MIN_ENTITIES = 30, 10
I2_MIN_PAIRS = 10


def points(gaap: dict[str, Any], tag: str, unit: str, closings: frozenset[str]) -> dict[tuple[str, str], float]:
    """{(clôture, dépôt): valeur} des rapports annuels, hors clôture écarté."""
    years = {xf.fiscal_year_of(c) for c in closings}
    out: dict[tuple[str, str], float] = {}
    for row in ((gaap.get(tag) or {}).get("units") or {}).get(unit) or ():
        if (row.get("start") or not xf._is_annual_report(row) or row.get("val") is None
                or not row.get("filed") or xf._off_closing(row, closings, years)):
            continue
        out[(str(row["end"]), f"{row['filed']}|{row.get('accn')}")] = float(row["val"])
    return out


def latest(rows: dict[tuple[str, str], float]) -> dict[int, float]:
    """Par exercice, la valeur du dépôt le plus récent."""
    best: dict[int, tuple[str, float]] = {}
    for (end, filing), value in rows.items():
        year = int(end[:4])
        if year not in best or filing > best[year][0]:
            best[year] = (filing, value)
    return {year: value for year, (_, value) in best.items()}


def candidates(facts: dict[str, Any], currency: str, closings: frozenset[str]) -> dict[str, dict[int, float]]:
    gaap = (facts.get("facts") or {}).get(xf.USGAAP) or {}

    def pts(tag: str, unit: str = currency) -> dict[tuple[str, str], float]:
        return points(gaap, tag, unit, closings)

    notes, gross, allowance, net = pts(NOTES), pts(GROSS), pts(ALLOWANCE), pts(NET)
    gross_less = {k: gross[k] - allowance[k] for k in gross.keys() & allowance.keys()}
    issued = pts(ISSUED, "shares")
    treasury: dict[tuple[str, str], float] = {}
    for tag in TREASURY:
        for key, value in pts(tag, "shares").items():
            treasury.setdefault(key, value)
    return {
        "A1": latest(notes),
        "A2": latest({k: v for k, v in notes.items() if k in gross_less and is_exact(v, gross_less[k])}),
        "I1": latest({k: gross_less[k] for k in gross_less if k in net}),
        "I1_net": latest({k: net[k] for k in gross_less if k in net}),
        "B": latest({k: issued[k] - abs(treasury[k]) for k in issued.keys() & treasury.keys()}),
    }


def read_entity(facts: dict[str, Any]) -> dict[str, Any] | None:
    taxonomy, currency = xf.profile(facts)
    if not currency:
        return None
    order = xf.taxonomy_order(taxonomy)
    closings = xf.fiscal_year_ends(facts)
    cand = candidates(facts, currency, closings)
    if not any(cand.values()):
        return {}

    def served(name: str) -> dict[int, float]:
        rows, _ = xf.build_concept(facts, xf.CONCEPTS[name], currency, order, closings)
        return {r["year"]: r["value"] for r in rows}

    receivable, shares = served("accounts_receivable"), served("shares_outstanding_end")
    base = {"A1": receivable, "A2": receivable, "I1": cand.pop("I1_net"), "B": shares}
    return {cid: {"served": base[cid], "candidate": series} for cid, series in cand.items() if series}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    counts: Counter[str] = Counter()
    rows: dict[str, list[dict[str, Any]]] = {"A1": [], "A2": [], "I1": [], "B": []}
    bsx: dict[str, Any] | None = None
    try:
        for cik, facts in iter_archive(args.archive):
            counts["members"] += 1
            if facts is None:
                counts["unreadable"] += 1
                continue
            rec = read_entity(facts)
            if rec is None:
                counts["no_currency"] += 1
                continue
            counts["read"] += 1
            if cik == BSX:
                bsx = rec
                continue
            for cid, series in rec.items():
                rows[cid].append({"cik": cik, "name": facts.get("entityName"), **series})
    except ArchiveError as exc:
        sys.stdout.write(f"{exc}\n".encode("ascii", "replace").decode("ascii"))
        return 3

    stats = {cid: measure_candidate(entries) for cid, entries in rows.items()}
    i1, i2 = stats["I1"], stats["A2"]
    i1_ok = (i1["overlap_pairs"] >= I1_MIN_PAIRS and i1["overlap_entities"] >= I1_MIN_ENTITIES
             and i1["exact_share"] >= I_EXACT_SHARE)
    i2_judged = i2["overlap_pairs"] >= I2_MIN_PAIRS
    i2_ok = not i2_judged or i2["exact_share"] >= I_EXACT_SHARE
    result = {
        "protocol": "docs/phase0/creances-actions-bsx.md",
        "counts": dict(counts),
        "stats": stats,
        "verdicts": {"A1": decide(stats["A1"]), "B": decide(stats["B"]),
                     "A2": "adopt" if i1_ok and i2_ok else "reject"},
        "A2_conditions": {"I1": i1_ok, "I2": i2_ok if i2_judged else None},
        "bsx": bsx,
        # Les couples non exacts, pour relire le sens des écarts.
        "mismatches": {
            cid: [
                {"cik": r["cik"], "name": r["name"], "year": y, "served": r["served"][y], "candidate": v}
                for r in entries for y, v in sorted(r["candidate"].items())
                if y in r["served"] and not is_exact(v, r["served"][y])
            ][:400]
            for cid, entries in rows.items()
        },
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"{result['verdicts']} {result['A2_conditions']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
