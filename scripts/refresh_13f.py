"""Ingestion de la breadth institutionnelle 13F dans la table `thirteenf_breadth`.

Source : jeux de données structurés Form 13F de la SEC.
https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets

Pourquoi passer par ces ZIP plutôt que par l'API
------------------------------------------------
Un 13F est déposé PAR un gérant et liste SES positions. Pour savoir combien
d'institutions détiennent un titre, il faut inverser l'index — ce qu'aucune API
SEC ni edgartools ne propose. Parcourir les dépôts un par un coûterait ~8 900
requêtes par trimestre (~25 min à 6 req/s). Le jeu structuré donne exactement
la même information en **une requête**, et pour tous les titres à la fois.

    python -m scripts.refresh_13f                 # dernier trimestre publié
    python -m scripts.refresh_13f --year 2026 --quarter 1
    python -m scripts.refresh_13f --if-new        # rien si déjà ingéré (D151)

Jamais au démarrage de l'app.

Coût mesuré : ~10 s de téléchargement (2 × ~90 Mo) + ~14 s de scan CPU, pour
33 000 CUSIP et deux trimestres. À relancer une fois par trimestre, ~70 jours
après la clôture (cf. `DATASET_PUBLICATION_LAG_DAYS`).

Garanties :
- tout le trafic SEC passe par `SEC_LIMITER`, comme le reste de l'app ;
- les deux trimestres sont téléchargés et scannés AVANT toute écriture ;
- l'upsert est idempotent (relançable sans doublon) ;
- un titre sans trimestre précédent exploitable est écrit avec des NULL, jamais
  des 0 ;
- les compteurs de rejet sont loggés.
"""

from __future__ import annotations

import argparse
import asyncio
import calendar
import collections
import logging
import os
import sys
import tempfile
import time
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, Iterable

import httpx

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db.database import engine
from app.db.models import ThirteenFBreadth
from app.services.edgar import SEC_LIMITER
from app.services.thirteenf import (
    MIN_INVESTORS_FOR_SIGNAL,
    dataset_name,
    dataset_urls,
    latest_available_quarter,
    previous_quarter,
    pct_change,
    quarter_end,
    quarter_median_pct_change,
)
from scripts.scheduled_refresh import read_thirteenf_published_through

logger = logging.getLogger("refresh_13f")

HTTP_TIMEOUT = httpx.Timeout(300.0, connect=15.0)
UPSERT_BATCH = 1000

# Colonnes attendues dans les TSV. Une absence fait échouer le run AVANT toute
# écriture : le format SEC a déjà changé une fois (schéma de nommage 2024).
SUBMISSION_COLUMNS = {"ACCESSION_NUMBER", "SUBMISSIONTYPE", "PERIODOFREPORT", "CIK"}
INFOTABLE_COLUMNS = {"ACCESSION_NUMBER", "CUSIP"}

# Seuls les rapports de portefeuille portent des positions. Les 13F-NT sont des
# avis « mes positions sont déclarées par un autre gérant » : les compter
# gonflerait le nombre de détenteurs avec des déclarants sans holdings.
HOLDINGS_FORMS = ("13F-HR", "13F-HR/A")


class SchemaError(RuntimeError):
    """Le format d'un TSV SEC ne correspond plus à ce que le script attend."""


class DatasetUnavailable(RuntimeError):
    """Le jeu structuré du trimestre demandé n'est pas (encore) publié."""


# ---------------------------------------------------------------------------
# Téléchargement
# ---------------------------------------------------------------------------


def download_dataset(
    client: httpx.Client, year: int, quarter: int, target_dir: Path
) -> Path:
    """Télécharge le ZIP d'un trimestre.

    `DatasetUnavailable` sur 404 aux DEUX adresses seulement ; tout autre statut
    est une panne et remonte tel quel.
    """
    path = target_dir / f"{dataset_name(year, quarter)}.zip"
    started = time.monotonic()
    for url in dataset_urls(year, quarter):
        # Même budget SEC que le reste de l'app — un script n'a pas de passe-droit.
        SEC_LIMITER.acquire_sync()
        with client.stream("GET", url) as resp:
            if resp.status_code == 404:
                continue
            resp.raise_for_status()
            with path.open("wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=1 << 20):
                    fh.write(chunk)
        break
    else:
        raise DatasetUnavailable(
            f"{dataset_name(year, quarter)} : 404 aux deux adresses, pas encore publié"
        )

    size_mb = path.stat().st_size / 1048576
    logger.info(
        "%s téléchargé : %.1f Mo en %.1f s",
        path.name,
        size_mb,
        time.monotonic() - started,
    )
    return path


def _header_index(raw: bytes, required: set[str], filename: str) -> dict[str, int]:
    columns = raw.decode("utf-8", "replace").rstrip("\r\n").split("\t")
    index = {name: position for position, name in enumerate(columns)}
    missing = required - set(index)
    if missing:
        raise SchemaError(f"{filename} : colonnes manquantes {sorted(missing)}")
    return index


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------


def holders_by_ticker(
    zip_path: Path, period: date, cusip_to_ticker: dict[str, str]
) -> tuple[dict[str, set[str]], dict[str, set[str]], int, int]:
    """Compte les CIK distincts détenteurs, par ticker, pour `period`.

    L'agrégation se fait au niveau du TICKER, par union des ensembles de CIK sur
    tous ses CUSIP. Sommer les comptes par CUSIP double-compterait les
    institutions détenant plusieurs classes d'actions du même émetteur — XOM en
    a deux (`30231G102`, `30233Q108`).

    Retourne (ticker → CIK, ticker → CUSIP, lignes scannées, dépôts retenus).
    """
    period_sec = f"{period.day:02d}-{calendar.month_abbr[period.month].upper()}-{period.year}"
    archive = zipfile.ZipFile(zip_path)

    accession_to_cik: dict[str, str] = {}
    with archive.open("SUBMISSION.tsv") as handle:
        index = _header_index(handle.readline(), SUBMISSION_COLUMNS, "SUBMISSION.tsv")
        for line in handle:
            parts = line.decode("utf-8", "replace").rstrip("\r\n").split("\t")
            if len(parts) <= max(index.values()):
                continue
            if parts[index["PERIODOFREPORT"]] != period_sec:
                continue
            if parts[index["SUBMISSIONTYPE"]] not in HOLDINGS_FORMS:
                continue
            accession_to_cik[parts[index["ACCESSION_NUMBER"]]] = parts[index["CIK"]]

    holders: dict[str, set[str]] = collections.defaultdict(set)
    cusips: dict[str, set[str]] = collections.defaultdict(set)
    rows = 0
    with archive.open("INFOTABLE.tsv") as handle:
        index = _header_index(handle.readline(), INFOTABLE_COLUMNS, "INFOTABLE.tsv")
        acc_at, cusip_at = index["ACCESSION_NUMBER"], index["CUSIP"]
        needed = max(acc_at, cusip_at) + 1
        for line in handle:
            rows += 1
            parts = line.split(b"\t", needed)
            if len(parts) < needed:
                continue
            cik = accession_to_cik.get(parts[acc_at].decode())
            if cik is None:
                continue
            cusip = parts[cusip_at].decode()
            ticker = cusip_to_ticker.get(cusip)
            if ticker is None:
                continue
            holders[ticker].add(cik)
            cusips[ticker].add(cusip)

    logger.info(
        "%s : %d dépôts %s pour %s, %s lignes scannées, %d tickers résolus",
        zip_path.name,
        len(accession_to_cik),
        "/".join(HOLDINGS_FORMS),
        period_sec,
        f"{rows:,}",
        len(holders),
    )
    return holders, cusips, rows, len(accession_to_cik)


def load_cusip_to_ticker() -> dict[str, str]:
    """Table CUSIP → ticker, lue depuis le parquet packagé avec edgartools.

    Aucune requête réseau : le fichier est embarqué dans la distribution.
    """
    from edgar.reference.tickers import cusip_ticker_mapping

    frame = cusip_ticker_mapping(allow_duplicate_cusips=False)
    mapping = frame["Ticker"].to_dict()
    logger.info("Table CUSIP → ticker : %s entrées (hors ligne)", f"{len(mapping):,}")
    return mapping


# ---------------------------------------------------------------------------
# Construction des lignes
# ---------------------------------------------------------------------------


def build_rows(
    current: dict[str, set[str]],
    previous: dict[str, set[str]],
    cusips: dict[str, set[str]],
    period: date,
    previous_period: date,
    source_dataset: str,
    snapshot_date: date,
) -> tuple[list[dict[str, Any]], float | None, dict[str, int]]:
    """Assemble les lignes à écrire et la dérive médiane du trimestre.

    La médiane est calculée sur la MÊME population que celle à laquelle le seuil
    s'applique (titres au-dessus du plancher de matérialité). La calculer sur
    tout l'univers la ferait dériver vers le bruit des micro-caps.
    """
    eligible_changes: list[float] = []
    for ticker, holder_ciks in current.items():
        before = previous.get(ticker)
        if before and len(before) >= MIN_INVESTORS_FOR_SIGNAL:
            change = pct_change(len(holder_ciks), len(before))
            if change is not None:
                eligible_changes.append(change)

    median = quarter_median_pct_change(eligible_changes)
    logger.info(
        "Dérive du trimestre : médiane %s sur %s titres éligibles "
        "(>= %d institutions au trimestre précédent)",
        f"{median:+.2f}%" if median is not None else "indisponible",
        f"{len(eligible_changes):,}",
        MIN_INVESTORS_FOR_SIGNAL,
    )

    rows: list[dict[str, Any]] = []
    stats = collections.Counter()
    for ticker, holder_ciks in current.items():
        before = previous.get(ticker)
        before_count = len(before) if before else None
        change = (
            pct_change(len(holder_ciks), before_count) if before_count else None
        )
        # L'excès n'a de sens qu'au-dessus du plancher : en dessous, la variation
        # est du bruit et le stocker inviterait à l'interpréter.
        if (
            change is not None
            and median is not None
            and before_count is not None
            and before_count >= MIN_INVESTORS_FOR_SIGNAL
        ):
            excess = change - median
            stats["avec_signal"] += 1
        else:
            excess = None
            stats["sans_signal"] += 1
        rows.append(
            {
                "symbol": ticker,
                "period": period,
                "investors_holding": len(holder_ciks),
                "previous_period": previous_period if before_count else None,
                "previous_investors_holding": before_count,
                "pct_change": change,
                "quarter_median_pct_change": median,
                "excess_vs_median": excess,
                "cusips": ",".join(sorted(cusips.get(ticker, ()))) or None,
                "source_dataset": source_dataset,
                "snapshot_date": snapshot_date,
            }
        )
    return rows, median, dict(stats)


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------


def build_upsert(rows: list[dict[str, Any]]):
    from sqlalchemy.dialects.postgresql import insert

    statement = insert(ThirteenFBreadth).values(rows)
    updatable = {
        column.name: statement.excluded[column.name]
        for column in ThirteenFBreadth.__table__.columns
        if column.name not in ("symbol", "period")
    }
    return statement.on_conflict_do_update(
        index_elements=["symbol", "period"], set_=updatable
    )


async def upsert_rows(rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Écrit les lignes en base. Retourne (insérées, mises à jour)."""
    from sqlalchemy import select, tuple_

    from app.db.database import Base

    if engine is None:
        raise RuntimeError("DATABASE_URL absente : ingestion impossible")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with engine.begin() as conn:
        keys = [(row["symbol"], row["period"]) for row in rows]
        existing: set[tuple[str, date]] = set()
        for start in range(0, len(keys), UPSERT_BATCH):
            chunk = keys[start : start + UPSERT_BATCH]
            found = await conn.execute(
                select(ThirteenFBreadth.symbol, ThirteenFBreadth.period).where(
                    tuple_(ThirteenFBreadth.symbol, ThirteenFBreadth.period).in_(chunk)
                )
            )
            existing.update(found.all())
        inserted = sum(1 for key in keys if key not in existing)
        for start in range(0, len(rows), UPSERT_BATCH):
            await conn.execute(build_upsert(rows[start : start + UPSERT_BATCH]))
    return inserted, len(rows) - inserted


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def _require_user_agent() -> str:
    """User-Agent identifiant, exigé par la politique SEC.

    La SEC impose un UA qui nomme l'appelant ET un contact ; un UA anonyme se
    fait bloquer. Le script échoue plutôt que d'émettre une requête non
    conforme — c'est la règle de dégradation gracieuse appliquée à l'envers :
    l'app doit démarrer sans config, mais un batch qui tape la SEC doit
    refuser de partir sans identité.
    """
    agent = config.SEC_EDGAR_USER_AGENT or os.environ.get("EDGAR_IDENTITY")
    if not agent or "@" not in agent:
        raise RuntimeError(
            "SEC_EDGAR_USER_AGENT (ou EDGAR_IDENTITY) requis, au format "
            '"Nom contact@domaine" : la SEC refuse les User-Agent anonymes'
        )
    return agent


def _resolve_quarters(
    client: httpx.Client, year: int | None, quarter: int | None, today: date
) -> tuple[int, int]:
    """Trimestre cible : celui demandé, sinon le dernier réellement publié.

    Le délai de publication est régulier mais pas contractuel. Plutôt que de
    faire confiance au calendrier seul, on sonde les adresses et on recule d'un
    trimestre si la SEC n'a pas encore publié (404 aux deux). Un autre statut
    est une panne : reculer écrirait un trimestre ancien sans le dire.
    """
    if year is not None and quarter is not None:
        return year, quarter

    candidate = latest_available_quarter(today)
    for _ in range(3):
        for url in dataset_urls(*candidate):
            SEC_LIMITER.acquire_sync()
            response = client.head(url, follow_redirects=True)
            if response.status_code == 404:
                continue
            response.raise_for_status()
            return candidate
        logger.warning(
            "%s en 404 aux deux adresses : recul d'un trimestre",
            dataset_name(*candidate),
        )
        candidate = previous_quarter(*candidate)
    raise DatasetUnavailable("Aucun jeu 13F publié trouvé sur 3 trimestres")


async def refresh(
    year: int | None = None,
    quarter: int | None = None,
    today: date | None = None,
    if_new: bool = False,
) -> int:
    """Exécute l'ingestion complète. Retourne le code de sortie du process."""
    today = today or date.today()
    cusip_to_ticker = load_cusip_to_ticker()

    headers = {"User-Agent": _require_user_agent()}
    with httpx.Client(timeout=HTTP_TIMEOUT, headers=headers, follow_redirects=True) as client:
        target = _resolve_quarters(client, year, quarter, today)
        # D151 : le passage hebdomadaire sonde l'adresse, et ne retélécharge pas
        # 2 × 90 Mo pour un trimestre déjà en table.
        if if_new:
            ingested = await read_thirteenf_published_through()
            if ingested is not None and ingested >= quarter_end(*target):
                logger.info("Rien de neuf : %s déjà ingéré", ingested.isoformat())
                if engine is not None:
                    await engine.dispose()
                return 0
        reference = previous_quarter(*target)
        logger.info(
            "Trimestre cible %d-Q%d, référence %d-Q%d",
            target[0], target[1], reference[0], reference[1],
        )

        # Tout est téléchargé et scanné AVANT la moindre écriture : un trimestre
        # de référence manquant ne doit pas laisser la table à moitié à jour.
        with tempfile.TemporaryDirectory(prefix="finterminal-13f-") as tmp:
            tmp_dir = Path(tmp)
            started = time.monotonic()
            current_zip = download_dataset(client, *target, tmp_dir)
            previous_zip = download_dataset(client, *reference, tmp_dir)

            current, cusips, _, filers_now = holders_by_ticker(
                current_zip, quarter_end(*target), cusip_to_ticker
            )
            previous, _, _, filers_before = holders_by_ticker(
                previous_zip, quarter_end(*reference), cusip_to_ticker
            )
            logger.info(
                "Scan terminé en %.1f s (%d déposants -> %d)",
                time.monotonic() - started, filers_before, filers_now,
            )

    if not current:
        logger.error("Aucun détenteur résolu : ingestion abandonnée, table intacte")
        return 1

    rows, median, stats = build_rows(
        current,
        previous,
        cusips,
        quarter_end(*target),
        quarter_end(*reference),
        dataset_name(*target),
        today,
    )

    try:
        inserted, updated = await upsert_rows(rows)
    finally:
        if engine is not None:
            await engine.dispose()

    logger.info(
        "Ingestion terminée : %d insérées, %d mises à jour, %d avec signal, "
        "%d sans (période=%s, médiane=%s, source=%s)",
        inserted,
        updated,
        stats.get("avec_signal", 0),
        stats.get("sans_signal", 0),
        quarter_end(*target).isoformat(),
        f"{median:+.2f}%" if median is not None else "n/a",
        dataset_name(*target),
    )
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingestion breadth 13F SEC")
    parser.add_argument("--year", type=int, default=None)
    parser.add_argument("--quarter", type=int, choices=(1, 2, 3, 4), default=None)
    parser.add_argument("--if-new", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return asyncio.run(refresh(args.year, args.quarter, if_new=args.if_new))
    except SchemaError as exc:
        logger.error("ÉCHEC schéma : %s", exc)
        return 2
    except DatasetUnavailable as exc:
        logger.error("ÉCHEC jeu indisponible : %s", exc)
        return 3
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC ingestion : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
