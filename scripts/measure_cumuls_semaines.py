"""D234 : les cumuls de 10-Q hors des fourchettes de trois, six et neuf mois.

    python -m scripts.measure_cumuls_semaines --extract
    python -m scripts.measure_cumuls_semaines --fetch
    python -m scripts.measure_cumuls_semaines

Protocole et critères : `docs/phase0/cumuls-douze-semaines.md`. La règle d'avant
et la règle candidate sont posées ICI, pour que la mesure se rejoue une fois le
module corrigé.
"""

from __future__ import annotations

import argparse
import json
import re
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
from app.services import xbrl_ttm  # noqa: E402
from scripts.measure_douze_mois import MIN_ASSETS, ROWS, agree, frame  # noqa: E402

ARCHIVE = "mesures/companyfacts.zip"
KNOWN = Path("mesures/douze-mois.json")
TICKERS = Path("mesures/company_tickers_exchange.json")
OUT = Path("docs/phase0/cumuls-douze-semaines.json")
YAHOO = Path("docs/phase0/cumuls-douze-semaines-yahoo.json")
WORKERS = 6
CLOSE_DAYS = 20
PEP = 77476
OLD = (xq.QUARTER, xq.HALF, xq.NINE)
NEW = ((xq.QUARTER[0], xq.NINE[1]),)
TAGS = tuple({
    tag for name in (*xbrl_ttm.TTM_CONCEPTS, "revenues", "pretax_income")
    for tag in xf.CONCEPTS[name].usgaap
})


def reader(bands: tuple[tuple[int, int], ...]) -> Any:
    def year_to_date(rows: list[dict[str, Any]], year_end: str) -> list[dict[str, Any]]:
        return [
            r for r in rows
            if xq._form(r) in xq.STRICT_FORMS
            and any(xq._in(xq._days(r), band) for band in bands)
            and xq._follows(year_end, r["start"])
        ]
    return year_to_date


def odd_lengths(raw: dict[str, Any], year_end: str) -> list[int]:
    """Durées des cumuls que seule la règle candidate lit."""
    new, old = reader(NEW), reader(OLD)
    found = set()
    for tag in TAGS:
        rows = xq._usd_rows(raw, tag)
        found |= {xq._days(r) for r in new(rows, year_end)}
        found -= {xq._days(r) for r in old(rows, year_end)}
    return sorted(found)


def may_have_odd(body: bytes, *year_ends: str) -> bool:
    """Lu sur les octets : un cumul de durée inhabituelle part-il d'une de ces clôtures ?

    Un tri large (toute balise, tout formulaire), en UNE lecture, qui évite de
    décoder 99 % des fichiers ; `odd_lengths` tranche ensuite.
    """
    starts = sorted({
        str(date.fromisoformat(close) + timedelta(days=shift)).encode()
        for close in year_ends for shift in range(xq.SAME_DAY + 1)
    })
    pattern = rb'"start":\s*"(' + b"|".join(starts) + rb')",\s*"end":\s*"([0-9-]{10})"'
    for start, end in set(re.findall(pattern, body)):
        days = (date.fromisoformat(end.decode()) - date.fromisoformat(start.decode())).days
        if xq._in(days, NEW[0]) and not any(xq._in(days, band) for band in OLD):
            return True
    return False


def trailing(raw: dict[str, Any], concepts: dict[str, Any], bands: Any) -> dict[str, Any]:
    xbrl_ttm._year_to_date = reader(bands)
    return xbrl_ttm.extract_trailing(raw, xf.USGAAP, "USD", concepts)


def read_slice(job: list[tuple[int, str]]) -> list[dict[str, Any]]:
    out = []
    with zipfile.ZipFile(ARCHIVE) as zf:
        for cik, year_end in job:
            body = zf.read(f"CIK{cik:010d}.json")
            if not may_have_odd(body, year_end):
                continue
            raw = json.loads(body)
            lengths = odd_lengths(raw, year_end)
            if not lengths:
                continue
            concepts = xf.extract_fundamentals(raw)["concepts"]
            assets = concepts["assets"]["series"]
            out.append({
                "cik": cik, "entity": raw.get("entityName"), "lengths": lengths,
                "year_end": year_end, "assets": assets[0]["value"] if assets else None,
                "annual": {n: (concepts[n]["series"] or [None])[0] for n in ROWS},
                "before": trailing(raw, concepts, OLD),
                "after": trailing(raw, concepts, NEW),
            })
    return out


def extract() -> int:
    started = time.time()
    issuers = json.loads(KNOWN.read_text(encoding="utf-8"))["issuers"]
    jobs = []
    for r in issuers:
        ends = [str(y["end"])[:10] for y in r["annual"].values() if y]
        jobs.append((r["cik"], max(ends)))
    with ProcessPoolExecutor(WORKERS) as pool:
        lines = [x for part in pool.map(read_slice, [jobs[i::WORKERS] for i in range(WORKERS)])
                 for x in part]
    table = json.loads(TICKERS.read_text(encoding="utf-8"))
    at = {f: i for i, f in enumerate(table["fields"])}
    symbols: dict[int, str] = {}
    for row in table["data"]:
        if row[at["exchange"]] in ("NYSE", "Nasdaq"):
            symbols.setdefault(int(row[at["cik"]]), row[at["ticker"]])
    for r in lines:
        r["symbol"] = symbols.get(r["cik"])
    lines.sort(key=lambda r: r["cik"])
    OUT.write_text(json.dumps({"issuers_read": len(jobs), "issuers": lines}, indent=1,
                              ensure_ascii=False), encoding="utf-8")
    sys.stdout.write(f"{len(lines)} / {len(jobs)} en {time.time() - started:.0f}s\n")
    return 0


def changed(r: dict[str, Any]) -> list[str]:
    def key(cell: dict[str, Any]) -> tuple[Any, ...]:
        return cell["value"], cell["end"], cell["reason"]
    return [n for n in ROWS
            if key(r["before"]["concepts"][n]) != key(r["after"]["concepts"][n])]


def load() -> dict[str, Any]:
    return json.loads(OUT.read_text(encoding="utf-8"))


def fetch() -> int:
    import yfinance as yf

    def read(symbol: str) -> dict[str, Any]:
        t = yf.Ticker(symbol)
        try:
            return {
                "ttm": {"income": frame(t.ttm_income_stmt), "cash": frame(t.ttm_cashflow)},
                "annual": {"income": frame(t.income_stmt), "cash": frame(t.cashflow)},
            }
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"}

    symbols = [r["symbol"] for r in load()["issuers"] if r["symbol"] and changed(r)]
    with ThreadPoolExecutor(4) as pool:
        out = dict(zip(symbols, pool.map(read, symbols)))
    mute = [s for s, r in out.items() if "error" in r or not r["ttm"]["income"]]
    if len(mute) > len(symbols) // 4:
        sys.stdout.write(f"Yahoo muet sur {len(mute)} / {len(symbols)}, rien ecrit\n")
        return 3
    YAHOO.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    sys.stdout.write(f"{len(symbols)} titres, vides: {mute}\n")
    return 0


def nearest(cells: dict[str, float], end: str) -> float | None:
    def gap(d: str) -> int:
        return abs((date.fromisoformat(d) - date.fromisoformat(end[:10])).days)
    best = min(cells, key=gap, default=None)
    return cells[best] if best and gap(best) <= CLOSE_DAYS else None


def judge() -> int:
    data = load()
    issuers = data["issuers"]
    yahoo = json.loads(YAHOO.read_text(encoding="utf-8"))
    counts: Counter[str] = Counter()
    wrong, lost, stale = [], [], []
    pep = None
    for r in issuers:
        for name in changed(r):
            before, after = r["before"]["concepts"][name], r["after"]["concepts"][name]
            if before["value"] is not None:
                stale.append([r["symbol"] or r["cik"], name, before["end"], after["end"]])
                if after["value"] is None and not after["end"] > before["end"]:
                    lost.append([r["entity"], name, after["reason"]])
            theirs = yahoo.get(r["symbol"]) or {}
            state, label = ROWS[name]
            sign = -1 if name == "capex" else 1
            ttm = ((theirs.get("ttm") or {}).get(state) or {}).get(label) or {}
            annual = ((theirs.get("annual") or {}).get(state) or {}).get(label) or {}
            if after["value"] is None:
                counts["refused"] += 1
                continue
            t, a = nearest(ttm, after["end"]), nearest(annual, r["annual"][name]["end"])
            if t is None or a is None:
                key = "not_same_close"
            elif not agree(sign * a, r["annual"][name]["value"]):
                key = "other_definition"
            else:
                key = "agree" if agree(sign * t, after["value"]) else "disagree"
            counts[key] += 1
            if key == "disagree":
                wrong.append([r["symbol"], name, after["end"], after["value"], sign * t])
            if r["cik"] == PEP and name == "net_income":
                pep = {"end": after["end"], "ours": after["value"], "yahoo": t, "verdict": key}
    big = [r for r in issuers if (r["assets"] or 0) >= MIN_ASSETS and r["annual"]["net_income"]]
    proven = [r for r in big if r["after"]["concepts"]["net_income"]["value"] is not None]
    compared = counts["agree"] + counts["disagree"]
    out = {
        "issuers_read": data["issuers_read"], "issuers_concerned": len(issuers),
        "listed": [[r["symbol"], r["lengths"], len(changed(r))] for r in issuers if r["symbol"]],
        "cells": dict(counts),
        "C1_agree_pct": round(100 * counts["agree"] / compared, 2) if compared else None,
        "C2_compared": compared, "C3_pep": pep, "C4_lost": lost,
        "C5_net_income": [len(proven), len(big)],
        "C5_refused": [[r["symbol"] or r["entity"], r["after"]["concepts"]["net_income"]["reason"]]
                       for r in big if r not in proven],
        "served_before_at_an_older_close": stale, "disagreements": wrong,
    }
    sys.stdout.write(json.dumps(out, indent=1, ensure_ascii=True) + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    return extract() if args.extract else fetch() if args.fetch else judge()


if __name__ == "__main__":
    raise SystemExit(main())
