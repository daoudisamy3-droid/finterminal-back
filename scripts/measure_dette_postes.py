"""D224 — Phase 0 : l'ordre des balises de la dette à long terme, et le plafond
du coût de la dette. Protocole et critères, écrits avant la lecture :
`docs/phase0/dette-postes.md`.

    python -m scripts.extract_dette_postes --archive mesures/companyfacts.zip
    python -m scripts.measure_dette_postes

Réseau : Yahoo, témoin des seuls déposants jugés. Yahoo muet partout : sortie 3,
rien d'écrit.
"""

from __future__ import annotations

import json
import sys
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from scripts.extract_dette_postes import OUT as EXTRACT

OUT_JSON = Path("docs/phase0/dette-postes.json")
TICKERS = Path("mesures/company_tickers_exchange.json")
AUDITED = {"BA", "URI", "CCI", "TMO", "GE", "HD", "LOW", "T", "UNP", "OXY", "DPZ", "MAR", "MU", "VLO"}

NC, T, CL, LB = (
    "LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations",
    "LongTermBorrowings",
)
C, CLC, DC, ST = (
    "LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "DebtCurrent",
    "ShortTermBorrowings",
)
OLD, NEW = (NC, T, CL, LB), (NC, CL, T, LB)
KD_CAP = 0.50
Line = dict[str, Any]


def value(r: Line, tag: str, year: int | None = None) -> float | None:
    point = r["tags"].get(tag, {}).get(str(year or r["year"]))
    return point[0] if point else None


def first(r: Line, tags: tuple[str, ...], year: int | None = None) -> float | None:
    return next((v for t in tags if (v := value(r, t, year)) is not None), None)


def current(r: Line, year: int | None = None) -> float | None:
    """L'arbitrage de `quality_scores.resolve_current_debt`, sur le relevé."""
    total, ltc, stb = value(r, DC, year), first(r, (C, CLC), year), value(r, ST, year)
    if total is not None:
        return total
    return ltc if stb is None else stb if ltc is None else None


def cost_of_debt(r: Line, order: tuple[str, ...]) -> float | None:
    """`dcf.cost_of_debt_effective`, sans le plafond."""
    for year in range(r["year"], r["year"] - 4, -1):
        interest = r["concepts"]["interest_expense"].get(str(year))
        if interest is None:
            continue
        debts = []
        for y in (year, year - 1):
            ltd, cur = first(r, order, y), current(r, y)
            if ltd is not None and cur is not None:
                debts.append(ltd + cur)
        if debts and sum(debts) > 0:
            return interest / (sum(debts) / len(debts))
        if year == r["year"]:
            return None
    return None


def differ(a: float, b: float) -> bool:
    return abs(a - b) > 0.01 * max(abs(a), abs(b))


def yahoo(r: Line) -> dict[str, float | None] | str:
    import yfinance as yf

    warnings.filterwarnings("ignore")
    if not r["symbol"]:
        return "no_symbol"
    end = next(r["tags"][t][str(r["year"])][1] for t in NEW if value(r, t) is not None)
    for attempt in range(3):
        try:
            sheet = yf.Ticker(r["symbol"]).balance_sheet
            break
        except Exception:  # noqa: BLE001 - relu, puis nommé
            time.sleep(2.0 * (attempt + 1))
    else:
        return "yahoo_error"
    for col in sheet.columns:
        if str(col)[:10] == end:
            got = {}
            for name, row in (("long", "Long Term Debt"), ("current", "Current Debt")):
                v = sheet.loc[row, col] if row in sheet.index else None
                got[name] = None if v is None or v != v else float(v)
            return got
    return "no_column_at_end"


def witnessed(rows: list[Line]) -> tuple[list[Line], list[Line]]:
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(yahoo, rows))
    judged, left = [], []
    for r, y in zip(rows, answers):
        out = {"symbol": r["symbol"], "cik": r["cik"], "entity": r["entity"], "year": r["year"],
               "classified": r["classified"],
               **{n: value(r, t) for n, t in (("NC", NC), ("T", T), ("CL", CL), ("C", C),
                                              ("CLC", CLC), ("DC", DC), ("ST", ST))},
               "yahoo": y}
        (judged if isinstance(y, dict) and y["long"] is not None else left).append(out)
    return judged, left


def main() -> int:
    data = json.loads(EXTRACT.read_text(encoding="utf-8"))
    symbols: dict[int, str] = {}
    for row in json.loads(TICKERS.read_text(encoding="utf-8"))["data"]:
        symbols.setdefault(int(row[0]), str(row[2]))
    lines = data["lines"]
    for r in lines:
        r["symbol"] = symbols.get(r["cik"])
    audited = [r for r in lines if r["symbol"] in AUDITED]
    fresh = [r for r in lines if r["cik"] % 2 == 1 and r["symbol"] not in AUDITED]

    k12 = [r for r in fresh if value(r, NC) is None and value(r, T) is not None
           and value(r, CL) is not None and differ(value(r, T), value(r, CL))]
    k3 = [r for r in fresh if value(r, NC) is not None and value(r, CL) is not None
          and differ(value(r, NC), value(r, CL))]
    alone = [r for r in fresh if value(r, NC) is None and value(r, CL) is None
             and value(r, T) and (value(r, C) or value(r, CLC) or value(r, DC))]
    (j12, l12), (j3, l3), (ja, la) = witnessed(k12), witnessed(k3), witnessed(alone)
    if not j12 and not j3:
        sys.stdout.write("reseau: Yahoo muet -- sortie 3, rien d'ecrit\n")
        return 3

    worse = []
    for j in j12:
        j["cl_closer"] = abs(j["CL"] - j["yahoo"]["long"]) < abs(j["T"] - j["yahoo"]["long"])
        cur = j["DC"]
        if cur is None:
            ltc = j["C"] if j["C"] is not None else j["CLC"]
            cur = 0.0 if ltc is not None and j["ST"] is not None else (ltc or j["ST"] or 0.0)
        truth = j["yahoo"]["long"] + (j["yahoo"]["current"] or 0.0)
        j["old_error"] = abs(j["T"] + cur - truth) / truth if truth else None
        j["new_error"] = abs(j["CL"] + cur - truth) / truth if truth else None
        if truth and j["new_error"] > j["old_error"] + 0.05:
            worse.append(j["symbol"])
    for j in j3:
        a, b = (abs(j[k] - j["yahoo"]["long"]) for k in ("NC", "CL"))
        j["closer"] = "NC" if a < b else "CL" if b < a else "tie"
    for j in ja:
        c = j["C"] or j["CLC"] or j["DC"]
        j["reads_as"] = ("total" if abs(j["T"] - c - j["yahoo"]["long"]) < abs(j["T"] - j["yahoo"]["long"])
                         else "noncurrent")

    kd = [k for r in fresh if r["classified"] and (k := cost_of_debt(r, NEW)) is not None]
    above = sum(k > KD_CAP for k in kd)
    share1 = sum(j["cl_closer"] for j in j12) / len(j12)
    nc, cl = (sum(j["closer"] == k for j in j3) for k in ("NC", "CL"))
    changed = [(first(r, OLD), first(r, NEW), r) for r in lines if first(r, OLD) != first(r, NEW)]
    out = {
        "archive": data["archive"], "counts": data["counts"], "fresh": len(fresh),
        "K1": {"judged": len(j12), "unwitnessed": len(l12), "cl_closer": share1,
               "passes": len(j12) >= 15 and share1 >= 0.90},
        "K2": {"judged": len(j12), "worse": worse, "passes": len(worse) <= 0.05 * len(j12)},
        "K3": {"judged": len(j3), "unwitnessed": len(l3), "nc_closer": nc, "cl_closer": cl,
               "passes": nc >= cl},
        "K4": {"computed": len(kd), "above_cap": above, "cap": KD_CAP,
               "passes": above <= 0.05 * len(kd)},
        "changed": {
            "issuers": len(changed),
            "classified": sum(r["classified"] for _, _, r in changed),
            "old_over_twice_new": sum(bool(n) and o > 2 * n for o, n, _ in changed),
            "old_under_half_new": sum(o < n / 2 for o, n, _ in changed),
            "falls_to_zero": [r["symbol"] or r["entity"] for o, n, r in changed if o and not n],
        },
        "T_alone_with_current": {
            "issuers": len(alone), "judged": len(ja),
            "total": sum(j["reads_as"] == "total" for j in ja),
            "noncurrent": sum(j["reads_as"] == "noncurrent" for j in ja)},
        "audited": [{"symbol": r["symbol"], "year": r["year"], "old": first(r, OLD),
                     "new": first(r, NEW), "current": current(r),
                     "cost_of_debt_old": cost_of_debt(r, OLD), "cost_of_debt_new": cost_of_debt(r, NEW)}
                    for r in audited],
        "lines": {"K1_K2": j12 + l12, "K3": j3 + l3, "T_alone": ja + la},
    }
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for key in ("K1", "K2", "K3", "K4", "changed", "T_alone_with_current"):
        sys.stdout.write(f"{key} {json.dumps(out[key])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
