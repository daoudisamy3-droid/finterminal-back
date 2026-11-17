"""Phase 0 de R36 — DDM (Gordon, deux étapes) et residual income.

Protocole : `docs/phase0/ddm-residual-income.md` (commité et poussé avant la
lecture, `4e44401`). Relit les points figés
`docs/phase0/ddm-residual-income-brut.json` : aucun réseau, aucune base,
rejouable au bit près.

    python -m scripts.measure_ddm_residual_income [--json <f>]
    python -m scripts.measure_ddm_residual_income --freeze --coc <f> --div <f> --fl <f>... --extra <f>

`--freeze` réécrit les points figés à partir des réponses `tickers_batch`
enregistrées en fichier par le client MCP (`ticker_cost_of_capital`,
`ticker_dividends_splits`, `ticker_fundamentals_long`) et de celles rendues
en ligne, recopiées dans `docs/phase0/ddm-residual-income-transcrit.json`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import sys
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "ddm-residual-income-brut.json"
OUT = DOCS / "ddm-residual-income.json"
SUSTAINABLE = DOCS / "croissance-durable.json"

#: Protocole §1.
PANEL = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX", "6525.T",
         "KO", "JPM", "XOM")
READ_AT = "2026-11-17"
#: Protocole §2 et §4.
YIELD_CHECK_MAX = 0.20
GORDON_GRID = (0.01, 0.02, 0.03)
C2_MAX_MEDIAN_SWING = 0.25
C3_MAX_BASIS_GAP = 0.15
C5_MIN_RI = 9
C6_MAX_BYTES = 20_000
FOREIGN_FORMS = ("20-F", "40-F")


# --------------------------------------------------------------------- gel


def _results(path: str) -> dict[str, Any]:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return {x["symbol"]: x["response"] for x in d["results"]}


def freeze(coc: str, div: str, fl: list[str], extra: str) -> dict[str, Any]:
    tr = json.loads(Path(extra).read_text(encoding="utf-8"))
    out: dict[str, Any] = {"read_at": READ_AT, "protocol_commit": "4e44401", "symbols": {}}
    coc_r = _results(coc)
    div_r = _results(div)
    fl_r: dict[str, Any] = {}
    for p in fl:
        fl_r.update(_results(p))
    for s in PANEL:
        row: dict[str, Any] = {}
        price, priced_at = tr["quote"][s]
        row["quote"] = {"price": price, "priced_at": priced_at}
        row["ratios"] = tr["ratios"].get(s)
        # Coût des fonds propres.
        if s in coc_r:
            r = coc_r[s]
            data = (r.get("body") or {}).get("data") or {}
            ke = data.get("cost_of_equity")
            row["cost_of_equity"] = {
                "http_status": r["http_status"], "status": data.get("status"),
                "reason": data.get("reason"),
                "value": ke.get("value") if ke else None,
                "ke_status": ke.get("status") if ke else None,
            }
        else:
            row["cost_of_equity"] = tr["cost_of_equity_inline"][s]
        # Versements.
        if s in div_r:
            body = div_r[s]["body"]
            served = body["data"]["dividends"]  # FMP : une liste de dicts
            rows = [[x["date"], x["adjDividend"]] for x in served
                    if x["date"] >= "2020-01-01"]
            row["dividends"] = {"source": body["source"], "history_empty": not served,
                                "rows": sorted(rows)}
        else:
            d = tr["dividends_yfinance"][s]
            row["dividends"] = {"source": "yfinance", **d}
        # Fonds propres et actions.
        r = fl_r[s]
        body = r.get("body") or {}
        data = body.get("data") or {}
        concepts = data.get("concepts") or {}
        row["fundamentals"] = {
            "http_status": r["http_status"], "source": body.get("source"),
            "taxonomy": data.get("taxonomy"), "currency": data.get("currency"),
            "concepts": {
                name: {str(p["year"]): [p["value"], p.get("tag_used"), p.get("form")]
                       for p in concepts.get(name, {}).get("series", [])}
                for name in ("stockholders_equity", "shares_outstanding_end",
                             "shares_outstanding_diluted")
            },
        }
        row["estimates"] = tr["estimates"][s]
        row["ltg_stock_trend"] = tr["growth_ltg_stock_trend"].get(s)
        out["symbols"][s] = row
    return out


# ------------------------------------------------------------------ mesure


def _r(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(value, digits)


def _date(s: str) -> dt.date:
    return dt.date.fromisoformat(s[:10])


def dividends_block(div: dict[str, Any], read_at: dt.date) -> dict[str, Any]:
    """Protocole §2 : D0 TTM, n, f, D0 régulier, croissance sur 5 ans."""
    rows = [(_date(d), float(a)) for d, a in div["rows"]]
    future = [d for d, _ in rows if d > read_at]
    past = [(d, a) for d, a in rows if d <= read_at]
    out: dict[str, Any] = {"source": div["source"], "history_empty": div["history_empty"],
                           "future_rows_excluded": len(future)}
    if div["history_empty"]:
        out.update(status="no_dividend_rows", d0_ttm=None)
        return out
    y1 = read_at - dt.timedelta(days=365)
    y2 = read_at - dt.timedelta(days=730)
    ttm = [a for d, a in past if d > y1]
    two = [a for d, a in past if d > y2]
    f = round(len(two) / 2)
    out["n_ttm"] = len(ttm)
    out["frequency"] = f
    out["d0_ttm"] = _r(sum(ttm)) if ttm else 0.0
    last = past[-1][1] if past else None
    out["last_amount"] = last
    out["d0_regular"] = _r(last * f) if last is not None and f else None
    out["ttm_over_regular_minus_1"] = (
        _r(out["d0_ttm"] / out["d0_regular"] - 1.0)
        if out["d0_regular"] and out["d0_ttm"] else None
    )
    by_year: dict[int, float] = {}
    for d, a in past:
        by_year[d.year] = by_year.get(d.year, 0.0) + a
    s20, s25 = by_year.get(2020), by_year.get(2025)
    out["calendar_sums"] = {str(y): _r(v) for y, v in sorted(by_year.items())}
    out["dps_cagr_5y"] = (_r((s25 / s20) ** (1 / 5) - 1.0)
                         if s20 and s25 and s20 > 0 and s25 > 0 else None)
    out["status"] = "payer" if out["d0_ttm"] > 0 else "no_payment_in_window"
    return out


def gordon(price: float, d0: float, r: float) -> dict[str, Any]:
    g_star = (r * price - d0) / (price + d0)
    out: dict[str, Any] = {"g_implied": _r(g_star), "g_implied_minus_r_pp": _r((g_star - r) * 100, 3)}
    if r <= GORDON_GRID[-1]:
        out.update(grid=None, swing=None, swing_reason="cost_of_equity_at_or_below_grid")
        return out
    grid = {f"{g:.2f}": d0 * (1 + g) / (r - g) for g in GORDON_GRID}
    out["grid"] = {k: _r(v, 4) for k, v in grid.items()}
    out["grid_over_price"] = {k: _r(v / price, 4) for k, v in grid.items()}
    out["swing"] = _r((grid["0.03"] - grid["0.01"]) / grid["0.02"], 4)
    return out


def residual_income(row: dict[str, Any], r: float | None, price: float,
                    quote_ccy: str | None) -> dict[str, Any]:
    fu = row["fundamentals"]
    out: dict[str, Any] = {"status": None, "missing_inputs": []}
    if fu["http_status"] != 200:
        out.update(status="missing_inputs", missing_inputs=["fundamentals"])
        return out
    c = fu["concepts"]
    se = c["stockholders_equity"]
    if not se:
        out.update(status="missing_inputs", missing_inputs=["stockholders_equity"])
        return out
    t = max(int(y) for y in se)
    eq, _, form = se[str(t)]
    if str(t) in c["shares_outstanding_end"]:
        sh, basis = c["shares_outstanding_end"][str(t)][0], "shares_outstanding_end"
    elif str(t) in c["shares_outstanding_diluted"]:
        sh, basis = c["shares_outstanding_diluted"][str(t)][0], "shares_outstanding_diluted"
    else:
        sh, basis = None, None
    b0 = eq / sh if sh else None
    est = row["estimates"]
    eps_row = next((e for e in est["rows"] if int(e[0][:4]) > t), None)
    eps1 = eps_row[1] if eps_row else None
    eps_ccy = eps_row[2] if eps_row else None
    out.update(fiscal_year=t, equity=eq, shares=sh, shares_basis=basis,
               b0=_r(b0, 4), eps1=eps1, eps1_period=eps_row[0] if eps_row else None,
               eps_source=est["source"], currencies={
                   "accounts": fu["currency"], "estimate": eps_ccy, "quote": quote_ccy},
               form=form)
    missing = [n for n, v in (("b0", b0), ("eps1", eps1), ("cost_of_equity", r)) if v is None]
    if missing:
        out.update(status="missing_inputs", missing_inputs=missing)
        return out
    if form in FOREIGN_FORMS:
        out.update(status="not_served", reason="foreign_private_issuer_adr_ratio_unknown")
        return out
    if eps_ccy is None:
        out["currency_unverified"] = True
    ccys = {fu["currency"], quote_ccy} | ({eps_ccy} if eps_ccy else set())
    if len(ccys) != 1 or None in ccys:
        out.update(status="not_served", reason="currency_mismatch")
        return out
    if b0 <= 0:
        out.update(status="undefined", reason="non_positive_book_value")
        return out
    v = b0 + (eps1 - r * b0) / r
    out.update(status="computed", value=_r(v, 4), value_over_price=_r(v / price, 4),
               book_weight=_r(b0 / v, 4), roe1=_r(eps1 / b0, 4),
               roe1_minus_r_pp=_r((eps1 / b0 - r) * 100, 3))
    return out


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    read_at = dt.date.fromisoformat(frozen["read_at"])
    sustainable = {}
    if SUSTAINABLE.exists():
        sg = json.loads(SUSTAINABLE.read_text(encoding="utf-8"))
        for s, row in sg["rows"].items():
            ref = row.get("reference") or {}
            sustainable[s] = ref.get("g_opening")
    rows: dict[str, Any] = {}
    for s, row in frozen["symbols"].items():
        price = row["quote"]["price"]
        ratios = row["ratios"] or {}
        quote_ccy = ratios.get("quote_currency")
        coe = row["cost_of_equity"]
        r = coe.get("value") if coe.get("http_status") == 200 else None
        r_reason = (None if r is not None else
                    coe.get("error") or coe.get("reason") or coe.get("status"))
        div = dividends_block(row["dividends"], read_at)
        out: dict[str, Any] = {"price": price, "quote_currency": quote_ccy,
                               "cost_of_equity": _r(r), "cost_of_equity_unavailable": r_reason,
                               "dividends": div}
        if div.get("status") == "payer":
            y_calc = div["d0_ttm"] / price
            served = ratios.get("dividendYield")
            served_frac = served / 100 if served is not None else None
            gap = (y_calc / served_frac - 1.0) if served_frac else None
            check = ("no_served_yield" if gap is None else
                     "passes" if abs(gap) <= YIELD_CHECK_MAX else "yield_check_failed")
            out["yield"] = {"computed": _r(y_calc), "served": served_frac,
                            "relative_gap": _r(gap, 4), "check": check}
            missing = [n for n, v in (("price", price), ("cost_of_equity", r)) if v is None]
            out["ddm_status"] = ("missing_inputs" if missing else
                                 "yield_check_failed" if check == "yield_check_failed" else
                                 "servable")
            out["ddm_missing"] = missing
            if r is not None:
                out["gordon"] = gordon(price, div["d0_ttm"], r)
            out["stage_one_candidates"] = {
                "dps_cagr_5y": div.get("dps_cagr_5y"),
                "sustainable_growth_r10": sustainable.get(s),
                "ltg_stock_trend": row.get("ltg_stock_trend"),
            }
        out["residual_income"] = residual_income(row, r, price, quote_ccy)
        rows[s] = out

    payers = [s for s, o in rows.items() if o["dividends"].get("status") == "payer"]
    servable = [s for s in payers if rows[s]["ddm_status"] == "servable"]
    swings = [rows[s]["gordon"]["swing"] for s in servable
              if rows[s]["gordon"].get("swing") is not None]
    basis_gaps = {s: rows[s]["dividends"]["ttm_over_regular_minus_1"] for s in payers}
    over = sorted(s for s, g in basis_gaps.items() if g is not None and abs(g) > C3_MAX_BASIS_GAP)
    cand_counts = {
        k: sum(1 for s in payers if rows[s]["stage_one_candidates"][k] is not None)
        for k in ("dps_cagr_5y", "sustainable_growth_r10", "ltg_stock_trend")
    }
    best = max(cand_counts, key=lambda k: cand_counts[k])
    ri = {s: o["residual_income"] for s, o in rows.items()}
    ri_ok = sorted(s for s, v in ri.items() if v["status"] == "computed")
    book_w = [ri[s]["book_weight"] for s in ri_ok]

    block_sizes = {}
    for s, o in rows.items():
        block = {k: o.get(k) for k in ("cost_of_equity", "yield", "gordon", "residual_income")}
        block["d0"] = {k: o["dividends"].get(k) for k in ("d0_ttm", "d0_regular", "n_ttm", "frequency",
                                                          "dps_cagr_5y", "status")}
        block_sizes[s] = len(json.dumps(block, separators=(",", ":"), ensure_ascii=False).encode())

    decision = {
        "payers": payers,
        "non_payers": {s: rows[s]["dividends"]["status"] for s in rows if s not in payers},
        "c1": {"servable": servable, "n": len(servable), "of_payers": len(payers),
               "passes": len(payers) > 0 and len(servable) * 3 >= len(payers) * 2,
               "not_servable": {s: rows[s]["ddm_status"] for s in payers if s not in servable},
               "missing": {s: rows[s]["ddm_missing"] for s in payers if rows[s]["ddm_missing"]},
               "cost_of_equity_unavailable": {s: rows[s]["cost_of_equity_unavailable"]
                                              for s in rows if rows[s]["cost_of_equity"] is None}},
        "c2": {"median_swing": _r(statistics.median(swings), 4) if swings else None,
               "n": len(swings),
               "reverse_first": bool(swings) and statistics.median(swings) > C2_MAX_MEDIAN_SWING},
        "c3": {"ttm_over_regular_minus_1": basis_gaps, "over_threshold": over,
               "serve_both_bases": bool(over)},
        "c4": {"availability_among_payers": cand_counts, "best": best,
               "default_stage_one": best if cand_counts[best] * 3 >= len(payers) * 2 else None},
        "c5": {"computed": ri_ok, "n": len(ri_ok), "of": len(rows),
               "passes": len(ri_ok) >= C5_MIN_RI,
               "not_computed": {s: v.get("reason") or v.get("missing_inputs") or v["status"]
                                for s, v in ri.items() if v["status"] != "computed"},
               "median_book_weight": _r(statistics.median(book_w), 4) if book_w else None},
        "c6": {"bytes_max": max(block_sizes.values()), "bytes_by_symbol": block_sizes,
               "split": max(block_sizes.values()) > C6_MAX_BYTES},
    }
    return {"protocol": "docs/phase0/ddm-residual-income.md", "read_at": frozen["read_at"],
            "rows": rows, "decision": decision}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--coc")
    parser.add_argument("--div")
    parser.add_argument("--fl", nargs="*")
    parser.add_argument("--extra", default=str(DOCS / "ddm-residual-income-transcrit.json"))
    parser.add_argument("--json", default=str(OUT))
    args = parser.parse_args(argv)
    if args.freeze:
        frozen = freeze(args.coc, args.div, args.fl or [], args.extra)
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
