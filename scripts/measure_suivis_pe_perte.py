"""D96 : ce que le releve de cotation porte quand le P/E des titres suivis est vide.

`--fetch` lit `.info` chez yfinance (le blob que `get_quote_snapshot` met en
cache) pour le panel de D95 et le gele ; sans option, relit le gel sans reseau.
Un titre illisible reste nomme dans `unread` ; sortie 3, rien d'ecrit, au-dela
de deux.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "docs/phase0/fiche-pe-perte.json"
GEL = ROOT / "docs/phase0/suivis-pe-perte.json"
FIELDS = ("trailingPE", "trailingEps", "profitMargins", "netIncomeToCommon")


def fetch() -> int:
    import yfinance

    rows, unread = [], []
    for item in json.loads(PANEL.read_text(encoding="utf-8"))["rows"]:
        try:
            info, error = yfinance.Ticker(item["symbol"]).info, "pas de cotation"
        except Exception as e:  # noqa: BLE001 - titre nomme dans le gel
            info, error = None, type(e).__name__
        if not info or not info.get("regularMarketTime"):
            sys.stdout.write(f"illisible : {item['symbol']} ({error})\n")
            unread.append({"symbol": item["symbol"], "error": error})
            continue
        row = {"symbol": item["symbol"], "group": item["group"]}
        row.update({f: info.get(f) for f in FIELDS})
        row["absent_keys"] = [f for f in FIELDS if f not in info]
        rows.append(row)
    if len(unread) > 2:
        return 3
    GEL.write_text(
        json.dumps(
            {
                "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
                "source": "yfinance Ticker.info, poste local",
                "panel_rule": "panel de docs/phase0/fiche-pe-perte.json (D95)",
                "rows": rows,
                "unread": unread,
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


def report() -> None:
    rows = json.loads(GEL.read_text(encoding="utf-8"))["rows"]
    absent = [r for r in rows if r["trailingPE"] is None]
    margin = [r for r in absent if r["profitMargins"] is not None and r["profitMargins"] <= 0]
    eps = [r for r in absent if r["trailingEps"] is not None and r["trailingEps"] <= 0]
    served = [r for r in rows if r["trailingPE"] is not None]
    print(f"titres : {len(rows)}")
    print(f"P/E absent : {len(absent)} {[r['symbol'] for r in absent]}")
    print(f"dont marge nette <= 0 : {len(margin)} {[r['symbol'] for r in margin]}")
    print(f"dont BPA <= 0 : {len(eps)} {[r['symbol'] for r in eps]}")
    print(
        "P/E servi avec marge <= 0 : "
        f"{[r['symbol'] for r in served if r['profitMargins'] is not None and r['profitMargins'] <= 0]}"
    )
    print(
        "P/E servi avec BPA <= 0 : "
        f"{[r['symbol'] for r in served if r['trailingEps'] is not None and r['trailingEps'] <= 0]}"
    )
    for r in absent:
        print(r["symbol"], r["trailingEps"], r["profitMargins"], r["netIncomeToCommon"])


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        code = fetch()
        if code:
            sys.exit(code)
    report()
