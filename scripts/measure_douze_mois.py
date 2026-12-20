"""D228 : juge les douze mois SEC contre ceux de Yahoo, sur deux panels.

    python -m scripts.measure_douze_mois --fetch A     # gèle Yahoo pour un panel
    python -m scripts.measure_douze_mois               # relit les gels, écrit la synthèse

Lit `mesures/douze-mois.json` (`scripts/extract_douze_mois.py`). Protocole et
critères : `docs/phase0/multiple-douze-mois.md`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

SOURCE = Path("mesures/douze-mois.json")
TICKERS = Path("mesures/company_tickers_exchange.json")
OUT = Path("docs/phase0/multiple-douze-mois.json")
PANEL_SIZE = 60
MIN_ASSETS = 1e9
FETCHERS = 4
ROWS = {
    "net_income": ("income", "Net Income"),
    "operating_income": ("income", "Operating Income"),
    "operating_cash_flow": ("cash", "Operating Cash Flow"),
    "capex": ("cash", "Capital Expenditure"),
    "depreciation_amortization": ("cash", "Depreciation And Amortization"),
}


def freeze_path(panel: str) -> Path:
    return Path(f"docs/phase0/multiple-douze-mois-yahoo-{panel}.json")


def issuers() -> dict[int, dict[str, Any]]:
    return {r["cik"]: r for r in json.loads(SOURCE.read_text(encoding="utf-8"))["issuers"]}


def panels(by_cik: dict[int, dict[str, Any]]) -> dict[str, list[tuple[str, int]]]:
    table = json.loads(TICKERS.read_text(encoding="utf-8"))
    cik_at, ticker_at, place_at = (
        table["fields"].index(f) for f in ("cik", "ticker", "exchange")
    )
    first: dict[int, str] = {}
    for row in table["data"]:
        if row[place_at] in ("NYSE", "Nasdaq"):
            first.setdefault(int(row[cik_at]), row[ticker_at])
    eligible = sorted(
        ((t, c) for c, t in first.items()
         if c in by_cik and (by_cik[c]["assets"] or 0) >= MIN_ASSETS),
        key=lambda x: hashlib.sha256(x[0].encode()).hexdigest(),
    )
    return {"A": eligible[:PANEL_SIZE], "B": eligible[PANEL_SIZE:2 * PANEL_SIZE]}


def frame(df: Any) -> dict[str, dict[str, float]]:
    """{poste: {date: valeur}}, cellules vides omises."""
    wanted = {label for _, label in ROWS.values()}
    return {
        str(label): {str(c)[:10]: float(v) for c, v in row.items() if v == v and v is not None}
        for label, row in df.iterrows() if str(label) in wanted
    } if df is not None and not df.empty else {}


def fetch(panel: str) -> int:
    import yfinance as yf

    def read(symbol: str) -> dict[str, Any]:
        ticker = yf.Ticker(symbol)
        try:
            return {
                "ttm": {"income": frame(ticker.ttm_income_stmt), "cash": frame(ticker.ttm_cashflow)},
                "annual": {"income": frame(ticker.income_stmt), "cash": frame(ticker.cashflow)},
            }
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"}

    symbols = [s for s, _ in panels(issuers())[panel]]
    with ThreadPoolExecutor(FETCHERS) as pool:
        out = dict(zip(symbols, pool.map(read, symbols)))
    failed = [s for s, r in out.items() if "error" in r or not r["ttm"]["income"]]
    if len(failed) > PANEL_SIZE // 4:
        sys.stdout.write(f"Yahoo muet sur {len(failed)} titres, rien ecrit\n")
        return 3
    freeze_path(panel).write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    sys.stdout.write(f"{panel}: {len(out)} titres, vides: {failed}\n")
    return 0


def agree(a: float, b: float) -> bool:
    return abs(a - b) <= max(1e6, 0.01 * max(abs(a), abs(b)))


def judge(panel: list[tuple[str, int]], by_cik: dict[int, Any], yahoo: dict[str, Any]) -> dict:
    counts: Counter[str] = Counter()
    per: dict[str, Counter[str]] = {n: Counter() for n in ROWS}
    wrong = []
    for symbol, cik in panel:
        theirs = yahoo.get(symbol) or {}
        for name, (state, label) in ROWS.items():
            ours = by_cik[cik]["ttm"]["concepts"][name]
            year = by_cik[cik]["annual"][name]
            if ours["value"] is None:
                key = "refused"
            else:
                sign = -1 if name == "capex" else 1
                ttm = ((theirs.get("ttm") or {}).get(state) or {}).get(label) or {}
                annual = ((theirs.get("annual") or {}).get(state) or {}).get(label) or {}
                # Yahoo arrondit l'arrete a la fin de mois : meme annee et meme mois.
                t = next((v for d, v in ttm.items() if d[:7] == ours["end"][:7]), None)
                a = next((v for d, v in annual.items() if d[:7] == str(year["end"])[:7]), None)
                if t is None or a is None:
                    key = "not_same_close"
                elif not agree(sign * a, year["value"]):
                    key = "other_definition"
                elif ours["basis"] == "fiscal_year_is_the_latest_report":
                    key = "fiscal_year"
                elif agree(sign * t, ours["value"]):
                    key = "agree"
                else:
                    key = "disagree"
                    wrong.append({"symbol": symbol, "concept": name, "ours": ours["value"],
                                  "yahoo": sign * t, "fiscal_year": year["value"]})
            counts[key] += 1
            per[name][key] += 1
    compared = counts["agree"] + counts["disagree"]
    return {"counts": counts, "per_concept": per, "compared": compared,
            "agree_pct": round(100 * counts["agree"] / compared, 2) if compared else None,
            "disagreements": wrong}


def coverage(by_cik: dict[int, Any], minimum: float) -> dict[str, Any]:
    out = {}
    for name in ROWS:
        reasons: Counter[str] = Counter()
        for r in by_cik.values():
            if (r["assets"] or 0) >= minimum and r["annual"][name]:
                cell = r["ttm"]["concepts"][name]
                reasons[cell["reason"] or cell["basis"]] += 1
        total = sum(reasons.values())
        served = sum(v for k, v in reasons.items() if k.startswith("fiscal_year"))
        out[name] = {"issuers": total, "served_pct": round(100 * served / total, 1),
                     "by_outcome": dict(reasons.most_common())}
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=("A", "B"))
    args = parser.parse_args()
    if args.fetch:
        return fetch(args.fetch)
    by_cik = issuers()
    lists = panels(by_cik)
    out: dict[str, Any] = {
        "coverage_all": coverage(by_cik, 0), "coverage_1bn": coverage(by_cik, MIN_ASSETS),
        "googl": by_cik[1652044]["ttm"]["concepts"]["net_income"], "panels": {},
    }
    for name in ("A", "B"):
        if freeze_path(name).exists():
            yahoo = json.loads(freeze_path(name).read_text(encoding="utf-8"))
            out["panels"][name] = judge(lists[name], by_cik, yahoo)
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    sys.stdout.write(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
