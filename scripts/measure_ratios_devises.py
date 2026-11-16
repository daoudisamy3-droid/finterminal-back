"""Phase 0 de la dette D13 — quels ratios de `/ratios` mêlent deux devises.

Protocole : `docs/phase0/ratios-devises.md` (commité avant la lecture, `525dbcb`).
Relit les clés figées `docs/phase0/ratios-devises-brut.json` : aucun réseau,
rejouable au bit près.

    python -m scripts.measure_ratios_devises [--json <f>]
    python -m scripts.measure_ratios_devises --fetch

`--fetch` lit `yfinance.Ticker(s).info` depuis le poste (Yahoo refuse les
sessions cloud) et réécrit les clés figées du protocole §3, rien d'autre.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "ratios-devises-brut.json"
OUT = DOCS / "ratios-devises.json"

#: Protocole §2 : (référence attendue, cotations testées).
PAIRS = (
    ("RIO", ("RIO.L",)),
    ("NOVO-B.CO", ("NVO",)),
    ("ASML.AS", ("ASML",)),
    ("SAP.DE", ("SAP",)),
    ("6758.T", ("SONY",)),
    ("UNA.AS", ("UL", "ULVR.L")),
)
#: Protocole §3 — les dix-huit clés de `get_ratios`, dans son ordre.
RATIO_KEYS = (
    "trailingPE", "forwardPE", "priceToBook", "priceToSalesTrailing12Months",
    "pegRatio", "enterpriseToRevenue", "enterpriseToEbitda", "profitMargins",
    "operatingMargins", "grossMargins", "returnOnAssets", "returnOnEquity",
    "debtToEquity", "currentRatio", "quickRatio", "dividendYield",
    "payoutRatio", "beta",
)
CONTROL = (
    "currency", "financialCurrency", "regularMarketPrice", "marketCap",
    "totalRevenue", "bookValue", "trailingEps", "forwardEps", "dividendRate",
    "enterpriseValue", "ebitda",
)
#: Protocole §4.
TOUCHED_GAP = 0.10
SANE_GAP = 0.03
SANE_MIN_PAIRS = 3


def _all_symbols() -> list[str]:
    out: list[str] = []
    for ref, tested in PAIRS:
        out.append(ref)
        out.extend(tested)
    return out


# --------------------------------------------------------------------- gel


def fetch() -> dict[str, Any]:
    import yfinance as yf

    symbols: dict[str, Any] = {}
    for s in _all_symbols():
        info = yf.Ticker(s).info or {}
        symbols[s] = {k: info.get(k) for k in RATIO_KEYS + CONTROL}
    return {
        "read_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "library": f"yfinance {yf.__version__}",
        "symbols": symbols,
    }


# ------------------------------------------------------------------ mesure


def _num(row: dict[str, Any], key: str) -> float | None:
    v = row.get(key)
    return None if v is None else float(v)


def quote_unit(currency: str | None) -> str | None:
    """Devise de cotation ramenée à l'unité (pence -> livre, cents -> rand)."""
    if currency in ("GBp", "GBX"):
        return "GBP"
    if currency == "ZAc":
        return "ZAR"
    return currency


def _rel(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return round(a / b - 1.0, 6)


def _reference(group: list[str], rows: dict[str, Any]) -> str | None:
    """Protocole §2 : la cotation dont la devise est celle des comptes."""
    for s in group:
        r = rows[s]
        fc = r.get("financialCurrency")
        if fc is not None and quote_unit(r.get("currency")) == fc:
            return s
    return None


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    rows = frozen["symbols"]
    pairs_out: dict[str, Any] = {}
    gaps: dict[str, list[tuple[str, float]]] = {k: [] for k in RATIO_KEYS}
    unmeasured: list[str] = []
    for expected_ref, tested in PAIRS:
        group = [expected_ref, *tested]
        ref = _reference(group, rows)
        if ref is None:
            unmeasured.append(expected_ref)
            continue
        for t in (s for s in group if s != ref):
            rr, rt = rows[ref], rows[t]
            label = f"{t}/{ref}"
            per_key = {k: _rel(_num(rt, k), _num(rr, k)) for k in RATIO_KEYS}
            for k, g in per_key.items():
                if g is not None:
                    gaps[k].append((label, g))
            pairs_out[label] = {
                "reference_redesignated": ref != expected_ref,
                "currencies": {
                    "tested": [rt.get("currency"), rt.get("financialCurrency")],
                    "reference": [rr.get("currency"), rr.get("financialCurrency")],
                },
                # Contrôle de décalage horaire (§4) : la capitalisation de la
                # cotation testée contre celle de la référence, chacune dans sa
                # devise de cotation — n'est comparable que via le change, donc
                # servie brute ; le jugement se fait sur les clés saines.
                "gaps": per_key,
            }

    verdicts: dict[str, Any] = {}
    for k in RATIO_KEYS:
        gs = gaps[k]
        worst = max((abs(g) for _, g in gs), default=None)
        if any(abs(g) > TOUCHED_GAP for _, g in gs):
            v = "touched"
        elif len(gs) >= SANE_MIN_PAIRS and all(abs(g) <= SANE_GAP for _, g in gs):
            v = "sane"
        else:
            v = "undetermined"
        verdicts[k] = {"verdict": v, "measured_on": len(gs),
                       "worst_abs_gap": worst, "gaps": dict(gs)}

    # Contrôle du mécanisme (§4) : la valeur « mélangée » recalculée sur la
    # cotation testée, comparée à la valeur servie.
    mechanism: dict[str, Any] = {}
    for label in pairs_out:
        t = label.split("/")[0]
        r = rows[t]
        mc, rev = _num(r, "marketCap"), _num(r, "totalRevenue")
        ev, ebitda = _num(r, "enterpriseValue"), _num(r, "ebitda")
        price, bv = _num(r, "regularMarketPrice"), _num(r, "bookValue")
        mechanism[t] = {
            "ps_served_vs_mc_over_revenue": _rel(_num(r, "priceToSalesTrailing12Months"),
                                                 None if mc is None or not rev else mc / rev),
            "ev_ebitda_served_vs_ev_over_ebitda": _rel(_num(r, "enterpriseToEbitda"),
                                                       None if ev is None or not ebitda
                                                       else ev / ebitda),
            "pb_served_vs_price_over_book": _rel(_num(r, "priceToBook"),
                                                 None if price is None or not bv else price / bv),
        }

    return {
        "protocol": "docs/phase0/ratios-devises.md",
        "read_at": frozen["read_at"],
        "library": frozen["library"],
        "pairs": pairs_out,
        "unmeasured_groups": unmeasured,
        "mechanism": mechanism,
        "decision": {
            "touched": [k for k in RATIO_KEYS if verdicts[k]["verdict"] == "touched"],
            "undetermined": [k for k in RATIO_KEYS if verdicts[k]["verdict"] == "undetermined"],
            "sane": [k for k in RATIO_KEYS if verdicts[k]["verdict"] == "sane"],
            "per_key": verdicts,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--json", default=str(OUT))
    args = parser.parse_args(argv)
    if args.fetch:
        frozen = fetch()
        FROZEN.write_text(json.dumps(frozen, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {len(frozen['symbols'])} cotations\n")
        return 0
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    Path(args.json).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    d = result["decision"]
    for name in ("touched", "undetermined", "sane"):
        sys.stdout.write(f"{name}: {', '.join(d[name])}\n")
    for k in d["touched"] + d["undetermined"]:
        sys.stdout.write(f"  {k}: {json.dumps(d['per_key'][k]['gaps'], ensure_ascii=True)}\n")
    sys.stdout.write(f"unmeasured: {result['unmeasured_groups']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
