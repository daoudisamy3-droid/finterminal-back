"""Phase 0 de R21 : prochains resultats, BPA previsionnel, etat de seance.

Protocole : `docs/phase0/cotation-watchlist.md` (pousse avant la lecture).

    python -m scripts.measure_cotation_watchlist --fetch   # lit Yahoo, fige le brut
    python -m scripts.measure_cotation_watchlist           # relit le gel, rend T1-T5

Le gel porte les cles du §2 telles que `Ticker(s).info` les rend, et un bloc
`mcp` transcrit a la main depuis les outils MCP (calendrier recoupe, consensus).
Sortie 3 sans rien ecrire si Yahoo ne repond sur aucun titre.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "cotation-watchlist-brut.json"
OUT = ROOT / "cotation-watchlist.json"

PANEL_A = ["RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX", "6525.T"]
PANEL_B = ["NVDA", "WMT", "HD", "CRM", "AVGO", "ORCL"]
KEYS = [
    "earningsTimestamp", "earningsTimestampStart", "earningsTimestampEnd",
    "isEarningsDateEstimate", "earningsCallTimestampStart",
    "epsForward", "forwardEps", "forwardPE", "epsCurrentYear", "priceEpsCurrentYear",
    "marketState", "regularMarketTime", "exchangeTimezoneName", "fullExchangeName",
    "currency", "financialCurrency", "regularMarketPrice", "lastFiscalYearEnd", "quoteType",
]
REF_DAY = date(2026, 11, 16)
TOL = 0.01


def fetch() -> dict:
    import yfinance as yf

    rows = {}
    for sym in PANEL_A + PANEL_B:
        try:
            info = yf.Ticker(sym).info or {}
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rows[sym] = {"_error": f"{type(exc).__name__}: {exc}"}
            continue
        rows[sym] = {k: info.get(k) for k in KEYS}
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "info": rows}


def _day(ts) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat()


def _rel(a, b) -> float | None:
    if a is None or b in (None, 0):
        return None
    return round(abs(a / b - 1), 6)


def analyse(raw: dict) -> dict:
    info, mcp = raw["info"], raw.get("mcp", {})
    t1 = {
        panel: {k: sum(1 for s in syms if info.get(s, {}).get(k) is not None) for k in KEYS}
        for panel, syms in (("A", PANEL_A), ("B", PANEL_B))
    }
    rows = {}
    for sym in PANEL_A + PANEL_B:
        i = info.get(sym, {})
        m = mcp.get(sym, {})
        d = _day(i.get("earningsTimestamp"))
        cal = m.get("calendar_dates") or {}
        match = sorted(r for r, v in cal.items() if v == d) if d else []
        eps = i.get("epsForward")
        cons = m.get("consensus") or {}
        rows[sym] = dict(
            date=d,
            start=_day(i.get("earningsTimestampStart")),
            end=_day(i.get("earningsTimestampEnd")),
            days_out=(date.fromisoformat(d) - REF_DAY).days if d else None,
            estimate_flag=i.get("isEarningsDateEstimate"),
            calendar_status=m.get("calendar_status"),
            calendar_dates=cal,
            date_matches_routes=match,
            eps_forward=eps,
            forward_eps=i.get("forwardEps"),
            eps_forward_vs_forwardEps=_rel(eps, i.get("forwardEps")),
            eps_vs_next_year=_rel(eps, cons.get("next_year")),
            eps_vs_current_year=_rel(eps, cons.get("current_year")),
            market_state=i.get("marketState"),
        )
    def _ok(r, k):
        return r[k] is not None and r[k] <= TOL
    a_rows = [rows[s] for s in PANEL_A]
    summary = dict(
        flag_bool_A=sum(isinstance(r["estimate_flag"], bool) for r in a_rows),
        flag_false_B=[s for s in PANEL_B if rows[s]["estimate_flag"] is False],
        eps_identified_A=sum(_ok(r, "eps_vs_next_year") or _ok(r, "eps_vs_current_year") for r in a_rows),
        eps_next_year_A=sum(_ok(r, "eps_vs_next_year") for r in a_rows),
        eps_current_year_A=sum(_ok(r, "eps_vs_current_year") for r in a_rows),
        date_in_calendar_A=sum(bool(r["date_matches_routes"]) for r in a_rows),
        market_states=sorted({str(r["market_state"]) for r in rows.values()}),
    )
    return {"read_at": raw["read_at"], "T1_presence": t1, "rows": rows, "summary": summary}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args()
    if args.fetch:
        raw = fetch()
        if all("_error" in r or r.get("quoteType") is None for r in raw["info"].values()):
            print("Yahoo muet sur tout le panel : rien d'ecrit")
            return 3
        if RAW.exists():
            raw["mcp"] = json.loads(RAW.read_text(encoding="utf-8")).get("mcp", {})
        RAW.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    res = analyse(raw)
    OUT.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(res["summary"], ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
