"""Relit les 6-K des titres suivis et le tableau des documents de chacun (R45-1a).

Planifié (`foreign_reports` dans `app/services/scheduled_refresh.py`) et
lançable à la main :

    python -m scripts.refresh_foreign_reports                 # titres suivis
    python -m scripts.refresh_foreign_reports --symbols NVO   # un titre
    python -m scripts.refresh_foreign_reports --dry-run       # n'écrit rien
    python -m scripts.refresh_foreign_reports --force         # relit les pages d'index

Périmètre : la watchlist et les positions ouvertes, comme R34-1a. Un titre qui
ne dépose pas à la SEC (AIXA.DE) est nommé et passé, ce n'est pas un échec :
il n'a pas de ligne, donc pas de zéro. Un titre américain (EOG) a une ligne et
aucun 6-K : c'est un zéro lu.

Pour chaque titre : l'index `submissions` (une lecture), puis la page d'index
de chaque 6-K de la fenêtre pour son tableau des documents (R45-0 : 0,298 s
la page, 74 6-K chez NVO). **Seul un numéro d'accès jamais lu coûte une
page** ; un titre dont l'index n'a pas changé n'en relit aucune.

**Aucun sujet, aucun classement, le document n'est pas lu** : la règle
d'extraction du sujet a échoué deux fois (R45-0b, R45-0c), et
`primaryDocDescription` ne le nomme jamais (R45-0 C2a, 0 sur 324).

**Un titre se remplace entier, en une transaction.** Une page illisible après
une relecture laisse ses lignes d'avant, son âge monte, et le job sort en 1.

Codes de sortie : 0 fait, 1 au moins un titre en échec, 2 ni `EDGAR_IDENTITY`
ni `SEC_EDGAR_USER_AGENT` (la SEC refuse un client sans contact déclaré),
3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import ForeignReport, ForeignReportCheck
from app.log_redaction import install_secret_redaction

logger = logging.getLogger("refresh_foreign_reports")

FORMS = frozenset({"6-K", "6-K/A"})
#: 365 jours : la fenêtre de R45-0 (C1 : RIO 25, NVO 74, TTAM 14, VOXR 27 ;
#: C4 : 14 801 o au pire, NVO).
WINDOW_DAYS = 365
#: La SEC demande au plus dix requêtes par seconde.
PAUSE_SECONDS = 0.12

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2
EXIT_NO_DATABASE = 3

NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, OSError)


class NotAnSecFiler(Exception):
    """Le titre n'a pas de CIK à la SEC : ce n'est pas une panne."""


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


def window_start(today: date) -> date:
    return today - timedelta(days=WINDOW_DAYS)


def _clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


def index_documents(html: str) -> list[dict[str, str]]:
    """Le tableau des documents d'une page d'index, tel que publié, dans son ordre.

    Sans la ligne sans `Seq` (« Complete submission text file ») : EDGAR
    l'ajoute à chaque dépôt, l'émetteur ne l'écrit pas (R45-0 §5, défaut 1).
    """
    from lxml import html as lxml_html

    tree = lxml_html.fromstring(html)
    out: list[dict[str, str]] = []
    for table in tree.xpath('//table[contains(concat(" ", normalize-space(@class), " "), " tableFile ")]'):
        if "Document Format" not in (table.get("summary") or ""):
            continue
        for tr in table.xpath("./tr|./tbody/tr")[1:]:
            tds = tr.xpath("./td")
            if len(tds) < 5:
                continue
            seq = _clean(tds[0].text_content())
            if not seq:
                continue
            out.append({"seq": seq, "description": _clean(tds[1].text_content()),
                        "document": _clean(tds[2].text_content()).split(" ")[0],
                        "type": _clean(tds[3].text_content())})
    return out


# --- lecture SEC, injectée dans `run` pour que les tests la jouent -------------


def sec_get(url: str) -> bytes:
    """Les octets d'une adresse SEC ; une relecture sur toute erreur, puis l'erreur.

    Un 404 se relit aussi : les 7 pages d'index en 404 du gel R45-0 (VOXR 4,
    SHEL 3, lues à 03:22 UTC) rendaient toutes 200 vers 04:40 UTC le même jour.
    """
    req = urllib.request.Request(url, headers={"User-Agent": _identity() or "", "Accept-Encoding": "identity"})
    for attempt in (1, 2):
        time.sleep(PAUSE_SECONDS)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except (urllib.error.HTTPError, *NETWORK_ERRORS):
            if attempt == 2:
                raise
            time.sleep(5)
    raise AssertionError("inatteignable")


_CIKS: dict[str, int] = {}


def sec_list(symbol: str, since: date) -> dict[str, Any]:
    """Le CIK du titre, ses 6-K depuis `since`, et le début de la fenêtre LUE."""
    if not _CIKS:
        tickers = json.loads(sec_get("https://www.sec.gov/files/company_tickers.json"))
        _CIKS.update({v["ticker"].upper(): int(v["cik_str"]) for v in tickers.values()})
    cik = _CIKS.get(symbol.upper())
    if cik is None:
        raise NotAnSecFiler(symbol)
    subs = json.loads(sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
    pages = [subs["filings"]["recent"]]
    # `recent` garde les 1 000 derniers dépôts ; au-delà, des pages d'archive
    # datées. Toutes celles qui touchent la fenêtre sont lues.
    for f in subs["filings"].get("files") or []:
        if f.get("filingTo", "") >= since.isoformat():
            pages.append(json.loads(sec_get(f"https://data.sec.gov/submissions/{f['name']}")))
    filings: list[dict[str, Any]] = []
    oldest: str | None = None
    for p in pages:
        dates = p.get("filingDate") or []
        if dates:
            oldest = min([d for d in (oldest, min(dates)) if d])
        for i, form in enumerate(p.get("form") or []):
            if form in FORMS and dates[i] >= since.isoformat():
                filings.append({"form": form, "filing_date": dates[i],
                                "accession_no": p["accessionNumber"][i],
                                "primary_document": p["primaryDocument"][i] or None,
                                "primary_doc_description": p["primaryDocDescription"][i] or None})
    # Un émetteur qui n'a rien déposé depuis `since` a lu toute la fenêtre ; un
    # index qui s'arrête APRÈS `since` ne couvre que ce qu'il montre.
    read_from = since if oldest is None or oldest <= since.isoformat() else date.fromisoformat(oldest)
    return {"cik": cik, "read_from": read_from, "filings": filings}


def split_graphics(rows: list[dict[str, str]]) -> dict[str, Any]:
    """Les documents tels que publiés, les images comptées à part.

    Gel R45-0 : 2 006 lignes `GRAPHIC` sur 2 206 chez RIO, toutes décrites
    « GRAPHIC » — 194 Ko sur un an avec elles, 18 Ko sans (seuil C4 : 30 Ko).
    """
    if not rows:
        # Une page sans tableau lisible n'est pas un 6-K sans document.
        raise ValueError("page d'index sans tableau des documents")
    kept = [r for r in rows if r["type"].upper() != "GRAPHIC"]
    return {"documents": kept, "graphics": len(rows) - len(kept)}


def sec_documents(cik: int, accession_no: str) -> dict[str, Any]:
    """Le tableau des documents de la page d'index d'un dépôt, images comptées."""
    url = (f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession_no.replace('-', '')}/"
           f"{accession_no}-index.htm")
    return split_graphics(index_documents(sec_get(url).decode("utf-8", "replace")))


# --- périmètre ----------------------------------------------------------------


async def tracked_symbols(session_factory: Any) -> list[str]:
    """La watchlist et les positions ouvertes : le périmètre de R34-1a."""
    from scripts.refresh_presented_statements import tracked_symbols as tracked

    return await tracked(session_factory)


# --- écriture -----------------------------------------------------------------


async def _stored(session_factory: Any, symbol: str) -> tuple[dict[str, dict[str, Any]], date] | None:
    """Les 6-K en base pour le titre, par numéro d'accès, et le jour de lecture ; `None` s'il n'a jamais été lu."""
    async with session_factory() as session:
        row = await session.get(ForeignReportCheck, symbol)
        if row is None:
            return None
        reports = (await session.execute(
            select(ForeignReport).where(ForeignReport.symbol == symbol)
        )).scalars()
        return {r.accession_no: {"form": r.form, "filing_date": r.filing_date.isoformat(),
                                 "accession_no": r.accession_no,
                                 "primary_document": r.primary_document,
                                 "primary_doc_description": r.primary_doc_description,
                                 "documents": json.loads(r.documents), "graphics": r.graphics}
                for r in reports}, row.read_on


async def _touch(session_factory: Any, symbol: str, today: date, since: date) -> None:
    async with session_factory() as session:
        row = await session.get(ForeignReportCheck, symbol)
        row.checked_on = today
        row.window_start = since
        await session.commit()


async def persist(
    session_factory: Any,
    symbol: str,
    cik: int,
    reports: list[dict[str, Any]],
    *,
    today: date,
    read_on: date,
    since: date,
) -> None:
    """Remplace la ligne de contrôle et les 6-K du titre, en une transaction."""
    async with session_factory() as session:
        await session.execute(delete(ForeignReport).where(ForeignReport.symbol == symbol))
        await session.execute(delete(ForeignReportCheck).where(ForeignReportCheck.symbol == symbol))
        session.add(ForeignReportCheck(symbol=symbol, cik=cik, checked_on=today,
                                       read_on=read_on, window_start=since))
        for r in reports:
            session.add(ForeignReport(
                symbol=symbol, accession_no=r["accession_no"], form=r["form"],
                filing_date=date.fromisoformat(r["filing_date"]),
                primary_document=r["primary_document"],
                primary_doc_description=r["primary_doc_description"],
                documents=json.dumps(r["documents"], separators=(",", ":"), ensure_ascii=False),
                graphics=r["graphics"],
            ))
        await session.commit()


async def run(
    *,
    session_factory: Any,
    symbols: list[str],
    listing: Callable[[str, date], dict[str, Any]],
    documents: Callable[[int, str], dict[str, Any]],
    today: date,
    dry_run: bool,
    force: bool,
) -> int:
    """Une exécution complète. Les lectures SEC sont injectées."""
    try:
        return await _run(session_factory=session_factory, symbols=symbols, listing=listing,
                          documents=documents, today=today, dry_run=dry_run, force=force)
    except SQLAlchemyError as exc:
        # Le cas le plus probable est un schéma non encore déployé : les tables
        # naissent au `create_all` du démarrage de l'app.
        logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
        return EXIT_NO_DATABASE


async def _run(
    *,
    session_factory: Any,
    symbols: list[str],
    listing: Callable[[str, date], dict[str, Any]],
    documents: Callable[[int, str], dict[str, Any]],
    today: date,
    dry_run: bool,
    force: bool,
) -> int:
    since = window_start(today)
    failed: list[str] = []
    for symbol in symbols:
        try:
            idx = await asyncio.to_thread(listing, symbol, since)
        except NotAnSecFiler:
            _write(f"6-K {symbol} | PASSE | aucun CIK a la SEC")
            continue
        except Exception as exc:  # noqa: BLE001 - l'échec est nommé et compté
            _write(f"6-K {symbol} | ECHEC | index SEC : {type(exc).__name__}")
            failed.append(symbol)
            continue
        cik, read_from = idx["cik"], idx["read_from"]
        listed = sorted(f["accession_no"] for f in idx["filings"])

        stored = await _stored(session_factory, symbol) if session_factory and not force else None
        if stored is not None and sorted(stored[0]) == listed:
            if not dry_run:
                await _touch(session_factory, symbol, today, read_from)
            _write(f"6-K {symbol} | INCHANGE | {len(listed)} 6-K")
            continue

        # Seuls les numéros d'accès jamais lus coûtent une page d'index : un 6-K
        # qui sort de la fenêtre glissante ne fait rien relire.
        known, read_on = stored if stored is not None else ({}, today)
        reports: list[dict[str, Any]] = []
        try:
            for item in sorted(idx["filings"], key=lambda f: (f["filing_date"], f["accession_no"]), reverse=True):
                if item["accession_no"] in known:
                    reports.append(known[item["accession_no"]])
                    continue
                read_on = today
                read = await asyncio.to_thread(documents, cik, item["accession_no"])
                reports.append(item | read)
        except Exception as exc:  # noqa: BLE001 - un 6-K manquant fausserait le compte
            _write(f"6-K {symbol} | ECHEC | page d'index : {type(exc).__name__}")
            failed.append(symbol)
            continue
        fresh = sum(1 for r in reports if r["accession_no"] not in known)
        line = f"6-K {symbol} | {len(reports)} 6-K | {fresh} pages d'index lues | depuis {read_from}"
        if dry_run:
            _write(line + " | DRY-RUN")
            continue
        await persist(session_factory, symbol, cik, reports, today=today, read_on=read_on, since=read_from)
        _write(line)

    _write(f"6-K | {len(symbols)} titres | {len(failed)} en echec"
           + (f" : {', '.join(failed)}" if failed else ""))
    return EXIT_FAILED if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Relit les 6-K des titres suivis et le tableau des documents de chacun."
    )
    parser.add_argument("--symbols", help="liste séparée par des virgules ; défaut : titres suivis")
    parser.add_argument("--dry-run", action="store_true", help="lit, n'écrit rien")
    parser.add_argument("--force", action="store_true", help="relit les pages d'index même si l'index n'a pas changé")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    install_secret_redaction()

    if not _identity():
        logger.error("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien lu")
        return EXIT_CONFIG

    factory = db_module.AsyncSessionLocal
    if factory is None and not (args.dry_run and args.symbols):
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE

    async def _go() -> int:
        if args.symbols:
            symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
        else:
            try:
                symbols = await tracked_symbols(factory)
            except Exception as exc:  # noqa: BLE001
                logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
                return EXIT_NO_DATABASE
        return await run(
            session_factory=factory,
            symbols=symbols,
            listing=sec_list,
            documents=sec_documents,
            today=datetime.now(timezone.utc).date(),
            dry_run=args.dry_run,
            force=args.force,
        )

    return asyncio.run(_go())


if __name__ == "__main__":
    raise SystemExit(main())
