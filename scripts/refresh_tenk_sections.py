"""Relit les deux derniers 10-K des titres suivis et range le volume de leurs sections (R47-1a).

Planifié (`tenk_sections` dans `app/services/scheduled_refresh.py`) et
lançable à la main :

    python -m scripts.refresh_tenk_sections                 # titres suivis
    python -m scripts.refresh_tenk_sections --symbols EOG   # un titre
    python -m scripts.refresh_tenk_sections --dry-run       # n'écrit rien
    python -m scripts.refresh_tenk_sections --force         # relit les 10-K déjà lus

Périmètre : la watchlist et les positions ouvertes, comme R34-1a. Un titre qui
ne dépose pas à la SEC (AIXA.DE) est nommé et passé, ce n'est pas un échec :
il n'a pas de ligne. Un émetteur à 20-F (RIO, NVO) a une ligne et aucun
10-K : c'est un zéro lu.

Lu : les DEUX derniers 10-K, sans 10-K/A (R47-0 §1), item par item
(`TenK["Item 1A"]`), puis rangés par `app/services/tenk_sections.py`. Aucun
texte n'est gardé.

**Un 10-K déposé ne change plus** : seul un numéro d'accès jamais lu, ou
illisible la fois d'avant, coûte une lecture (6,35 à 7,37 s en médiane).

**Un 10-K illisible est une ligne nommée** (numéro d'accès, cause) : il est
relu une fois sur-le-champ, puis au passage suivant, et ne fait tomber ni le
titre ni le job. Un index illisible laisse les lignes d'avant du titre, son
âge monte et le job sort en 1.

Codes de sortie : 0 fait, 1 au moins un titre en échec, 2 ni `EDGAR_IDENTITY`
ni `SEC_EDGAR_USER_AGENT` (la SEC refuse un client sans contact déclaré),
3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
from datetime import date, datetime, timezone
from typing import Any, Callable

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import TenKSection, TenKSectionCheck
from app.log_redaction import install_secret_redaction
from app.services.tenk_sections import ITEMS, SUMMARY_PARAS, classify, paragraphs
from scripts.refresh_presented_statements import NotAnSecFiler, _identity, _write, tracked_symbols

logger = logging.getLogger("refresh_tenk_sections")

#: Les deux derniers : le couple N / N−1 que la route compare (R47-0 S2).
N_FILINGS = 2
#: R47-0b : PG illisible puis relu une minute après ; NUE 2025 illisible cinq
#: minutes de suite. Une relecture sur-le-champ, la suivante au passage d'après.
RETRY_PAUSE_SECONDS = 20
ERROR_CHARS = 300

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2
EXIT_NO_DATABASE = 3

__all__ = ["NotAnSecFiler", "run", "sec_list", "sec_read"]


# --- lecture SEC (edgartools), injectée dans `run` pour que les tests la jouent --

_FILINGS: dict[str, Any] = {}


def _iso(v: Any) -> str | None:
    s = str(v or "")[:10]
    return s or None


def sec_list(symbol: str) -> dict[str, Any]:
    """Le CIK, le nombre de 10-K déposés et les deux derniers : une lecture d'index."""
    from edgar import Company

    from app.services.edgar import _is_company_not_found

    try:
        company = Company(symbol)
        filings = company.get_filings(form="10-K", amendments=False)
    except Exception as exc:
        if _is_company_not_found(exc):
            raise NotAnSecFiler(symbol) from exc
        raise
    picked = [filings[i] for i in range(min(N_FILINGS, len(filings)))] if filings else []
    out = []
    for f in picked:
        _FILINGS[f.accession_no] = f
        out.append({"accession_no": f.accession_no, "filing_date": _iso(f.filing_date),
                    "period_of_report": _iso(getattr(f, "period_of_report", None)),
                    "primary_document": getattr(f, "primary_document", None) or None})
    return {"cik": int(company.cik), "tenk_count": len(filings) if filings else 0, "filings": out}


def _item_chars(tk: Any, item: str) -> tuple[int | None, str | None]:
    """La longueur de l'item, et son texte s'il en faut les paragraphes."""
    try:
        text = tk[f"Item {item}"]
    except Exception:  # noqa: BLE001 - edgartools lève ou rend None selon l'item : les deux sont « non trouvé »
        return None, None
    if not text or not text.strip():
        return None, None
    return len(text), text


def sec_read(accession_no: str) -> dict[str, Any]:
    """Les longueurs des items 1, 1A, 1C, 7, 7A et les débuts de l'Item 1A."""
    from edgar.company_reports import TenK

    filing = _FILINGS[accession_no]
    t0 = time.perf_counter()
    filing.html()  # lève quand edgartools ne trouve pas le document (R47-0b)
    tk = TenK(filing)
    chars: dict[str, int | None] = {}
    heads: list[str] = []
    for item in ITEMS:
        chars[item], text = _item_chars(tk, item)
        if item == "1A" and text:
            heads = paragraphs(text)[:SUMMARY_PARAS]
    return {"chars": chars, "heads_1a": heads, "seconds": round(time.perf_counter() - t0, 3)}


# --- écriture -----------------------------------------------------------------


async def _stored(session_factory: Any, symbol: str) -> dict[str, TenKSection] | None:
    """Les 10-K en base pour le titre, par numéro d'accès ; `None` s'il n'a jamais été lu."""
    async with session_factory() as session:
        if await session.get(TenKSectionCheck, symbol) is None:
            return None
        rows = (await session.execute(select(TenKSection).where(TenKSection.symbol == symbol))).scalars()
        return {r.accession_no: r for r in rows}


async def _touch(session_factory: Any, symbol: str, today: date, tenk_count: int) -> None:
    async with session_factory() as session:
        row = await session.get(TenKSectionCheck, symbol)
        row.checked_on = today
        row.tenk_count = tenk_count
        await session.commit()


def _row_values(row: TenKSection) -> dict[str, Any]:
    return {c: getattr(row, c) for c in ("accession_no", "filing_date", "period_of_report",
                                         "primary_document", "read_on", "read_seconds",
                                         "items", "error")}


def _fresh_values(item: dict[str, Any], read: dict[str, Any] | None, error: str | None,
                  today: date) -> dict[str, Any]:
    return {
        "accession_no": item["accession_no"],
        "filing_date": date.fromisoformat(item["filing_date"]),
        "period_of_report": date.fromisoformat(item["period_of_report"]) if item.get("period_of_report") else None,
        "primary_document": item.get("primary_document"),
        "read_on": today,
        "read_seconds": read.get("seconds") if read else None,
        "items": json.dumps(classify(read["chars"], read["heads_1a"]), separators=(",", ":"))
        if read else None,
        "error": error,
    }


async def persist(session_factory: Any, symbol: str, cik: int, tenk_count: int,
                  rows: list[dict[str, Any]], *, today: date) -> None:
    """Remplace la ligne de contrôle et les 10-K du titre, en une transaction."""
    async with session_factory() as session:
        await session.execute(delete(TenKSection).where(TenKSection.symbol == symbol))
        await session.execute(delete(TenKSectionCheck).where(TenKSectionCheck.symbol == symbol))
        session.add(TenKSectionCheck(symbol=symbol, cik=cik, checked_on=today, tenk_count=tenk_count))
        for values in rows:
            session.add(TenKSection(symbol=symbol, **values))
        await session.commit()


async def _read_once_more(read: Callable[[str], dict[str, Any]], accession_no: str,
                          pause: float) -> tuple[dict[str, Any] | None, str | None]:
    """Le 10-K lu, ou la cause après une relecture."""
    for attempt in (1, 2):
        try:
            return await asyncio.to_thread(read, accession_no), None
        except Exception as exc:  # noqa: BLE001 - nommé, gardé, relu au passage suivant
            error = f"{type(exc).__name__}: {exc}"[:ERROR_CHARS]
            if attempt == 1 and pause:
                await asyncio.sleep(pause)
    return None, error


async def run(
    *,
    session_factory: Any,
    symbols: list[str],
    listing: Callable[[str], dict[str, Any]],
    read: Callable[[str], dict[str, Any]],
    today: date,
    dry_run: bool,
    force: bool,
    retry_pause: float = RETRY_PAUSE_SECONDS,
) -> int:
    """Une exécution complète. Les lectures SEC sont injectées."""
    try:
        return await _run(session_factory=session_factory, symbols=symbols, listing=listing,
                          read=read, today=today, dry_run=dry_run, force=force,
                          retry_pause=retry_pause)
    except SQLAlchemyError as exc:
        # Le cas le plus probable est un schéma non encore déployé : les tables
        # naissent au `create_all` du démarrage de l'app.
        logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
        return EXIT_NO_DATABASE


async def _run(
    *,
    session_factory: Any,
    symbols: list[str],
    listing: Callable[[str], dict[str, Any]],
    read: Callable[[str], dict[str, Any]],
    today: date,
    dry_run: bool,
    force: bool,
    retry_pause: float,
) -> int:
    failed: list[str] = []
    for symbol in symbols:
        try:
            idx = await asyncio.to_thread(listing, symbol)
        except NotAnSecFiler:
            _write(f"10-K {symbol} | PASSE | aucun CIK a la SEC")
            continue
        except Exception as exc:  # noqa: BLE001 - l'échec est nommé et compté
            _write(f"10-K {symbol} | ECHEC | index SEC : {type(exc).__name__}")
            failed.append(symbol)
            continue
        listed = [f["accession_no"] for f in idx["filings"]]

        stored = await _stored(session_factory, symbol) if session_factory else None
        known = {a: r for a, r in (stored or {}).items() if r.error is None and not force}
        if stored is not None and sorted(stored) == sorted(listed) and all(a in known for a in listed):
            if not dry_run:
                await _touch(session_factory, symbol, today, idx["tenk_count"])
            _write(f"10-K {symbol} | INCHANGE | {len(listed)} 10-K lus sur {idx['tenk_count']}")
            continue

        rows: list[dict[str, Any]] = []
        notes: list[str] = []
        for item in idx["filings"]:
            acc = item["accession_no"]
            if acc in known:
                rows.append(_row_values(known[acc]))
                continue
            got, error = await _read_once_more(read, acc, retry_pause)
            if got is None and acc in (stored or {}) and stored[acc].error is None:
                # --force sur un 10-K déjà lu : l'échec ne remplace pas la lecture d'avant.
                rows.append(_row_values(stored[acc]))
                notes.append(f"{acc} illisible, lecture d'avant gardee")
                continue
            values = _fresh_values(item, got, error, today)
            rows.append(values)
            if got is None:
                notes.append(f"{acc} ILLISIBLE ({error.split(':')[0]})")
            else:
                refused = sorted({c["cause"] for c in json.loads(values["items"]).values()} - {None})
                notes.append(f"{acc} lu {got['seconds']:.1f} s" + (f" [{', '.join(refused)}]" if refused else ""))
        line = (f"10-K {symbol} | {len(rows)} 10-K lus sur {idx['tenk_count']} | "
                + ("; ".join(notes) if notes else "aucun 10-K"))
        if dry_run:
            _write(line + " | DRY-RUN")
            continue
        await persist(session_factory, symbol, idx["cik"], idx["tenk_count"], rows, today=today)
        _write(line)

    _write(f"10-K | {len(symbols)} titres | {len(failed)} en echec"
           + (f" : {', '.join(failed)}" if failed else ""))
    return EXIT_FAILED if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Relit les deux derniers 10-K des titres suivis et range le volume de leurs sections."
    )
    parser.add_argument("--symbols", help="liste séparée par des virgules ; défaut : titres suivis")
    parser.add_argument("--dry-run", action="store_true", help="lit et range, n'écrit rien")
    parser.add_argument("--force", action="store_true", help="relit les 10-K déjà lus")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    install_secret_redaction()

    identity = _identity()
    if not identity:
        logger.error("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien lu")
        return EXIT_CONFIG
    # edgartools journalise en INFO le contact déclaré, en clair (R34-1a).
    logging.getLogger("edgar").setLevel(logging.WARNING)
    from edgar import set_identity

    set_identity(identity)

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
            read=sec_read,
            today=datetime.now(timezone.utc).date(),
            dry_run=args.dry_run,
            force=args.force,
        )

    return asyncio.run(_go())


if __name__ == "__main__":
    raise SystemExit(main())
