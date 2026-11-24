"""Range le chiffre d'affaires par segment et par zone des titres suivis et l'écrit (R35-1a).

Planifié (`revenue_segments` dans `app/services/scheduled_refresh.py`) et
lançable à la main :

    python -m scripts.refresh_revenue_segments                 # titres suivis
    python -m scripts.refresh_revenue_segments --symbols NVO   # un titre
    python -m scripts.refresh_revenue_segments --dry-run       # n'écrit rien
    python -m scripts.refresh_revenue_segments --force         # relit tout

Périmètre : la watchlist et les positions ouvertes du portefeuille, comme
`presented_statements`. Un titre qui ne dépose pas à la SEC (AIXA.DE) est
nommé et passé, ce n'est pas un échec.

Lu : le DERNIER dépôt annuel (10-K, 20-F ou 40-F, sans amendement) ; il porte
trois exercices sur 10 titres sur 13 (R35-0 C5), un seul dépôt suffit.

**Un titre dont le dernier dépôt annuel n'a pas changé n'est pas relu** : une
seule lecture de l'index de ses dépôts, puis `checked_on` avance.

**Un titre que la SEC ne sert pas garde sa ligne d'avant**, `checked_on`
compris : son âge monte, et le job sort en 1. Les autres titres sont écrits.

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

from sqlalchemy.exc import SQLAlchemyError

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import RevenueSegments
from app.log_redaction import install_secret_redaction
from app.services.revenue_segments import REVENUE_CONCEPTS, assemble
from scripts.refresh_presented_statements import (
    NotAnSecFiler,
    _annual_filings,
    _identity,
    _write,
    sec_latest,
    tracked_symbols,
)

logger = logging.getLogger("refresh_revenue_segments")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2
EXIT_NO_DATABASE = 3

__all__ = ["NotAnSecFiler", "run", "sec_latest", "sec_read"]


def _qname(raw: str) -> str:
    """`us-gaap_Revenues` -> `us-gaap:Revenues` ; un nom déjà qualifié passe."""
    return raw if ":" in raw else raw.replace("_", ":", 1)


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


# --- lecture SEC (edgartools), injectée dans `run` pour que les tests la jouent --


def sec_read(symbol: str) -> dict[str, Any]:
    """Le dernier dépôt annuel et ses faits de chiffre d'affaires, dans la forme
    du gel de R35-0b (`scripts/measure_segments_croises.py`)."""
    from edgar.xbrl import XBRL

    filing = _annual_filings(symbol)[0]
    row: dict[str, Any] = {
        "form": filing.form,
        "filing_date": str(filing.filing_date),
        "accession_no": filing.accession_no,
    }
    t0 = time.perf_counter()
    xbrl = XBRL.from_filing(filing)
    row["seconds"] = round(time.perf_counter() - t0, 3)
    if xbrl is None:
        raise ValueError("dépôt sans XBRL")
    row["period_of_report"] = str(xbrl.period_of_report) if xbrl.period_of_report else None
    facts = []
    for f in xbrl.facts.get_facts():
        concept = _qname(str(f.get("concept", "")))
        if concept not in REVENUE_CONCEPTS or f.get("period_type") != "duration":
            continue
        dims = {_qname(k[4:]): v for k, v in f.items() if k.startswith("dim_")}
        if not dims:
            continue  # le consolidé n'est pas un découpage
        label = f.get("dimension_member_label") if len(dims) == 1 else None
        member = next(iter(dims.values())) if len(dims) == 1 else None
        facts.append({
            "concept": concept,
            "start": str(f.get("period_start")),
            "end": str(f.get("period_end")),
            "value": _num(f.get("numeric_value")),
            "currency": f.get("currency"),
            "dims": dims,
            "member_label": label if label and label != member else None,
            "full_label": f.get("full_dimension_label") or None,
        })
    row["facts"] = facts
    return row


# --- écriture -----------------------------------------------------------------


async def _existing(session_factory: Any, symbol: str) -> str | None:
    async with session_factory() as session:
        row = await session.get(RevenueSegments, symbol)
        return row.accession_no if row is not None else None


async def _touch(session_factory: Any, symbol: str, today: date) -> None:
    async with session_factory() as session:
        row = await session.get(RevenueSegments, symbol)
        row.checked_on = today
        await session.commit()


def _date(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


async def persist(
    session_factory: Any,
    symbol: str,
    data: dict[str, Any],
    segments: dict[str, Any],
    *,
    today: date,
    now: datetime,
) -> str:
    """Écrit le découpage du titre, en place s'il existe déjà. Rend `insert` ou `update`."""
    values = {
        "checked_on": today,
        "computed_on": today,
        "computed_at": now,
        "form": data["form"],
        "accession_no": data["accession_no"],
        "filing_date": _date(data["filing_date"]),
        "period_of_report": _date(data.get("period_of_report")),
        "covered": segments["covered"],
        "read_seconds": data.get("seconds"),
        "segments": json.dumps(
            {"axes": segments["axes"], "fiscal_years": segments["fiscal_years"]},
            separators=(",", ":"), ensure_ascii=False,
        ),
    }
    async with session_factory() as session:
        row = await session.get(RevenueSegments, symbol)
        if row is None:
            session.add(RevenueSegments(symbol=symbol, **values))
            outcome = "insert"
        else:
            for key, value in values.items():
                setattr(row, key, value)
            outcome = "update"
        await session.commit()
    return outcome


async def run(
    *,
    session_factory: Any,
    symbols: list[str],
    latest: Callable[[str], str],
    read: Callable[[str], dict[str, Any]],
    today: date,
    dry_run: bool,
    force: bool,
    now: datetime | None = None,
) -> int:
    """Une exécution complète. Les lectures SEC sont injectées."""
    try:
        return await _run(
            session_factory=session_factory, symbols=symbols, latest=latest, read=read,
            today=today, dry_run=dry_run, force=force, now=now or datetime.now(timezone.utc),
        )
    except SQLAlchemyError as exc:
        # Le cas le plus probable est un schéma non encore déployé : la table
        # naît au `create_all` du démarrage de l'app.
        logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
        return EXIT_NO_DATABASE


async def _run(
    *,
    session_factory: Any,
    symbols: list[str],
    latest: Callable[[str], str],
    read: Callable[[str], dict[str, Any]],
    today: date,
    dry_run: bool,
    force: bool,
    now: datetime,
) -> int:
    failed: list[str] = []
    for symbol in symbols:
        try:
            accession = await asyncio.to_thread(latest, symbol)
        except NotAnSecFiler:
            _write(f"SEGMENTS {symbol} | PASSE | aucun dépôt annuel 10-K, 20-F ou 40-F à la SEC")
            continue
        except Exception as exc:  # noqa: BLE001 - l'échec est nommé et compté
            _write(f"SEGMENTS {symbol} | ECHEC | index SEC : {type(exc).__name__}")
            failed.append(symbol)
            continue

        known = await _existing(session_factory, symbol) if session_factory else None
        if known == accession and not force:
            if not dry_run:
                await _touch(session_factory, symbol, today)
            _write(f"SEGMENTS {symbol} | INCHANGE | dernier dépôt {accession}")
            continue

        try:
            data = await asyncio.to_thread(read, symbol)
        except Exception as exc:  # noqa: BLE001
            _write(f"SEGMENTS {symbol} | ECHEC | lecture : {type(exc).__name__}")
            failed.append(symbol)
            continue
        segments = assemble(data)
        n_facts = sum(len(y["facts"]) for y in segments["fiscal_years"])
        line = (
            f"SEGMENTS {symbol} | {data['form']} {data['accession_no']} | "
            f"{'decoupe' if segments['covered'] else 'NON DECOUPE'} | "
            f"{len(segments['fiscal_years'])} exercices, {n_facts} faits | {data.get('seconds') or 0:.1f} s"
        )
        if dry_run:
            _write(line + " | DRY-RUN")
            continue
        outcome = await persist(session_factory, symbol, data, segments, today=today, now=now)
        _write(line + f" | {outcome}")

    _write(f"SEGMENTS | {len(symbols)} titres | {len(failed)} en échec" + (f" : {', '.join(failed)}" if failed else ""))
    return EXIT_FAILED if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Range le chiffre d'affaires par segment et par zone des titres suivis et l'écrit."
    )
    parser.add_argument("--symbols", help="liste séparée par des virgules ; défaut : titres suivis")
    parser.add_argument("--dry-run", action="store_true", help="lit et range, n'écrit rien")
    parser.add_argument("--force", action="store_true", help="relit même un dépôt inchangé")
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
            latest=sec_latest,
            read=sec_read,
            today=datetime.now(timezone.utc).date(),
            dry_run=args.dry_run,
            force=args.force,
        )

    return asyncio.run(_go())


if __name__ == "__main__":
    raise SystemExit(main())
