"""D158 : FMP contre yfinance sur les objectifs de cours.

Criteres fixes avant lecture : docs/phase0/objectif-comptes.md. Le cote FMP est
ce que la production a servi, fige dans objectif-comptes-fmp.json ; le cote
yfinance est lu ici, sur le poste.

    python -m scripts.measure_objectif_comptes

Sortie 3 quand yfinance ne repond sur aucun titre (panne reseau : rien n'est
juge), sinon 0.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yfinance as yf

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
KEYS = ("high", "low", "mean", "median")


def read_yfinance(symbol: str) -> dict:
    ticker = yf.Ticker(symbol)
    raw = ticker.analyst_price_targets or {}
    out = {key: raw.get(key) for key in KEYS}
    out["count"] = (ticker.info or {}).get("numberOfAnalystOpinions")
    return out


def main() -> int:
    fmp = json.loads((PHASE0 / "objectif-comptes-fmp.json").read_text("utf-8"))
    served = fmp["served_by_fmp"]
    panel = list(served) + fmp["served_by_yfinance"]
    readings = {symbol: read_yfinance(symbol) for symbol in panel}
    full = {s: r for s, r in readings.items() if all(r[k] is not None for k in KEYS)}
    if not full:
        sys.stdout.write("yfinance muet sur tout le panel\n")
        return 3

    c1 = [s for s in served if s not in full or not (full[s]["count"] or 0) >= 1]
    c2 = [s for s in served if s not in full]
    ratios = {s: full[s]["mean"] / served[s]["mean"] - 1 for s in served if s in full}
    close = [s for s, r in ratios.items() if abs(r) <= 0.10]
    c4 = [
        s
        for s, r in full.items()
        if not (r["low"] <= r["mean"] <= r["high"] and r["low"] <= r["median"] <= r["high"])
    ]
    gaps = sorted(abs(r) for r in ratios.values())
    result = {
        "yfinance": readings,
        "ecart_moyenne": {s: round(r, 4) for s, r in ratios.items()},
        "C1_manques": c1,
        "C2_perdus": c2,
        "C3": {
            "a_10_pct": len(close),
            "sur": len(ratios),
            "median": round(gaps[len(gaps) // 2], 4),
            "maximum": round(gaps[-1], 4),
        },
        "C4_incoherents": c4,
    }
    (PHASE0 / "objectif-comptes-yfinance.json").write_text(
        json.dumps(result, indent=1) + "\n", "utf-8"
    )
    sys.stdout.write(json.dumps(result, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
