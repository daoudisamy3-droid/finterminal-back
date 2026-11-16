"""Phase 0 de R10 — la croissance durable g = ROE × taux de rétention.

Protocole : `docs/phase0/croissance-durable.md` (commité et poussé avant la
lecture des séries). Relit les points figés
`docs/phase0/croissance-durable-brut.json` : aucun réseau, aucune base,
rejouable au bit près.

    python -m scripts.measure_croissance_durable [--json <f>]
    python -m scripts.measure_croissance_durable --freeze <réponse MCP>... --extra <f>

`--freeze` réécrit les points figés à partir des réponses brutes de
`ticker_fundamentals_long` enregistrées par le client MCP, en ne gardant que
les postes du protocole §2 ; `--extra` ajoute les réponses que le client a
rendues en ligne, recopiées dans `docs/phase0/croissance-durable-transcrit.json`.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "croissance-durable-brut.json"
OUT = DOCS / "croissance-durable.json"

#: Protocole §1.
PANEL = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX", "6525.T")
#: Protocole §2.
CONCEPTS = (
    "net_income",
    "stockholders_equity",
    "dividends_paid",
    "share_repurchases",
    "share_issuance_proceeds",
    "revenues",
)
#: Protocole §4.
C1_MIN_SERVABLE = 6
C2_MAX_MEDIAN_GAP_PP = 1.0
C3_MAX_MEDIAN_RANGE_PP = 5.0
STABILITY_YEARS = 5


# --------------------------------------------------------------------- gel


def freeze_one(raw: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    body = raw.get("body") or {}
    symbol = body.get("symbol")
    if raw.get("http_status") != 200:
        return symbol, {"http_status": raw.get("http_status"), "error": body.get("error")}
    data = body["data"]
    concepts = {
        name: {str(p["year"]): [p["value"], p["tag_used"]]
               for p in data["concepts"].get(name, {}).get("series", [])}
        for name in CONCEPTS
    }
    return symbol, {
        "source": body.get("source"),
        "taxonomy": data.get("taxonomy"),
        "currency": data.get("currency"),
        "concepts": concepts,
    }


def freeze(paths: list[str], extra: str | None) -> dict[str, Any]:
    symbols: dict[str, Any] = {}
    origin: dict[str, str] = {}
    for path in paths:
        symbol, row = freeze_one(json.loads(Path(path).read_text(encoding="utf-8")))
        symbols[symbol] = row
        origin[symbol] = "mcp_response_file"
    if extra:
        transcribed = json.loads(Path(extra).read_text(encoding="utf-8"))
        for symbol, row in transcribed["symbols"].items():
            symbols[symbol] = row
            origin[symbol] = "transcribed_inline_response"
    missing = [s for s in PANEL if s not in symbols]
    if missing:
        raise SystemExit(f"panel incomplet : {missing}")
    return {
        "read_at": "2026-11-16",
        "tool": "ticker_fundamentals_long",
        "origin": origin,
        "symbols": {s: symbols[s] for s in PANEL},
    }


# ------------------------------------------------------------------ mesure


def _v(concepts: dict[str, Any], name: str, year: int) -> float | None:
    p = concepts.get(name, {}).get(str(year))
    return None if p is None else float(p[0])


def _r(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(value, digits)


def growth_for_year(concepts: dict[str, Any], t: int) -> dict[str, Any]:
    """Protocole §2 : ROE d'ouverture et de clôture, taux, b, g, statut."""
    ni = _v(concepts, "net_income", t)
    e_open = _v(concepts, "stockholders_equity", t - 1)
    e_close = _v(concepts, "stockholders_equity", t)
    div = _v(concepts, "dividends_paid", t)
    out: dict[str, Any] = {
        "year": t, "net_income": ni, "equity_opening": e_open, "equity_closing": e_close,
        "dividends_paid": div,
        "roe_opening": None, "roe_closing": None, "payout_ratio": None,
        "retention_ratio": None, "g_opening": None, "g_closing": None,
    }
    missing = [n for n, v in ((f"net_income[{t}]", ni),
                              (f"stockholders_equity[{t - 1}]", e_open),
                              (f"dividends_paid[{t}]", div)) if v is None]
    if ni is not None and e_open is not None and e_open > 0:
        out["roe_opening"] = _r(ni / e_open)
    if ni is not None and e_close is not None and e_close > 0:
        out["roe_closing"] = _r(ni / e_close)
    if missing:
        out.update(status="missing_inputs", missing_inputs=missing)
        return out
    if ni <= 0:
        out.update(status="undefined", reason="non_positive_net_income")
        return out
    if e_open <= 0:
        out.update(status="undefined", reason="non_positive_opening_equity")
        return out
    payout = div / ni
    b = 1.0 - payout
    out.update(payout_ratio=_r(payout), retention_ratio=_r(b),
               g_opening=_r(b * ni / e_open), status="computed")
    if e_close is not None and e_close > 0:
        out["g_closing"] = _r(b * ni / e_close)
    return out


def revenue_cagr(concepts: dict[str, Any], t: int) -> dict[str, Any]:
    """La règle de `dcf.scenario_assumptions`, rejouée sur les séries figées."""
    years = sorted(int(y) for y in concepts.get("revenues", {}))
    if not years:
        return {"value": None, "horizon": None}
    ref = max(years)
    horizon = 5 if (ref - 5) in years else (ref - min(years) if len(years) > 1 else 0)
    first = _v(concepts, "revenues", ref - horizon) if horizon else None
    last = _v(concepts, "revenues", ref)
    if not horizon or first is None or last is None or first <= 0 or last <= 0:
        return {"value": None, "horizon": horizon, "reference_year": ref}
    return {"value": _r((last / first) ** (1.0 / horizon) - 1.0), "horizon": horizon,
            "reference_year": ref}


def identity(concepts: dict[str, Any], t: int, g_open: float | None) -> dict[str, Any]:
    """Protocole §3.5 : croissance réelle des fonds propres contre g."""
    e_open = _v(concepts, "stockholders_equity", t - 1)
    e_close = _v(concepts, "stockholders_equity", t)
    out: dict[str, Any] = {"equity_growth": None, "gap_pp": None, "net_buybacks_over_equity": None}
    if e_open is None or e_close is None or e_open <= 0:
        return out
    eg = e_close / e_open - 1.0
    out["equity_growth"] = _r(eg)
    if g_open is not None:
        out["gap_pp"] = _r((eg - g_open) * 100, 3)
    rep = _v(concepts, "share_repurchases", t)
    iss = _v(concepts, "share_issuance_proceeds", t)
    if rep is not None and iss is not None:
        out["net_buybacks_over_equity"] = _r((rep - iss) / e_open)
    return out


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    for symbol, row in frozen["symbols"].items():
        if "concepts" not in row:
            rows[symbol] = {"http_status": row.get("http_status"), "error": row.get("error"),
                            "status": "not_served"}
            continue
        c = row["concepts"]
        ni_years = sorted(int(y) for y in c.get("net_income", {}))
        if not ni_years:
            rows[symbol] = {"source": row["source"], "status": "missing_inputs",
                            "missing_inputs": ["net_income"]}
            continue
        t = max(ni_years)
        ref = growth_for_year(c, t)
        history = [growth_for_year(c, y) for y in sorted(ni_years, reverse=True)]
        computed = [h["g_opening"] for h in history if h["status"] == "computed"][:STABILITY_YEARS]
        cagr = revenue_cagr(c, t)
        rows[symbol] = {
            "source": row["source"],
            "currency": row["currency"],
            "reference_year": t,
            "present_at_t": sorted(n for n in CONCEPTS if _v(c, n, t) is not None),
            "present_at_t_minus_1": sorted(n for n in CONCEPTS if _v(c, n, t - 1) is not None),
            "tags": {n: c[n][str(t)][1] for n in CONCEPTS if str(t) in c.get(n, {})},
            "no_dividend_point_in_series": not c.get("dividends_paid"),
            "reference": ref,
            "identity": identity(c, t, ref["g_opening"]),
            "stability": {
                "g_opening_last_computed": computed,
                "n": len(computed),
                "range_pp": _r((max(computed) - min(computed)) * 100, 3) if len(computed) >= 2 else None,
                "median": _r(statistics.median(computed)) if computed else None,
            },
            "revenue_cagr": cagr,
            "g_minus_revenue_cagr_pp": (
                _r((ref["g_opening"] - cagr["value"]) * 100, 3)
                if ref["g_opening"] is not None and cagr["value"] is not None else None
            ),
            "history": history,
        }

    served = {s: r for s, r in rows.items() if "reference" in r}
    status = {s: r["reference"]["status"] for s, r in served.items()}
    status.update({s: r["status"] for s, r in rows.items() if "reference" not in r})
    servable = sorted(s for s, st in status.items() if st in ("computed", "undefined"))
    computed = [s for s, st in status.items() if st == "computed"]

    gaps = [abs(served[s]["reference"]["g_opening"] - served[s]["reference"]["g_closing"]) * 100
            for s in computed if served[s]["reference"]["g_closing"] is not None]
    ranges = [served[s]["stability"]["range_pp"] for s in served
              if served[s]["stability"]["range_pp"] is not None]
    ni_and_e = [s for s in served
                if served[s]["reference"]["net_income"] is not None
                and served[s]["reference"]["equity_opening"] is not None]
    no_div = [s for s in ni_and_e if served[s]["no_dividend_point_in_series"]]

    decision = {
        "status_by_symbol": status,
        "c1": {"servable": len(servable), "of": len(rows),
               "passes": len(servable) >= C1_MIN_SERVABLE,
               "not_servable": sorted(set(rows) - set(servable))},
        "c2": {"median_abs_gap_opening_vs_closing_pp": _r(statistics.median(gaps), 3) if gaps else None,
               "n": len(gaps),
               "own_roe_with_opening_basis": bool(gaps) and statistics.median(gaps) > C2_MAX_MEDIAN_GAP_PP},
        "c3": {"median_range_pp": _r(statistics.median(ranges), 3) if ranges else None,
               "n": len(ranges),
               "serve_five_year_median": bool(ranges) and statistics.median(ranges) > C3_MAX_MEDIAN_RANGE_PP},
        "c4": {"no_dividend_point_in_series": no_div, "among_net_income_and_equity_served": len(ni_and_e),
               "limit_written": len(no_div) * 2 >= len(ni_and_e) if ni_and_e else None},
        "c5": {"yfinance_computed": [s for s in computed if served[s]["source"] == "yfinance"]},
        "negative_retention": [s for s in computed
                               if served[s]["reference"]["retention_ratio"] < 0],
    }
    decision["c5"]["lives_in"] = "/quality" if decision["c5"]["yfinance_computed"] else "/dcf"

    block_keys = ("roe_opening", "payout_ratio", "retention_ratio", "g_opening", "status")
    sizes = {s: len(json.dumps({k: served[s]["reference"].get(k) for k in block_keys}
                               | {"equity_basis": "opening",
                                  "missing_inputs": served[s]["reference"].get("missing_inputs"),
                                  "reason": served[s]["reference"].get("reason")},
                               separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
             for s in served}
    decision["bytes_per_year_max"] = max(sizes.values()) if sizes else None
    return {"protocol": "docs/phase0/croissance-durable.md", "rows": rows, "decision": decision}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", nargs="*")
    parser.add_argument("--extra")
    parser.add_argument("--json", default=str(OUT))
    args = parser.parse_args(argv)
    if args.freeze is not None:
        frozen = freeze(args.freeze, args.extra)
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
