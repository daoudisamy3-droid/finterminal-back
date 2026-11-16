"""Phase 0 de R9 — EV, EBITDA, flux libre, dette, trésorerie, flottant de `.info`.

Protocole : `docs/phase0/info-normalisees.md` (commité avant la lecture).
Relit les clés figées `docs/phase0/info-normalisees-brut.json` : aucun réseau,
rejouable au bit près.

    python -m scripts.measure_info_normalisees [--json <f>]
    python -m scripts.measure_info_normalisees --fetch

`--fetch` lit `yfinance.Ticker(s).info` depuis le poste (Yahoo refuse les
sessions cloud) et réécrit les clés figées du protocole §2, rien d'autre.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "info-normalisees-brut.json"
OUT = DOCS / "info-normalisees.json"

#: Protocole §1.
PANEL_A = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX", "6525.T")
PAIRS = (("RIO", "RIO.L"), ("NVO", "NOVO-B.CO"))
#: Protocole §2.
TARGET = ("enterpriseValue", "ebitda", "freeCashflow", "totalDebt", "totalCash", "floatShares")
CONTROL = (
    "currency", "financialCurrency", "marketCap", "sharesOutstanding",
    "impliedSharesOutstanding", "regularMarketPrice", "enterpriseToEbitda",
    "enterpriseToRevenue", "totalRevenue", "mostRecentQuarter", "lastFiscalYearEnd",
)
AMOUNTS = ("enterpriseValue", "ebitda", "freeCashflow", "totalDebt", "totalCash", "marketCap")
#: Protocole §4.
C1_MIN = 6
T2_TOL = 0.005
T4_TOL = 0.01
C3_GAP, C3_MIN_TITLES = 0.05, 3


def _all_symbols() -> list[str]:
    out = list(PANEL_A)
    for a, b in PAIRS:
        for s in (a, b):
            if s not in out:
                out.append(s)
    return out


# --------------------------------------------------------------------- gel


def fetch() -> dict[str, Any]:
    import yfinance as yf

    symbols: dict[str, Any] = {}
    for s in _all_symbols():
        info = yf.Ticker(s).info or {}
        symbols[s] = {k: info.get(k) for k in TARGET + CONTROL}
    return {
        "read_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "library": f"yfinance {yf.__version__}",
        "symbols": symbols,
    }


# ------------------------------------------------------------------ mesure


def _num(row: dict[str, Any], key: str) -> float | None:
    v = row.get(key)
    return None if v is None else float(v)


def _quote_ccy(row: dict[str, Any]) -> tuple[str | None, float]:
    """Devise de cotation ramenée à l'unité, et le diviseur du prix (pence)."""
    c = row.get("currency")
    if c in ("GBp", "GBX"):
        return "GBP", 100.0
    if c == "ZAc":
        return "ZAR", 100.0
    return c, 1.0


def _rel(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return round(a / b - 1.0, 6)


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    rows = frozen["symbols"]
    per: dict[str, Any] = {}
    for s, r in rows.items():
        ccy, div = _quote_ccy(r)
        price = _num(r, "regularMarketPrice")
        shares = _num(r, "impliedSharesOutstanding") or _num(r, "sharesOutstanding")
        shares_basis = ("impliedSharesOutstanding" if _num(r, "impliedSharesOutstanding")
                        else "sharesOutstanding")
        ev, ebitda, mc = _num(r, "enterpriseValue"), _num(r, "ebitda"), _num(r, "marketCap")
        debt, cash, fl = _num(r, "totalDebt"), _num(r, "totalCash"), _num(r, "floatShares")
        # T3
        t3 = None
        if ev is not None and ebitda not in (None, 0) and r.get("enterpriseToEbitda") is not None:
            t3 = _rel(ev / ebitda, float(r["enterpriseToEbitda"]))
        # T4
        t4 = None
        if mc is not None and price is not None and shares:
            t4 = round(mc / (price / div * shares), 6)
        # T5 — seulement si cotation et comptes partagent la devise.
        same_ccy = ccy is not None and ccy == r.get("financialCurrency")
        t5 = None
        if same_ccy and None not in (ev, mc, debt, cash):
            t5 = _rel(ev, mc + debt - cash)
        # T6
        so, iso = _num(r, "sharesOutstanding"), _num(r, "impliedSharesOutstanding")
        per[s] = {
            "currency": r.get("currency"),
            "financialCurrency": r.get("financialCurrency"),
            "present": [k for k in TARGET if r.get(k) is not None],
            "t3_ev_over_ebitda_vs_served": t3,
            "t4_market_cap_over_price_x_shares": t4,
            "t4_shares_basis": shares_basis,
            "t5_ev_vs_mc_plus_debt_minus_cash": t5,
            "t6_float_over_shares_outstanding": None if fl is None or not so else round(fl / so, 4),
            "t6_float_over_implied_shares": None if fl is None or not iso else round(fl / iso, 4),
        }

    # T1 / C1
    t1 = {k: sum(1 for s in PANEL_A if rows[s].get(k) is not None) for k in TARGET + (
        "mostRecentQuarter", "lastFiscalYearEnd")}
    c1 = {k: {"served": n, "of": len(PANEL_A), "passes": n >= C1_MIN} for k, n in t1.items()}

    # T2 / C2
    t2: dict[str, Any] = {}
    for a, b in PAIRS:
        t2[f"{b}/{a}"] = {k: _rel(_num(rows[b], k), _num(rows[a], k)) for k in AMOUNTS}
    c2 = {}
    for k in AMOUNTS:
        gaps = [t2[p][k] for p in t2]
        c2[k] = {
            "pair_gaps": gaps,
            "financial_currency_on_both_pairs": all(g is not None and abs(g) <= T2_TOL for g in gaps),
        }

    # C3
    t5_over = [s for s in PANEL_A
               if per[s]["t5_ev_vs_mc_plus_debt_minus_cash"] is not None
               and abs(per[s]["t5_ev_vs_mc_plus_debt_minus_cash"]) > C3_GAP]
    t5_measured = [s for s in PANEL_A if per[s]["t5_ev_vs_mc_plus_debt_minus_cash"] is not None]
    c3 = {"measured_on": len(t5_measured), "over_5pct": t5_over,
          "ev_not_sum_of_components": len(t5_over) >= C3_MIN_TITLES}

    # C4
    float_over = sorted({s for s, p in per.items()
                         for k in ("t6_float_over_shares_outstanding", "t6_float_over_implied_shares")
                         if p[k] is not None and p[k] > 1.0})
    c4 = {"float_exceeds_shares": float_over, "no_float_share_served": bool(float_over)}

    # T7 — le bloc servi d'un titre, au format compact.
    sizes = {}
    for s in PANEL_A:
        r = rows[s]
        block = {k: r.get(k) for k in TARGET}
        block.update({"currency": r.get("financialCurrency"), "currency_basis": "financialCurrency",
                      "most_recent_quarter": r.get("mostRecentQuarter"),
                      "last_fiscal_year_end": r.get("lastFiscalYearEnd")})
        sizes[s] = len(json.dumps(block, separators=(",", ":")).encode("utf-8"))

    return {
        "protocol": "docs/phase0/info-normalisees.md",
        "read_at": frozen["read_at"],
        "library": frozen["library"],
        "rows": per,
        "t2_pairs": t2,
        "decision": {"c1": c1, "c2": c2, "c3": c3, "c4": c4,
                     "t7_bytes_max": max(sizes.values()), "t7_bytes": sizes},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--json", default=str(OUT))
    args = parser.parse_args(argv)
    if args.fetch:
        frozen = fetch()
        FROZEN.write_text(json.dumps(frozen, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {len(frozen['symbols'])} titres\n")
        return 0
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    Path(args.json).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    for name, d in result["decision"].items():
        sys.stdout.write(f"{name}: {json.dumps(d, ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
