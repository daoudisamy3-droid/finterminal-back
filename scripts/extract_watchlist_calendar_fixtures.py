"""Extraction des fixtures RÉELLES du panneau calendrier.

**Aucune écriture nulle part, et surtout pas dans la base de production.** Ce
script n'émet que des `GET`, vers les deux routes que le panneau confronte :
`/ticker/{s}/earnings-calendar` et `/ticker/{s}/earnings-surprises`. Il ne
touche ni Postgres, ni la watchlist, ni aucune route d'écriture.

Pourquoi l'API servie et pas la source, contrairement aux deux autres scripts
watchlist : la chaîne `/earnings-calendar` passe par **Finnhub**, et un poste de
développement n'a pas sa clé (constaté en Phase 0). Extraire à la source
figerait donc une chaîne qui ne répond jamais par Finnhub — c'est-à-dire
exactement le chemin que la production n'emprunte pas. La route servie rend
`{source, data}` : le nom du fournisseur qui a répondu et ce qu'il a rendu,
c'est-à-dire ce que `try_sources_chain` remet au panneau.

| symbole | ce qu'il exerce |
|---|---|
| `RS`, `MU` | **accord** — même date sur les deux routes |
| `KEX` | **désaccord**, forme yfinance (`Earnings Date`) |
| `NKE` | **désaccord**, forme FMP (`date`) sur `/earnings-surprises` |
| `AIXA.DE`, `6525.T` | **hors États-Unis** : Finnhub sauté, une seule route |
| `TTAN` | US, `/earnings-surprises` a répondu **sans date à venir** |
| `CSWI` | US, `/earnings-calendar` **muette** |
| `SBBP` | **aucune date**, et une route US muette |
| `EUNL.DE` | **aucune date**, et la route jointe n'annonce rien (un ETF ne publie pas de résultats) |

Usage :

    FINTERMINAL_API_KEY=... python -m scripts.extract_watchlist_calendar_fixtures

`FINTERMINAL_API_URL` pointe par défaut la production. Ré-extraire change les
dates attendues des tests : c'est voulu, une fixture qui bouge doit se voir. Les
tests rejouent chaque fixture à SA date d'extraction (`as_of`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx

FIXTURES_DIR = (
    Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "watchlist_calendar"
)

DEFAULT_API = "https://finterminal-back-production.up.railway.app"

SYMBOLS: tuple[str, ...] = (
    "RS", "MU", "KEX", "NKE", "AIXA.DE", "6525.T", "TTAN", "CSWI", "SBBP",
    "EUNL.DE",
)

ROUTES = {
    "earnings_calendar": "earnings-calendar",
    "earnings_surprises": "earnings-surprises",
}


def fixture_name(symbol: str) -> str:
    """`AIXA.DE` -> `calendar_AIXA_DE.json`. Même convention que les autres jeux."""
    return f"calendar_{symbol.replace('.', '_').replace('-', '_')}.json"


async def extract(api: str, key: str) -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(tz=timezone.utc)
    async with httpx.AsyncClient(
        timeout=60, headers={"X-FinTerminal-Key": key}
    ) as client:
        for symbol in SYMBOLS:
            routes = {}
            for name, path in ROUTES.items():
                response = await client.get(f"{api}/api/v1/ticker/{symbol}/{path}")
                body = response.json()
                routes[name] = {
                    "http_status": response.status_code,
                    "source": body.get("source"),
                    "data": body.get("data"),
                }
            payload = {
                "symbol": symbol,
                "extracted_at": now.isoformat(timespec="seconds"),
                "as_of": now.date().isoformat(),
                "method": "GET, route servie",
                "routes": routes,
            }
            path = FIXTURES_DIR / fixture_name(symbol)
            path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
            print(
                f"{symbol}: "
                + " ".join(
                    f"{name}={r['http_status']}/{r['source']}/{len(r['data'] or [])}"
                    for name, r in routes.items()
                )
                + f" -> {path.name}"
            )


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    key = os.environ.get("FINTERMINAL_API_KEY", "").strip()
    if not key:
        raise SystemExit("FINTERMINAL_API_KEY absente : les routes exigent la clé partagée.")
    api = os.environ.get("FINTERMINAL_API_URL", DEFAULT_API).rstrip("/")
    asyncio.run(extract(api, key))


if __name__ == "__main__":
    main()
