"""D236-4 : une ligne de Yahoo absente chez tous les titres à la fois.

    python -m scripts.measure_surveillance_lignes_yahoo --fetch   # gèle Yahoo (poste)
    python -m scripts.measure_surveillance_lignes_yahoo           # relit le gel

Protocole et critères, commités avant lecture :
`docs/phase0/surveillance-lignes-yahoo.md`.
"""

from __future__ import annotations

import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import yf_fundamentals as yff  # noqa: E402

OUT = Path("docs/phase0/surveillance-lignes-yahoo.json")
PANEL = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "BSX", "ADBE", "PODD", "NAVN", "RS", "MPWR")
FRAMES = {
    "income_annual": "income_stmt",
    "balance_annual": "balance_sheet",
    "cashflow_annual": "cashflow",
    "income_quarterly": "quarterly_income_stmt",
}
STATEMENT_OF = {"income_annual": yff.INCOME, "balance_annual": yff.BALANCE,
                "cashflow_annual": yff.CASHFLOW, "income_quarterly": yff.INCOME}
# Fixtures d'avant la panne : (fichier, clé de l'état) par cadre.
REFERENCE = {
    "income_annual": ("tests/fixtures/yf_fundamentals", "income"),
    "balance_annual": ("tests/fixtures/yf_fundamentals", "balance"),
    "cashflow_annual": ("tests/fixtures/yf_fundamentals", "cashflow"),
    "income_quarterly": ("tests/fixtures/yf_ttm", "quarterly_income"),
}
MIN_READ = 5
C3_MAX_SINGLE = 3
C4_SECONDS = 120
SIX = set(yff.WATCHED_INCOME_LINES)


def watched(frame: str) -> list[str]:
    statement = STATEMENT_OF[frame]
    labels: list[str] = []
    for line in yff.YF_LINES.values():
        if line.statement == statement:
            labels += [label for label in line.labels if label not in labels]
    if statement == yff.INCOME:
        labels += [label for label in yff.WATCHED_INCOME_LINES if label not in labels]
    return labels


def _value(v: Any) -> float | None:
    try:
        number = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def has_values(line: Any) -> bool:
    return isinstance(line, dict) and any(_value(v) is not None for v in line.values())


def read(symbol: str) -> dict[str, Any]:
    import yfinance

    ticker = yfinance.Ticker(symbol)
    out: dict[str, Any] = {}
    for frame, attr in FRAMES.items():
        try:
            df = getattr(ticker, attr)
        except Exception as error:  # nommée dans le gel, jamais avalée
            out[frame] = {"error": type(error).__name__}
            continue
        if df is None or df.empty:
            out[frame] = {"lines": {}}
            continue
        out[frame] = {"lines": {
            str(label): {str(c)[:10]: _value(df.at[label, c]) for c in df.columns}
            for label in df.index if str(label) in watched(frame)
        }}
    return out


def fetch() -> int:
    rows: dict[str, Any] = {}
    started = time.monotonic()
    for symbol in PANEL:
        t0 = time.monotonic()
        try:
            rows[symbol] = read(symbol)
        except Exception as error:  # nommée dans le gel, jamais avalée
            rows[symbol] = {"error": type(error).__name__}
        rows[symbol]["seconds"] = round(time.monotonic() - t0, 2)
        sys.stdout.write(f"{symbol} ")
        sys.stdout.flush()
    elapsed = round(time.monotonic() - started, 2)
    control = rows.get("EOG", {}).get("balance_annual", {}).get("lines")
    if not control:
        print("\ncontrole EOG (bilan) muet : rien d'ecrit")
        return 3
    OUT.write_text(json.dumps({
        "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "panel": list(PANEL), "seconds_total": elapsed, "rows": rows,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\ngel ecrit, {elapsed} s")
    return 0


def expected(frame: str) -> dict[str, list[str]]:
    """Ligne -> titres de référence (avant la panne) qui la servent."""
    folder, key = REFERENCE[frame]
    out: dict[str, list[str]] = {}
    for path in sorted(Path(folder).glob("*.json")):
        statement = json.loads(path.read_text(encoding="utf-8")).get(key) or {}
        for label in watched(frame):
            if has_values(statement.get(label)):
                out.setdefault(label, []).append(path.stem)
    return out


def judge() -> int:
    frozen = json.loads(OUT.read_text(encoding="utf-8"))
    rows = frozen["rows"]
    print(f"gel du {frozen['fetched_at_utc']}, {len(rows)} titres, {frozen['seconds_total']} s")
    c1_bad, c2_extra, single = [], [], []
    for frame in FRAMES:
        ok = [s for s, r in rows.items() if "error" not in r and "error" not in r.get(frame, {})]
        errs = [s for s in rows if s not in ok]
        ref = expected(frame)
        print(f"\n== {frame} : {len(ok)} titres lus, en erreur {errs}, lignes attendues {len(ref)}/{len(watched(frame))}")
        if len(ok) < MIN_READ:
            print("   panel_insuffisant")
            continue
        for label in watched(frame):
            carriers = [s for s in ok if has_values(rows[s][frame]["lines"].get(label))]
            was = ref.get(label, [])
            flag = "ABSENTE PARTOUT" if not carriers else ""
            if not carriers and was:
                flag += " (disparue)"
            print(f"   {label:48} servie {len(carriers):2}/{len(ok)} ref {len(was)} {flag}")
            if label in SIX and carriers:
                c1_bad.append((frame, label, carriers))
            if label not in SIX and was and not carriers:
                c2_extra.append((frame, label))
            if label not in SIX and was and len(carriers) == 1:
                single.append((frame, label, carriers[0]))
    print()
    print(f"C1 six encore servies quelque part (non jugees) : {c1_bad}")
    print(f"C2 lignes attendues signalees hors des six : {c2_extra} -> {'passe' if not c2_extra else 'a relire'}")
    print(f"C3 lignes attendues a un seul porteur : {len(single)} {single} -> "
          f"{'passe' if len(single) <= C3_MAX_SINGLE else 'echoue'}")
    print(f"C4 {frozen['seconds_total']} s (seuil {C4_SECONDS}) -> "
          f"{'passe' if frozen['seconds_total'] < C4_SECONDS else 'echoue'}")
    return 0


def main() -> int:
    if "--fetch" in sys.argv:
        code = fetch()
        if code:
            return code
    return judge()


if __name__ == "__main__":
    sys.exit(main())
