"""D234, second protocole : la règle candidate rejouée à la date de dépôts passés.

    python -m scripts.measure_cumuls_semaines_rejeu --replay   # archive SEC
    python -m scripts.measure_cumuls_semaines_rejeu --fetch    # trimestres Yahoo
    python -m scripts.measure_cumuls_semaines_rejeu            # relit et juge

Protocole et critères : `docs/phase0/cumuls-douze-semaines.md` §6.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import xbrl_facts as xf  # noqa: E402
from app.services import xbrl_quarters as xq  # noqa: E402
from scripts.measure_cumuls_semaines import (  # noqa: E402
    ARCHIVE, KNOWN, NEW, OLD, TAGS, TICKERS, WORKERS,
    changed, load, may_have_odd, reader, trailing,
)
from scripts.measure_douze_mois import ROWS, agree, frame  # noqa: E402

OUT = Path("docs/phase0/cumuls-douze-semaines-rejeu.json")
YAHOO = Path("docs/phase0/cumuls-douze-semaines-rejeu-yahoo.json")
SINCE = "2025-12-01"


def odd_filings(raw: dict[str, Any]) -> list[tuple[str, str]]:
    """(fin, premier dépôt) des 10-Q récents qui portent un cumul hors fourchettes."""
    found = set()
    for tag in TAGS:
        rows = xq._usd_rows(raw, tag)
        closes = {str(r["end"])[:10] for r in rows if xf._is_annual_duration(r)}
        latest: dict[str, str] = {}
        for r in rows:  # la période propre à chaque dépôt, pas ses comparatifs
            latest[r["accn"]] = max(latest.get(r["accn"], ""), str(r["end"])[:10])
        for close in closes:
            known = {id(r) for r in reader(OLD)(rows, close)}
            for r in reader(NEW)(rows, close):
                end = str(r["end"])[:10]
                if id(r) not in known and end >= SINCE and end == latest[r["accn"]]:
                    found.add((end, str(r["filed"])))
    first: dict[str, str] = {}
    for end, filed in sorted(found, reverse=True):
        first[end] = filed
    return sorted(first.items())


def as_of(raw: dict[str, Any], filed: str) -> dict[str, Any]:
    """Les faits déposés ce jour-là au plus tard."""
    facts: dict[str, Any] = {}
    for taxonomy, tags in raw["facts"].items():
        facts[taxonomy] = {}
        for tag, node in tags.items():
            units = {u: [r for r in rows if str(r.get("filed")) <= filed]
                     for u, rows in (node.get("units") or {}).items()}
            facts[taxonomy][tag] = {**node, "units": units}
    return {**raw, "facts": facts}


def replay_slice(job: list[tuple[int, str]]) -> list[dict[str, Any]]:
    out = []
    with zipfile.ZipFile(ARCHIVE) as zf:
        for cik, year_end in job:
            body = zf.read(f"CIK{cik:010d}.json")
            close = date.fromisoformat(year_end)
            # Le dernier exercice, ou un jour où le précédent a pu finir.
            closes = [close] + [close - timedelta(days=d) for d in range(361, 373, 3)]
            if not any(may_have_odd(body, str(c)) for c in closes):
                continue
            raw = json.loads(body)
            for end, filed in odd_filings(raw):
                past = as_of(raw, filed)
                data = xf.extract_fundamentals(past)
                if data["taxonomy"] != xf.USGAAP or data["currency"] != "USD":
                    continue
                concepts = data["concepts"]
                out.append({
                    "cik": cik, "entity": raw.get("entityName"), "end": end, "filed": filed,
                    "annual": {n: (concepts[n]["series"] or [None])[0] for n in ROWS},
                    "before": trailing(past, concepts, OLD),
                    "after": trailing(past, concepts, NEW),
                })
    return out


def replay() -> int:
    started = time.time()
    jobs = []
    for r in json.loads(KNOWN.read_text(encoding="utf-8"))["issuers"]:
        jobs.append((r["cik"], max(str(y["end"])[:10] for y in r["annual"].values() if y)))
    with ProcessPoolExecutor(WORKERS) as pool:
        parts = list(pool.map(replay_slice, [jobs[i::WORKERS] for i in range(WORKERS)]))
    lines = [x for part in parts for x in part if x["after"]["concepts"]]
    table = json.loads(TICKERS.read_text(encoding="utf-8"))
    at = {f: i for i, f in enumerate(table["fields"])}
    symbols: dict[int, str] = {}
    for row in table["data"]:
        if row[at["exchange"]] in ("NYSE", "Nasdaq"):
            symbols.setdefault(int(row[at["cik"]]), row[at["ticker"]])
    seen = {(r["cik"], r["after"]["end"]) for r in load()["issuers"] if changed(r)}
    for r in lines:
        r["symbol"] = symbols.get(r["cik"])
        r["already_seen"] = (r["cik"], r["after"]["end"]) in seen
    lines.sort(key=lambda r: (r["cik"], r["end"]))
    OUT.write_text(json.dumps(lines, indent=1, ensure_ascii=False), encoding="utf-8")
    issuers = {r["cik"] for r in lines}
    sys.stdout.write(f"{len(lines)} depots, {len(issuers)} emetteurs, "
                     f"{time.time() - started:.0f}s\n")
    return 0


def fetch() -> int:
    import yfinance as yf

    def read(symbol: str) -> dict[str, Any]:
        t = yf.Ticker(symbol)
        try:
            return {
                "quarterly": {"income": frame(t.quarterly_income_stmt),
                              "cash": frame(t.quarterly_cashflow)},
                "annual": {"income": frame(t.income_stmt), "cash": frame(t.cashflow)},
            }
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"}

    lines = json.loads(OUT.read_text(encoding="utf-8"))
    symbols = sorted({r["symbol"] for r in lines if r["symbol"] and not r["already_seen"]})
    with ThreadPoolExecutor(4) as pool:
        out = dict(zip(symbols, pool.map(read, symbols)))
    mute = [s for s, r in out.items() if "error" in r or not r["quarterly"]["income"]]
    if len(mute) > len(symbols) // 4:
        sys.stdout.write(f"Yahoo muet sur {len(mute)} / {len(symbols)}, rien ecrit\n")
        return 3
    YAHOO.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    sys.stdout.write(f"{len(symbols)} titres, vides: {mute}\n")
    return 0


def four_quarters(cells: dict[str, float], end: str) -> float | None:
    """Les quatre trimestres consécutifs de Yahoo qui finissent au mois de `end`."""
    days = sorted((d for d in cells if d[:7] <= end[:7]), reverse=True)[:4]
    if len(days) < 4 or days[0][:7] != end[:7]:
        return None
    span = (date.fromisoformat(days[0]) - date.fromisoformat(days[3])).days
    return sum(cells[d] for d in days) if 240 <= span <= 310 else None


def judge() -> int:
    yahoo = json.loads(YAHOO.read_text(encoding="utf-8"))
    counts: Counter[str] = Counter()
    wrong, lost, judged = [], [], []
    for r in json.loads(OUT.read_text(encoding="utf-8")):
        for name in changed(r):
            before, after = r["before"]["concepts"][name], r["after"]["concepts"][name]
            if (before["value"] is not None and after["value"] is None
                    and after["end"] <= before["end"]):
                lost.append([r["entity"], name, after["reason"]])
            if r["already_seen"]:
                continue
            if after["value"] is None:
                counts["refused: " + after["reason"]] += 1
                continue
            theirs = yahoo.get(r["symbol"])
            if not theirs or "error" in theirs:
                counts["no_yahoo"] += 1
                continue
            state, label = ROWS[name]
            sign = -1 if name == "capex" else 1
            total = four_quarters(theirs["quarterly"][state].get(label) or {}, after["end"])
            year = r["annual"][name]
            annual = next((v for d, v in (theirs["annual"][state].get(label) or {}).items()
                           if d[:7] == str(year["end"])[:7]), None)
            if total is None or annual is None:
                key = "not_same_close"
            elif not agree(sign * annual, year["value"]):
                key = "other_definition"
            else:
                key = "agree" if agree(sign * total, after["value"]) else "disagree"
                judged.append(" ".join([r["symbol"], name, after["end"], key]))
            counts[key] += 1
            if key == "disagree":
                wrong.append([r["symbol"], name, after["end"], after["value"], sign * total])
    compared = counts["agree"] + counts["disagree"]
    sys.stdout.write(json.dumps({
        "cells": dict(counts),
        "E1_agree_pct": round(100 * counts["agree"] / compared, 2) if compared else None,
        "E2_compared": compared, "E3_lost": lost, "disagreements": wrong, "judged": judged,
    }, indent=1) + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    return replay() if args.replay else fetch() if args.fetch else judge()


if __name__ == "__main__":
    raise SystemExit(main())
