"""D286 — la part « financial_services » d'ISDW.L, relue sur la source brute.

Rejouable : .venv/Scripts/python docs/phase0/measure_d286_financials.py
Lit funds_data (sector_weightings, top_holdings) et le secteur Yahoo de chaque
ligne détenue ; imprime les lignes classées en services financiers.
"""
import json
import sys
from datetime import datetime, timezone

import yfinance as yf

f = yf.Ticker("ISDW.L").funds_data
sw = dict(f.sector_weightings)
print("lu le", datetime.now(timezone.utc).isoformat(timespec="seconds"))
print(json.dumps(sw, indent=1))
print("somme", sum(sw.values()))
top = f.top_holdings
print(top.to_string())
for sym in list(top.index):
    try:
        i = yf.Ticker(sym).info
        print(sym, "|", i.get("sector"), "|", i.get("industry"), file=sys.stdout)
    except Exception as e:  # noqa: BLE001 - mesure : on dit l'échec
        print(sym, "ERREUR", type(e).__name__)
