"""D236-5 — relire chaque soir les lignes que Yahoo sert, et dire ce qui tombe.

    python -m scripts.watch_yahoo_lines
    python -m scripts.watch_yahoo_lines --dry-run     # lit, n'écrit rien
    python -m scripts.watch_yahoo_lines --today 2026-12-21   # rejouer un jour

**Seconde étape du job `estimates`** (`0 22 * * *`, service `cron-estimates`) :
même panel, même cadence, **aucun service Railway neuf**. Un `Job` porte une
SÉQUENCE d'étapes, et `fails_to_deliver` y avait déjà ajouté le 13F.

La règle est dans `app/services/yahoo_line_watch.py`, mesurée avant d'être
écrite (`docs/phase0/surveillance-lignes-yahoo.md`, quatre critères, tous
passés). Ce script ne décide rien : il lit, il écrit, il compte.

## Le panel n'est pas une liste, c'est une RÈGLE

Les positions ouvertes et les titres suivis, dédoublonnés par cotation — donc
exactement `capture_symbols`, ce que lit déjà `snapshot_estimates`. Écrire la
liste des onze titres en dur l'aurait figée au 2026-12-20 : un titre acheté
demain ne serait pas surveillé, et personne ne le verrait. Le nombre de titres
LUS est servi avec le verdict, précisément parce que le panel bouge.

## Une lecture FRAÎCHE, et c'est tout l'intérêt de l'étape

Les trois états sont cachés **7 jours** sous `fundamentals`. Une surveillance
quotidienne qui relit le cache relirait la même réponse six soirs de suite :
elle ne verrait une disparition qu'une semaine après, et daterait la panne du
jour où le cache a expiré. D'où `fresh=True` — qui saute la LECTURE du cache,
jamais son écriture : le passage du soir réchauffe l'entrée, et
`/fundamentals` sert alors une donnée d'un jour au lieu de sept sur ces titres.

## Ce qui fait échouer l'étape, et ce qui ne le fait pas

**Une ligne absente n'est PAS un échec** : c'est la donnée que l'étape existe
pour produire, et sortir en erreur dessus mettrait `cron-estimates` au rouge
tous les soirs pendant toute la durée d'une panne Yahoo — l'alarme qui détruit
toutes les autres. L'alerte est portée par `/health` et `check_schedules`, qui
ne crient que sur une disparition NOUVELLE.

**Une lecture qui LÈVE sur tous les titres, si.** Là, on ne sait rien, et le
taire laisserait croire que Yahoo va bien.

| code | sens |
|---|---|
| **0** | passage écrit (lignes absentes comprises) |
| **1** | aucun titre lu, ou base indisponible |
| **2** | argument illisible |
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from datetime import date, datetime, timezone
from typing import Any

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.cache import Cache
from app.log_redaction import install_secret_redaction
from app.services.estimates_snapshot import capture_symbols
from app.services.ticker_mapping import resolve_quote_ticker
from app.services.yahoo_line_watch import FRAMES, build_rows

logger = logging.getLogger("watch_yahoo_lines")

EXIT_OK = 0
EXIT_NOTHING_READ = 1
EXIT_BAD_ARGUMENT = 2


async def panel() -> list[str]:
    """Les cotations à relire, par la règle du job et non par une liste.

    `resolve_quote_ticker` parce que c'est la cotation que Yahoo connaît :
    `AIXA` est stocké au portefeuille, `AIXA.DE` est ce qui se lit.
    """
    from scripts.snapshot_estimates import CASH_TICKER, portfolio_symbols, watchlist_symbols

    held = await portfolio_symbols()
    watched = await watchlist_symbols()
    out: list[str] = []
    for symbol in capture_symbols(held, watched, cash_ticker=CASH_TICKER):
        quote = resolve_quote_ticker(symbol)
        if quote and quote not in out:
            out.append(quote)
    return out


async def read_panel(service: Any, symbols: list[str]) -> tuple[dict, list[str]]:
    """Les quatre cadres par titre, lus FRAIS. Un titre qui lève est nommé.

    Séquentiel et jamais en parallèle : même règle que les étapes d'un job et
    que le préchauffage macro — on ne met pas onze lectures en vol chez un
    fournisseur qui n'annonce aucun budget. Mesuré : 12,0 s pour onze titres.
    """
    readings: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for symbol in symbols:
        frames: dict[str, Any] = {}
        failed = False
        for statement, frequency, _attr in FRAMES:
            reader = {
                "income": service.get_financials,
                "balance": service.get_balance_sheet,
                "cashflow": service.get_cashflow,
            }[statement]
            try:
                frames[f"{statement}:{frequency}"] = await reader(
                    symbol, period=frequency, fresh=True
                )
            except Exception as e:  # noqa: BLE001
                logger.warning("%s %s/%s illisible : %s", symbol, statement, frequency, e)
                failed = True
        readings[symbol] = frames
        if failed and not any(frames.values()):
            errors.append(symbol)
    return readings, errors


async def write(session_factory: Any, rows: list[Any], day: date, errors: list[str]) -> str:
    """Écrit le passage du jour, en place s'il existe déjà.

    Réécriture en place et non ajout : relancer le job le même soir doit
    corriger le passage, pas en fabriquer un second que la comparaison de deux
    passages lirait comme un jour de plus.
    """
    from sqlalchemy import delete

    from app.db.models import YahooLineWatch

    payload = json.dumps(sorted(errors), ensure_ascii=False)
    async with session_factory() as session:
        await session.execute(
            delete(YahooLineWatch).where(YahooLineWatch.checked_on == day)
        )
        session.add_all(
            [
                YahooLineWatch(
                    checked_on=day,
                    statement=row.statement,
                    frequency=row.frequency,
                    label=row.label,
                    symbols_read=row.symbols_read,
                    symbols_serving=row.symbols_serving,
                    absent_everywhere=row.absent_everywhere,
                    unavailable_reason=row.unavailable_reason,
                    read_errors=payload,
                )
                for row in rows
            ]
        )
        await session.commit()
    return "written"


async def run(
    *, session_factory: Any, today: date, dry_run: bool = False
) -> int:
    symbols = await panel()
    if not symbols:
        logger.error("panel VIDE : ni position ouverte ni titre suivi")
        return EXIT_NOTHING_READ

    service = None
    try:
        from app.services.yfinance_service import YFinanceService

        service = YFinanceService(Cache())
        readings, errors = await read_panel(service, symbols)
    finally:
        if service is not None:
            await service.close()

    if len(errors) >= len(symbols):
        logger.error("AUCUN titre lu sur %d : on ne sait rien", len(symbols))
        return EXIT_NOTHING_READ

    rows = build_rows(readings, read_errors=errors)
    absent = [r for r in rows if r.absent_everywhere]
    thin = [r for r in rows if r.absent_everywhere is None]
    logger.info(
        "%s | %d titres, %d lignes, %d absentes partout, %d non jugées%s",
        today.isoformat(),
        len(symbols) - len(errors),
        len(rows),
        len(absent),
        len(thin),
        f", {len(errors)} illisibles ({', '.join(errors)})" if errors else "",
    )
    for row in absent:
        logger.warning(
            "ABSENTE PARTOUT | %s/%s | %s | 0 titre sur %d",
            row.statement, row.frequency, row.label, row.symbols_read,
        )
    if dry_run:
        logger.info("--dry-run : rien d'écrit")
        return EXIT_OK
    if session_factory is None:
        logger.error("base indisponible : DATABASE_URL absente")
        return EXIT_NOTHING_READ
    await write(session_factory, rows, today, errors)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="lit, n'écrit rien")
    parser.add_argument("--today", help="jour de lecture (ISO), pour rejouer")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    install_secret_redaction()

    today = datetime.now(timezone.utc).date()
    if args.today:
        try:
            today = date.fromisoformat(args.today)
        except ValueError:
            logger.error("--today illisible : %s", args.today)
            return EXIT_BAD_ARGUMENT

    from app.db import database as db_module

    return asyncio.run(
        run(
            session_factory=getattr(db_module, "AsyncSessionLocal", None),
            today=today,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
