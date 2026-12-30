"""Extraction des fixtures RÉELLES des mesures de risque et de performance.

Fige sur disque, dans `tests/fixtures/risk_metrics/` :

- trois titres (AAPL, RIO.L en pence, AIXA.DE) et leurs indices (^GSPC,
  ^FTSE, ^GDAXI) : clôtures NON ajustées des dividendes et détachements,
  10 ans, tels que `get_history(..., auto_adjust=False)` les sert ;
- leurs métadonnées (`currency`, `exchangeTimezoneName`, `market`) ;
- le portefeuille réel : la courbe de `/portfolio/history` et les
  transactions, lues en GET sur l'API (aucune écriture), plus ISDW.L en
  rendement total, la série EUR/USD de `/history` et l'€STR de la BCE.

Aucune donnée synthétique, aucun mock. Usage :

    FINTERMINAL_API_BASE=https://… FINTERMINAL_API_KEY=… \\
        python -m scripts.extract_risk_metrics_fixtures --cutoff 2026-09-16

La clé n'est jamais écrite ni affichée. Ré-extraire change les nombres
attendus des tests : c'est voulu.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from app.cache import Cache
from app.services.ecb import EcbClient
from app.services.fx import FXService
from app.services.risk import parse_closes
from app.services.risk_metrics import LOOKBACK_PERIOD, parse_dividends
from app.services.yfinance_service import YFinanceService
from scripts._acces_api import en_tete_proprietaire

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "risk_metrics"

# Un titre US, un titre coté en PENCE (celui qui exerce la reconstruction du
# rendement total), un titre XETRA du portefeuille (mapping d'indice).
SYMBOLS = ("AAPL", "RIO.L", "AIXA.DE")
INDICES = ("^GSPC", "^FTSE", "^GDAXI")
PORTFOLIO_BENCHMARK = "ISDW.L"


def _name(symbol: str) -> str:
    return symbol.replace("^", "IDX_").replace(".", "_")


def _write(name: str, payload: dict) -> None:
    path = FIXTURES_DIR / name
    # Compact : dix ans de clôtures pèsent ~80 Ko par série.
    path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"{name} : {path.stat().st_size} octets")


async def extract(cutoff: date) -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    yf = YFinanceService(cache=Cache())
    try:
        for symbol in SYMBOLS + INDICES:
            rows = await yf.get_history(
                symbol, period=LOOKBACK_PERIOD, interval="1d", auto_adjust=False
            )
            info = await yf.get_info(symbol)
            closes = parse_closes(rows, cutoff)
            dividends = parse_dividends(rows, cutoff)
            # `Adj Close` n'est PAS lu par le calcul. Il est figé pour les
            # titres seulement, pour que les tests prouvent deux choses : la
            # reconstruction le recoupe là où la source a juste (AAPL), et il
            # est faux d'un facteur 100 sur une ligne en pence (RIO.L).
            adjusted = (
                parse_closes(
                    [{"Date": r.get("Date"), "Close": r.get("Adj Close")} for r in rows],
                    cutoff,
                )
                if symbol in SYMBOLS
                else {}
            )
            _write(
                f"{_name(symbol)}.json",
                {
                    "symbol": symbol,
                    "source": "yfinance",
                    "period": LOOKBACK_PERIOD,
                    "auto_adjust": False,
                    "cutoff": cutoff.isoformat(),
                    "extracted_at": stamp,
                    "meta": {
                        k: info.get(k)
                        for k in ("currency", "exchangeTimezoneName", "market")
                    },
                    "closes": {d.isoformat(): v for d, v in sorted(closes.items())},
                    "dividends": {d.isoformat(): v for d, v in sorted(dividends.items())},
                    "adj_closes_not_used": {
                        d.isoformat(): v for d, v in sorted(adjusted.items())
                    },
                },
            )
        bench_rows = await yf.get_history(PORTFOLIO_BENCHMARK, period="1y", interval="1d")
    finally:
        await yf.close()

    base = os.environ.get("FINTERMINAL_API_BASE")
    key = os.environ.get("FINTERMINAL_API_KEY")
    if not base or not key:
        raise SystemExit("FINTERMINAL_API_BASE / FINTERMINAL_API_KEY requises")
    en_tetes = {"X-FinTerminal-Key": key, **en_tete_proprietaire()}
    async with httpx.AsyncClient(timeout=60, headers=en_tetes) as client:
        history = (await client.get(f"{base}/api/v1/portfolio/history")).raise_for_status().json()
        transactions = (
            await client.get(f"{base}/api/v1/portfolio/transactions")
        ).raise_for_status().json()

    fx = FXService(cache=Cache())
    try:
        fx_series = await fx.get_eurusd_daily_series(history.get("period_requested") or "1y")
    finally:
        await fx.close()

    first = date.fromisoformat(history["points"][0]["date"])
    ecb = EcbClient(cache=Cache())
    try:
        raw = await ecb.get_series_observations(
            "ESTR", last_n=None, start_period=first - timedelta(days=14)
        )
    finally:
        await ecb.close()
    estr = EcbClient._parse_history(raw) or []

    _write(
        "portfolio.json",
        {
            "source": "GET /api/v1/portfolio/history et /transactions (production)",
            "cutoff": cutoff.isoformat(),
            "extracted_at": stamp,
            "history": history,
            "transactions": transactions,
            "benchmark": {
                "symbol": PORTFOLIO_BENCHMARK,
                "period": "1y",
                "auto_adjust": True,
                "closes": {
                    str(r.get("Date"))[:10]: r.get("Close")
                    for r in bench_rows
                    if r.get("Close") == r.get("Close")
                },
            },
            "fx_eurusd": fx_series,
            "estr": [[d.isoformat(), v] for d, v in estr],
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cutoff", required=True, help="Dernière séance close (ISO).")
    args = parser.parse_args()
    asyncio.run(extract(date.fromisoformat(args.cutoff)))


if __name__ == "__main__":
    main()
