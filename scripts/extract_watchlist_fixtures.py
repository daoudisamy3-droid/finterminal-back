"""Extraction des fixtures RÉELLES de la watchlist.

Fige sur disque les séries d'un an qui servent aux tests hors réseau. Aucune
donnée synthétique, aucun mock, aucune série tronquée à la main : les cas de
bord testés sont des titres qui existent et dont la fenêtre est réellement
courte, pas des séries complètes qu'on aurait raccourcies.

Les six symboles ont été choisis le 2026-09-13 en balayant 60 symboles tirés au
hasard de `universe` (voir `docs/phase0/watchlist.md`). Chacun exerce un cas
qu'aucun autre n'exerce :

| symbole   | séances | amplitude | ce qu'il prouve                                   |
|-----------|--------:|----------:|---------------------------------------------------|
| `EOG`     |     251 |     364 j | la fenêtre pleine : les six colonnes sont servies   |
| `AIXA.DE` |     253 |     365 j | une place non US — le compte de séances diffère     |
| `TTAN`    |     251 |     364 j | clôture SUR son plus bas : `position` vaut **0.0**  |
| `BHAV`    |     103 |     148 j | fenêtre courte : 1 an et 52 semaines à `null`       |
| `FTRK`    |      40 |      56 j | plus courte encore, le mois reste servi             |
| `BCTXL`   |       1 |       0 j | une seule séance : variation du jour à `null`       |

Un septième cas ne se fige pas : un symbole dont la source ne rend RIEN
(`SBBP`, `CATM`, mesurés muets le même jour). Il se teste avec une série vide,
qui est exactement ce que la source a rendu.

Usage :

    python -m scripts.extract_watchlist_fixtures

Ré-extraire change les nombres attendus des tests : c'est voulu, et c'est la
même règle que `extract_risk_fixtures`. Une fixture qui bouge doit se voir, pas
être rattrapée par une tolérance.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from app.cache import Cache
from app.services.watchlist import SERIES_INTERVAL, SERIES_PERIOD
from app.services.yfinance_service import YFinanceService

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "watchlist"

# `^GSPC` s'ajoute aux six titres pour la PR du graphe comparatif : c'est la
# série de RÉFÉRENCE, et elle doit être figée sous le MÊME réglage
# (`auto_adjust=False`, même période) que les titres qu'elle sert à comparer.
# Mesuré : sur un indice, `auto_adjust` ne change rien — il ne verse pas de
# dividende — donc le réglage commun est sûr des deux côtés.
SYMBOLS: tuple[str, ...] = (
    "EOG", "AIXA.DE", "TTAN", "BHAV", "FTRK", "BCTXL", "^GSPC",
)


def fixture_name(symbol: str) -> str:
    """`AIXA.DE` -> `closes_AIXA_DE.json`. Même convention que les fixtures risque."""
    return f"closes_{symbol.replace('.', '_').replace('-', '_').replace('^', '')}.json"


async def extract() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")

    # `Cache()` sans `connect()` : no-op, donc l'extraction part de la SOURCE et
    # jamais d'une entrée Redis tiède. Même précaution qu'`extract_risk_fixtures`.
    service = YFinanceService(cache=Cache())
    try:
        for symbol in SYMBOLS:
            try:
                rows = await service.get_history(
                    symbol,
                    period=SERIES_PERIOD,
                    interval=SERIES_INTERVAL,
                    auto_adjust=False,
                )
            except Exception as e:  # noqa: BLE001
                # Un symbole muet est un RÉSULTAT, pas un échec d'extraction :
                # on fige la série vide et la raison, parce que c'est ce que la
                # watchlist devra servir.
                print(f"{symbol}: aucune série ({type(e).__name__})")
                rows = []
            payload = {
                "symbol": symbol,
                "source": "yfinance",
                "period": SERIES_PERIOD,
                "interval": SERIES_INTERVAL,
                # NOMMÉ dans la fixture : la série est ajustée des splits et
                # PAS des dividendes. Une fixture extraite avec l'autre réglage
                # porterait d'autres nombres sous le même nom de fichier.
                "auto_adjust": False,
                "extracted_at": stamp,
                "rows": rows,
            }
            path = FIXTURES_DIR / fixture_name(symbol)
            path.write_text(
                json.dumps(payload, indent=1, default=str), encoding="utf-8"
            )
            print(f"{symbol}: {len(rows)} séances -> {path.name}")
    finally:
        await service.close()


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    asyncio.run(extract())


if __name__ == "__main__":
    main()
