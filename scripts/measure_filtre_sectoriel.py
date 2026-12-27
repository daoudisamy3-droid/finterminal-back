"""Lot 3-0 — les entrées des filtres financiers MSCI et S&P sont-elles servies ?

    python -m scripts.measure_filtre_sectoriel [--fetch]

Sans argument : relit le gel `docs/phase0/filtre-sectoriel.json` et rend les
critères. `--fetch` refait le gel depuis Yahoo, la source que relaie
`ticker_fundamentals` ; un titre illisible = sortie 3, rien d'écrit. Protocole
et critères : `docs/phase0/filtre-sectoriel.md` §1, poussés avant la lecture
(`32ca239e`). Aucun verdict : la sonde dit si un ratio se CALCULE.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date

GEL = "docs/phase0/filtre-sectoriel.json"
PANEL = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "BSX", "ADBE", "PODD", "NAVN", "RS", "MPWR")
BALANCE = (
    "Total Debt",
    "Cash And Cash Equivalents",
    "Cash Cash Equivalents And Short Term Investments",
    "Accounts Receivable",
    "Receivables",
    "Total Assets",
)
INCOME = ("Interest Income", "Interest Income Non Operating", "Operating Revenue")
# Fins de mois de décembre 2023 à novembre 2026 : 36 mois, le dernier clos.
MONTHS = [f"{y}-{m:02d}" for y in (2023, 2024, 2025, 2026) for m in range(1, 13)][11:47]
# R0 : le payload MCP `ticker_fundamentals('EOG')` relu le 2026-12-27 à 22:5x UTC.
R0_EOG = {
    "period": "2025-12-31",
    "Total Debt": 8408000000,
    "Total Assets": 51799000000,
    "Cash And Cash Equivalents": 3396000000,
    "Cash Cash Equivalents And Short Term Investments": 3396000000,
    "Accounts Receivable": 2681000000,
    "Interest Income": 210000000,
    "Operating Revenue": 22582000000,
}
NETWORK_ERRORS = (OSError, ConnectionError, TimeoutError)


def _num(value):
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def _latest_column(frame):
    """Le dernier exercice qui porte au moins une valeur."""
    for col in sorted(frame.columns, reverse=True):
        if frame[col].notna().any():
            return col
    return None


def fetch_one(symbol: str) -> dict:
    import yfinance as yf

    t = yf.Ticker(symbol)
    bs, inc = t.balance_sheet, t.income_stmt
    if bs is None or bs.empty:
        raise RuntimeError(f"{symbol}: bilan vide")
    col = _latest_column(bs)
    out = {"symbol": symbol, "period": str(col.date())}
    out["balance"] = {k: (_num(bs.at[k, col]) if k in bs.index else None) for k in BALANCE}
    icol = col if inc is not None and col in inc.columns else (_latest_column(inc) if inc is not None and not inc.empty else None)
    out["income_period"] = str(icol.date()) if icol is not None else None
    out["income"] = {k: (_num(inc.at[k, icol]) if icol is not None and k in inc.index else None) for k in INCOME}
    hist = t.history(start="2023-11-01", end="2026-12-01", interval="1mo", auto_adjust=False)
    closes: dict[str, float] = {}
    for ts, row in hist.iterrows():
        v = _num(row.get("Close"))
        if v is not None:
            closes[ts.strftime("%Y-%m")] = v  # barre mensuelle datée du 1er : sa clôture est celle de fin de mois
    out["monthly_close"] = closes
    out["currency"] = (t.history_metadata or {}).get("currency")
    shares = t.get_shares_full(start="2023-01-01", end="2026-12-27")
    out["shares"] = (
        {} if shares is None else {ts.strftime("%Y-%m-%d"): float(v) for ts, v in shares.items() if _num(v)}
    )
    out["splits"] = {ts.strftime("%Y-%m-%d"): float(v) for ts, v in t.splits.items() if ts.year >= 2023}
    info = t.info or {}
    out["info"] = {
        k: _num(info.get(k)) for k in ("marketCap", "regularMarketPrice", "currentPrice", "sharesOutstanding")
    }
    out["info"]["financialCurrency"] = info.get("financialCurrency")
    return out


def split_factor_after(splits: dict[str, float], day: str) -> float:
    f = 1.0
    for d, r in splits.items():
        if d > day:
            f *= r
    return f


def shares_at(row: dict, month: str):
    """Dernier nombre d'actions connu au plus tard le dernier jour du mois, à l'échelle des cours."""
    end = f"{month}-31"
    known = [d for d in row["shares"] if d <= end]
    if not known:
        return None
    d = max(known)
    return row["shares"][d] * split_factor_after(row["splits"], d)


def spikes(row: dict, tolerance: float = 0.10) -> list[str]:
    """Constat hors critère (§2.2 point 3) : les relevés à plus de 10 % de LEURS DEUX voisins.

    Les relevés à moins de 0,1 % l'un de l'autre forment une même marche : deux
    relevés hauts de suite (RIO, 22/01 et 04/02/2026) sont UNE pointe.
    """
    days = sorted(row["shares"])
    runs: list[list[str]] = []
    for d in days:
        if runs and abs(row["shares"][d] / row["shares"][runs[-1][-1]] - 1) < 0.001:
            runs[-1].append(d)
        else:
            runs.append([d])
    out = []
    for i in range(1, len(runs) - 1):
        v = row["shares"][runs[i][0]]
        if all(abs(v / row["shares"][runs[j][0]] - 1) > tolerance for j in (i - 1, i + 1)):
            out.extend(runs[i])
    return out


def spike_effect(row: dict) -> tuple[list[str], float | None]:
    """Les mois dont la valeur retenue est une pointe, et l'effet sur la moyenne 36 mois."""
    bad = set(spikes(row))
    clean = dict(row, shares={d: v for d, v in row["shares"].items() if d not in bad})
    hit = [m for m in MONTHS if shares_at(row, m) != shares_at(clean, m)]
    a, b = analyse(row)["avg_cap_36m"], analyse(clean)["avg_cap_36m"]
    return hit, (None if a is None or b is None else round(a / b - 1, 5))


def analyse(row: dict) -> dict:
    b, i = row["balance"], row["income"]
    recv = b["Accounts Receivable"] if b["Accounts Receivable"] is not None else b["Receivables"]
    cash = b["Cash Cash Equivalents And Short Term Investments"]
    debt, assets = b["Total Debt"], b["Total Assets"]
    interest = i["Interest Income"] if i["Interest Income"] is not None else i["Interest Income Non Operating"]
    revenue = i["Operating Revenue"]
    missing_msci = [k for k, v in (("Total Debt", debt), ("Cash+ST", cash), ("Receivables", recv), ("Total Assets", assets)) if v is None]
    caps = {}
    for m in MONTHS:
        c, s = row["monthly_close"].get(m), shares_at(row, m)
        caps[m] = c * s if c is not None and s is not None else None
    months_ok = sum(v is not None for v in caps.values())
    avg36 = sum(caps.values()) / 36 if months_ok == 36 else None
    info = row["info"]
    price = info.get("regularMarketPrice") or info.get("currentPrice")
    implied = info["marketCap"] / price if info.get("marketCap") and price else None
    last_known = shares_at(row, "2026-12")
    gap = (last_known / implied - 1) if implied and last_known else None
    def r(n, d):
        return None if n is None or not d else round(n / d, 4)
    return {
        "symbol": row["symbol"],
        "period": row["period"],
        "msci_inputs_missing": missing_msci,
        "msci": {"debt": r(debt, assets), "cash": r(cash, assets), "recv_cash": r(None if recv is None or cash is None else recv + cash, assets)},
        "cash_strict_differs": b["Cash And Cash Equivalents"] != cash,
        "months_with_cap": months_ok,
        "avg_cap_36m": avg36,
        "sp": {"debt": r(debt, avg36), "cash": r(cash, avg36)},
        "shares_gap_vs_marketcap": None if gap is None else round(gap, 4),
        "interest_share": r(interest, None if revenue is None or interest is None else revenue + interest),
        "interest_inputs": {"interest": interest, "revenue": revenue},
        "currency": row.get("currency"),
        "financial_currency": info.get("financialCurrency"),
    }


def r0(rows: dict) -> list[str]:
    e = rows["EOG"]
    found = {"period": e["period"], **e["balance"], **e["income"]}
    return [k for k, v in R0_EOG.items() if found.get(k) != v]


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    a = p.parse_args(argv)
    if a.fetch:
        rows = {}
        for s in PANEL:
            try:
                rows[s] = fetch_one(s)
            except (RuntimeError, KeyError, *NETWORK_ERRORS) as exc:
                sys.stdout.write(f"illisible {s}: {exc}\n")
                return 3
        gel = {"read_on": date.today().isoformat(), "source": "yfinance", "panel": list(PANEL), "rows": rows}
        with open(GEL, "w", encoding="utf-8") as f:
            json.dump(gel, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
    with open(GEL, encoding="utf-8") as f:
        gel = json.load(f)
    rows = gel["rows"]
    bad = r0(rows)
    if bad:
        sys.stdout.write(f"R0 echoue sur EOG : {bad}\n")
        return 4
    res = [analyse(rows[s]) for s in PANEL]
    c1 = sum(not x["msci_inputs_missing"] for x in res)
    c2 = sum(x["months_with_cap"] == 36 for x in res)
    c2b = sum(x["shares_gap_vs_marketcap"] is not None and abs(x["shares_gap_vs_marketcap"]) < 0.05 for x in res)
    c3 = sum(None not in x["interest_inputs"].values() for x in res)
    for x in res:
        sys.stdout.write(json.dumps(x, ensure_ascii=True) + "\n")
    for s in PANEL:
        hit, effect = spike_effect(rows[s])
        sys.stdout.write(f"pointes {s}: {len(spikes(rows[s]))} releves, mois touches {hit}, effet {effect}\n")
    sys.stdout.write(
        f"R0 ok | C1 {c1}/11 {'passe' if c1 >= 10 else 'echoue'} | C2 {c2}/11 {'passe' if c2 >= 10 else 'echoue'}"
        f" | C2b {c2b}/11 {'passe' if c2b >= 10 else 'echoue'} | C3 {c3}/11 {'passe' if c3 >= 10 else 'echoue'}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
