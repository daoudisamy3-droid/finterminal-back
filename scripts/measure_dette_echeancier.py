"""D224-2 — Phase 0 : `LongTermDebt` seul à côté d'une part courante est-il un
total ? Protocole et critères : `docs/phase0/dette-echeancier.md`.

    python -m scripts.extract_dette_echeancier --archive mesures/companyfacts.zip
    python -m scripts.measure_dette_echeancier --panel vu
    python -m scripts.measure_dette_echeancier --panel neuf
    python -m scripts.measure_dette_echeancier --panel sec      (sans reseau)
    python -m scripts.measure_dette_echeancier --panel effet    (sans reseau)

Réseau : Yahoo, témoin seulement. Yahoo muet partout : sortie 3, rien d'écrit.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import warnings
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from app.services.xbrl_facts import extract_fundamentals
from scripts.extract_dette_echeancier import OUT as EXTRACT

OUT_JSON = Path("docs/phase0/dette-echeancier.json")
ARCHIVE = Path("mesures/companyfacts.zip")
NEAR = 0.01
SAME = 0.02
WITNESS_FROM = 2022
Row = dict[str, Any]


def part(r: Row) -> float | None:
    return r["C"] if r["C"] is not None else r["CLC"]


def own_verdict(r: Row) -> str:
    """Ce que les comptes d'UN exercice prouvent de `LongTermDebt`."""
    t, cur = r["T"], part(r)
    if t in (r["C"], r["CLC"], r["DC"]):
        return "equal"
    if not cur or cur > t:
        return "no_proof"
    for family in ("fixed", "rolling"):
        plan = r["schedule"].get(family, {})
        if "next_12_months" in plan:
            total = sum(plan.values())
            if abs(total - t) <= NEAR * t and abs(total - t) < abs(total - t - cur):
                return "total"
            return "noncurrent" if total >= t + 0.5 * cur else "no_proof"
    return "no_proof"


def ceiling(r: Row) -> float | None:
    """Le passif non courant, ou ce qui le majore quand `Liabilities` manque :
    actif moins capitaux propres compte aussi les minoritaires."""
    sheet = r["sheet"]
    current = sheet.get("LiabilitiesCurrent")
    if current is None:
        return None
    if sheet.get("Liabilities") is not None:
        return sheet["Liabilities"] - current
    if sheet.get("Assets") is None or sheet.get("StockholdersEquity") is None:
        return None
    return sheet["Assets"] - sheet["StockholdersEquity"] - current


def exceeds(r: Row) -> bool:
    """Une ligne non courante ne dépasse jamais le passif non courant."""
    top, cur = ceiling(r), part(r)
    return top is not None and bool(cur) and cur <= r["T"] and r["T"] > (1 + NEAR) * top


def sec_panel(rows: list[Row]) -> dict[str, Any]:
    """Second protocole : la part non courante déposée par l'émetteur est le témoin."""
    told = []
    for r in rows:
        cur = part(r)
        gaps = {"total": abs(r["NC"] - (r["T"] - cur)), "noncurrent": abs(r["NC"] - r["T"])}
        best = min(gaps, key=gaps.__getitem__)
        if gaps[best] <= SAME * r["T"]:
            told.append((r, best))
    inside = sum(truth == "noncurrent" for _, truth in told)
    out: dict[str, Any] = {"rows": len(rows), "judged": len(told), "truth_noncurrent": inside}
    proofs = {"equality": lambda r: r["T"] in (r["C"], r["CLC"]),
              "schedule": lambda r: own_verdict(r) == "total", "ceiling": exceeds}
    for name, proof in proofs.items():
        hits = [(r, truth) for r, truth in told if proof(r)]
        wrong = [r["symbol"] or r["entity"] for r, truth in hits if truth != "total"]
        out[name] = {"told_total": len(hits), "wrong": wrong,
                     "passes": len(hits) >= 15 and len(wrong) <= 0.05 * len(hits)
                     and inside >= 40 and len(wrong) <= 0.05 * inside}
    return out


def serve(ciks: list[int]) -> list[dict[str, Any]]:
    """Le code SERVI, rejoué sur l'archive."""
    out = []
    with zipfile.ZipFile(ARCHIVE) as zf:
        for cik in ciks:
            data = extract_fundamentals(json.loads(zf.read(f"CIK{cik:010d}.json")))
            latest = max(p["year"] for p in data["concepts"]["net_income"]["series"])
            check = data["coverage"]["long_term_debt_check"]
            out.append({"cik": cik, "entity": data["entity_name"], "latest": latest,
                        "removed": check["current_portion_removed"],
                        "undetermined": [u["year"] for u in check["undetermined"]]})
    return out


def effect(ciks: list[int]) -> dict[str, Any]:
    with ProcessPoolExecutor(4) as pool:
        lines = [x for part_ in pool.map(serve, [ciks[i::4] for i in range(4)]) for x in part_]
    now = [(x["entity"], r) for x in lines for r in x["removed"] if r["year"] == x["latest"]]
    return {
        "issuers": len(lines), "issuers_changed": sum(bool(x["removed"]) for x in lines),
        "years_changed": sum(len(x["removed"]) for x in lines),
        "proofs": dict(Counter(r["proof"] for x in lines for r in x["removed"])),
        "negative": sum(r["value_served"] < 0 for x in lines for r in x["removed"]),
        "undetermined_years": sum(len(x["undetermined"]) for x in lines),
        "latest_year_changed": len(now),
        "latest_year_undetermined": [x["entity"] for x in lines if x["latest"] in x["undetermined"]],
        "latest_year": [{"entity": e, **r} for e, r in
                        sorted(now, key=lambda p: -p[1]["current_portion"])],
    }


def witness(r: Row, y: dict[str, float | None]) -> str:
    """La lecture de Yahoo. Sans part courante chez lui, sa ligne longue est le
    total ; a plus de 2 % des deux lectures, il compte une autre dette."""
    t = r["T"]
    cur = part(r) or r["DC"]
    if y["current"] is None:
        gaps = {"total": abs(y["long"] - t), "noncurrent": abs(y["long"] - t - cur)}
    else:
        long = y["long"] or 0.0
        gaps = {"total": abs(long - (t - cur)), "noncurrent": abs(long - t)}
    best = min(gaps, key=gaps.__getitem__)
    return best if gaps[best] <= SAME * t else "other_perimeter"


def sheets(symbol: str) -> dict[str, dict[str, float | None]] | None:
    import yfinance as yf

    warnings.filterwarnings("ignore")
    for attempt in range(3):
        try:
            sheet = yf.Ticker(symbol).balance_sheet
            break
        except Exception:  # noqa: BLE001 - relu, puis compté sans témoin
            time.sleep(2.0 * (attempt + 1))
    else:
        return None
    out = {}
    for col in sheet.columns:
        got = {}
        for name, row in (("long", "Long Term Debt"), ("current", "Current Debt")):
            v = sheet.loc[row, col] if row in sheet.index else None
            got[name] = None if v is None or v != v else float(v)
        out[str(col)[:10]] = got
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--panel", choices=("vu", "neuf", "sec", "effet"), required=True)
    panel = parser.parse_args().panel
    rows = json.loads(EXTRACT.read_text(encoding="utf-8"))
    if panel == "effet":
        out = effect(sorted({r["cik"] for r in rows if r["NC"] is None}))
    elif panel == "sec":
        out = sec_panel([r for r in rows if r["NC"] is not None])
    if panel in ("sec", "effet"):
        done = json.loads(OUT_JSON.read_text(encoding="utf-8"))
        done[panel] = out
        OUT_JSON.write_text(json.dumps(done, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(json.dumps(out, indent=1) + "\n")
        return 0
    rows = [r for r in rows if r["NC"] is None]
    for r in rows:
        r["verdict"] = own_verdict(r)
    # Un exercice par émetteur, le plus récent : deux clôtures d'une même société
    # ne sont pas deux preuves.
    chosen: dict[int, Row] = {}
    for r in rows:
        if (r["latest_alone"] == (panel == "vu") and r["symbol"] and r["year"] >= WITNESS_FROM
                and r["verdict"] != "no_proof"
                and r["year"] > chosen.get(r["cik"], {"year": 0})["year"]):
            chosen[r["cik"]] = r
    symbols = [r["symbol"] for r in chosen.values()]
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(sheets, symbols))
    judged, unjudged = [], Counter()
    for r, sheet in zip(chosen.values(), answers):
        y = (sheet or {}).get(r["end"])
        if sheet is None or y is None:
            unjudged["yahoo_error" if sheet is None else "no_column_at_end"] += 1
            continue
        # Yahoo ne publie pas de ligne à long terme quand tout est courant.
        if y["long"] is None and y["current"] is None:
            unjudged["no_debt_line"] += 1
            continue
        cur = part(r) or r["DC"]
        truth = (y["long"] or 0.0) + (y["current"] or 0.0)
        served = r["T"] - cur if r["verdict"] != "noncurrent" else r["T"]
        # Deux composantes sans total : l'application sert `null`, rien a juger.
        resolved = r["DC"] if r["DC"] is not None else cur if r["ST"] is None else None
        known = resolved is not None and truth > 0
        judged.append({
            **{k: r[k] for k in ("symbol", "cik", "year", "end", "verdict", "T", "C", "CLC", "DC", "ST")},
            "yahoo": y, "witness": witness(r, y), "served": served,
            "error_before": abs(r["T"] + resolved - truth) / truth if known else None,
            "error_after": abs(served + resolved - truth) / truth if known else None,
        })
    if not judged:
        sys.stdout.write("reseau: Yahoo muet -- sortie 3, rien d'ecrit\n")
        return 3

    def right(group: list[Row], expected: str) -> dict[str, Any]:
        told = [j for j in group if j["witness"] != "other_perimeter"]
        return {"judged": len(told), "right": sum(j["witness"] == expected for j in told),
                "missed": [j["symbol"] for j in told if j["witness"] != expected],
                "other_perimeter": [j["symbol"] for j in group if j["witness"] == "other_perimeter"]}

    changed = [j for j in judged if j["verdict"] != "noncurrent"]
    q1 = right(changed, "total")
    q2 = right([j for j in changed if j["verdict"] == "total"], "total")
    sized = [j for j in changed if j["error_before"] is not None]
    worse = [j["symbol"] for j in sized if j["error_after"] > j["error_before"] + 0.05]
    better = sum(j["error_after"] < j["error_before"] - 0.05 for j in sized)
    out = {
        "judged": dict(Counter(j["verdict"] for j in judged)), "unjudged": dict(unjudged),
        "Q1": {**q1, "passes": q1["judged"] >= 15 and q1["right"] >= 0.90 * q1["judged"]},
        "Q2": {**q2, "passes": q2["judged"] >= 8 and q2["right"] >= 0.85 * q2["judged"]},
        "Q3": {"judged": len(sized), "better": better, "worse": worse,
               "passes": len(worse) <= 0.10 * len(sized)},
        "noncurrent": right([j for j in judged if j["verdict"] == "noncurrent"], "noncurrent"),
        "all_rows": dict(Counter(r["verdict"] for r in rows)),
        "lines": judged,
    }
    done = json.loads(OUT_JSON.read_text(encoding="utf-8")) if OUT_JSON.exists() else {}
    done[panel] = out
    OUT_JSON.write_text(json.dumps(done, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for key in ("judged", "unjudged", "Q1", "Q2", "Q3", "noncurrent", "all_rows"):
        sys.stdout.write(f"{key} {json.dumps(out[key])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
