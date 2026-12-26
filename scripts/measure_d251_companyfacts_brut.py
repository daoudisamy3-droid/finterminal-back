# -*- coding: utf-8 -*-
"""D251 / C3 — le companyfacts BRUT pese-t-il sa place dans Redis ?

Lecture par le chemin du depot : `EDGARService`, donc `SEC_LIMITER`. UN SEUL
processus, un appel par symbole. Rejouable.
"""
from __future__ import annotations

import asyncio
import json
import os

from app.cache import Cache
from app.services.edgar import EDGARService
from app.services import xbrl_facts, xbrl_quarters

PANEL = ["AAPL", "JPM", "MSFT", "EOG", "KO", "XOM", "NVDA", "PLD"]


class _CacheMuet(Cache):
    def __init__(self) -> None:
        self.redis = None

    async def get(self, key):
        return None

    async def set(self, key, value, ttl):
        return None


def _octets(obj) -> int:
    return len(json.dumps(obj, default=str).encode("utf-8"))


async def main() -> None:
    assert os.environ.get("SEC_EDGAR_USER_AGENT"), "SEC_EDGAR_USER_AGENT requis"
    service = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], _CacheMuet())
    lignes = []
    try:
        for symbol in PANEL:
            try:
                facts = await service.get_company_facts(symbol)
            except Exception as e:  # noqa: BLE001
                print(f"  {symbol:<6} indisponible : {type(e).__name__} {e}")
                continue
            brut = _octets(facts)
            annuel = _octets(xbrl_facts.extract_fundamentals(facts))
            trimestres = _octets(xbrl_quarters.extract_quarters(facts))
            lignes.append((symbol, brut, annuel, trimestres))
            print(f"  {symbol:<6} brut {brut/1_048_576:7.2f} Mio   "
                  f"annuel {annuel/1024:7.1f} Kio   trimestres {trimestres/1024:7.1f} Kio   "
                  f"ratio x{brut / max(annuel + trimestres, 1):6.1f}")
    finally:
        await service.close()

    if not lignes:
        print("aucune mesure")
        return
    tb = sum(l[1] for l in lignes)
    tp = sum(l[2] + l[3] for l in lignes)
    print()
    print(f"  panel : {len(lignes)} emetteurs")
    print(f"  brut cumule   : {tb/1_048_576:8.2f} Mio")
    print(f"  parse cumule  : {tp/1_048_576:8.2f} Mio")
    print(f"  RATIO MOYEN   : x{tb/tp:.1f}")
    print(f"  mediane du ratio par emetteur : x"
          f"{sorted(l[1]/(l[2]+l[3]) for l in lignes)[len(lignes)//2]:.1f}")
    print(f"  pire emetteur : {max(lignes, key=lambda l: l[1])[0]} "
          f"a {max(l[1] for l in lignes)/1_048_576:.2f} Mio de brut")
    # Extrapolation a l'univers XBRL servi par le bulk.
    moyen = tb / len(lignes)
    for n in (1_000, 7_007):
        print(f"  {n:>5} symboles chauffes -> {n * moyen / 1_073_741_824:6.2f} Gio de brut en cache")
    print()
    verdict = tb / tp
    if verdict < 3:
        print("  C3 : le cache du brut SE GARDE (moins de trois fois le parse)")
    elif verdict > 10:
        print("  C3 : le cache du brut SAUTE (plus de dix fois le parse)")
    else:
        print("  C3 : entre trois et dix — on garde, et on le DIT")


asyncio.run(main())
