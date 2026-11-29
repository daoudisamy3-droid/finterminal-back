"""Phase 0 de la dette D81 : de combien la référence du livre fictif était faussée.

Le livre est tenu en euros, sa référence (`ISDW.L`) cote en dollars. On mesure
sur les vraies séries ce que sépare un rendement lu en dollars du même rendement
converti au fixing BCE.

    python -m scripts.measure_reference_livre_eur

Sortie 3 sans rien conclure si l'une des deux sources est muette.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import timedelta

import numpy as np

from app.config_portfolio import PORTFOLIO_BENCHMARK
from app.services.ecb import EcbClient
from app.services.portfolio_performance import benchmark_eur_levels
from app.services.risk import last_closed_session_date, parse_closes
from app.services.yfinance_service import YFinanceService


class _NoCache:
    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        return None


async def main() -> int:
    cache = _NoCache()
    ecb = EcbClient(cache=cache)
    as_of = last_closed_session_date()
    try:
        rows = await YFinanceService(cache=cache).get_history(
            PORTFOLIO_BENCHMARK["symbol"], period="10y", interval="1d", auto_adjust=False
        )
        closes = parse_closes(rows or [], as_of)
        if not closes:
            sys.stdout.write("serie de reference muette\n")
            return 3
        days = sorted(closes)
        raw = await ecb.get_eurusd_reference_rates(days[0] - timedelta(days=7), as_of)
    finally:
        await ecb.close()
    if not raw:
        sys.stdout.write("fixing BCE muet\n")
        return 3

    from datetime import date

    fx = {date.fromisoformat(d): r for d, r in raw.items()}
    eur, _, _, _ = benchmark_eur_levels(days, closes, fx, currency="USD")
    common = sorted(eur)
    sys.stdout.write(f"{PORTFOLIO_BENCHMARK['symbol']} : {len(common)} seances, "
                     f"{common[0]} -> {common[-1]}\n")
    for label, n in (("21 seances", 21), ("252 seances", 252), ("tout", len(common) - 1)):
        a, b = common[-n - 1], common[-1]
        usd_pct = (closes[b] / closes[a] - 1.0) * 100
        eur_pct = (eur[b] / eur[a] - 1.0) * 100
        sys.stdout.write(f"{label} ({a} -> {b}) : USD {usd_pct:.2f} %, EUR {eur_pct:.2f} %, "
                         f"ecart {usd_pct - eur_pct:.2f} points\n")
    x = np.array([closes[b] / closes[a] - 1.0 for a, b in zip(common, common[1:])])
    y = np.array([eur[b] / eur[a] - 1.0 for a, b in zip(common, common[1:])])
    sys.stdout.write(f"correlation quotidienne USD/EUR : {np.corrcoef(x, y)[0, 1]:.3f}\n")
    sys.stdout.write(f"ecart type de la difference quotidienne : {np.std(x - y, ddof=1) * 100:.3f} %\n")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
