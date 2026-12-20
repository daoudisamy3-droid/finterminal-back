"""D236-1 : la règle des actions de fin d'exercice hors US, sans moyenne diluée.

    python -m scripts.measure_actions_sans_temoin --fetch   # lit Yahoo, fige
    python -m scripts.measure_actions_sans_temoin           # rejoue le gel

Protocole et critères : `docs/phase0/actions-sans-temoin.md` §1, écrits avant
la lecture. Le gel est `docs/phase0/actions-sans-temoin.json`. Sortie 3, rien
d'écrit, si une cotation ne répond pas après deux reprises.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PHASE0 = ROOT / "docs" / "phase0"
PANEL = PHASE0 / "actions-fin-exercice-regle-brut.json"
GEL = PHASE0 / "actions-sans-temoin.json"
LINES = ("DilutedAverageShares", "BasicAverageShares", "OrdinarySharesNumber")
#: Les trois cotations que la règle retirait sur ce panel en novembre (D20-1 §5).
WITHHELD_BEFORE = ("005935.KS", "PRX.AS", "BBD-B.TO")
URL = (
    "https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/"
    "timeseries/{sym}?symbol={sym}&type={types}&period1=1483142400&period2={now}"
)


def _read(data: Any, sym: str) -> dict[str, dict[str, float]]:
    now = int(time.time())
    url = URL.format(sym=sym, types=",".join("annual" + n for n in LINES), now=now)
    response = data.get(url=url, timeout=20)
    if response.status_code != 200:
        raise OSError(f"http {response.status_code}")
    out: dict[str, dict[str, float]] = {n: {} for n in LINES}
    for block in (response.json().get("timeseries") or {}).get("result") or []:
        kind = block["meta"]["type"][0]
        name = kind[len("annual"):]
        if name not in out:
            continue
        for point in block.get(kind) or []:
            if point and point.get("reportedValue"):
                out[name][point["asOfDate"]] = point["reportedValue"]["raw"]
    return out


def fetch() -> int:
    from yfinance.data import YfData

    data = YfData()
    symbols = [e["symbol"] for e in json.loads(PANEL.read_text(encoding="utf-8"))["symbols"]]
    rows = []
    for sym in symbols:
        lines = None
        for attempt in range(3):
            try:
                lines = _read(data, sym)
                break
            except Exception as exc:  # noqa: BLE001 — relu, puis sortie 3 nommée
                print(f"{sym}: essai {attempt + 1} en erreur ({type(exc).__name__})")
                time.sleep(5)
        if lines is None:
            print(f"{sym}: illisible apres trois essais, rien d'ecrit")
            return 3
        rows.append({"symbol": sym, "lines": lines})
    GEL.write_text(
        json.dumps(
            {
                "protocol": "docs/phase0/actions-sans-temoin.md",
                "source": "query2.finance.yahoo.com fundamentals-timeseries, annuel, sans cache",
                "read_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "symbols": rows,
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


def replay() -> dict[str, Any]:
    from app.services import yf_fundamentals as yf

    gel = json.loads(GEL.read_text(encoding="utf-8"))
    k1, k3, statuses = [], [], {}
    for row in gel["symbols"]:
        lines = row["lines"]
        income = {"Diluted Average Shares": lines["DilutedAverageShares"]}
        balance = {"Ordinary Shares Number": lines["OrdinarySharesNumber"]}
        out = yf.build_fundamentals_long(income, balance, {}, {})
        check = out["coverage"]["shares_end_check"]
        served = bool(out["concepts"][yf.SHARES_END]["series"])
        statuses[row["symbol"]] = (check or {}).get("status")
        if lines["DilutedAverageShares"]:
            k1.append(row["symbol"])
        if served and check is None:
            k3.append(row["symbol"])
    return {
        "read_at_utc": gel["read_at_utc"],
        "panel": len(gel["symbols"]),
        "K1_with_diluted_average": k1,
        "K2_withheld_before_now_served_unchecked": [s for s in WITHHELD_BEFORE if s in k3],
        "K3_served_unchecked": k3,
        "status_by_symbol": statuses,
    }


def main(argv: list[str]) -> int:
    if "--fetch" in argv:
        code = fetch()
        if code:
            return code
    result = replay()
    print(json.dumps(result, ensure_ascii=True, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
