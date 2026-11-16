"""Phase 0 de R17 : la profondeur de l'historique des surprises (yfinance).

Mesure : `docs/phase0/surprises-profondeur.md`. Interroge yfinance en direct
(reseau requis) pour un panel, avec `limit` 12 (defaut de la propriete
`earnings_dates`) puis 40, et lit `earnings_history`.

    python -m scripts.measure_surprises_profondeur [--out <f>]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yfinance as yf

PANEL = ["EOG", "RIO", "NVO", "CRWD", "AIXA.DE", "AAPL"]
OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "surprises-profondeur.json"


def _span(df) -> dict:
    if df is None or len(df) == 0:
        return dict(lignes=0, du=None, au=None, publiees=0)
    return dict(
        lignes=len(df),
        du=str(df.index.min())[:10],
        au=str(df.index.max())[:10],
        publiees=int(df["Reported EPS"].notna().sum()),
    )


def measure() -> dict:
    rows = {}
    for sym in PANEL:
        t = yf.Ticker(sym)
        hist = t.earnings_history
        rows[sym] = dict(
            limit_12=_span(t.get_earnings_dates(limit=12)),
            limit_40=_span(t.get_earnings_dates(limit=40)),
            earnings_history_lignes=0 if hist is None else len(hist),
        )
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    data = measure()
    Path(args.out).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for sym, r in data.items():
        print(sym, r["limit_12"]["lignes"], "->", r["limit_40"]["lignes"], r["limit_40"]["du"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
