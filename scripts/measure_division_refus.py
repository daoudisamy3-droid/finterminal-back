"""D134, contrôle du code livré — `get_history` refuse-t-il les seules séries amputées ?

    python -m scripts.measure_division_refus

Réseau ; écrit `docs/phase0/division-refus.json`. Le gel de
`measure_division_historique` a servi à juger la règle sur `1y` et `3mo` : ici le
VRAI service est appelé en `1mo`, `5y` et `max` quotidiens et en `1y`
hebdomadaire, sur ses amputés et sur un panel NEUF : les lignes du même
calendrier que le gel n'a pas lues (30 premiers symboles `US`, 30 premiers hors
`US`, ordre alphabétique), plus les témoins sans division.

Critères, fixés avant lecture : les titres amputés du gel sont refusés aux
quatre lectures ; hors d'eux, tout refus est comparé aux jours des barres d'une
heure sur trois mois (même vérité : 20 jours de plus que le quotidien), et un
refus que cette vérité ne confirme pas est un faux positif, nommé.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import date

from app.cache import Cache
from app.exceptions import HistoryTruncatedError
from app.services.yahoo_splits import YahooSplitsClient
from app.services.yfinance_service import YFinanceService
from scripts.measure_division_historique import END, FREEZE, REPO, START, WITNESSES, _now, _read, truth

OUT = REPO / "docs" / "phase0" / "division-refus.json"
READS = (("1mo", "1d"), ("5y", "1d"), ("max", "1d"), ("1y", "1wk"))


async def run() -> int:
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    cut = [s for s, row in frozen["rows"].items() if truth(row)]
    client = YahooSplitsClient(Cache())
    data, reason = await client.get_splits(START, END)
    await client.close()
    if data is None:
        sys.stdout.write(f"calendrier illisible : {reason}\n")
        return 3
    fresh = sorted({s["symbol"] for s in data["splits"] if s["symbol"] not in frozen["rows"]})
    panel = (
        cut
        + [s for s in fresh if "." not in s][:30]
        + [s for s in fresh if "." in s][:30]
        + list(WITNESSES)
    )
    service, gate = YFinanceService(Cache()), asyncio.Semaphore(4)

    async def one(symbol: str, period: str, interval: str) -> str:
        async with gate:
            try:
                rows = await service.get_history(symbol, period=period, interval=interval)
                return f"{len(rows)} lignes"
            except HistoryTruncatedError as e:
                return f"refus ({e.received})"
            except Exception as e:  # noqa: BLE001 — l'erreur est une lecture, gardée nommée
                return type(e).__name__

    out: dict = {"started_at": _now(), "amputes_du_gel": cut, "rows": {}}
    for symbol in panel:
        reads = await asyncio.gather(*(one(symbol, p, i) for p, i in READS))
        row: dict = {f"{p}_{i}": r for (p, i), r in zip(READS, reads)}
        if any(r.startswith("refus") for r in reads) and symbol not in cut:
            row["verite"] = truth(await asyncio.to_thread(_read, symbol))
        out["rows"][symbol] = row
        if symbol in cut or "verite" in row:
            sys.stdout.write(f"{symbol} {row}\n")
    OUT.write_text(json.dumps(out, indent=0) + "\n", encoding="utf-8")
    served = sum(
        not any(v.startswith("refus") for k, v in r.items() if k != "verite")
        for r in out["rows"].values()
    )
    sys.stdout.write(f"{date.today()} : {len(panel)} titres, {served} sans aucun refus\n")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
