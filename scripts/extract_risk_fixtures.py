"""Extraction des fixtures RÉELLES du module risque (chantier 8).

Fige sur disque les séries qui servent aux tests hors réseau : clôtures
quotidiennes de deux positions réelles (une USD, une EUR) et taux de référence
EUR/USD de l'ECB sur la même fenêtre.

Aucune donnée synthétique, aucun mock : les tests s'exécutent sur les séries
réellement servies par les sources, simplement figées à une date.

Usage :

    python -m scripts.extract_risk_fixtures

Ré-extraire change les nombres attendus des tests : c'est voulu. Une fixture
qui bouge doit se voir, pas être rattrapée par une tolérance.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.cache import Cache
from app.services.ecb import EcbClient
from app.services.risk import LOOKBACK_PERIOD, last_closed_session_date, parse_closes
from app.services.yfinance_service import YFinanceService

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "risk"

# Une position USD et une position EUR : le couple minimal qui exerce à la fois
# la conversion de change et l'intersection de calendriers US/XETRA.
SYMBOLS = {"EOG": "EOG", "AIXA": "AIXA.DE"}


async def extract(cutoff_override: str | None = None) -> None:
    cutoff = (
        datetime.fromisoformat(cutoff_override).date()
        if cutoff_override
        else last_closed_session_date()
    )
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")

    # Cache() sans connect() : no-op, donc extraction reproductible depuis la
    # source, jamais depuis une entrée Redis tiède.
    service = YFinanceService(cache=Cache())
    try:
        for ticker, quote in SYMBOLS.items():
            rows = await service.get_history(
                quote, period=LOOKBACK_PERIOD, interval="1d"
            )
            closes = parse_closes(rows, cutoff)
            payload = {
                "ticker": ticker,
                "quote_ticker": quote,
                "source": "yfinance",
                "period": LOOKBACK_PERIOD,
                "cutoff": cutoff.isoformat(),
                "extracted_at": stamp,
                "closes": {d.isoformat(): v for d, v in sorted(closes.items())},
            }
            path = FIXTURES_DIR / f"closes_{quote.replace('.', '_')}.json"
            path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
            print(f"{path.name} : {len(closes)} séances")
    finally:
        await service.close()

    ecb = EcbClient(cache=Cache())
    try:
        start = cutoff - timedelta(days=int(365.25 * 5) + 1)
        rates = await ecb.get_eurusd_reference_rates(start, cutoff)
    finally:
        await ecb.close()
    if not rates:
        raise SystemExit("ECB : série EUR/USD indisponible, extraction abandonnée")

    path = FIXTURES_DIR / "ecb_eurusd.json"
    path.write_text(
        json.dumps(
            {
                "series": EcbClient.FX_EURUSD_SERIES,
                "source": "ECB",
                "start": start.isoformat(),
                "cutoff": cutoff.isoformat(),
                "extracted_at": stamp,
                "rates": rates,
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"{path.name} : {len(rates)} taux")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cutoff",
        default=None,
        help="Date de fin (ISO). Défaut : dernière séance close.",
    )
    args = parser.parse_args()
    asyncio.run(extract(args.cutoff))


if __name__ == "__main__":
    main()
