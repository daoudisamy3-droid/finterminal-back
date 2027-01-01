"""Charge budget, dette, réserves, or et dépenses par fonction des États du FMI
(WEO, GDD, IL, GFS COFOG) en base (R149-1, R149-2, R149-3).

Planifié (`imf_fiscal` dans `app/services/scheduled_refresh.py`) et lançable à
la main :

    python -m scripts.refresh_imf_fiscal              # lit et écrit
    python -m scripts.refresh_imf_fiscal --dry-run    # lit et compte, n'écrit rien
    python -m scripts.refresh_imf_fiscal --dataset weo

Quatre requêtes par passage, une par flux, les 40 pays du panel dans la clé
(le FMI interdit l'aspiration en masse). Chaque passage relit tout
l'historique servi : 13 242 valeurs (9 433 WEO, 3 809 GDD), mesure du 2027-01-01,
plus 11 048 pour IL (R149-2) et ses 62 ruptures de série, plus COFOG (R149-3)
et le marquage publié de chaque observation (`imf_fiscal_flags`).

**Ajout ou mise à jour, jamais de suppression** : une valeur absente de
l'édition du jour reste en base telle qu'elle a été lue. Une valeur identique
ne réécrit rien ; une valeur révisée (nouvelle édition du WEO) est mise à jour
et `captured_on` avance. La série (frontière, notes) est réécrite à chaque
passage, et son `checked_on` date le jeu dans `/health`. Les ruptures de série
(`imf_fiscal_breaks`) sont un attribut, comme la frontière : celles d'un flux
lu sont réécrites entières.

**Un flux se traite entier ou pas du tout** : injoignable, illisible, ou sous
son plancher de séries (réponse tronquée) → rien n'est écrit pour ce flux,
ses séries gardent leur `checked_on` d'avant, et le script sort en 1.

Codes de sortie : 0 tout écrit, 1 au moins un flux en échec, 2 usage
invalide, 3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, insert, select, update

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import ImfFiscalBreak, ImfFiscalFlag, ImfFiscalSeries, ImfFiscalValue
from app.log_redaction import install_secret_redaction
from app.services import imf_fiscal as imf

logger = logging.getLogger("refresh_imf_fiscal")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_NO_DATABASE = 3

#: Planchers de séries par flux : au-dessous, la réponse est tenue pour
#: tronquée. Mesuré le 2027-01-01 sur le panel : 228 séries WEO (6 grandeurs,
#: 40 pays, dette nette 29, solde primaire 39), 69 GDD (au moins une valeur ;
#: 33 et 34 pays en ont une de 2023 ou après). IL : 160 séries (4 × 40, R149-2).
#: COFOG : 344 séries (dix fonctions et le total) sur 34 pays qui servent au
#: moins une valeur, 8 522 valeurs (R149-3) ; le plancher tolère ~7 pays perdus.
MIN_SERIES: dict[str, int] = {
    imf.DATASET_WEO: 200, imf.DATASET_GDD: 55, imf.DATASET_IL: 140, imf.DATASET_COFOG: 270,
}

DATASETS: tuple[str, ...] = (imf.DATASET_WEO, imf.DATASET_GDD, imf.DATASET_IL, imf.DATASET_COFOG)

Reader = Callable[[str], Awaitable[imf.ImfRead]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def read_from_imf(dataset: str) -> imf.ImfRead:
    client = imf.ImfFiscalClient()
    try:
        return await client.read(dataset)
    finally:
        await client.close()


def _series_values(s: imf.ImfSeries, edition: datetime | None, today: date) -> dict[str, Any]:
    years = sorted(s.values)
    return {
        "latest_actual": s.latest_actual,
        "reporting_year": s.reporting_year,
        "methodology_notes": s.methodology_notes,
        "basis_of_projections": s.basis_of_projections,
        "government_composition": s.government_composition,
        "debt_valuation": s.debt_valuation,
        "first_year": years[0],
        "last_year": years[-1],
        "edition": edition,
        "checked_on": today,
    }


async def persist(session_factory: Any, read: imf.ImfRead, *, today: date) -> dict[str, int]:
    """Écrit un flux en UNE transaction. Rend les comptes insérées / révisées / inchangées."""
    counts = {"inserted": 0, "updated": 0, "unchanged": 0, "breaks": 0, "flags": 0}
    dataset = read.dataset
    async with session_factory() as session:
        known = {
            (i, c) for i, c in (
                await session.execute(
                    select(ImfFiscalSeries.indicator, ImfFiscalSeries.country)
                    .where(ImfFiscalSeries.dataset == dataset)
                )
            ).all()
        }
        existing = {
            (i, c, y): v for i, c, y, v in (
                await session.execute(
                    select(
                        ImfFiscalValue.indicator, ImfFiscalValue.country,
                        ImfFiscalValue.year, ImfFiscalValue.value,
                    ).where(ImfFiscalValue.dataset == dataset)
                )
            ).all()
        }
        fresh: list[dict[str, Any]] = []
        for s in read.series:
            values = _series_values(s, read.edition, today)
            if (s.indicator, s.country) in known:
                await session.execute(
                    update(ImfFiscalSeries)
                    .where(
                        ImfFiscalSeries.dataset == dataset,
                        ImfFiscalSeries.indicator == s.indicator,
                        ImfFiscalSeries.country == s.country,
                    )
                    .values(**values)
                )
            else:
                await session.execute(
                    insert(ImfFiscalSeries).values(
                        dataset=dataset, indicator=s.indicator, country=s.country, **values
                    )
                )
            for year, value in sorted(s.values.items()):
                old = existing.get((s.indicator, s.country, year))
                if old is None:
                    fresh.append({
                        "dataset": dataset, "indicator": s.indicator, "country": s.country,
                        "year": year, "value": value, "captured_on": today, "source": imf.SOURCE,
                    })
                elif old != value:
                    await session.execute(
                        update(ImfFiscalValue)
                        .where(
                            ImfFiscalValue.dataset == dataset,
                            ImfFiscalValue.indicator == s.indicator,
                            ImfFiscalValue.country == s.country,
                            ImfFiscalValue.year == year,
                        )
                        .values(value=value, captured_on=today)
                    )
                    counts["updated"] += 1
                else:
                    counts["unchanged"] += 1
        for start in range(0, len(fresh), 2_000):
            await session.execute(insert(ImfFiscalValue), fresh[start:start + 2_000])
        counts["inserted"] = len(fresh)
        await session.execute(delete(ImfFiscalBreak).where(ImfFiscalBreak.dataset == dataset))
        breaks = [
            {"dataset": dataset, "indicator": s.indicator, "country": s.country,
             "year": year, "checked_on": today}
            for s in read.series for year in s.breaks
        ]
        if breaks:
            await session.execute(insert(ImfFiscalBreak), breaks)
        counts["breaks"] = len(breaks)
        await session.execute(delete(ImfFiscalFlag).where(ImfFiscalFlag.dataset == dataset))
        flags = [
            {"dataset": dataset, "indicator": s.indicator, "country": s.country, "year": year,
             "nature_of_data": nature, "recording_basis": basis, "checked_on": today}
            for s in read.series for year, (nature, basis) in sorted(s.flags.items())
            if year in s.values
        ]
        for start in range(0, len(flags), 2_000):
            await session.execute(insert(ImfFiscalFlag), flags[start:start + 2_000])
        counts["flags"] = len(flags)
        await session.commit()
    return counts


async def run(
    *,
    session_factory: Any,
    read: Reader,
    today: date,
    dry_run: bool,
    datasets: tuple[str, ...] = DATASETS,
) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    failed = 0
    for dataset in datasets:
        try:
            result = await read(dataset)
        except Exception as exc:  # noqa: BLE001 — un flux en échec n'arrête pas l'autre
            logger.error("FMI %s | ILLISIBLE OU INJOIGNABLE | %s: %s", dataset, type(exc).__name__, exc)
            failed += 1
            continue
        floor = MIN_SERIES[dataset]
        if len(result.series) < floor:
            logger.error("FMI %s | TRONQUÉ | %d séries < plancher %d", dataset, len(result.series), floor)
            failed += 1
            continue
        points = sum(len(s.values) for s in result.series)
        marked = sum(1 for s in result.series if s.latest_actual)
        edition = result.edition.isoformat() if result.edition else "absente"
        _write(
            f"FMI {dataset} {today.isoformat()}" + (" (DRY-RUN)" if dry_run else "")
            + f" | {len(result.series)} séries, {points} valeurs, {marked} frontières"
            + f" | édition {edition}"
        )
        if dry_run:
            continue
        try:
            counts = await persist(session_factory, result, today=today)
        except Exception as exc:  # noqa: BLE001
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return EXIT_NO_DATABASE
        _write(
            f"  {counts['inserted']} insérées, {counts['updated']} révisées, "
            f"{counts['unchanged']} inchangées, {counts['breaks']} ruptures, "
            f"{counts['flags']} marquages"
        )
    return EXIT_FAILED if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Charge le budget et la dette des États (FMI).")
    parser.add_argument("--dry-run", action="store_true", help="lit, n'écrit rien.")
    parser.add_argument("--dataset", choices=DATASETS, help="un seul flux.")
    parser.add_argument("--today", help="jour de vérification (ISO). Défaut : aujourd'hui UTC.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    install_secret_redaction()

    today = datetime.now(UTC).date()
    if args.today:
        try:
            today = date.fromisoformat(args.today)
        except ValueError:
            logger.error("--today illisible : %s", args.today)
            return EXIT_USAGE
    return asyncio.run(
        run(
            session_factory=db_module.AsyncSessionLocal,
            read=read_from_imf,
            today=today,
            dry_run=args.dry_run,
            datasets=(args.dataset,) if args.dataset else DATASETS,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
