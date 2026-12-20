"""D235 : le premier trimestre de 16 semaines, et les cumuls de 24 et 36 semaines.

    python -m scripts.measure_trimestre_seize_semaines --extract
    python -m scripts.measure_trimestre_seize_semaines --fetch
    python -m scripts.measure_trimestre_seize_semaines

`--first` rejoue le premier protocole, refuse (§5).

Protocole et critères : `docs/phase0/premier-trimestre-seize-semaines.md`. Les deux
règles sont posées ICI, pour que la mesure se rejoue une fois le module corrigé.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import xbrl_facts as xf  # noqa: E402
from app.services import xbrl_quarters as xq  # noqa: E402
from scripts.measure_cumuls_semaines import ARCHIVE, KNOWN, TICKERS, WORKERS  # noqa: E402
from scripts.measure_cumuls_semaines_depots import rows_of  # noqa: E402
from scripts.measure_douze_mois import frame  # noqa: E402

OUT = Path("docs/phase0/premier-trimestre-seize-semaines.json")
OUT_FIRST = Path("docs/phase0/premier-trimestre-seize-semaines-refuse.json")
YAHOO = Path("docs/phase0/premier-trimestre-seize-semaines-yahoo.json")
SINCE = "2025-03-01"
NEAREST_DAYS = 35
#: Trimestre, six mois, neuf mois, puis le trimestre long et s'il doit commencer
#: au lendemain d'une clôture annuelle de la même balise.
OLD = ((80, 100), (170, 195), (260, 285), None, False)
FIRST = ((80, 100), (160, 200), (245, 285), (105, 120), False)
NEW = ((80, 100), (160, 200), (245, 285), (108, 114), True)
#: Trimestre lu par le premier protocole : juste ou faux, il ne juge plus rien.
READ_ALREADY = ("JACK", "2026-01-18")
LABELS = {
    "revenues": ("income", "Total Revenue"),
    "net_income": ("income", "Net Income"),
    "operating_income": ("income", "Total Operating Income As Reported"),
    "pretax_income": ("income", "Pretax Income"),
    "operating_cash_flow": ("cash", "Operating Cash Flow"),
}


def strict(rows: list[dict[str, Any]], band: tuple[int, int]) -> list[dict[str, Any]]:
    return xq._dedupe([
        r for r in rows if xq._form(r) in xq.STRICT_FORMS and xq._in(xq._days(r), band)])


def singles(rows: list[dict[str, Any]], rule: Any) -> list[dict[str, Any]]:
    """Les trimestres isolés, un par fin : à fin égale, le trimestre court reste."""
    found = {}
    if rule[3]:
        closes = [str(y["end"])[:10] for y in xq._fiscal_years(rows)] if rule[4] else []
        for r in strict(rows, rule[3]):
            if not rule[4] or any(xq._follows(c, r["start"]) for c in closes):
                found[str(r["end"])[:10]] = r
    for r in strict(rows, rule[0]):
        found[str(r["end"])[:10]] = r
    return list(found.values())


def triplets(rows: list[dict[str, Any]], rule: Any) -> dict[str, str]:
    """Par fin de neuf-mois, le verdict du recoupement."""
    checks = xq._nine_month_checks(singles(rows, rule), strict(rows, rule[2]))
    return {c["nine_months_end"]: c["status"] for c in checks.values()}


def quarters(tags: dict[str, list[dict[str, Any]]], rule: Any) -> dict[str, dict[str, Any]]:
    """Les trimestres coalescés d'un poste, comme `build_quarters`, sans le quatrième."""
    merged: dict[str, dict[str, Any]] = {}
    for tag, rows in tags.items():
        found = singles(rows, rule)
        checks = xq._nine_month_checks(found, strict(rows, rule[2]))
        for r in found:
            end = str(r["end"])[:10]
            scale = (checks.get(end) or {}).get("status") == xq.CHECK_SCALE
            merged.setdefault(end, {"tag": tag, "days": xq._days(r), "filed": float(r["val"]),
                                    "value": None if scale else float(r["val"])})
    return merged


def odd(rows: list[dict[str, Any]], rule: Any) -> bool:
    """Un fait que seule la règle candidate lit."""
    def seen(r: Any) -> int:
        return len(singles(rows, r)) + len(strict(rows, r[1])) + len(strict(rows, r[2]))
    return seen(rule) > seen(OLD)


def read_slice(ciks: list[int], rule: Any) -> tuple[Counter[str], list[dict[str, Any]]]:
    control: Counter[str] = Counter()
    out = []
    with zipfile.ZipFile(ARCHIVE) as zf:
        for cik in ciks:
            body = zf.read(f"CIK{cik:010d}.json")
            if b'"10-Q"' not in body:
                continue
            line: dict[str, Any] = {"cik": cik, "triplets": [], "long": [], "changed": [],
                                    "removed": [], "served": {}}
            for name in xq.QUARTER_CONCEPTS:
                tags = {t: rows for t in xf.CONCEPTS[name].usgaap if (rows := rows_of(body, t))}
                for tag, rows in tags.items():
                    before = triplets(rows, OLD)
                    control.update(before.values())
                    if odd(rows, rule):
                        line["triplets"] += [[tag, end, s] for end, s in
                                             triplets(rows, rule).items() if end not in before]
                if not any(odd(rows, rule) for rows in tags.values()):
                    continue
                old, new = quarters(tags, OLD), quarters(tags, rule)
                for end, point in old.items():
                    if point["value"] is None or point["value"] == new[end]["value"]:
                        continue
                    key = "removed" if new[end]["value"] is None else "changed"
                    line[key].append([name, end, point["value"], new[end]["filed"]])
                line["long"] += [[name, end, p["days"], p["value"], p["tag"]]
                                 for end, p in new.items() if xq._in(p["days"], rule[3])]
                line["served"][name] = {e: p["value"] for e, p in old.items()
                                        if e >= SINCE and p["value"] is not None}
            if line["triplets"] or line["long"] or line["changed"] or line["removed"]:
                out.append(line)
    return control, out


def extract(rule: Any, target: Path) -> int:
    started = time.time()
    ciks = [r["cik"] for r in json.loads(KNOWN.read_text(encoding="utf-8"))["issuers"]]
    control: Counter[str] = Counter()
    lines = []
    with ProcessPoolExecutor(WORKERS) as pool:
        for c, part in pool.map(read_slice, [ciks[i::WORKERS] for i in range(WORKERS)],
                                [rule] * WORKERS):
            control += c
            lines += part
    table = json.loads(TICKERS.read_text(encoding="utf-8"))
    at = {f: i for i, f in enumerate(table["fields"])}
    symbols: dict[int, str] = {}
    for row in table["data"]:
        if row[at["exchange"]] in ("NYSE", "Nasdaq"):
            symbols.setdefault(int(row[at["cik"]]), row[at["ticker"]])
    for r in lines:
        r["symbol"] = symbols.get(r["cik"])
    lines.sort(key=lambda r: r["cik"])
    target.write_text(json.dumps({"issuers_read": len(ciks), "control": control,
                                  "issuers": lines}), encoding="utf-8")
    sys.stdout.write(f"{len(lines)} / {len(ciks)} en {time.time() - started:.0f}s\n")
    return 0


def recent(r: dict[str, Any]) -> list[list[Any]]:
    return [x for x in r["long"] if x[1] >= SINCE and x[3] is not None]


def fetch() -> int:
    import yfinance as yf

    def read(symbol: str) -> dict[str, Any]:
        t = yf.Ticker(symbol)
        try:
            return {"income": frame(t.quarterly_income_stmt), "cash": frame(t.quarterly_cashflow)}
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"}

    issuers = json.loads(OUT.read_text(encoding="utf-8"))["issuers"]
    symbols = [r["symbol"] for r in issuers if r["symbol"] and recent(r)]
    with ThreadPoolExecutor(4) as pool:
        out = dict(zip(symbols, pool.map(read, symbols)))
    mute = [s for s, r in out.items() if "error" in r or not r["income"]]
    if len(mute) > len(symbols) // 4:
        sys.stdout.write(f"Yahoo muet sur {len(mute)} / {len(symbols)}, rien ecrit\n")
        return 3
    YAHOO.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    sys.stdout.write(f"{len(symbols)} titres, vides: {mute}\n")
    return 0


def column_of(cells: dict[str, float], end: str, first: bool) -> float | None:
    """La colonne de Yahoo du même mois (premier protocole), ou la plus proche."""
    if first:
        return next((v for d, v in cells.items() if d[:7] == end[:7]), None)
    best = min(cells, key=lambda d: abs((xq._d(d) - xq._d(end)).days), default=None)
    near = best and abs((xq._d(best) - xq._d(end)).days) <= NEAREST_DAYS
    return cells[best] if near else None


def judge(source: Path, first: bool) -> int:
    data = json.loads(source.read_text(encoding="utf-8"))
    yahoo = json.loads(YAHOO.read_text(encoding="utf-8"))
    issuers = data["issuers"]
    new = [(r["cik"], *t) for r in issuers for t in r["triplets"]]
    ok = sum(t[3] == xq.CHECK_CONCORDANT for t in new)
    control = data["control"]
    cells: Counter[str] = Counter()
    wrong = []
    for r in issuers:
        theirs = yahoo.get(r["symbol"]) or {}
        for name, end, days, value, tag in recent(r):
            state, label = LABELS[name]
            column = (theirs.get(state) or {}).get(label) or {}
            mine = column_of(column, end, first)
            others = [(v, column_of(column, e, first)) for e, v in r["served"][name].items()]
            if mine is None:
                key = "no_column"
            elif not first and (r["symbol"], end) == READ_ALREADY:
                key = "read_already"
            elif not all(xq.concordant(v, w) for v, w in others if w is not None):
                key = "other_definition"
            else:
                key = "agree" if xq.concordant(value, mine) else "disagree"
            cells[key] += 1
            if key == "disagree":
                wrong.append([r["symbol"], name, end, days, value, mine, tag])
    compared = cells["agree"] + cells["disagree"]
    sys.stdout.write(json.dumps({
        "issuers_read": data["issuers_read"], "issuers_concerned": len(issuers),
        "issuers_with_long_quarter": sum(bool(r["long"]) for r in issuers),
        "long_quarters": sum(len(r["long"]) for r in issuers),
        "long_without_a_concordant_triplet": [
            [r["symbol"] or r["cik"], x] for r in issuers if r["long"]
            and not any(t[2] == xq.CHECK_CONCORDANT for t in r["triplets"]) for x in r["long"]],
        "recent": [[r["symbol"] or r["cik"], len(recent(r))] for r in issuers if recent(r)],
        "G1_new_pct": round(100 * ok / len(new), 2) if new else None,
        "G1_control_pct": round(100 * control["concordant"] / sum(control.values()), 2),
        "G1_control": control, "G1_new": Counter(t[3] for t in new),
        "G2": [len(new), len({t[0] for t in new})],
        "G3_agree_pct": round(100 * cells["agree"] / compared, 2) if compared else None,
        "G4_compared": compared, "yahoo_cells": cells, "disagreements": wrong,
        "G5_changed": [[r["cik"], *x] for r in issuers for x in r["changed"]],
        "G6_removed_for_scale": [[r["cik"], *x] for r in issuers for x in r["removed"]],
    }) + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--first", action="store_true")
    args = parser.parse_args()
    target = OUT_FIRST if args.first else OUT
    if args.extract:
        return extract(FIRST if args.first else NEW, target)
    return fetch() if args.fetch else judge(target, args.first)


if __name__ == "__main__":
    raise SystemExit(main())
