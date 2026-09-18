"""Fige les fixtures RÉELLES du chantier « résilience des sources ».

    python -m scripts.extract_source_resilience_fixtures

Écrit dans `tests/fixtures/source_resilience/` :

- `yf_per_ticker_{SYMBOLE}.json` — `Ticker.history(period="1y", interval="1d",
  auto_adjust=False)` passé par `_df_to_records`, l'ANCIEN chemin de la
  watchlist ;
- `yf_batch.json` — la MÊME fenêtre pour les mêmes symboles, obtenue par
  `yf.download(group_by="ticker")`. **Le chemin groupé a été abandonné** (cf.
  `docs/source-resilience.md`) ; cette fixture reste parce qu'elle porte la
  mesure qui l'a abandonné, et parce qu'un test en tire le fait le plus utile
  du lot : les deux chemins rendent des enregistrements DIFFÉRENTS (fuseau,
  float32) mais des lignes de watchlist IDENTIQUES ;
- `twelvedata_time_series_AAPL.json` — la réponse `/time_series` telle que
  TwelveData la sert (clé `demo`).

**Chaque symbole protège une décision nommée**, comme les dix autres scripts
d'extraction du dépôt :

| symbole   | décision protégée                                               |
|-----------|-----------------------------------------------------------------|
| `AAPL`    | le cas nominal US, et la ligne la plus liquide du panel          |
| `AIXA.DE` | une place à +02:00 — `yf.download` rend un index SANS fuseau, et |
|           | c'est là qu'un décalage d'un jour se verrait                     |
| `RIO.L`   | une cotation en GBp, à +01:00, et la ligne du piège `Adj Close`  |
| `EOG`     | un deuxième US, pour que le lot ne soit pas un lot d'un seul     |

Ré-extraire FAIT BOUGER les nombres attendus de `tests/test_source_resilience.py`
— c'est voulu : un nombre attendu qui ne bouge pas quand la donnée bouge ne
teste rien.

Réseau requis (Yahoo + `api.twelvedata.com`), donc lancé à la main, jamais en
test.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import yfinance as yf

from app.cache import Cache
from app.services.yfinance_service import _df_to_records

SYMBOLS = ["AAPL", "EOG", "AIXA.DE", "RIO.L"]
PERIOD = "1y"
INTERVAL = "1d"
OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "source_resilience"


def _write(name: str, payload: object) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.json"
    path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    size = path.stat().st_size
    print(f"  {path.name:<40} {size:>9,} octets")


def main() -> None:
    print(f"Fixtures -> {OUT}")

    for symbol in SYMBOLS:
        frame = yf.Ticker(symbol).history(
            period=PERIOD, interval=INTERVAL, auto_adjust=False
        )
        _write(f"yf_per_ticker_{symbol}", _df_to_records(frame))

    wide = yf.download(
        SYMBOLS,
        period=PERIOD,
        interval=INTERVAL,
        auto_adjust=False,
        actions=True,
        group_by="ticker",
        progress=False,
        threads=True,
    )
    batch = {
        symbol: _df_to_records(wide[symbol].dropna(how="all")) for symbol in SYMBOLS
    }
    _write("yf_batch", batch)

    # Clé `demo` : publique, documentée par TwelveData pour « la familiarité
    # initiale ». Elle ne sert QU'À figer la forme — la couverture réelle, elle,
    # se mesure avec la vraie clé.
    resp = httpx.get(
        "https://api.twelvedata.com/time_series",
        params={
            "symbol": "AAPL",
            "interval": "1day",
            "outputsize": 5,
            "apikey": "demo",
        },
        timeout=20.0,
    )
    _write("twelvedata_time_series_AAPL", resp.json())


if __name__ == "__main__":
    main()
    # `asyncio` et `Cache` sont importés pour que ce script échoue à l'import
    # si les modules applicatifs ne se chargent plus — un extracteur muet qui
    # écrit des fixtures vides est exactement le faux vert qu'on proscrit.
    assert asyncio is not None and Cache is not None
