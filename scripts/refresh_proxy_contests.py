"""Relit les courses aux procurations qui visent les titres suivis et les écrit (R42-1b).

Planifié (`proxy_contests` dans `app/services/scheduled_refresh.py`) et
lançable à la main :

    python -m scripts.refresh_proxy_contests                 # titres suivis
    python -m scripts.refresh_proxy_contests --symbols DIS   # un titre
    python -m scripts.refresh_proxy_contests --dry-run       # n'écrit rien
    python -m scripts.refresh_proxy_contests --force         # relit les en-têtes

Périmètre : la watchlist et les positions ouvertes, comme R34-1a. Un titre qui
ne dépose pas à la SEC (AIXA.DE) est nommé et passé, ce n'est pas un échec :
il n'a pas de ligne, donc pas de zéro.

Pour chaque titre : l'index de ses formulaires de contestation sur trois ans
(une lecture), puis l'en-tête de chacun pour savoir QUI il vise (R42-0 §5.1-2 :
l'index d'un émetteur liste aussi ce qu'il dépose sur d'autres sociétés). C'est
la lecture des en-têtes qui coûte (84 s pour les 122 dépôts de DIS) : **seul
un numéro d'accès jamais lu coûte un en-tête** ; un titre dont l'index n'a pas
changé n'en relit aucun, seul `checked_on` avance.

**Un titre se remplace entier, en une transaction** : sa ligne de contrôle et
ses dépôts. Un index ou un en-tête illisible laisse ses lignes d'avant, son
âge monte, et le job sort en 1. Les autres titres sont écrits.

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
import sys
from datetime import date, datetime, timezone
from typing import Any, Callable

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import ProxyContestCheck, ProxyContestFiling
from app.log_redaction import install_secret_redaction

logger = logging.getLogger("refresh_proxy_contests")

#: Les formulaires de contestation, amendements compris : la liste de R42-0 (§2).
CONTEST_FORMS = ("DEFC14A", "DEFC14C", "PREC14A", "PREC14C", "DFAN14A",
                 "DEFN14A", "PREN14A", "DFRN14A", "PRRN14A")
#: Trois ans glissants : la fenêtre de R42-0, qui a vu la saison 2024 de DIS
#: et la saison 2025 de PSX.
WINDOW_YEARS = 3

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2
EXIT_NO_DATABASE = 3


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
    try:
        return today.replace(year=today.year - WINDOW_YEARS)
    except ValueError:  # un 29 février
        return today.replace(year=today.year - WINDOW_YEARS, day=28)


def _cik(v: Any) -> int | None:
    """`0001534701` (en-tête) et `1534701` (Company) sont le même CIK (R42-0 §5.1-1)."""
    try:
        return int(str(v))
    except (TypeError, ValueError):
        return None


def about_issuer(filers: list[dict[str, Any]], subject_ciks: list[Any], cik: int) -> bool:
    """Le dépôt vise l'émetteur : sa société visée, ou à défaut son seul déposant."""
    subjects = {_cik(x) for x in subject_ciks} - {None}
    if subjects:
        return cik in subjects
    return {f["cik"] for f in filers} == {cik}


# --- lecture SEC (edgartools), injectée dans `run` pour que les tests la jouent --


def sec_list(symbol: str, since: date) -> dict[str, Any]:
    """Le CIK du titre et ses formulaires de contestation depuis `since` : une lecture d'index."""
    from edgar import Company

    from app.services.edgar import _is_company_not_found

    try:
        company = Company(symbol)
        filings = company.get_filings(form=list(CONTEST_FORMS), amendments=True,
                                      filing_date=f"{since.isoformat()}:")
    except Exception as exc:
        if _is_company_not_found(exc):
            raise NotAnSecFiler(symbol) from exc
        raise
    return {
        "cik": int(company.cik),
        "filings": [{"form": f.form, "filing_date": str(f.filing_date),
                     "accession_no": f.accession_no, "_filing": f}
                    for f in (list(filings) if filings is not None else [])],
    }


def sec_header(item: dict[str, Any]) -> dict[str, Any]:
    """Les déposants et les sociétés visées, tels que l'en-tête du dépôt les écrit."""
    header = item["_filing"].header
    return {
        "filers": [{"cik": _cik(p.company_information.cik), "name": p.company_information.name or None}
                   for p in header.filers or []],
        "subject_ciks": [p.company_information.cik for p in header.subject_companies or []],
    }


# --- périmètre ----------------------------------------------------------------


async def tracked_symbols(session_factory: Any) -> list[str]:
    """La watchlist et les positions ouvertes : le périmètre de R34-1a."""
    from scripts.refresh_presented_statements import tracked_symbols as tracked

    return await tracked(session_factory)


# --- écriture -----------------------------------------------------------------


async def _stored(session_factory: Any, symbol: str) -> tuple[list[str], dict[str, dict], date] | None:
    """Ce qui est en base pour le titre : l'index lu, ses dépôts retenus, le jour de lecture."""
    async with session_factory() as session:
        row = await session.get(ProxyContestCheck, symbol)
        if row is None:
            return None
        filings = (await session.execute(
            select(ProxyContestFiling).where(ProxyContestFiling.symbol == symbol)
        )).scalars()
        kept = {f.accession_no: {"form": f.form, "filing_date": f.filing_date.isoformat(),
                                 "accession_no": f.accession_no, "filers": json.loads(f.filers)}
                for f in filings}
        return json.loads(row.listed), kept, row.read_on


async def _touch(session_factory: Any, symbol: str, today: date) -> None:
    async with session_factory() as session:
        row = await session.get(ProxyContestCheck, symbol)
        row.checked_on = today
        await session.commit()


async def persist(
    session_factory: Any,
    symbol: str,
    cik: int,
    listed: list[str],
    kept: list[dict[str, Any]],
    *,
    today: date,
    read_on: date,
    since: date,
) -> None:
    """Remplace la ligne de contrôle et les dépôts du titre, en une transaction."""
    async with session_factory() as session:
        await session.execute(delete(ProxyContestFiling).where(ProxyContestFiling.symbol == symbol))
        await session.execute(delete(ProxyContestCheck).where(ProxyContestCheck.symbol == symbol))
        session.add(ProxyContestCheck(
            symbol=symbol, cik=cik, checked_on=today, read_on=read_on, window_start=since,
            listed=json.dumps(listed, separators=(",", ":")),
            about_other_company=len(listed) - len(kept),
        ))
        for k in kept:
            session.add(ProxyContestFiling(
                symbol=symbol, accession_no=k["accession_no"], form=k["form"],
                filing_date=date.fromisoformat(k["filing_date"]),
                filers=json.dumps(k["filers"], separators=(",", ":"), ensure_ascii=False),
                by_issuer={f["cik"] for f in k["filers"]} == {cik},
            ))
        await session.commit()


async def run(
    *,
    session_factory: Any,
    symbols: list[str],
    listing: Callable[[str, date], dict[str, Any]],
    header: Callable[[dict[str, Any]], dict[str, Any]],
    today: date,
    dry_run: bool,
    force: bool,
) -> int:
    """Une exécution complète. Les lectures SEC sont injectées."""
    try:
        return await _run(session_factory=session_factory, symbols=symbols, listing=listing,
                          header=header, today=today, dry_run=dry_run, force=force)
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
    header: Callable[[dict[str, Any]], dict[str, Any]],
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
            _write(f"COURSES {symbol} | PASSE | aucun CIK a la SEC")
            continue
        except Exception as exc:  # noqa: BLE001 - l'échec est nommé et compté
            _write(f"COURSES {symbol} | ECHEC | index SEC : {type(exc).__name__}")
            failed.append(symbol)
            continue
        cik = idx["cik"]
        listed = sorted(f["accession_no"] for f in idx["filings"])

        stored = await _stored(session_factory, symbol) if session_factory and not force else None
        if stored is not None and stored[0] == listed:
            if not dry_run:
                await _touch(session_factory, symbol, today)
            _write(f"COURSES {symbol} | INCHANGE | {len(listed)} formulaires listes")
            continue

        # Seuls les numéros d'accès jamais lus coûtent un en-tête. Un dépôt déjà
        # lu garde son classement : retenu s'il est en base, sinon il visait une
        # autre société. Sans ça, chaque semaine où le plus vieux dépôt de DIS
        # sort de la fenêtre glissante relirait ses 122 en-têtes (trouvé au test).
        known, known_kept, read_on = stored if stored is not None else ([], {}, today)
        known_set = set(known)
        kept: list[dict[str, Any]] = [known_kept[a] for a in listed if a in known_kept]
        fresh = [item for item in idx["filings"] if item["accession_no"] not in known_set]
        try:
            for item in fresh:
                read_on = today
                h = await asyncio.to_thread(header, item)
                if not h["filers"] or any(f["cik"] is None for f in h["filers"]):
                    raise ValueError("en-tete sans deposant lisible")
                if about_issuer(h["filers"], h["subject_ciks"], cik):
                    kept.append({k: item[k] for k in ("form", "filing_date", "accession_no")}
                                | {"filers": h["filers"]})
        except Exception as exc:  # noqa: BLE001 - un en-tête manquant fausserait le compte
            _write(f"COURSES {symbol} | ECHEC | en-tete : {type(exc).__name__}")
            failed.append(symbol)
            continue
        others = sum(1 for k in kept if {f["cik"] for f in k["filers"]} != {cik})
        line = (f"COURSES {symbol} | {len(listed)} listes | {len(kept)} visent l'emetteur "
                f"dont {others} d'un autre deposant")
        if dry_run:
            _write(line + " | DRY-RUN")
            continue
        await persist(session_factory, symbol, cik, listed, kept, today=today, read_on=read_on, since=since)
        _write(line)

    _write(f"COURSES | {len(symbols)} titres | {len(failed)} en echec"
           + (f" : {', '.join(failed)}" if failed else ""))
    return EXIT_FAILED if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Relit les courses aux procurations qui visent les titres suivis et les écrit."
    )
    parser.add_argument("--symbols", help="liste séparée par des virgules ; défaut : titres suivis")
    parser.add_argument("--dry-run", action="store_true", help="lit et classe, n'écrit rien")
    parser.add_argument("--force", action="store_true", help="relit les en-têtes même si l'index n'a pas changé")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    install_secret_redaction()

    identity = _identity()
    if not identity:
        logger.error("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien lu")
        return EXIT_CONFIG
    # edgartools journalise en INFO le contact déclaré, en clair (relevé à R34-1a).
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
            header=sec_header,
            today=datetime.now(timezone.utc).date(),
            dry_run=args.dry_run,
            force=args.force,
        )

    return asyncio.run(_go())


if __name__ == "__main__":
    raise SystemExit(main())
