"""Ingestion des ratios financiers depuis le bulk XBRL SEC (companyfacts.zip).

MANUEL, jamais au boot — même contrat que `scripts/refresh_13f.py`.

    python -m scripts.refresh_bulk_facts                 # ingestion complète
    python -m scripts.refresh_bulk_facts --limit 200     # échantillon
    python -m scripts.refresh_bulk_facts --keep-zip      # conserve l'archive

Le bulk fait 1,41 Go compressé et **19,27 Go décompressé** : il n'est JAMAIS
extrait. `zipfile` lit l'index central en 0,08 s, et seules les entrées des
émetteurs du périmètre sont décompressées à la volée — 6 909 sur 20 237, soit
34 % de l'archive.

Coûts mesurés en Phase 0 : téléchargement 90 s, parse ~2,9 min, écriture 18 s.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import time
import zipfile
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import (  # noqa: E402
    SEC_EDGAR_SEARCH_URL,
    SEC_EDGAR_USER_AGENT,
    SEC_RATE_LIMIT_PER_SEC,
)
from app.db.database import Base, engine  # noqa: E402
from app.db.models import FinancialMetrics, Universe  # noqa: E402
from app.models.universe import WHITELIST_MIC_US  # noqa: E402
from app.services import cik_resolution, financial_metrics, xbrl_facts  # noqa: E402
from app.services.rate_limiter import RateLimiter  # noqa: E402

logger = logging.getLogger("refresh_bulk_facts")

BULK_URL = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"

UPSERT_BATCH = 1000
DOWNLOAD_CHUNK = 1 << 20  # 1 Mio

# Le script partage la politique de débit SEC du service, pas une copie.
# Deux requêtes seulement ici — le bulk et la table des tickers — mais la règle
# est sans exception : tout appel vers sec.gov passe par un limiteur.
LIMITER = RateLimiter(SEC_RATE_LIMIT_PER_SEC)


class IngestionError(RuntimeError):
    """Échec bloquant de l'ingestion."""


def _user_agent() -> str:
    agent = SEC_EDGAR_USER_AGENT or os.environ.get("EDGAR_IDENTITY")
    if not agent:
        raise IngestionError(
            "SEC_EDGAR_USER_AGENT (ou EDGAR_IDENTITY) absent : la SEC exige "
            "un User-Agent identifiant l'appelant"
        )
    return agent


async def download_bulk(destination: Path) -> date | None:
    """Télécharge l'archive et rend la date de publication SEC.

    Un seul GET : ce n'est pas du crawl. Le corps est écrit en flux, jamais
    chargé en mémoire — 1,41 Go d'un coup mettrait le process à genoux.
    """
    agent = _user_agent()
    destination.parent.mkdir(parents=True, exist_ok=True)

    started = time.monotonic()
    await LIMITER.acquire()
    async with httpx.AsyncClient(
        headers={"User-Agent": agent}, timeout=httpx.Timeout(600.0, connect=30.0)
    ) as client:
        async with client.stream("GET", BULK_URL) as response:
            if response.status_code != 200:
                raise IngestionError(f"bulk SEC : HTTP {response.status_code}")
            last_modified = response.headers.get("Last-Modified")
            with destination.open("wb") as handle:
                async for chunk in response.aiter_bytes(DOWNLOAD_CHUNK):
                    handle.write(chunk)

    size = destination.stat().st_size
    logger.info(
        "bulk téléchargé : %.2f Go en %.0f s",
        size / 1e9,
        time.monotonic() - started,
    )
    if not last_modified:
        return None
    try:
        return parsedate_to_datetime(last_modified).date()
    except (TypeError, ValueError):
        return None


async def fetch_ticker_to_cik() -> dict[str, int]:
    """Table ticker → CIK de la SEC."""
    agent = _user_agent()
    await LIMITER.acquire()
    async with httpx.AsyncClient(
        headers={"User-Agent": agent}, timeout=60.0
    ) as client:
        response = await client.get(TICKERS_URL)
    if response.status_code != 200:
        raise IngestionError(f"company_tickers : HTTP {response.status_code}")
    raw = response.json()
    mapping: dict[str, int] = {}
    for entry in raw.values():
        ticker = str(entry.get("ticker", "")).strip().upper()
        cik = entry.get("cik_str")
        if ticker and cik is not None:
            mapping[ticker] = int(cik)
    return mapping


async def load_scope(ticker_to_cik: dict[str, int]) -> list[tuple[str, int]]:
    """Émetteurs à ingérer : univers vivant US, résolus en CIK.

    `universe` n'est PAS modifiée — le CIK est porté par `financial_metrics`.
    Mesuré : 9 497 symboles US vivants, dont 7 092 résolus en CIK. Les 25 %
    restants sont des warrants, units et préférentielles, qui ne déposent pas
    sous leur propre CIK. Ce n'est pas une perte de couverture.
    """
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")

    from app.db.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        symbols = (
            (
                await session.execute(
                    select(Universe.symbol)
                    .where(Universe.delisted.is_(False))
                    .where(Universe.mic.in_(sorted(WHITELIST_MIC_US)))
                )
            )
            .scalars()
            .all()
        )
    scope = [(s, ticker_to_cik[s]) for s in symbols if s in ticker_to_cik]
    logger.info(
        "périmètre : %d symboles US vivants, %d résolus en CIK",
        len(symbols),
        len(scope),
    )
    return sorted(scope)


def _row(
    symbol: str,
    cik: int,
    metrics: dict[str, Any],
    source_snapshot: date | None,
    today: date,
) -> dict[str, Any]:
    period_end = metrics.pop("fiscal_period_end", None)
    return {
        "symbol": symbol,
        "cik": cik,
        **metrics,
        "fiscal_period_end": _as_date(period_end),
        "source_snapshot": source_snapshot,
        "snapshot_date": today,
    }


def build_rows(
    archive: Path,
    scope: list[tuple[str, int]],
    source_snapshot: date | None,
    today: date,
) -> tuple[list[dict[str, Any]], dict[str, int], list[tuple[str, int]]]:
    """Parcourt l'archive et calcule une ligne par émetteur du périmètre.

    Robustesse hors échantillon : un émetteur illisible est **compté et loggé**,
    jamais bloquant. Sur les milliers d'émetteurs qu'on ne peut pas tester un à
    un, c'est la seule garantie tenable — le script doit finir.

    Rend aussi les émetteurs du cas C (une taxonomie, aucune série annuelle) :
    ceux dont `resolve_predecessors` peut chercher l'entité qui dépose.
    """
    counters = {
        "scope": len(scope),
        "absent_du_bulk": 0,
        "parses": 0,
        "us_gaap": 0,
        "ifrs": 0,
        "autres_taxonomies": 0,
        # Ratios calculés, entrées brutes laissées nulles : la table n'a pas
        # de colonne de devise (cf. `financial_metrics.RAW_INPUTS`).
        "devise_non_usd": 0,
        # Émetteurs dont le CIK résolu ne porte AUCUNE série : le cas `XOM`,
        # où `company_tickers.json` désigne une entité successeur sans
        # comptes. Le service le refuse en 404 `entity_without_xbrl_facts` ;
        # l'ingestion, elle, doit finir, donc elle écrit la ligne vide — mais
        # elle la COMPTE. Sans ce compteur, 529 tickers de la table
        # ressemblaient à des émetteurs sans ratios, ce qu'ils ne sont pas.
        "sans_fait_exploitable": 0,
        "avec_ratio": 0,
        "sans_ratio": 0,
        "equity_non_positive": 0,
        "illisibles": 0,
        # D28 : le cas C relu sur l'entité qui dépose (`resolve_predecessors`).
        # `sans_fait_exploitable` reste le compte AVANT résolution ;
        # `avec_ratio` / `sans_ratio` sont recomptés après.
        "predecesseur_substitue": 0,
        "predecesseur_refuse": 0,
        "predecesseur_aucun_candidat": 0,
        "index_injoignable": 0,
    }
    rows: list[dict[str, Any]] = []
    empties: list[tuple[str, int]] = []

    with zipfile.ZipFile(archive) as zf:
        available = set(zf.namelist())
        for symbol, cik in scope:
            name = f"CIK{cik:010d}.json"
            if name not in available:
                counters["absent_du_bulk"] += 1
                continue
            try:
                facts = json.loads(zf.read(name))
                fundamentals = xbrl_facts.extract_fundamentals(facts)
                metrics = financial_metrics.compute_metrics(fundamentals)
            except Exception as exc:  # noqa: BLE001
                counters["illisibles"] += 1
                logger.warning(
                    "émetteur %s (CIK %d) illisible : %s: %s",
                    symbol, cik, type(exc).__name__, exc,
                )
                continue

            counters["parses"] += 1
            if metrics.get("taxonomy") == xbrl_facts.USGAAP:
                counters["us_gaap"] += 1
            elif metrics.get("taxonomy") == xbrl_facts.IFRS:
                counters["ifrs"] += 1
            else:
                counters["autres_taxonomies"] += 1
            if fundamentals.get("currency") not in (
                financial_metrics.RAW_INPUTS_CURRENCY, None
            ):
                counters["devise_non_usd"] += 1
            if (fundamentals.get("coverage") or {}).get("concepts_with_data") == 0:
                counters["sans_fait_exploitable"] += 1
                if is_case_c(fundamentals):
                    empties.append((symbol, cik))

            if financial_metrics.has_any_metric(metrics):
                counters["avec_ratio"] += 1
            else:
                counters["sans_ratio"] += 1

            equity = metrics.get("stockholders_equity")
            if equity is not None and equity <= 0:
                counters["equity_non_positive"] += 1

            rows.append(_row(symbol, cik, metrics, source_snapshot, today))
    return rows, counters, empties


async def fetch_annual_filers(
    symbols: list[str],
) -> dict[str, list[dict[str, Any]] | None]:
    """Agrégat `entity_filter` de l'index full-text, un appel par ticker du cas C.

    Même requête que `EDGARService._annual_filers_named_by_sec`. `None` dit
    « index injoignable » et n'est PAS une liste vide : l'un se compte en
    `index_injoignable`, l'autre en `predecesseur_aucun_candidat`.
    """
    if not symbols:
        return {}
    out = await _fetch_annual_filers_once(symbols)
    # Seconde passe sur les seuls ratés : mesuré en Phase 0, SPME a échoué
    # trois fois de suite puis répondu 200 une minute plus tard.
    failed = [symbol for symbol, buckets in out.items() if buckets is None]
    if failed:
        await asyncio.sleep(RETRY_PAUSE_S)
        out.update(await _fetch_annual_filers_once(failed))
    return out


RETRY_PAUSE_S = 30.0


async def _fetch_annual_filers_once(
    symbols: list[str],
) -> dict[str, list[dict[str, Any]] | None]:
    agent = _user_agent()
    out: dict[str, list[dict[str, Any]] | None] = {}
    async with httpx.AsyncClient(
        headers={"User-Agent": agent}, timeout=60.0
    ) as client:
        for symbol in symbols:
            await LIMITER.acquire()
            try:
                response = await client.get(
                    SEC_EDGAR_SEARCH_URL,
                    params={
                        "entityName": symbol.upper(),
                        "forms": ",".join(cik_resolution.ANNUAL_SEARCH_FORMS),
                    },
                )
                data = response.json() if response.status_code == 200 else None
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("index full-text %s injoignable : %s", symbol, exc)
                data = None
            if not isinstance(data, dict):
                out[symbol] = None
                continue
            entity_filter = (data.get("aggregations") or {}).get("entity_filter") or {}
            out[symbol] = list(entity_filter.get("buckets") or [])
    return out


def is_case_c(fundamentals: dict[str, Any]) -> bool:
    """Une taxonomie, aucune série annuelle : le cas où chercher qui dépose."""
    return (fundamentals.get("coverage") or {}).get(
        "concepts_with_data"
    ) == 0 and fundamentals.get("taxonomy") is not None


def find_case_c(archive: Path, scope: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Le cas C du périmètre, pour un script qui ne passe pas par `build_rows`.

    Même critère que `build_rows` (`is_case_c`), même parse : un émetteur
    illisible ou absent de l'archive n'est pas un cas C.
    """
    out: list[tuple[str, int]] = []
    with zipfile.ZipFile(archive) as zf:
        available = set(zf.namelist())
        for symbol, cik in scope:
            name = f"CIK{cik:010d}.json"
            if name not in available:
                continue
            try:
                fundamentals = xbrl_facts.extract_fundamentals(json.loads(zf.read(name)))
            except Exception:  # noqa: BLE001 — compté illisible par `build_rows`
                continue
            if is_case_c(fundamentals):
                out.append((symbol, cik))
    return out


# Les compteurs que `find_reporting_entities` incrémente.
PREDECESSOR_COUNTERS = (
    "predecesseur_substitue",
    "predecesseur_refuse",
    "predecesseur_aucun_candidat",
    "index_injoignable",
)


def find_reporting_entities(
    archive: Path,
    empties: list[tuple[str, int]],
    filers: dict[str, list[dict[str, Any]] | None],
    counters: dict[str, int],
) -> dict[str, tuple[str, dict[str, Any]]]:
    """`{symbole: (CIK qui dépose, fondamentaux)}` pour le cas C (D28).

    La règle n'est pas neuve : c'est celle de `/fundamentals/long`
    (`docs/cik-entite-vide.md`, `EDGARService._resolve_reporting_cik_uncached`)
    — ticker EXACT attaché par l'index de la SEC, zéro contradiction sur les
    faits communs, dix montants > 1 M$ concordants, une série annuelle, un
    SEUL candidat retenu. Les faits viennent ici de l'archive, pas du réseau.
    Mesuré sur l'archive du 2026-11-23 : `docs/phase0/bulk-predecesseur.md`.

    Partagée avec `refresh_discovery_metrics` (D29-1) : deux copies de la
    règle divergeraient au premier réglage.
    """
    found: dict[str, tuple[str, dict[str, Any]]] = {}
    with zipfile.ZipFile(archive) as zf:
        available = set(zf.namelist())
        for symbol, cik in empties:
            buckets = filers.get(symbol)
            if buckets is None:
                counters["index_injoignable"] += 1
                continue
            candidates = cik_resolution.candidates_from_entity_filter(
                buckets, symbol, f"{cik:010d}"
            )
            if not candidates:
                counters["predecesseur_aucun_candidat"] += 1
                continue
            mapped_index = cik_resolution.latest_fact_index(
                json.loads(zf.read(f"CIK{cik:010d}.json"))
            )
            accepted: list[tuple[str, dict[str, Any]]] = []
            for candidate in candidates[: cik_resolution.MAX_CANDIDATES]:
                name = f"CIK{candidate['cik']}.json"
                if name not in available:
                    continue
                facts = json.loads(zf.read(name))
                evidence = cik_resolution.crosscheck(
                    mapped_index, cik_resolution.latest_fact_index(facts)
                )
                if not evidence["passes"]:
                    continue
                fundamentals = xbrl_facts.extract_fundamentals(facts)
                if fundamentals["coverage"]["concepts_with_data"] == 0:
                    continue
                accepted.append((candidate["cik"], fundamentals))
            # Deux candidats défendables : une ambiguïté, pas un choix.
            if len(accepted) != 1:
                counters["predecesseur_refuse"] += 1
                continue
            counters["predecesseur_substitue"] += 1
            logger.info(
                "%s : comptes annuels lus sous CIK %s (CIK de la table %d)",
                symbol, accepted[0][0], cik,
            )
            found[symbol] = accepted[0]
    return found


def resolve_predecessors(
    archive: Path,
    empties: list[tuple[str, int]],
    filers: dict[str, list[dict[str, Any]] | None],
    source_snapshot: date | None,
    today: date,
    counters: dict[str, int],
) -> dict[str, dict[str, Any]]:
    """Lignes recalculées sur l'entité qui dépose les comptes annuels (D28).

    La ligne garde le CIK de la TABLE : `refresh_discovery_metrics` joint ses
    quatre étapes sur cette colonne, et deux d'entre elles (actions de la page
    de garde, achats d'initiés) lisent à raison ce que dépose la holding.
    """
    table_cik = dict(empties)
    return {
        symbol: _row(
            symbol,
            table_cik[symbol],
            financial_metrics.compute_metrics(fundamentals),
            source_snapshot,
            today,
        )
        for symbol, (_cik, fundamentals) in find_reporting_entities(
            archive, empties, filers, counters
        ).items()
    }


def apply_resolved(
    rows: list[dict[str, Any]],
    resolved: dict[str, dict[str, Any]],
    counters: dict[str, int],
) -> list[dict[str, Any]]:
    """Remplace les lignes résolues et recompte `avec_ratio` / `sans_ratio`."""
    out: list[dict[str, Any]] = []
    for row in rows:
        new = resolved.get(row["symbol"])
        if new is None:
            out.append(row)
            continue
        before = financial_metrics.has_any_metric(row)
        after = financial_metrics.has_any_metric(new)
        if after and not before:
            counters["avec_ratio"] += 1
            counters["sans_ratio"] -= 1
        out.append(new)
    return out


def _as_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except (TypeError, ValueError):
        return None


def build_upsert(rows: list[dict[str, Any]]) -> Any:
    statement = pg_insert(FinancialMetrics).values(rows)
    updatable = {
        column.name: statement.excluded[column.name]
        for column in FinancialMetrics.__table__.columns
        if column.name != "symbol"
    }
    return statement.on_conflict_do_update(
        index_elements=["symbol"], set_=updatable
    )


async def upsert_rows(rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Écrit les lignes. Retourne (insérées, mises à jour)."""
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with engine.begin() as conn:
        known = set(
            (await conn.execute(select(FinancialMetrics.symbol))).scalars().all()
        )
        inserted = sum(1 for row in rows if row["symbol"] not in known)
        for start in range(0, len(rows), UPSERT_BATCH):
            await conn.execute(build_upsert(rows[start : start + UPSERT_BATCH]))
    return inserted, len(rows) - inserted


async def refresh(archive_path: Path | None, limit: int | None, keep_zip: bool) -> int:
    started = time.monotonic()
    today = datetime.now(timezone.utc).date()

    ticker_to_cik = await fetch_ticker_to_cik()
    scope = await load_scope(ticker_to_cik)
    if limit:
        scope = scope[:limit]
        logger.info("périmètre tronqué à %d émetteurs (--limit)", len(scope))
    if not scope:
        raise IngestionError("périmètre vide : l'univers est-il ingéré ?")

    archive = archive_path or Path("companyfacts.zip")
    source_snapshot: date | None = None
    downloaded = False
    if archive_path and archive_path.exists():
        logger.info("archive locale réutilisée : %s", archive_path)
    else:
        source_snapshot = await download_bulk(archive)
        downloaded = True

    t_parse = time.monotonic()
    rows, counters, empties = build_rows(archive, scope, source_snapshot, today)
    logger.info("parse : %d lignes en %.0f s", len(rows), time.monotonic() - t_parse)

    filers = await fetch_annual_filers([symbol for symbol, _ in empties])
    resolved = resolve_predecessors(
        archive, empties, filers, source_snapshot, today, counters
    )
    rows = apply_resolved(rows, resolved, counters)

    if not rows:
        raise IngestionError("aucune ligne calculée")

    t_write = time.monotonic()
    inserted, updated = await upsert_rows(rows)
    logger.info(
        "écriture : %d insérées, %d mises à jour en %.0f s",
        inserted, updated, time.monotonic() - t_write,
    )

    if downloaded and not keep_zip:
        archive.unlink(missing_ok=True)
        logger.info("archive supprimée (--keep-zip pour la conserver)")

    logger.info("COMPTEURS %s", json.dumps(counters, ensure_ascii=False))
    logger.info("terminé en %.0f s", time.monotonic() - started)
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ingestion des ratios financiers depuis le bulk XBRL SEC"
    )
    parser.add_argument(
        "--archive", type=Path, default=None,
        help="archive locale déjà téléchargée (évite les 1,41 Go)",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--keep-zip", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return asyncio.run(refresh(args.archive, args.limit, args.keep_zip))
    except IngestionError as exc:
        logger.error("ÉCHEC : %s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC ingestion : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
