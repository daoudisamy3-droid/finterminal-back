"""Extraction des fixtures RÉELLES du correctif « rendement total en pence ».

Fige dans `tests/fixtures/pence_total_return/`, pour chaque symbole, les DEUX
réponses de `yfinance.Ticker.history` sur la même fenêtre — `auto_adjust=True`
(ce que la source sert) et `auto_adjust=False` (ce qui permet de
reconstruire) — telles que `yfinance_service._df_to_records` les aplatit,
plus la devise et le fuseau de `history_metadata`.

Appel DIRECT à yfinance, pas à `YFinanceService.get_history` : le service
corrige désormais les lignes en sous-unité, et la fixture doit porter la
réponse fautive de la source pour que les tests prouvent le correctif.

Panel (mesures : `docs/phase0/pence-total-return.md`) :

- en pence, avec coupons : RIO.L, BP.L, VOD.L ;
- en pence, sans coupon : OCDO.L ;
- témoins : VUSA.L (GBP, livres), ISDW.L (USD à Londres), AAPL, AIXA.DE.

Usage :

    python -m scripts.extract_pence_fixtures

Fenêtre `2y` : assez de détachements (4 à 8 par ligne), ~70 Ko par symbole.
Ré-extraire change les nombres attendus des tests : c'est voulu.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf
from curl_cffi import requests as curl_requests

from app.services.yfinance_service import _df_to_records

FIXTURES_DIR = (
    Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "pence_total_return"
)
SYMBOLS = ("RIO.L", "BP.L", "VOD.L", "OCDO.L", "VUSA.L", "ISDW.L", "AAPL", "AIXA.DE")
PERIOD = "2y"
INTERVAL = "1d"


def _name(symbol: str) -> str:
    return symbol.replace(".", "_")


def _columns(records: list[dict]) -> dict:
    """Enregistrements → `{columns, rows}` : même contenu, trois fois moins lourd."""
    columns = list(records[0]) if records else []
    return {"columns": columns, "rows": [[r.get(c) for c in columns] for r in records]}


def extract() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    session = curl_requests.Session(impersonate="chrome124")
    for symbol in SYMBOLS:
        ticker = yf.Ticker(symbol, session=session)
        adjusted = ticker.history(period=PERIOD, interval=INTERVAL, auto_adjust=True)
        metadata = ticker.history_metadata or {}
        raw = ticker.history(period=PERIOD, interval=INTERVAL, auto_adjust=False)
        payload = {
            "symbol": symbol,
            "source": "yfinance.Ticker.history",
            "yfinance_version": yf.__version__,
            "period": PERIOD,
            "interval": INTERVAL,
            "extracted_at": stamp,
            "currency": metadata.get("currency"),
            "exchange_timezone": metadata.get("exchangeTimezoneName"),
            "adjusted": _columns(_df_to_records(adjusted)),
            "raw": _columns(_df_to_records(raw)),
        }
        path = FIXTURES_DIR / f"{_name(symbol)}.json"
        # `allow_nan` : une clôture `NaN` servie doit survivre telle quelle.
        path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        print(f"{path.name} : {path.stat().st_size} octets, {payload['currency']}")


if __name__ == "__main__":
    extract()
