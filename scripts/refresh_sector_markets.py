"""Capture quotidienne des sociétés de Paris, de Xetra, de Londres, de Tokyo, de l'ASX et de Tadawul, secteur par secteur.

P30 étape 2 (France, Allemagne, Royaume-Uni, Japon, Australie, puis Arabie saoudite). Sans IA, sans clé :

    python -m scripts.refresh_sector_markets            # la séance close du jour
    python -m scripts.refresh_sector_markets --dry-run  # lit, n'écrit rien
    python -m scripts.refresh_sector_markets --market de  # une seule place

UN SEUL job capture les six places, l'une après l'autre (Paris, Xetra,
Londres, Tokyo, l'ASX, puis Tadawul) : chaque place a son calendrier (XPAR,
XETR, XLON, XTKS, XASX, XSAU), sa séance et son « tout ou rien ». Tokyo, close à 06:30 UTC, et
l'ASX, close à 05:00 UTC l'été austral (06:00 l'hiver), sont lues à 18:15 UTC
sur leur séance du même jour UTC (`settle_tz`), avant l'ouverture suivante
(00:00 UTC à Tokyo ; 23:00 UTC l'été austral à l'ASX, `settle_before_next_open`).
Tadawul cote du dimanche au jeudi et clôt à 12:00 UTC : lue sur sa séance du
jour, d'où le dimanche dans le cron.
Une place illisible n'empêche pas l'autre d'être écrite ; le job sort alors en
1, et le passage est rouge dans `scheduler_runs`.

Planifié par `scheduled_refresh --job sector_markets` (cron
`15 18 * * 0-5`, le dimanche pour Tadawul, après la clôture de Paris, de Xetra et de Londres dans les
deux régimes d'heure ; Tokyo, l'ASX et Tadawul sont closes depuis le matin
ou le midi UTC).

**Ce qu'il lit** : l'écran Yahoo de la place (`PAR`, `GER`, `LSE`, `JPX`, `ASX`, `SAU`), un appel par
secteur (onze, plus une page par tranche de 250 lignes au-delà ; douze à Xetra,
où l'industrie passe 250 lignes, douze à Londres, où la finance les passe,
vingt et un à Tokyo, 3 772 lignes le 28/12, treize à l'ASX, 1 709
lignes le 30/12, onze à Tadawul, 373 lignes le 30/12), EN SÉQUENCE avec une pause
d'une seconde — le quota Yahoo est partagé avec les autres jobs. Puis
`universe` (domicile, ISIN, industrie), en LECTURE seule.

Pour Xetra seulement (règle de cotation d'origine, décision du 28/12/2026),
les cotations `universe` des émetteurs étrangers, par ISIN puis par nom,
toujours en LECTURE seule.

**Ce qu'il écrit** : `sector_constituent_snapshot`, une ligne par symbole et par
séance, les cotations ÉCARTÉES comprises avec leur raison (règle de
`sector_markets.attachment_reason`).

Garanties :
- la séance est celle du calendrier de la place (XPAR, XETR), close depuis
  une heure : un jour sans séance, ou avant l'heure, rien n'est lu ni
  écrit (sortie 0, raison nommée) ;
- TOUT OU RIEN : un secteur illisible n'écrit aucune ligne de la séance, le job
  sort en 1 et le passage suivant rattrape (le jeu est encore vieux) ;
- UPSERT sur (séance, place, symbole) : rejouable sans doublon, jamais de
  suppression, UNE transaction.

Codes de sortie : 0 fait (ou pas de séance) ; 1 lecture incomplète, rien
d'écrit ; 2 base absente.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, datetime
from typing import Any

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db.models import SectorConstituentSnapshot, Universe
from app.log_redaction import install_secret_redaction
from app.services import sector_markets as M

logger = logging.getLogger("refresh_sector_markets")

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_NO_DB = 2

KEY = ["session_date", "venue", "symbol"]
PAUSE_S = 1.0
SORT_FIELD = "intradaymarketcap"

#: (secteur de l'écran, décalage) → `{"kind", "total", "quotes"}` de
#: `YahooGlobalScreener._post`. Injectable : les tests rejouent les vraies pages.
Fetch = Callable[[str, int], Awaitable[dict[str, Any]]]


def yahoo_fetch(screener: Any, venue: str = M.FR_VENUE) -> Fetch:
    from app.services.yahoo_global_screener import (
        PAGE_SIZE_MAX,
        build_query,
        scope_clauses,
    )

    async def fetch(sector: str, offset: int) -> dict[str, Any]:
        query = build_query(scope_clauses(None, venue, sector, None))
        return await screener._post(  # pas de cache : la capture lit la source
            query, size=PAGE_SIZE_MAX, offset=offset, sort_field=SORT_FIELD, sort_desc=True
        )

    return fetch


async def read_pages(
    fetch: Fetch,
    *,
    pause: float = PAUSE_S,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> tuple[list[tuple[str, list[dict[str, Any]]]], dict[str, Any]]:
    """Les onze secteurs, page par page, en séquence."""
    from app.services.yahoo_global_screener import PAGE_SIZE_MAX

    pages: list[tuple[str, list[dict[str, Any]]]] = []
    calls = 0
    failed: list[str] = []
    totals: dict[str, int | None] = {}
    for sector in M.YAHOO_SCREENER_SECTORS:
        quotes: list[dict[str, Any]] = []
        offset = 0
        while True:
            if calls:
                await sleep(pause)
            page = await fetch(sector, offset)
            calls += 1
            if page.get("kind") != "ok":
                failed.append(sector)
                break
            got = page.get("quotes") or []
            quotes.extend(got)
            totals[sector] = page.get("total")
            offset += PAGE_SIZE_MAX
            if not got or offset >= (page.get("total") or 0):
                break
        pages.append((sector, quotes))
    return pages, {"calls": calls, "failed_sectors": failed, "yahoo_totals": totals}


async def universe_rows(symbols: list[str], session_factory: Any) -> dict[str, dict[str, Any]]:
    """Domicile, ISIN, industrie et nom de chaque symbole connu de `universe`."""
    from sqlalchemy import select

    out: dict[str, dict[str, Any]] = {}
    async with session_factory() as session:
        for start in range(0, len(symbols), 500):
            chunk = symbols[start : start + 500]
            result = await session.execute(
                select(Universe.symbol, Universe.name, Universe.country,
                       Universe.isin, Universe.industry, Universe.exchange)
                .where(Universe.symbol.in_(chunk))
            )
            for symbol, name, country, isin, industry, exchange in result.all():
                out[symbol] = {"name": name, "country": country, "isin": isin,
                               "industry": industry, "exchange": exchange}
    return out


async def issuer_listings(
    universe: dict[str, dict[str, Any]], session_factory: Any, market: str
) -> dict[str, list[dict[str, Any]]] | None:
    """Les cotations `universe` de l'émetteur de chaque ligne étrangère (lecture seule).

    Seulement pour une place qui applique la règle de cotation d'origine
    (`primary_listing_rule`). Deux lectures : par ISIN, puis par nom pour les
    seuls émetteurs que l'ISIN ne montre pas cotés chez eux (un émetteur coté
    chez lui est écarté quoi que dise le nom) — la seconde ne lit que les
    lignes de leurs domiciles.
    """
    from sqlalchemy import select

    c = M.COUNTRY[market]
    if not c.get("primary_listing_rule"):
        return None
    cand = {s: u for s, u in universe.items()
            if M.attachment_reason(u, market) == M.EXCLUDED_FOREIGN}
    if not cand:
        return {}
    cols = (Universe.symbol, Universe.name, Universe.isin, Universe.country,
            Universe.exchange, Universe.mic)
    keys = ("symbol", "name", "isin", "country", "exchange", "mic")
    rows: list[dict[str, Any]] = []
    isins = sorted({u["isin"] for u in cand.values() if u.get("isin")})
    async with session_factory() as session:
        for start in range(0, len(isins), 500):
            result = await session.execute(select(*cols).where(
                Universe.isin.in_(isins[start : start + 500]), Universe.delisted.is_(False)))
            rows.extend(dict(zip(keys, r, strict=True)) for r in result.all())
        first = M.listings_for(cand, rows)
        home = {s for s, ls in first.items()
                if any(M.MIC_COUNTRY.get(x["mic"] or "") == cand[s]["country"] for x in ls)}
        domiciles = sorted({u["country"] for s, u in cand.items() if s not in home})
        if domiciles:
            result = await session.execute(select(*cols).where(
                Universe.country.in_(domiciles), Universe.delisted.is_(False)))
            rows.extend(dict(zip(keys, r, strict=True)) for r in result.all())
    return M.listings_for(cand, rows)


def _upsert(rows: list[dict[str, Any]], dialect: str) -> Any:
    """UPSERT idempotent ; Postgres en production, SQLite en test."""
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        from sqlalchemy.dialects.postgresql import insert
    statement = insert(SectorConstituentSnapshot).values(rows)
    updatable = {
        c.name: statement.excluded[c.name]
        for c in SectorConstituentSnapshot.__table__.columns
        if c.name not in KEY
    }
    return statement.on_conflict_do_update(index_elements=KEY, set_=updatable)


async def write_rows(rows: list[dict[str, Any]], session_factory: Any) -> None:
    """UNE transaction, par tranches (plafond de paramètres des pilotes)."""
    async with session_factory() as session:
        dialect = session.get_bind().dialect.name
        async with session.begin():
            for start in range(0, len(rows), 200):
                await session.execute(_upsert(rows[start : start + 200], dialect))


async def run(
    *,
    now: datetime,
    dry_run: bool,
    fetch: Fetch | None = None,
    session_factory: Any = None,
    pause: float = PAUSE_S,
    market: str = "fr",
) -> tuple[int, dict[str, Any]]:
    """Une place (`fr` : Paris, `de` : Xetra, `uk` : Londres, `jp` : Tokyo, `au` : ASX, `sa` : Tadawul) pour sa séance close du jour."""
    session_date = M.settled(market, now)
    if session_date is None:
        return EXIT_OK, {"written": False, "reason": "no_settled_session",
                         "market": market, "now": now.isoformat()}
    if session_factory is None:
        from app.db.database import AsyncSessionLocal as session_factory
    if session_factory is None:
        return EXIT_NO_DB, {"error": "DATABASE_URL absente"}

    screener = None
    if fetch is None:
        from app.services.yahoo_global_screener import YahooGlobalScreener

        screener = YahooGlobalScreener(cache=None)  # type: ignore[arg-type]
        fetch = yahoo_fetch(screener, M.COUNTRY[market]["venue"])
    started = time.perf_counter()
    try:
        pages, meta = await read_pages(fetch, pause=pause)
    finally:
        if screener is not None:
            await screener.close()
    if meta["failed_sectors"]:
        return EXIT_PARTIAL, {**meta, "written": False, "reason": "sector_unreadable",
                              "market": market, "session_date": session_date.isoformat()}
    symbols = sorted({str(q.get("symbol")) for _, qs in pages for q in qs if q.get("symbol")})
    universe = await universe_rows(symbols, session_factory)
    listings = await issuer_listings(universe, session_factory, market)
    rows, report = M.capture_rows(pages, universe, session_date=session_date,
                                  captured_at=now, market=market, listings=listings)
    report.update(meta, market=market, seconds=round(time.perf_counter() - started, 2))
    if dry_run:
        report["written"] = False
    else:
        await write_rows(rows, session_factory)
        report["written"] = True
    return EXIT_OK, report


#: Les places capturées par le job, dans l'ordre.
MARKETS: tuple[str, ...] = tuple(M.COUNTRY)


async def run_all(
    *,
    now: datetime,
    dry_run: bool,
    markets: Iterable[str] = MARKETS,
    pause: float = PAUSE_S,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    fetch: dict[str, Fetch] | None = None,
    session_factory: Any = None,
) -> tuple[int, dict[str, dict[str, Any]]]:
    """Chaque place l'une après l'autre ; le code de sortie est le pire de tous.

    Une base absente arrête tout (2) ; une place illisible (1) n'empêche pas la
    suivante d'être lue et écrite. Une pause sépare les deux places : le
    quota Yahoo est partagé. `fetch` : une lecture par place (tests), sinon Yahoo.
    """
    reports: dict[str, dict[str, Any]] = {}
    worst = EXIT_OK
    for i, market in enumerate(markets):
        if i:
            await sleep(pause)
        code, report = await run(now=now, dry_run=dry_run, market=market, pause=pause,
                                 fetch=(fetch or {}).get(market),
                                 session_factory=session_factory)
        reports[market] = report
        worst = max(worst, code)
        if code == EXIT_NO_DB:
            break
    return worst, reports


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="lit, n'écrit rien")
    parser.add_argument("--market", choices=MARKETS, action="append",
                        help="une place (fr, de, uk, jp, au, sa) ; défaut : toutes")
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    install_secret_redaction()
    code, reports = asyncio.run(run_all(now=datetime.now(UTC), dry_run=args.dry_run,
                                        markets=args.market or MARKETS))
    for market, report in reports.items():
        label = M.COUNTRY[market]["market_label"]
        if report.get("error"):
            logger.error("ÉCHEC : %s", report["error"])
            continue
        if not report.get("written") and report.get("reason"):
            logger.info("capture secteurs %s : rien d'écrit (%s)", label, report["reason"])
            continue
        logger.info(
            "capture secteurs %s %s : %d appels, %d cotations, %d retenues, exclues %s, "
            "sans cours %d, sans capitalisation %d, %.1f s, écrit=%s",
            label, report["session_date"], report["calls"], report["listed"],
            report["retained"], report["excluded"], report["retained_without_price"],
            report["retained_without_market_cap"], report["seconds"], report["written"],
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
