"""Extraction des fixtures RÉELLES des familles analystes yfinance.

Fige sur disque, dans `tests/fixtures/analysts/`, la sortie exacte des quatre
fetchers de `YFinanceService` — `get_analyst_estimates`,
`get_growth_estimates`, `get_price_target`, `get_upgrades_downgrades` — sur
les titres de la sonde (AAPL, RIO.L, AIXA.DE, EOG, et l'ADR RIO).

Même principe que `extract_risk_fixtures` : aucune donnée synthétique, aucun
mock, et une fixture produite par le chemin réel plutôt qu'écrite à la main —
c'est ce qui a révélé les scalaires numpy au chantier du snapshot.

Usage :

    python -m scripts.extract_analyst_fixtures

Deux entorses à « tout figer », dites dans `_meta` :

- l'historique des notes d'AAPL (969 lignes, ~190 Ko) et d'EOG (616) est
  réduit à ses `HEAD_ROWS` premières lignes et ses 3 dernières : assez pour
  couvrir 24 mois (250 lignes chez AAPL… d'où 300) et le plus ancien point ;
- un refus de source (RIO.L, AIXA.DE sur les notes) est figé comme tel —
  classe de l'exception levée par le service, pas de payload.

Ré-extraire change les nombres attendus des tests : c'est voulu.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.cache import Cache
from app.services.yfinance_service import YFinanceService

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "analysts"

SYMBOLS = ("AAPL", "RIO.L", "AIXA.DE", "EOG", "RIO")
HEAD_ROWS = 300
LOSS_BASE_SYMBOLS = ("NAVN", "ARDX")
# D225 : consensus dans une autre devise que les comptes (mesure du 2026-12-20,
# `scripts/measure_estimate_currency.py`).
CURRENCY_SYMBOLS = ("VALE3.SA", "INFY.NS", "TSM")


def _slug(symbol: str) -> str:
    return symbol.replace(".", "_").lower()


def _write(name: str, meta: dict, payload: object) -> None:
    path = FIXTURES_DIR / f"{name}.json"
    path.write_text(
        json.dumps({"_meta": meta, "payload": payload}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print(f"  {path.name:45s} {path.stat().st_size:>8d} octets")


async def extract() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    # Cache() sans connect() : no-op, donc extraction depuis la source,
    # jamais depuis une entrée Redis tiède.
    service = YFinanceService(cache=Cache())
    fetchers = {
        "estimates": service.get_analyst_estimates,
        "growth": service.get_growth_estimates,
        "price_target": service.get_price_target,
        "actions": service.get_upgrades_downgrades,
    }
    try:
        for symbol in SYMBOLS:
            print(symbol)
            for kind, fetch in fetchers.items():
                meta = {
                    "symbol": symbol,
                    "captured_at": stamp,
                    "how": f"YFinanceService.{fetch.__name__}('{symbol}'), cache no-op",
                }
                try:
                    payload = await fetch(symbol)
                except Exception as e:  # noqa: BLE001
                    meta["raised"] = type(e).__name__
                    meta["message"] = str(e)[:300]
                    _write(f"{kind}_{_slug(symbol)}", meta, None)
                    continue
                if kind == "actions" and len(payload) > HEAD_ROWS + 3:
                    meta["extract"] = (
                        f"{HEAD_ROWS} premières lignes + 3 dernières, "
                        f"sur {len(payload)} servies"
                    )
                    meta["rows_total"] = len(payload)
                    payload = payload[:HEAD_ROWS] + payload[-3:]
                _write(f"{kind}_{_slug(symbol)}", meta, payload)
    finally:
        await service.close()


async def extract_loss_base() -> None:
    """D100 : les deux croissances à base négative ou nulle, sans ré-extraire le reste."""
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    service = YFinanceService(cache=Cache())
    try:
        for symbol in LOSS_BASE_SYMBOLS:
            meta = {
                "symbol": symbol,
                "captured_at": stamp,
                "how": f"YFinanceService.get_growth_estimates('{symbol}'), cache no-op",
            }
            _write(f"growth_{_slug(symbol)}", meta, await service.get_growth_estimates(symbol))
    finally:
        await service.close()


async def extract_currency() -> None:
    """D225 : les estimations de trois titres dont le consensus n'est pas dans la devise des comptes."""
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    service = YFinanceService(cache=Cache())
    try:
        for symbol in CURRENCY_SYMBOLS:
            meta = {
                "symbol": symbol,
                "captured_at": stamp,
                "how": f"YFinanceService.get_analyst_estimates('{symbol}'), cache no-op",
            }
            _write(f"estimates_{_slug(symbol)}", meta, await service.get_analyst_estimates(symbol))
    finally:
        await service.close()


if __name__ == "__main__":
    if "--devise" in sys.argv:
        asyncio.run(extract_currency())
    else:
        asyncio.run(extract_loss_base() if "--base-perte" in sys.argv else extract())
