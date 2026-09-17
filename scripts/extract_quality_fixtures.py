"""Extraction des fixtures de MARCHÉ réelles des scores de qualité.

Fige, pour les émetteurs de `tests/fixtures/quality/`, ce que
`app/services/quality.load_market` lit chez yfinance : devise de cotation,
plan de splits, et les clôtures `auto_adjust=False` des DIX jours qui
précèdent chaque fin d'exercice (la fenêtre de `PRICE_MAX_GAP_DAYS`, plus une
marge). Le reste de l'historique n'est pas gardé : il pèserait des Mo et aucun
test ne le lit.

Aucun appel SEC : les fins d'exercice sont lues dans les fixtures XBRL déjà
figées par `scripts.extract_xbrl_fixtures`.

Usage :

    python -m scripts.extract_quality_fixtures

Ré-extraire change les nombres attendus de `tests/test_quality_scores.py`
(yfinance rétro-ajuste ses clôtures à chaque split) : c'est voulu.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app.cache import Cache
from app.services import quality, xbrl_facts
from app.services.yfinance_service import YFinanceService

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "quality"

# Les émetteurs domestiques (10-K) du jeu : les seuls pour qui le prix est lu.
SYMBOLS = ("AAPL", "CAT")

_WINDOW_DAYS = 10


async def extract() -> None:
    stamp = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    service = YFinanceService(cache=Cache())
    out: dict = {"_fixture": {"source": "yfinance", "extracted_at": stamp,
                              "price_series": quality.PRICE_SERIES}}
    try:
        for symbol in SYMBOLS:
            facts = json.loads((FIXTURES_DIR / f"{symbol}.json").read_text(encoding="utf-8"))
            ends = {
                date.fromisoformat(p["end"])
                for p in xbrl_facts.extract_fundamentals(facts)["concepts"]
                ["net_income"]["series"]
            }
            info = await service.get_info(symbol)
            history = await service.get_history(symbol, period="max", auto_adjust=False)
            splits = await service.get_splits(symbol)
            closes = [
                (d, c) for d, c in quality._closes(history)
                if any(0 <= (end - date.fromisoformat(d)).days <= _WINDOW_DAYS for end in ends)
            ]
            out[symbol] = {
                "currency": info.get("currency"),
                "history": [{"Date": d, "Close": c} for d, c in closes],
                "splits": splits,
            }
            print(f"{symbol} : {len(closes)} clôtures, {len(splits)} splits")
    finally:
        await service.close()
    path = FIXTURES_DIR / "market.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")


def main() -> None:
    asyncio.run(extract())


if __name__ == "__main__":
    main()
