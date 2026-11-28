"""D61 — que vaut la « clôture » d'une barre quotidienne `EURUSD=X` ?

Rejouable : `python -m scripts.measure_fx_courant`. Lit Yahoo, n'écrit rien.
Sort en 3 si la source ne répond pas. Compte rendu : `docs/phase0/fx-courant.md`.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

import yfinance as yf
from curl_cffi import requests as curl_requests


def main() -> int:
    ticker = yf.Ticker("EURUSD=X", session=curl_requests.Session(impersonate="chrome124"))
    recent = ticker.history(period="5d")
    year = ticker.history(period="1y")
    live = (ticker.info or {}).get("regularMarketPrice")
    if recent.empty or year.empty or not live:
        sys.stdout.write("source muette, rien de mesure\n")
        return 3

    same_day = ((year["Close"] / year["Open"] - 1).abs() * 100).dropna()
    next_day = ((year["Close"] / year["Open"].shift(-1) - 1).abs() * 100).dropna()
    last_close = float(recent["Close"].dropna().iloc[-1])

    sys.stdout.write(f"releve a {datetime.now(timezone.utc).isoformat()}\n")
    sys.stdout.write(recent[["Open", "High", "Low", "Close"]].to_string() + "\n")
    sys.stdout.write(f"derniere cloture de barre : {last_close:.6f}\n")
    sys.stdout.write(f"regularMarketPrice        : {live:.6f}\n")
    sys.stdout.write(f"ecart pct                 : {(last_close / live - 1) * 100:.3f}\n")
    sys.stdout.write(f"seances                   : {len(year)}\n")
    sys.stdout.write(
        f"cloture/ouverture du meme jour, ecart pct : mediane {same_day.median():.4f} "
        f"max {same_day.max():.4f}\n"
    )
    sys.stdout.write(
        f"cloture/ouverture du lendemain, ecart pct : mediane {next_day.median():.4f} "
        f"max {next_day.max():.4f}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
