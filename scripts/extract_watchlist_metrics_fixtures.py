"""Extraction des fixtures RÉELLES des trois colonnes payantes.

**Aucune écriture nulle part, et surtout pas dans la base de production.** Les
fixtures se prennent À LA SOURCE — `yfinance` — et non en peuplant la watchlist
de prod pour se fabriquer un payload à relire. La PR front #50 l'avait fait ;
ça ne se reproduit pas. Ce script ne touche ni Postgres ni un endpoint.

Fige deux choses par symbole :

1. **les trois champs lus du blob `.info`** — `trailingPE`, `dividendYield`,
   `currency`. Pas le blob entier : il pèse des dizaines de kilo-octets de
   champs que personne ne lit, et une fixture qu'on ne relit pas est une
   fixture qu'on ne vérifie pas ;
2. **le payload complet de volatilité**, ou l'erreur levée. Celui-là est figé
   en entier parce que `merge_volatility` en aplatit plusieurs niveaux, et
   qu'une fixture tronquée cacherait un changement de forme amont.

Les six symboles sont ceux de `extract_watchlist_fixtures`, pour que les deux
jeux parlent des mêmes titres, plus ce que chacun exerce ICI :

| symbole | ce qu'il exerce sur les colonnes payantes |
|---|---|
| `EOG` | les trois servies — PER, rendement, volatilité |
| `AIXA.DE` | une place non US, devise EUR, et un rendement faible mais réel |
| `TTAN` | **436 séances contre 1 000** : volatilité `null`, PER servi |
| `CRWD` | **aucun dividende versé** : rendement `null`, jamais 0 |
| `BCTXL` | une ligne quasi sans historique |
| `SBBP` | la source muette de bout en bout |

Usage :

    python -m scripts.extract_watchlist_metrics_fixtures

Ré-extraire change les nombres attendus des tests : c'est voulu, et c'est la
même règle que `extract_risk_fixtures`. Une fixture qui bouge doit se voir.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from app.cache import Cache
from app.services.ecb import EcbClient
from app.services.risk import RiskService
from app.services.yfinance_service import YFinanceService

FIXTURES_DIR = (
    Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "watchlist_metrics"
)

SYMBOLS: tuple[str, ...] = ("EOG", "AIXA.DE", "TTAN", "CRWD", "BCTXL", "SBBP")

# Les seuls champs du blob `.info` que `build_quote_metrics` lit. Figer le blob
# entier ferait une fixture de 40 Ko dont 39 ne serviraient à rien.
INFO_FIELDS = ("trailingPE", "dividendYield", "currency")

# R21-1 : l'état de séance, lu dans le MEME `.info` (aucun appel de plus en
# service). `--session-only` n'ajoute que ces deux champs aux fixtures déjà
# figées, sans toucher ni PER, ni rendement, ni volatilité : ré-extraire tout
# ferait bouger les nombres attendus de vingt tests pour rien.
SESSION_FIELDS = ("marketState", "regularMarketTime")


def fixture_name(symbol: str) -> str:
    """`AIXA.DE` -> `metrics_AIXA_DE.json`. Même convention que les autres jeux."""
    return f"metrics_{symbol.replace('.', '_').replace('-', '_')}.json"


async def extract() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")

    # `Cache()` sans `connect()` : no-op, donc l'extraction part de la SOURCE et
    # jamais d'une entrée Redis tiède.
    cache = Cache()
    service = YFinanceService(cache=cache)
    risk = RiskService(cache=cache, yfinance=service, ecb=EcbClient(cache=cache))
    try:
        for symbol in SYMBOLS:
            try:
                info = await service.get_quote_snapshot(symbol)
                quote = {field: info.get(field) for field in INFO_FIELDS}
                quote_error = None
            except Exception as e:  # noqa: BLE001
                quote, quote_error = None, type(e).__name__

            try:
                volatility = await risk.compute_ticker_volatility(symbol)
                volatility_error = None
            except Exception as e:  # noqa: BLE001
                # L'erreur est un RÉSULTAT, pas un échec d'extraction :
                # `OutOfCoverageError` est exactement ce que `TTAN` doit
                # produire, et la fixture doit le porter.
                volatility, volatility_error = None, type(e).__name__

            payload = {
                "symbol": symbol,
                "source": "yfinance",
                "extracted_at": stamp,
                "info_fields": list(INFO_FIELDS),
                "quote": quote,
                "quote_error": quote_error,
                "volatility": volatility,
                "volatility_error": volatility_error,
            }
            path = FIXTURES_DIR / fixture_name(symbol)
            path.write_text(
                json.dumps(payload, indent=1, default=str), encoding="utf-8"
            )
            annualized = (
                ((volatility or {}).get("garch") or {}).get("volatility") or {}
            ).get("annualized_pct")
            print(
                f"{symbol}: PER={(quote or {}).get('trailingPE')} "
                f"rendement={(quote or {}).get('dividendYield')} "
                f"vol={annualized} {volatility_error or ''} -> {path.name}"
            )
    finally:
        await service.close()


async def extract_session() -> None:
    """Ajoute `SESSION_FIELDS` au bloc `quote` de chaque fixture existante."""
    service = YFinanceService(cache=Cache())
    try:
        for symbol in SYMBOLS:
            path = FIXTURES_DIR / fixture_name(symbol)
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload["quote"] is None:
                print(f"{symbol}: cotation muette a l'extraction, rien a ajouter")
                continue
            try:
                info = await service.get_quote_snapshot(symbol)
            except Exception as e:  # noqa: BLE001
                print(f"{symbol}: {type(e).__name__}, fixture laissee telle quelle")
                continue
            for field in SESSION_FIELDS:
                payload["quote"][field] = info.get(field)
            payload["info_fields"] = [*INFO_FIELDS, *SESSION_FIELDS]
            payload["session_extracted_at"] = datetime.now(tz=timezone.utc).isoformat(
                timespec="seconds"
            )
            path.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
            print(
                f"{symbol}: marketState={info.get('marketState')} "
                f"regularMarketTime={info.get('regularMarketTime')} -> {path.name}"
            )
    finally:
        await service.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--session-only",
        action="store_true",
        help="n'ajoute que marketState et regularMarketTime aux fixtures existantes",
    )
    args = parser.parse_args()
    asyncio.run(extract_session() if args.session_only else extract())


if __name__ == "__main__":
    main()
