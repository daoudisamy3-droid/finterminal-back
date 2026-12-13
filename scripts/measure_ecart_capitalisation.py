"""Phase 0 de la dette D163 — notre capitalisation contre celle de la cotation.

Protocole : `docs/phase0/ecart-capitalisation.md` (commité avant la lecture).

    python -m scripts.measure_ecart_capitalisation --fetch --archive mesures/companyfacts.zip
    python -m scripts.measure_ecart_capitalisation        # relit le gel, hors réseau

`--fetch` lit Yahoo, et la SEC pour les pages de garde absentes de l'archive
(contact lu dans l'environnement, jamais imprimé). Sortie 3 sans rien écrire si une
source manque.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.services import relative_valuation as rv
from app.services import xbrl_facts as xf
from app.services.quality_scores import _Series
from scripts.measure_capitalisation_symbole import NetworkDown, _get

REPO = Path(__file__).resolve().parents[1]
GEL = REPO / "docs" / "phase0" / "ecart-capitalisation-gel.json"
OUT = REPO / "docs" / "phase0" / "ecart-capitalisation.json"
TICKERS = REPO / "mesures" / "company_tickers_exchange.json"

SYMBOL = re.compile(r"^[A-Z]{1,5}$")
LISTED = {"Nasdaq", "NYSE", "CBOE"}
N_A, N_B = 300, 300
NAMED = ("EOG", "TMDX", "TTAN", "BSX", "ADBE", "PODD", "NAVN", "RS", "MPWR", "EG")
KNOWN = {"EG", "NAVN"}
THRESHOLDS = (0.10, 0.20, 0.50, 1.00)
K1_SHARE, K1_MIN, K2_MAX = 0.90, 30, 0.10
PERIODIC = ("10-K", "10-K/A", "10-Q", "10-Q/A")
COVER = "EntityCommonStockSharesOutstanding"
SCALE = {"thousands": 1e3, "millions": 1e6, "billions": 1e9}


# ---------------------------------------------------------------- lecture


def our_point(facts: dict[str, Any]) -> tuple[dict[str, Any], int, str] | None:
    """(comptes, exercice, concept) que `current_multiple_blocks` multiplie, ou `None`."""
    fundamentals = xf.extract_fundamentals(facts)
    series = _Series(fundamentals)
    years = [y for n in ("net_income", "stockholders_equity") for y in series.values.get(n) or {}]
    if not years or not rv.is_domestic_filer(fundamentals):
        return None
    concept, _ = rv.share_count_concept(series)
    return (fundamentals, max(years), concept) if series.point(concept, max(years)) else None


def last_filing(facts: dict[str, Any]) -> tuple[str, str] | None:
    """(date de dépôt, numéro) du dernier 10-K ou 10-Q de l'archive."""
    rows = ((r["filed"], r["accn"]) for tax in (facts.get("facts") or {}).values() for c in tax.values()
            for unit in (c.get("units") or {}).values() for r in unit
            if r.get("form") in PERIODIC and r.get("filed") and r.get("accn"))
    return max(rows, default=None)


def archive_cover(facts: dict[str, Any], accn: str) -> tuple[str, float] | None:
    node = ((facts.get("facts") or {}).get("dei") or {}).get(COVER) or {}
    points = {(r["end"], float(r["val"])) for r in (node.get("units") or {}).get("shares") or ()
              if r.get("accn") == accn and r.get("val")}
    return points.pop() if len(points) == 1 else None


def page_cover(document: str) -> float | None:
    """Somme des classes de la page de garde rendue par la SEC (`R1.htm`)."""
    found = re.search(r"shares in (Thousands|Millions|Billions)", document, re.I)
    scale = SCALE[found.group(1).lower()] if found else 1.0
    total = 0.0
    for row in re.findall(r"<tr\b.*?</tr>", document, re.I | re.S):
        if COVER in row:
            for cell in re.findall(r'<td class="nump?">(.*?)</td>', row, re.I | re.S):
                digits = re.sub(r"<[^>]+>|[^\d.]", "", cell)
                total += float(digits) * scale if digits else 0.0
    return total or None


def quote(symbol: str) -> dict[str, Any]:
    import yfinance as yf

    info: dict[str, Any] = {}
    for attempt in range(3):
        try:
            info = yf.Ticker(symbol).info or {}
            if info.get("regularMarketPrice"):
                break
        except Exception:  # noqa: BLE001 - relu, puis compté illisible
            pass
        time.sleep(2.0 * (attempt + 1))
    return {k: info.get(k) for k in (
        "marketCap", "regularMarketPrice", "regularMarketTime", "currency", "quoteType",
        "sharesOutstanding", "impliedSharesOutstanding", "lastSplitDate", "lastSplitFactor")}


def last_split(q: dict[str, Any]) -> list[tuple[str, float]]:
    try:
        new, old = str(q["lastSplitFactor"]).split(":")
        # Pas `fromtimestamp` : Windows refuse une division antérieure à 1970.
        day = date(1970, 1, 1) + timedelta(seconds=q["lastSplitDate"])
        return [(day.isoformat(), float(new) / float(old))]
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return []


def ours(point: tuple[dict[str, Any], int, str], q: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Notre capitalisation au cours de la cotation, par le code de l'application."""
    fundamentals, year, concept = point
    today = date.today()
    market = rv.normalise_market({
        "status": "loaded", "quote_currency": q["currency"],
        "closes": [(today.isoformat(), q["regularMarketPrice"])], "splits": last_split(q)})
    return rv.capitalisation(_Series(fundamentals), year, concept, market, fundamentals.get("currency"),
                             at="latest", until=today)


def gap(a: float, b: float) -> float:
    return max(a, b) / min(a, b) - 1


def panel(zf: zipfile.ZipFile) -> dict[str, dict[str, Any]]:
    members = set(zf.namelist())
    first: dict[int, str] = {}
    named: dict[str, int] = {}
    for cik, _name, ticker, exchange in json.loads(TICKERS.read_text(encoding="utf-8"))["data"]:
        if ticker in NAMED:
            named[ticker] = cik
        if exchange in LISTED and SYMBOL.match(str(ticker or "")) and f"CIK{cik:010d}.json" in members:
            first.setdefault(cik, ticker)
    out: dict[str, dict[str, Any]] = {}

    def take(pairs: list[tuple[int, str]], group: str, wanted: int) -> list[tuple[int, str]]:
        taken = 0
        for i, (cik, symbol) in enumerate(pairs):
            if taken == wanted:
                return pairs[i:]
            facts = json.loads(zf.read(f"CIK{cik:010d}.json"))
            point = our_point(facts)
            if point is None:
                continue
            taken += 1
            if symbol in out:
                out[symbol]["groups"].append(group)
                continue
            filing = last_filing(facts)
            out[symbol] = {"cik": cik, "groups": [group], "point": point, "filing": filing,
                           "cover": archive_cover(facts, filing[1]) if filing else None}
        return []

    rest = take(list(first.items()), "A", N_A)
    rest.sort(key=lambda p: hashlib.sha256(str(p[0]).encode()).hexdigest())
    take(rest, "B", N_B)
    take([(named[s], s) for s in NAMED if s in named], "C", len(NAMED))
    return out


def fetch(archive: Path) -> int:
    if not archive.is_file() or not TICKERS.is_file():
        sys.stdout.write("archive ou table des symboles absente\n")
        return 3
    with zipfile.ZipFile(archive) as zf:
        rows = panel(zf)
    sys.stdout.write(f"panel {len(rows)}\n")
    with ThreadPoolExecutor(4) as pool:
        quotes = dict(zip(rows, pool.map(quote, rows)))
    silent = [s for s, q in quotes.items() if not q["regularMarketPrice"]]
    if len(silent) > 0.1 * len(rows):
        sys.stdout.write(f"{len(silent)} cotations muettes, rien d'ecrit\n")
        return 3
    frozen = []
    for symbol, row in rows.items():
        q, line = quotes[symbol], {"symbol": symbol, "cik": row["cik"], "groups": row["groups"]}
        frozen.append(line)
        line["quote"] = q
        if not q["regularMarketPrice"] or not q["marketCap"]:
            line["unreadable"] = "no_quote_market_cap"
            continue
        mine, reason = ours(row["point"], q)
        if mine is None:
            line["unreadable"] = reason
            continue
        line |= {"O": mine["value"], "shares": mine["shares"], "basis": mine["shares_basis"],
                 "split_factor": mine["split_factor_since_filing"], "Q": q["marketCap"]}
        cover, source = row["cover"], "archive"
        if cover is None and row["filing"] and gap(line["O"], line["Q"]) >= THRESHOLDS[0]:
            filed, accn = row["filing"]
            url = f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/{accn.replace('-', '')}/R1.htm"
            try:
                page = _get(url, missing_ok=True)
            except NetworkDown as exc:
                sys.stdout.write(f"{exc}\n")
                return 3
            shares = page_cover(page.decode("utf-8", "replace")) if page else None
            cover, source = ((filed, shares) if shares else None), "R1"
        if cover:
            factor = math.prod(r for day, r in last_split(q) if day > cover[0])
            line |= {"G": cover[1] * factor * q["regularMarketPrice"], "cover_shares": cover[1],
                     "cover_date": cover[0], "cover_source": source}
    GEL.write_text(json.dumps({"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "rows": frozen}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    return 0


# ---------------------------------------------------------------- jugement


def founded(r: dict[str, Any]) -> bool:
    return abs(math.log(r["G"] / r["Q"])) < abs(math.log(r["G"] / r["O"]))


def judge(rows: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    comparable = [r for r in rows if "O" in r]
    drawn = [r for r in comparable if {"A", "B"} & set(r["groups"])]
    alerts = [r for r in comparable if gap(r["O"], r["Q"]) >= threshold]
    judged = [r for r in alerts if r.get("G") and r["symbol"] not in KNOWN]
    good = sum(map(founded, judged))
    rate = sum(1 for r in drawn if gap(r["O"], r["Q"]) >= threshold) / len(drawn)
    far = [r for r in comparable if r.get("cover_source") == "archive" and gap(r["G"], r["O"]) >= 1]
    return {
        "threshold": threshold, "alerts": len(alerts), "judged": len(judged), "founded": good,
        "K1": round(good / len(judged), 4) if judged else None, "K2": round(rate, 4),
        "K2_by_group": {g: round(sum(1 for r in drawn if g in r["groups"] and gap(r["O"], r["Q"]) >= threshold)
                                 / max(1, sum(1 for r in drawn if g in r["groups"])), 4) for g in "AB"},
        "K3": [sum(1 for r in far if gap(r["O"], r["Q"]) >= threshold), len(far)],
        "wrongly": sorted(r["symbol"] for r in judged if not founded(r)),
        "unjudged": sorted(r["symbol"] for r in alerts if not r.get("G")),
        "held": len(judged) >= K1_MIN and good / len(judged) >= K1_SHARE and rate <= K2_MAX,
    }


def analyse() -> int:
    frozen = json.loads(GEL.read_text(encoding="utf-8"))
    rows = frozen["rows"]
    tested = [judge(rows, t) for t in THRESHOLDS]
    gaps = sorted(gap(r["O"], r["Q"]) for r in rows if "O" in r)
    result = {
        "protocol": "docs/phase0/ecart-capitalisation.md", "read_at": frozen["read_at"],
        "rows": len(rows), "comparable": len(gaps),
        "unreadable": {r["symbol"]: r["unreadable"] for r in rows if "unreadable" in r},
        "gap_quantiles": {p: round(gaps[min(len(gaps) - 1, int(p / 100 * len(gaps)))], 4)
                          for p in (50, 75, 90, 95, 99)},
        "thresholds": tested, "retained": next((t["threshold"] for t in tested if t["held"]), None),
        "named": {r["symbol"]: round(gap(r["O"], r["Q"]), 4) for r in rows if "C" in r["groups"] and "O" in r},
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result) + "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--archive", type=Path, default=REPO / "mesures" / "companyfacts.zip")
    args = ap.parse_args(argv)
    if args.fetch:
        code = fetch(args.archive)
        if code:
            return code
    return analyse()


if __name__ == "__main__":
    raise SystemExit(main())
