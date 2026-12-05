"""Phase 0 de D99 : ce que Yahoo sert en consensus sur les titres suivis.

    python -m scripts.measure_consensus_suivis --fetch   # lit Yahoo et fige
    python -m scripts.measure_consensus_suivis           # rejuge le gel

Protocole et criteres : `docs/phase0/consensus-suivis.md`. Sortie 3 si le gel
manque ou si aucune lecture n'a repondu : rien n'est alors ecrit.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

from app.services.estimates_snapshot import STATUS_OK, rows_from_yfinance
from app.services.ticker_mapping import resolve_quote_ticker
from scripts.snapshot_estimates import fetch_yfinance_payload

FROZEN = Path("docs/phase0/consensus-suivis.json")

# Releves au MCP le 2026-12-05 (`portfolio_summary`, `watchlist`).
HELD = ("RIO", "AIXA", "EOG", "TMDX", "AIXA.DE", "TTAN")
WATCHED = ("NAVN", "6525.T", "RS", "MPWR", "KEX", "ARDX", "TTAN")

MAX_ADDED_SECONDS = 60.0


def added_symbols() -> list[str]:
    """La regle du protocole, ecrite ici AVANT que le job ne la porte."""
    covered = {resolve_quote_ticker(s).upper() for s in HELD}
    out = []
    for symbol in sorted(WATCHED):
        quote = resolve_quote_ticker(symbol).upper()
        if quote not in covered:
            covered.add(quote)
            out.append(symbol)
    return out


def fetch() -> int:
    now = datetime.now(timezone.utc)
    lines = []
    for symbol in added_symbols():
        quote = resolve_quote_ticker(symbol)
        started = time.perf_counter()
        try:
            payload = fetch_yfinance_payload(quote)
        except Exception as exc:  # noqa: BLE001
            lines.append({"symbol": symbol, "error": f"{type(exc).__name__}",
                          "seconds": round(time.perf_counter() - started, 2)})
            continue
        seconds = round(time.perf_counter() - started, 2)
        rows, capture = rows_from_yfinance(
            symbol, payload, snapshot_date=now.date(), fetched_at=now,
            requested_symbol=quote,
        )
        lines.append({
            "symbol": symbol,
            "seconds": seconds,
            "status": capture["status"],
            "reason": capture["error_message"],
            "rows": [
                {k: (v.isoformat() if isinstance(v, date) else v)
                 for k, v in row.items()
                 if k in ("period_label", "period_end", "symbol_returned",
                          "symbol_matches", "eps_avg", "eps_30d", "eps_90d",
                          "num_analysts_eps", "revenue_avg", "eps_up_30d",
                          "eps_down_30d")}
                for row in rows
            ],
        })
    if all("error" in line for line in lines):
        print("aucune lecture n'a repondu : rien d'ecrit")
        return 3
    FROZEN.write_text(
        json.dumps({"read_at": now.isoformat(), "held": HELD, "watched": WATCHED,
                    "lines": lines}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return judge()


def judge() -> int:
    if not FROZEN.exists():
        print("gel absent : lancer --fetch")
        return 3
    lines = json.loads(FROZEN.read_text(encoding="utf-8"))["lines"]
    ok = [l["symbol"] for l in lines if l.get("status") == STATUS_OK]
    other = [(l["symbol"], l.get("status") or l.get("error")) for l in lines
             if l.get("status") != STATUS_OK]
    mismatched = [l["symbol"] for l in lines
                  for r in l.get("rows", []) if r["symbol_matches"] is False]
    seconds = round(sum(l["seconds"] for l in lines), 2)
    print(f"ajoutes {len(lines)} : {[l['symbol'] for l in lines]}")
    print(f"C1 servis {len(ok)}/{len(lines)} {ok} ; non servis {other}")
    print(f"C2 identites fausses : {mismatched}")
    print(f"C3 duree ajoutee {seconds} s (seuil {MAX_ADDED_SECONDS})")
    passed = bool(ok) and not mismatched and seconds <= MAX_ADDED_SECONDS
    print("passe" if passed else "refuse")
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    sys.exit(fetch() if parser.parse_args().fetch else judge())
