"""D33 — Phase 0 : le total du passif reconstruit par différence.

`ticker_tear_sheet("EOG")` et `("KEX")` servent un Altman `null` faute du tag
`Liabilities`. Cette sonde mesure, sur les émetteurs qui le déposent, si
`LiabilitiesAndStockholdersEquity − fonds propres − fonds propres temporaires`
le redonne, et ce que la formule rend là où il manque. Protocole et critères,
écrits avant la lecture : `docs/phase0/passif-reconstruit.md`.

    python -m scripts.measure_passif_reconstruit --archive mesures/companyfacts.zip

Hors réseau : l'archive seule.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.quality_scores import DOMESTIC_ANNUAL_FORMS  # noqa: E402

OUT_JSON = Path("docs/phase0/passif-reconstruit.json")
FILED_SINCE = "2024-01-01"
NAMED = ("EOG", "KEX")

LSE = "LiabilitiesAndStockholdersEquity"
LIAB = "Liabilities"
LIAB_CURRENT = "LiabilitiesCurrent"
EQ_TOTAL = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"
EQ_PARENT = "StockholdersEquity"
MINORITY = "MinorityInterest"
TEMP_TOTAL = "TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterest"
TEMP_PARTS = ("TemporaryEquityCarryingAmountAttributableToParent",
              "RedeemableNoncontrollingInterestEquityCarryingAmount")
TAGS = (LSE, LIAB, LIAB_CURRENT, EQ_TOTAL, EQ_PARENT, MINORITY, TEMP_TOTAL, *TEMP_PARTS)

C1_TOL = 0.01
C1_SHARE = 0.95
EXACT_TOL = 0.001
C2_SHARE = 0.80
C3_SHARE = 0.98
Z2_X4 = 1.05
DZ2_NOTABLE = 0.10


class Ambiguous(Exception):
    pass


def _rows(gaap: dict[str, Any], tag: str) -> list[dict[str, Any]]:
    return ((gaap.get(tag) or {}).get("units") or {}).get("USD") or []


def balance_sheet(gaap: dict[str, Any]) -> tuple[str, str, str] | None:
    """(accn, fin, forme) : dernier dépôt annuel domestique depuis 2024 portant LSE."""
    best = None
    for row in _rows(gaap, LSE):
        if row.get("form") not in DOMESTIC_ANNUAL_FORMS or not row.get("end"):
            continue
        if (row.get("filed") or "") < FILED_SINCE:
            continue
        key = (row["filed"], row.get("accn") or "", row["end"])
        if best is None or key > best[0]:
            best = (key, row)
    if best is None:
        return None
    accn = best[1].get("accn")
    end = max(r["end"] for r in _rows(gaap, LSE) if r.get("accn") == accn and r.get("end"))
    return accn, end, best[1]["form"]


def value(gaap: dict[str, Any], tag: str, accn: str, end: str) -> float | None:
    vals = {float(r["val"]) for r in _rows(gaap, tag)
            if r.get("accn") == accn and r.get("end") == end and "start" not in r
            and r.get("val") is not None}
    if len(vals) > 1:
        raise Ambiguous(tag)
    return next(iter(vals)) if vals else None


def reconstruct(v: dict[str, float | None]) -> dict[str, Any]:
    if v[LSE] is None:
        return {"l_star": None, "reason": "no_lse"}
    minority_missing = False
    if v[EQ_TOTAL] is not None:
        equity, equity_rule = v[EQ_TOTAL], "total"
    elif v[EQ_PARENT] is not None:
        minority_missing = v[MINORITY] is None
        equity, equity_rule = v[EQ_PARENT] + (v[MINORITY] or 0.0), "parent_plus_minority"
    else:
        return {"l_star": None, "reason": "no_equity"}
    if v[TEMP_TOTAL] is not None:
        temp, temp_rule = v[TEMP_TOTAL], "total"
    else:
        parts = [v[t] for t in TEMP_PARTS if v[t] is not None]
        temp, temp_rule = sum(parts), ("parts" if parts else "none")
    return {"l_star": v[LSE] - equity - temp, "reason": None, "equity_rule": equity_rule,
            "temp_rule": temp_rule, "minority_missing": minority_missing}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()

    counts = {"files": 0, "unreadable": 0, "no_gaap": 0, "no_balance_sheet": 0,
              "ambiguous": 0, "A_non_reconstructible": 0, "A_non_positive": 0,
              "B_non_reconstructible": 0}
    reasons: dict[str, int] = {}
    a_lines: list[dict[str, Any]] = []
    b_lines: list[dict[str, Any]] = []
    with zipfile.ZipFile(args.archive) as zf:
        for name in zf.namelist():
            if not name.startswith("CIK") or not name.endswith(".json"):
                continue
            counts["files"] += 1
            try:
                raw = json.loads(zf.read(name))
            except Exception:  # noqa: BLE001 - compté
                counts["unreadable"] += 1
                continue
            gaap = (raw.get("facts") or {}).get("us-gaap")
            if not gaap:
                counts["no_gaap"] += 1
                continue
            sheet = balance_sheet(gaap)
            if sheet is None:
                counts["no_balance_sheet"] += 1
                continue
            accn, end, form = sheet
            try:
                v = {tag: value(gaap, tag, accn, end) for tag in TAGS}
            except Ambiguous:
                counts["ambiguous"] += 1
                continue
            rec = reconstruct(v)
            line = {"cik": int(raw.get("cik") or name[3:13]), "entity": raw.get("entityName"),
                    "accn": accn, "end": end, "form": form,
                    "values": {k: x for k, x in v.items() if x is not None}, **rec}
            if v[LIAB] is not None:
                if rec["l_star"] is None:
                    counts["A_non_reconstructible"] += 1
                    reasons["A_" + rec["reason"]] = reasons.get("A_" + rec["reason"], 0) + 1
                    continue
                if v[LIAB] <= 0:
                    counts["A_non_positive"] += 1
                    continue
                line["e"] = abs(rec["l_star"] - v[LIAB]) / v[LIAB]
                line["signed"] = (rec["l_star"] - v[LIAB]) / v[LIAB]
                eq = v[EQ_PARENT]
                line["dz2"] = (Z2_X4 * abs(eq) * abs(1 / rec["l_star"] - 1 / v[LIAB])
                               if eq is not None and rec["l_star"] > 0 else None)
                a_lines.append(line)
            else:
                if rec["l_star"] is None:
                    counts["B_non_reconstructible"] += 1
                    reasons["B_" + rec["reason"]] = reasons.get("B_" + rec["reason"], 0) + 1
                cl = v[LIAB_CURRENT]
                line["bracket"] = (None if cl is None or rec["l_star"] is None
                                   else cl <= rec["l_star"] <= v[LSE])
                b_lines.append(line)

    n_a = len(a_lines)
    within = sum(1 for r in a_lines if r["e"] <= C1_TOL)
    exact = sum(1 for r in a_lines if r["e"] <= EXACT_TOL)
    n_b = len(b_lines)
    b_ok = sum(1 for r in b_lines if r["l_star"] is not None)
    bracket = [r for r in b_lines if r["bracket"] is not None]
    bracket_ok = sum(1 for r in bracket if r["bracket"])

    named: dict[str, Any] = {}
    for sym in NAMED:
        hits = [r for r in a_lines + b_lines if _matches(r["entity"], sym)]
        named[sym] = hits

    c1 = n_a > 0 and within / n_a >= C1_SHARE
    named_ok = all(any(h["l_star"] is not None and "e" not in h for h in named[s]) for s in NAMED)
    c2 = n_b > 0 and b_ok / n_b >= C2_SHARE and named_ok
    c3 = bool(bracket) and bracket_ok / len(bracket) >= C3_SHARE

    dz = [r["dz2"] for r in a_lines if r.get("dz2") is not None]
    out = {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive": str(args.archive),
        "counts": {**counts, "A": n_a, "B": n_b, "reasons": reasons},
        "C1": {"within_1pct": within, "exact_0_1pct": exact, "share": within / n_a if n_a else None,
               "exact_share": exact / n_a if n_a else None, "passes": c1},
        "C2": {"computable": b_ok, "share": b_ok / n_b if n_b else None,
               "named_computable": named_ok, "passes": c2},
        "C3": {"checked": len(bracket), "inside": bracket_ok,
               "share": bracket_ok / len(bracket) if bracket else None, "passes": c3},
        "passes": c1 and c2 and c3,
        "side": {
            "A_dz2_readable": len(dz),
            "A_dz2_notable": sum(1 for x in dz if x >= DZ2_NOTABLE),
            "A_over_1pct_minority_missing": sum(1 for r in a_lines
                                                if r["e"] > C1_TOL and r["minority_missing"]),
            "A_over_1pct": n_a - within,
            "A_signed_over_1pct_positive": sum(1 for r in a_lines if r["e"] > C1_TOL and r["signed"] > 0),
            "B_bracket_outside": len(bracket) - bracket_ok,
            # Constaté APRÈS la lecture, donc sans effet sur C3 : l'encadrement
            # `L* ≤ LSE` du protocole est faux quand les fonds propres sont
            # négatifs (le passif dépasse alors le total du bilan).
            "B_bracket_outside_negative_equity": sum(
                1 for r in bracket if not r["bracket"] and _equity(r) is not None and _equity(r) < 0),
            "B_bracket_outside_below_current": sum(
                1 for r in bracket if not r["bracket"] and r["l_star"] < r["values"][LIAB_CURRENT]),
            # Décompte lexical, pas une classification : les noms d'entité qui
            # portent « Acquisition » (les sociétés d'acquisition à vocation
            # spéciale s'appellent presque toutes ainsi).
            "A_over_1pct_name_acquisition": sum(
                1 for r in a_lines if r["e"] > C1_TOL and "ACQUISITION" in (r["entity"] or "").upper()),
            "A_name_acquisition": sum(1 for r in a_lines if "ACQUISITION" in (r["entity"] or "").upper()),
        },
        "A_over_1pct": [_compact(r) for r in sorted(a_lines, key=lambda r: r["e"], reverse=True)
                        if r["e"] > C1_TOL],
        "B_outside": [_compact(r) for r in bracket if not r["bracket"]],
        "named": named,
        "seconds": round(time.monotonic() - started),
    }
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"ecrit {OUT_JSON} en {out['seconds']} s\n")
    return 0


def _equity(r: dict[str, Any]) -> float | None:
    v = r["values"]
    return v.get(EQ_TOTAL, v.get(EQ_PARENT))


def _compact(r: dict[str, Any]) -> dict[str, Any]:
    keep = ("cik", "entity", "end", "e", "signed", "dz2", "l_star", "equity_rule", "temp_rule",
            "minority_missing")
    return {**{k: r[k] for k in keep if k in r}, "tags": sorted(r["values"])}


# L'archive ne porte pas de symbole : EOG et KEX s'y retrouvent par le nom
# d'entité qu'elle dépose (`entityName`).
ENTITY_NAMES = {"EOG": "EOG RESOURCES", "KEX": "KIRBY CORP"}


def _matches(entity: str | None, sym: str) -> bool:
    return bool(entity) and entity.upper().startswith(ENTITY_NAMES[sym])


if __name__ == "__main__":
    sys.exit(main())
