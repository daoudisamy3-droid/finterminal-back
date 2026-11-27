"""D39 phase 0 : quel indice la règle écrite donne-t-elle à chaque ligne détenue ?

`python -m scripts.measure_indice_macro_context --freeze` lit le champ `market`
chez yfinance pour les lignes détenues et fige le résultat ; sans option, le
script rejoue la règle sur le fichier figé, hors réseau.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.config_portfolio import get_index_for_ticker
from app.services.risk_metrics import select_benchmark
from app.services.ticker_mapping import resolve_quote_ticker

FROZEN = Path("docs/phase0/indice-macro-context.json")
# Les lignes ouvertes lues au MCP `portfolio_macro_context` le 2026-11-27.
HELD = ("RIO", "AIXA", "EOG", "TMDX", "AIXA.DE", "TTAN")


def _freeze() -> int:
    import yfinance

    markets: dict[str, str] = {}
    for ticker in HELD:
        quote = resolve_quote_ticker(ticker)
        market = (yfinance.Ticker(quote).info or {}).get("market")
        if not market:
            sys.stdout.write(f"{quote} : market illisible, rien n'est ecrit\n")
            return 3
        markets[ticker] = market
    FROZEN.write_text(
        json.dumps(
            {
                "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "markets": markets,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    if parser.parse_args().freeze:
        code = _freeze()
        if code:
            return code
    markets = json.loads(FROZEN.read_text(encoding="utf-8"))["markets"]
    for ticker, market in markets.items():
        quote = resolve_quote_ticker(ticker)
        chosen = select_benchmark(quote, market)
        sys.stdout.write(
            f"{ticker:8} market={market:10} liste seule={get_index_for_ticker(ticker)} "
            f"regle={chosen['symbol']} ({chosen['selection']})\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
