"""Les achats et ventes d'initiés de tout le marché US, gardés depuis les jeux SEC.

D299-2a. Sans IA, sans clé (contact SEC déclaré, comme `discovery_insiders`) :

    python -m scripts.refresh_insider_lines
    python -m scripts.refresh_insider_lines --dry-run
    python -m scripts.refresh_insider_lines --from-dir mesures --dry-run

Planifié par `scheduled_refresh --job insider_lines` (cron `30 5 * * 0`).

**Pourquoi** : le signal d'initiés lit au plus 50 Form 4 en direct, et une
fenêtre de 730 jours en compte jusqu'à 163 (D299-0) ; les « Insider
Transactions Data Sets » trimestriels portent les achats hors de portée, tous
(D299-1, 57 sur 57, prix au centime). Ce script garde la matière ; la route
la lira au lot suivant (D299-2b).

**Ce qui est gardé** : chaque ligne `NONDERIV_TRANS` au code `P` ou `S`, de
tous les émetteurs et de tous les types de dépôt (4, 4/A, 5), sur les neuf
derniers trimestres civils — la fenêtre de 730 jours en touche neuf, le
trimestre en cours compris, qui n'est pas encore publié. Avec, par ligne, ce
que `form345_declaration` demande pour rejouer les filtres de la route :
déclarants, détention, nature, notes. **Rien n'est filtré à l'écriture** :
une quantité nulle ou un achat de plan est écarté à la lecture, compté, comme
dans la route.

Garanties :
- un jeu lu se remplace ENTIER, dans une transaction (un trimestre que la SEC
  reconstruit, comme le 2025-07-21, ne laisse aucune ligne périmée) ;
- un jeu en 404 aux deux adresses n'est pas touché (le trimestre en cours,
  ou un retard de publication) ;
- un jeu sorti de la fenêtre est effacé ;
- toute autre panne de lecture arrête le passage, rien d'écrit pour ce jeu.

Codes de sortie : 0 fait ; 2 base absente, ou aucun jeu publié, ou panne SEC.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import logging
import sys
import time
import zipfile
from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db.database import engine
from app.db.models import InsiderForm345Line
from app.log_redaction import install_secret_redaction
from app.services import discovery_metrics as dm
from scripts.refresh_discovery_metrics import (
    IngestionError,
    calendar_quarters,
    fetch_form345,
)

logger = logging.getLogger("refresh_insider_lines")

EXIT_OK = 0
EXIT_FAILED = 2

# Neuf trimestres civils : 730 jours en arrière depuis n'importe quel jour
# touchent huit trimestres pleins et le début d'un neuvième (le 2026-12-29,
# de 2024q4 à 2026q4), dont le plus récent n'est pas encore publié.
WINDOW_QUARTERS = 9

# Les codes que la route sert (`market_trades` d'edgartools : achats et
# ventes au marché). `F` (retenue fiscale) n'en est pas.
KEPT_CODES = frozenset({"P", "S"})

# 21 colonnes : 1 000 lignes restent sous le plafond de 32 767 paramètres
# d'asyncpg.
CHUNK = 1_000


def _tsv(zf: zipfile.ZipFile, name: str) -> Iterable[dict[str, str]]:
    with zf.open(name) as handle:
        yield from csv.DictReader(
            io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
        )


def _number(raw: Any) -> float | None:
    """Nombre du jeu, ou `None` : une case vide n'est pas un zéro."""
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if value == value else None  # NaN


def _plan_flag(raw: Any) -> bool | None:
    """`AFF10B5ONE` : « 1 »/« true », « 0 »/« false », vide = non déclaré."""
    text = str(raw or "").strip().lower()
    if text in ("1", "true"):
        return True
    if text in ("0", "false"):
        return False
    return None


def _note_ids(row: dict[str, str], holding: bool) -> list[str]:
    """Les notes que la ligne appelle ; `holding=False` écarte celles de la détention."""
    return sorted(
        {
            i.strip()
            for column, value in row.items()
            if column.endswith("_FN")
            and value
            and (holding or column not in dm.HOLDING_NOTE_COLUMNS)
            for i in str(value).split(",")
            if i.strip()
        }
    )


def read_lines(payload: bytes, dataset: str, today: date) -> list[dict[str, Any]]:
    """Les lignes P/S d'un jeu Form 345, prêtes à écrire. Aucune n'est écartée."""
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        submissions = {row["ACCESSION_NUMBER"]: row for row in _tsv(zf, "SUBMISSION.tsv")}
        owner_ciks: dict[str, list[str]] = {}
        owner_names: dict[str, list[str]] = {}
        for row in _tsv(zf, "REPORTINGOWNER.tsv"):
            accession = row["ACCESSION_NUMBER"]
            owner_ciks.setdefault(accession, []).append(str(row.get("RPTOWNERCIK") or "").strip())
            owner_names.setdefault(accession, []).append(str(row.get("RPTOWNERNAME") or "").strip())
        trades = [
            row
            for row in _tsv(zf, "NONDERIV_TRANS.tsv")
            if (row.get("TRANS_CODE") or "").strip() in KEPT_CODES
        ]
        wanted = {row["ACCESSION_NUMBER"] for row in trades}
        notes: dict[tuple[str, str], str] = {}
        if "FOOTNOTES.tsv" in zf.namelist():
            for row in _tsv(zf, "FOOTNOTES.tsv"):
                if row["ACCESSION_NUMBER"] in wanted:
                    notes[(row["ACCESSION_NUMBER"], (row.get("FOOTNOTE_ID") or "").strip())] = (
                        row.get("FOOTNOTE_TXT") or ""
                    )

    out: list[dict[str, Any]] = []
    for row in trades:
        accession = row["ACCESSION_NUMBER"]
        submission = submissions.get(accession) or {}
        cik = str(submission.get("ISSUERCIK") or "").strip()
        out.append(
            {
                "dataset": dataset,
                "accession_number": accession,
                "line_key": (row.get("NONDERIV_TRANS_SK") or "").strip(),
                "document_type": (submission.get("DOCUMENT_TYPE") or "").strip() or None,
                "filing_date": dm.parse_dataset_date(submission.get("FILING_DATE")),
                "issuer_cik": int(cik) if cik.isdigit() else None,
                "issuer_symbol": dm.clean_issuer_symbol(submission.get("ISSUERTRADINGSYMBOL")),
                "filing_10b5_1_plan": _plan_flag(submission.get("AFF10B5ONE")),
                "owner_ciks": json.dumps(owner_ciks.get(accession, []), ensure_ascii=False),
                "owner_names": json.dumps(owner_names.get(accession, []), ensure_ascii=False),
                "security_title": (row.get("SECURITY_TITLE") or "").strip() or None,
                "trans_date": dm.parse_dataset_date(row.get("TRANS_DATE")),
                "trans_code": (row.get("TRANS_CODE") or "").strip(),
                "acquired_disposed": (row.get("TRANS_ACQUIRED_DISP_CD") or "").strip() or None,
                "shares": _number(row.get("TRANS_SHARES")),
                "price": _number(row.get("TRANS_PRICEPERSHARE")),
                "direct_indirect": (row.get("DIRECT_INDIRECT_OWNERSHIP") or "").strip() or None,
                "nature_of_ownership": (row.get("NATURE_OF_OWNERSHIP") or "").strip() or None,
                "notes": json.dumps(
                    [notes.get((accession, i), "") for i in _note_ids(row, holding=True)],
                    ensure_ascii=False,
                ),
                "trade_notes": json.dumps(
                    [notes.get((accession, i), "") for i in _note_ids(row, holding=False)],
                    ensure_ascii=False,
                ),
                "snapshot_date": today,
            }
        )
    return out


async def replace_dataset(
    dataset: str, rows: list[dict[str, Any]], session_factory: Any = None
) -> None:
    """Efface le jeu et réécrit ses lignes, dans UNE transaction."""
    from sqlalchemy import delete, insert

    if session_factory is None:
        from app.db.database import AsyncSessionLocal as session_factory
    if session_factory is None:
        raise IngestionError("DATABASE_URL absente")
    table = InsiderForm345Line.__table__
    async with session_factory() as session:
        async with session.begin():
            await session.execute(delete(table).where(table.c.dataset == dataset))
            for start in range(0, len(rows), CHUNK):
                await session.execute(insert(table), rows[start : start + CHUNK])


async def drop_outside(window: list[str], session_factory: Any = None) -> int:
    """Efface les jeux sortis de la fenêtre ; rend le nombre de lignes effacées."""
    from sqlalchemy import delete

    if session_factory is None:
        from app.db.database import AsyncSessionLocal as session_factory
    if session_factory is None:
        raise IngestionError("DATABASE_URL absente")
    table = InsiderForm345Line.__table__
    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(delete(table).where(table.c.dataset.not_in(window)))
            return result.rowcount or 0


async def _payload(quarter: str, from_dir: Path | None) -> bytes | None:
    if from_dir is not None:
        path = from_dir / f"form345-{quarter}.zip"
        return path.read_bytes() if path.exists() else None
    response = await fetch_form345(quarter)
    return None if response is None else response.content


async def run(
    *, today: date, dry_run: bool, from_dir: Path | None = None
) -> dict[str, Any]:
    if engine is None and not dry_run:
        raise IngestionError("DATABASE_URL absente")
    window = calendar_quarters(today, WINDOW_QUARTERS)
    report: dict[str, Any] = {"fenetre": window, "jeux": {}, "absents": [], "ecrit": not dry_run}
    for quarter in window:
        started = time.monotonic()
        payload = await _payload(quarter, from_dir)
        if payload is None:
            logger.info("jeu initiés %s : absent (non publié ?), rien touché", quarter)
            report["absents"].append(quarter)
            continue
        rows = read_lines(payload, quarter, today)
        if not dry_run:
            await replace_dataset(quarter, rows)
        report["jeux"][quarter] = {
            "poids_mo": round(len(payload) / 1e6, 1),
            "lignes": len(rows),
            "achats": sum(1 for r in rows if r["trans_code"] == "P"),
            "emetteurs": len({r["issuer_cik"] for r in rows}),
            "secondes": round(time.monotonic() - started, 1),
        }
    if not report["jeux"]:
        raise IngestionError(f"aucun jeu Form 345 publié sur {window[-1]}..{window[0]}")
    report["effacees_hors_fenetre"] = 0 if dry_run else await drop_outside(window)
    report["lignes"] = sum(j["lignes"] for j in report["jeux"].values())
    return report


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", type=date.fromisoformat, default=None)
    parser.add_argument("--dry-run", action="store_true", help="n'écrit rien")
    parser.add_argument(
        "--from-dir",
        type=Path,
        default=None,
        help="lit `form345-<trimestre>.zip` sur disque au lieu de la SEC (mesure)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    install_secret_redaction()
    try:
        report = asyncio.run(
            run(
                today=args.date or datetime.now(UTC).date(),
                dry_run=args.dry_run,
                from_dir=args.from_dir,
            )
        )
    except IngestionError as exc:
        logger.error("ÉCHEC : %s", exc)
        return EXIT_FAILED
    logger.info("COMPTEURS insider_lines %s", json.dumps(report, ensure_ascii=True))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
