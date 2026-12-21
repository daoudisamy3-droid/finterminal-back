"""Troisième étape du job du soir : le SECOND avis sur les clôtures — S10-1.

Planifié avec `fund_valuation` (`app/services/scheduled_refresh.py`), après
`value_fund_book` et `resolve_claims`, et lançable à la main :

    python -m scripts.check_fund_closes [--dry-run]

**L'ordre compte.** Le contrôle lit ce que la valorisation vient d'écrire : il
ne refait pas la lecture du fonds, il confronte la clôture RÉELLEMENT retenue
(`fund_valuation.close_native`) à celle d'un second fournisseur. Un contrôle
qui relirait yfinance de son côté vérifierait sa propre lecture, pas celle du
fonds — exactement le faux vert que ce lot existe pour corriger.

**Aucune correction, jamais.** L'écart est une mesure. `fund_valuation` reste
ce qu'il est, et personne ici ne choisit la « bonne » des deux clôtures :
trancher demanderait un troisième avis que le dépôt n'a pas.

Un symbole sans second fournisseur n'est pas un échec : il est écrit avec
`unavailable_reason`, pour qu'un silence ne se lise jamais comme un accord.
Mesuré le 2026-12-21, c'est le cas d'`AIXA.DE` — la seule ligne non américaine
du panel.

Codes de sortie : 0 succès (y compris livre vide), 3 base indisponible,
2 mauvais argument, 1 le reste.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SECOND_SOURCE = "twelvedata"
#: Assez de points pour que le gel de la référence se voie sur deux séances
#: consécutives, sans tirer un historique entier à chaque soir.
OUTPUTSIZE = 10


async def _run(dry_run: bool) -> int:
    from sqlalchemy import delete, insert, select

    from app.cache import Cache
    from app.config import TWELVEDATA_API_KEY
    from app.db.database import engine
    from app.db.models import FundCloseCheck, FundPosition, FundValuation
    from app.services.close_verification import (
        check_one,
        parse_twelvedata_closes,
        summarise,
    )
    from app.services.ticker_mapping import resolve_quote_ticker
    from app.services.twelvedata import TwelveDataClient

    if engine is None:
        print("base indisponible : DATABASE_URL absente", flush=True)
        return 3

    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(
                    FundValuation.session_date,
                    FundPosition.symbol,
                    FundValuation.close_native,
                ).join(FundPosition, FundPosition.id == FundValuation.position_id)
            )
        ).fetchall()

    if not rows:
        # Livre vide : il n'y a rien à vérifier, et ce n'est pas une panne.
        # `/health` le dit déjà par `fund_valuation.unavailable_reason`.
        print("aucune valorisation a verifier (livre vide)", flush=True)
        return 0

    # La clôture est portée par le SYMBOLE, pas par la position : deux lignes
    # sur le même titre partagent la même séance et le même contrôle.
    par_symbole: dict[str, dict[date, float]] = defaultdict(dict)
    for session_date, symbol, close_native in rows:
        par_symbole[symbol][session_date] = close_native

    if not TWELVEDATA_API_KEY:
        print(f"{SECOND_SOURCE} sans cle : aucun second avis possible", flush=True)

    cache = Cache()
    td = TwelveDataClient(TWELVEDATA_API_KEY, cache) if TWELVEDATA_API_KEY else None
    a_ecrire: list[dict[str, Any]] = []
    try:
        for symbol, reference in sorted(par_symbole.items()):
            quote = resolve_quote_ticker(symbol)
            second: dict[date, float] = {}
            if td is not None:
                brut = await td.get_time_series(quote, "1day", OUTPUTSIZE)
                second = {
                    date.fromisoformat(j): v
                    for j, v in parse_twelvedata_closes(brut).items()
                }
            checks = [
                check_one(symbol, jour, reference.get(jour), second.get(jour))
                for jour in sorted(reference)
            ]
            resume = summarise(checks)
            print(
                f"  {symbol:8} {resume['compared']}/{resume['sessions']} comparees, "
                f"{len(resume['disagreements'])} desaccord(s), "
                f"max={resume['max_abs_bps']} bp",
                flush=True,
            )
            for c in checks:
                a_ecrire.append(
                    {
                        "session_date": c.session_date,
                        "symbol": c.symbol,
                        "quote_symbol": quote,
                        "reference_close": c.reference_close,
                        "second_close": c.second_close,
                        "second_source": SECOND_SOURCE,
                        "ecart_bps": c.ecart_bps,
                        "verdict": c.verdict,
                        "unavailable_reason": c.unavailable_reason,
                    }
                )
    finally:
        if td is not None:
            await td.close()
        await cache.close()

    if dry_run:
        print(f"a blanc : {len(a_ecrire)} ligne(s) non ecrites", flush=True)
        return 0

    async with engine.begin() as conn:
        # Réécriture des séances touchées plutôt qu'un `ON CONFLICT` : le second
        # fournisseur peut servir une clôture qu'il n'avait pas encore hier, et
        # une ligne `unavailable` figée masquerait ce rattrapage.
        for ligne in a_ecrire:
            await conn.execute(
                delete(FundCloseCheck).where(
                    FundCloseCheck.session_date == ligne["session_date"],
                    FundCloseCheck.symbol == ligne["symbol"],
                )
            )
        await conn.execute(insert(FundCloseCheck), a_ecrire)
    print(f"{len(a_ecrire)} ligne(s) ecrites", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2
    return asyncio.run(_run(args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
