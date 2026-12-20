"""D229 : le flux libre sur douze mois, contre la SEC et contre celui de Yahoo.

    python -m scripts.measure_flux_libre --fetch   # gèle Yahoo (réseau)
    python -m scripts.measure_flux_libre           # relit le gel, juge, écrit la synthèse

Protocole et critères : `docs/phase0/flux-libre-douze-mois.md`. Le juge SEC est
`mesures/douze-mois.json` (`scripts/extract_douze_mois.py`), recopié dans le gel
pour que la relecture ne dépende de rien d'autre.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from app.services.yf_ttm import WINDOW_VERIFIED, build_ttm
from scripts import measure_douze_mois as d228

FROZEN = Path("docs/phase0/flux-libre-douze-mois-brut.json")
OUT = Path("docs/phase0/flux-libre-douze-mois.json")
FETCHERS = 6
INFO = ("currency", "financialCurrency", "freeCashflow", "operatingCashflow", "mostRecentQuarter")
LABELS = ("Operating Cash Flow", "Capital Expenditure")
POSTES = ("operating_cash_flow", "capex")
OUTSIDE_US = (
    "RIO", "RIO.L", "AIXA.DE", "NVO", "NOVO-B.CO", "ASML.AS", "SAP.DE", "MC.PA", "SIE.DE",
    "AIR.PA", "NESN.SW", "SHEL.L", "AZN.L", "7203.T", "6758.T", "BHP.AX", "TSM", "SAN.PA",
    "ABBN.SW", "VOLV-B.ST",
)


def us_panel() -> list[tuple[str, int]]:
    """Les 60 qui suivent A et B, dans le même ordre."""
    size = d228.PANEL_SIZE
    d228.PANEL_SIZE = 3 * size
    try:
        return d228.panels(d228.issuers())["A"][2 * size:]
    finally:
        d228.PANEL_SIZE = size


def fetch() -> int:
    import yfinance as yf

    from app.services.yfinance_service import _df_to_dict

    def read(symbol: str) -> dict[str, Any]:
        ticker = yf.Ticker(symbol)

        def lines(frame: Any) -> dict[str, Any]:
            return {k: v for k, v in _df_to_dict(frame).items() if k in LABELS}

        try:
            info = ticker.info
            started = time.perf_counter()
            ttm, quarterly = lines(ticker.ttm_cashflow), lines(ticker.quarterly_cashflow)
            return {"info": {k: info.get(k) for k in INFO}, "ttm": ttm, "quarterly": quarterly,
                    "cashflow_seconds": round(time.perf_counter() - started, 2)}
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"}

    us = us_panel()
    symbols = [s for s, _ in us] + list(OUTSIDE_US)
    with ThreadPoolExecutor(FETCHERS) as pool:
        rows = dict(zip(symbols, pool.map(read, symbols), strict=True))
    failed = sorted(s for s, r in rows.items() if "error" in r)
    if len(failed) > len(symbols) // 10:
        sys.stdout.write(f"Yahoo muet sur {len(failed)} titres, rien ecrit: {rows[failed[0]]}\n")
        return 3
    by_cik = d228.issuers()
    sec = {s: {n: by_cik[cik]["ttm"]["concepts"][n] for n in POSTES} for s, cik in us}
    FROZEN.write_text(
        json.dumps({"us": [s for s, _ in us], "outside_us": list(OUTSIDE_US), "rows": rows,
                    "sec": sec}, indent=1, sort_keys=True), encoding="utf-8")
    sys.stdout.write(f"{len(rows)} titres, en erreur: {failed}\n")
    return 0


def candidate(row: dict[str, Any]) -> tuple[float | None, str | None, str]:
    """(valeur, arrêté, issue) : les deux fenêtres prouvées, arrêtées au même jour."""
    if "error" in row:
        return None, None, "source_error"
    concepts = build_ttm({}, row["ttm"], {}, row["quarterly"], {}, {}, row["info"])["concepts"]
    cells = [concepts[n] for n in POSTES]
    for cell in cells:
        if cell["value"] is None:
            return None, None, cell["unavailable_reason"]
    for cell in cells:
        if cell["window"]["status"] != WINDOW_VERIFIED:
            return None, cell["end"], cell["window"]["status"]
    if cells[0]["end"] != cells[1]["end"]:
        return None, None, "not_same_close"
    return cells[0]["value"] - cells[1]["value"], cells[0]["end"], "served"


def sec_source(frozen: dict[str, Any]) -> dict[str, Any]:
    """Lu APRÈS l'échec de C1 : la fenêtre SEC de D228 comme source, pas comme juge."""
    ocf_same = ocf_compared = served = both = far = 0
    reasons: Counter[str] = Counter()
    for symbol in frozen["us"]:
        cells = [frozen["sec"][symbol][n] for n in POSTES]
        row = frozen["rows"][symbol]
        theirs = build_ttm({}, row["ttm"], {}, {}, {}, {}, row["info"])["concepts"][POSTES[0]]
        if (cells[0]["value"] is not None and theirs["value"] is not None
                and cells[0]["end"][:7] == theirs["end"][:7]):
            ocf_compared += 1
            ocf_same += d228.agree(cells[0]["value"], theirs["value"])
        reason = cells[0]["reason"] or cells[1]["reason"]
        if reason:
            reasons[reason] += 1
            continue
        served += 1
        yahoo, value = row["info"]["freeCashflow"], cells[0]["value"] - cells[1]["value"]
        if yahoo is not None:
            both += 1
            far += abs(yahoo - value) > 0.25 * abs(value)
    return {"served": served, "reasons": dict(reasons.most_common()),
            "operating_cash_flow_compared_with_yahoo": ocf_compared,
            "operating_cash_flow_agree": ocf_same,
            "compared_with_yahoo_free_cashflow": both, "yahoo_beyond_25_pct": far}


def summarise(frozen: dict[str, Any]) -> dict[str, Any]:
    rows, out = frozen["rows"], {}
    for panel in ("us", "outside_us"):
        issues: Counter[str] = Counter()
        detail = {}
        for symbol in frozen[panel]:
            value, end, issue = candidate(rows[symbol])
            issues[issue] += 1
            yahoo = (rows[symbol].get("info") or {}).get("freeCashflow")
            detail[symbol] = {"ours": value, "end": end, "issue": issue, "yahoo_free_cashflow": yahoo}
        published = [d for d in detail.values() if d["end"] is not None]
        served = [d for d in published if d["ours"] is not None]
        both = [d for d in served if d["yahoo_free_cashflow"] is not None]
        far = [d for d in both if abs(d["yahoo_free_cashflow"] - d["ours"]) > 0.25 * abs(d["ours"])]
        out[panel] = {
            "titles": len(detail), "issues": dict(issues.most_common()),
            "served_of_published_pct": round(100 * len(served) / len(published), 1),
            "compared_with_yahoo": len(both), "yahoo_beyond_25_pct": len(far),
            "yahoo_beyond_25_share": round(100 * len(far) / len(both), 1) if both else None,
            "yahoo_lower": sum(d["yahoo_free_cashflow"] < d["ours"] for d in both),
            "detail": detail,
        }
    agree, wrong, untested = 0, [], Counter()
    for symbol in frozen["us"]:
        ours, sec = out["us"]["detail"][symbol], frozen["sec"][symbol]
        if ours["ours"] is None:
            continue
        ocf, capex = (sec[n] for n in POSTES)
        if ocf["value"] is None or capex["value"] is None:
            untested["sec_not_proven"] += 1
        elif not ocf["end"][:7] == capex["end"][:7] == ours["end"][:7]:
            untested["not_same_close"] += 1
        elif d228.agree(ocf["value"] - capex["value"], ours["ours"]):
            agree += 1
        else:
            wrong.append({"symbol": symbol, "ours": ours["ours"], "sec_ocf": ocf["value"],
                          "sec_capex": capex["value"], "sec": ocf["value"] - capex["value"]})
    compared = agree + len(wrong)
    out["sec"] = {"compared": compared, "agree": agree,
                  "agree_pct": round(100 * agree / compared, 1) if compared else None,
                  "untested": dict(untested), "disagreements": wrong}
    out["sec_source"] = sec_source(frozen)
    seconds = sorted(r["cashflow_seconds"] for r in rows.values() if "cashflow_seconds" in r)
    out["cashflow_seconds_median"] = seconds[len(seconds) // 2]
    out["criteria"] = {
        "c1": compared > 0 and agree / compared >= 0.95, "c2": compared >= 30,
        "c3": out["us"]["served_of_published_pct"] >= 80,
        "c4": (out["us"]["yahoo_beyond_25_share"] or 0) >= 25,
    }
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        return fetch()
    out = summarise(json.loads(FROZEN.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    sys.stdout.write(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
