"""Snapshot quotidien des estimations d'analystes.

Deux séries, JAMAIS mélangées (arbitrage Phase 0 §8) :

- **yfinance**, sur les positions ouvertes et les titres suivis. Aucun quota,
  aucun euro. C'est la seule source qui couvre les quatre positions de la
  mesure d'origine, FMP Basic les refusant toutes. Les titres suivis depuis D99
  (`docs/phase0/consensus-suivis.md` : 6 sur 6 servis, 4,9 s).
- **FMP**, sur son univers couvert. L'ensemble servi est une LISTE et non un
  critère dérivable — 12 servis sur 30 mesurés, sans que la capitalisation, le
  S&P 100, le DJIA ou le secteur ne les séparent. Il ne se déduit pas : il se
  demande et se retient, dans `analyst_estimates_capture`.

EXÉCUTION MANUELLE, ou par le cron Railway qui appelle exactement la même
commande :

    python -m scripts.snapshot_estimates                     # aujourd'hui
    python -m scripts.snapshot_estimates --date 2026-09-07   # rattrapage
    python -m scripts.snapshot_estimates --dry-run           # sans écrire
    python -m scripts.snapshot_estimates --skip-fmp          # yfinance seul
    python -m scripts.snapshot_estimates --probe-limit 0     # sans sondage

**Une fenêtre manquée se rattrape avec `--date`**, et c'est la propriété qui a
fait préférer un module `scripts/` à une tâche de fond : un redémarrage rate la
fenêtre en silence, un module se rejoue.

Garanties :
- l'écriture est un UPSERT sur la clé naturelle, donc rejouable sans doublon ;
- AUCUNE écriture sur les tables existantes — deux tables neuves, rien d'autre ;
- chaque tentative écrit sa ligne de capture, succès comme refus ;
- FMP est appelé avec `bypass_cache=True` : lecture sautée, écriture conservée,
  donc le cache est réchauffé pour les autres appelants au lieu d'être ignoré ;
- un refus n'est re-sondé que tous les `REFUSAL_RETRY_DAYS` jours.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import date, datetime, timezone
from typing import Any, Iterable

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.cache import Cache
from app.db.database import engine
from app.log_redaction import install_secret_redaction
from app.db.models import AnalystEstimatesCapture, AnalystEstimatesSnapshot
from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services.estimates_snapshot import (
    SOURCE_FMP,
    SOURCE_YFINANCE,
    STATUS_EMPTY,
    STATUS_ERROR,
    STATUS_OK,
    capture_row,
    capture_symbols,
    next_probe_batch,
    open_symbols,
    refusal,
    rows_from_fmp,
    rows_from_yfinance,
    stale_before,
)
from app.services.ticker_mapping import resolve_quote_ticker

logger = logging.getLogger("snapshot_estimates")

# Ticker conventionnel des versements : il ne cote nulle part.
CASH_TICKER = "CASH"

# Amorce du périmètre FMP : les 12 symboles mesurés servis en Phase 0 (§8.1).
# Ce n'est pas une règle, c'est le résultat d'un sondage — la table des
# captures prend le relais dès le premier run.
FMP_SEED_SYMBOLS: tuple[str, ...] = (
    "AAPL", "MSFT", "GOOGL", "NVDA", "TSLA", "INTC",
    "JPM", "BAC", "WFC", "XOM", "KO", "PFE",
)

# Un refus de plan ne change pas d'un jour à l'autre, et il recoûte un appel à
# chaque fois puisqu'il n'est jamais mis en cache. On le rejoue mensuellement.
REFUSAL_RETRY_DAYS = 30

# Sondage : marge volontairement large sur le budget partagé de 250/jour.
DEFAULT_PROBE_LIMIT = 50


class NoDatabase(RuntimeError):
    """DATABASE_URL absente : le job n'a nulle part où écrire."""


# --------------------------------------------------------------------------
# Extraction yfinance — le seul endroit où pandas est touché.
# --------------------------------------------------------------------------


def _native(value: Any) -> Any:
    """Scalaire numpy -> scalaire Python. `NaN` -> `None`.

    Nécessaire, et pas cosmétique : `frame.loc[...]` rend des `numpy.int64` /
    `numpy.float64`, qu'`asyncpg` refuse à l'écriture et que `json.dump`
    refuse à la sérialisation. Le défaut a été trouvé en figeant les fixtures,
    pas en relisant le code — c'est l'intérêt d'une fixture produite par le
    chemin réel plutôt qu'écrite à la main.
    """
    if value is None:
        return None
    if hasattr(value, "item"):  # scalaire numpy
        try:
            value = value.item()
        except (AttributeError, ValueError):
            return None
    if isinstance(value, float) and value != value:  # NaN
        return None
    return value


def _rows_of(frame: Any, labels: Iterable[str]) -> dict[str, dict[str, Any]]:
    """DataFrame indexé par période -> {label: {colonne: valeur}}.

    Les `NaN` deviennent `None` ici, à la frontière : la logique pure ne
    connaît pas pandas. Elle sait quand même les reconnaître, parce qu'un
    `float('nan')` peut arriver par un autre chemin.
    """
    out: dict[str, dict[str, Any]] = {}
    if frame is None or getattr(frame, "empty", True):
        return out
    for label in labels:
        if label not in frame.index:
            continue
        record = {}
        for column in frame.columns:
            record[str(column)] = _native(frame.loc[label, column])
        out[label] = record
    return out


def fetch_yfinance_payload(quote_symbol: str) -> dict[str, Any]:
    """Aplatit les accesseurs yfinance en un dict que la logique pure consomme.

    Synchrone : appelé via `asyncio.to_thread`, comme tout yfinance dans ce
    dépôt.
    """
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    labels = ("0q", "+1q", "0y", "+1y")
    session = curl_requests.Session(impersonate="chrome")
    ticker = yf.Ticker(quote_symbol, session=session)

    info = ticker.info or {}
    return {
        "info": {
            "symbol": info.get("symbol"),
            "nextFiscalYearEnd": info.get("nextFiscalYearEnd"),
            "numberOfAnalystOpinions": info.get("numberOfAnalystOpinions"),
        },
        "earnings_estimate": _rows_of(ticker.earnings_estimate, labels),
        "revenue_estimate": _rows_of(ticker.revenue_estimate, labels),
        "eps_trend": _rows_of(ticker.eps_trend, labels),
        "eps_revisions": _rows_of(ticker.eps_revisions, labels),
    }


# --------------------------------------------------------------------------
# Périmètre
# --------------------------------------------------------------------------


async def portfolio_symbols() -> list[str]:
    """Tickers des positions OUVERTES du portefeuille, hors versements.

    Passe par `compute_positions`, comme tout le reste du dépôt : les positions
    ne sont jamais stockées, elles sont recalculées depuis les transactions.

    **Un `SELECT DISTINCT ticker` ne convient pas**, et c'est mesuré : au
    premier run, il a rendu **7 titres au lieu de 4** — `CRWD`, `NVO` et `VOXR`
    sont clôturés depuis des mois mais restent dans l'historique. Le docstring
    disait déjà « ouvertes » ; la requête ne le faisait pas, et seule la
    production l'a montré, la base de test locale n'ayant aucune transaction
    (§11.3).

    Le plan de splits n'est PAS fourni : on ne lit ici que l'appartenance au
    périmètre, et un split multiplie les deux côtés sans jamais changer le
    signe de la quantité résiduelle. Aller chercher les splits coûterait un
    appel réseau par ligne pour une information qui ne changerait aucune
    réponse.
    """
    from sqlalchemy import select

    from app.db.database import AsyncSessionLocal
    from app.db.models import Transaction
    from app.services.portfolio_engine import compute_positions

    if AsyncSessionLocal is None:
        return []
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Transaction).order_by(Transaction.date))
        transactions = [tx.to_dict() for tx in result.scalars().all()]

    return open_symbols(compute_positions(transactions), cash_ticker=CASH_TICKER)


async def watchlist_symbols() -> list[str]:
    """Les titres suivis (D99) : sans capture, leur série n'existe pas et un
    jour manqué ne se rattrape pas à l'identique."""
    from sqlalchemy import select

    from app.db.database import AsyncSessionLocal
    from app.db.models import WatchlistItem

    if AsyncSessionLocal is None:
        return []
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(WatchlistItem.symbol))
        return list(result.scalars().all())


async def fmp_known_and_seen(
    snapshot_day: date,
) -> tuple[list[str], set[str]]:
    """(symboles à rappeler, symboles déjà connus du sondage).

    Un symbole servi une fois est rappelé tous les jours. Un symbole refusé
    n'est rappelé qu'après `REFUSAL_RETRY_DAYS`, et reste d'ici là dans
    `already_seen` pour ne pas consommer le budget de sondage.
    """
    from sqlalchemy import select

    from app.db.database import AsyncSessionLocal

    known = {s.upper() for s in FMP_SEED_SYMBOLS}
    seen: set[str] = set(known)
    if AsyncSessionLocal is None:
        return sorted(known), seen

    cutoff = stale_before(snapshot_day, REFUSAL_RETRY_DAYS)
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(
                AnalystEstimatesCapture.symbol,
                AnalystEstimatesCapture.status,
                AnalystEstimatesCapture.snapshot_date,
            ).where(AnalystEstimatesCapture.source == SOURCE_FMP)
        )
        for symbol, status, day in result.all():
            seen.add(symbol)
            if status == STATUS_OK:
                known.add(symbol)
            elif day is not None and day <= cutoff:
                # Refus assez ancien pour mériter une nouvelle tentative.
                seen.discard(symbol)
    return sorted(known), seen


async def probe_candidates(limit: int, already_seen: set[str]) -> list[str]:
    """Symboles US de l'univers jamais sondés, du plus gros au plus petit.

    **Deux corrections mesurées au premier run**, qui ont brûlé 50 appels pour
    zéro découverte (§11.4).

    1. **La gate `is_us_ticker`, la MÊME que la route.** `Universe.country` est
       le pays de la SOCIÉTÉ, pas celui de la place : filtrer dessus ramène les
       lignes londoniennes et francfortoises d'émetteurs américains. Les 50
       premiers candidats sondés étaient `0A3N.L`, `096.F`, `002795.SZ`… — zéro
       sur 50 au format `^[A-Z]{1,5}$`, donc zéro que `/ticker/{symbol}/
       analyst-estimates` aurait seulement accepté de transmettre. La fonction
       est importée, pas recopiée : deux regexes divergeraient.
    2. **L'ordre.** `ORDER BY symbol` faisait commencer par `0A…` et `002795`,
       soit le pire segment de l'univers. On trie désormais par TAILLE
       décroissante, pour que chaque journée de sondage découvre les émetteurs
       les plus susceptibles d'être servis.

    **La capitalisation n'existe nulle part en base** : `universe.market_cap`
    est une catégorie textuelle (« Large Cap »), et `financial_metrics` n'a pas
    de colonne de capitalisation. Le proxy retenu est donc
    `financial_metrics.revenues`, seul montant numérique de taille déjà stocké.
    C'est une approximation, elle est écrite ici plutôt que supposée ailleurs.
    """
    from sqlalchemy import select

    from app.db.database import AsyncSessionLocal
    from app.db.models import FinancialMetrics, Universe
    from app.routing import is_us_ticker

    if AsyncSessionLocal is None or limit <= 0:
        return []
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Universe.symbol)
            .select_from(Universe)
            .outerjoin(FinancialMetrics, FinancialMetrics.symbol == Universe.symbol)
            .where(
                Universe.country == "United States",
                Universe.delisted.is_(False),
                Universe.market_cap == "Large Cap",
            )
            # `NULLS LAST` explicite : un émetteur sans chiffre d'affaires connu
            # ne doit pas passer devant un émetteur mesuré. `symbol` départage,
            # sans quoi deux runs pourraient sonder deux lots différents.
            .order_by(FinancialMetrics.revenues.desc().nullslast(), Universe.symbol)
        )
        candidates = [
            row[0] for row in result.all() if row[0] and is_us_ticker(row[0])
        ]
    return next_probe_batch(candidates, already_seen, limit)


# --------------------------------------------------------------------------
# Écriture
# --------------------------------------------------------------------------


def _upsert(model: Any, rows: list[dict[str, Any]], keys: list[str]) -> Any:
    """UPSERT idempotent, dialecte détecté à l'exécution.

    Postgres en production, SQLite pour un run local sur base jetable : les
    deux dialectes exposent `on_conflict_do_update` avec la même API.
    """
    dialect = engine.dialect.name if engine is not None else "postgresql"
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        from sqlalchemy.dialects.postgresql import insert

    statement = insert(model).values(rows)
    updatable = {
        column.name: statement.excluded[column.name]
        for column in model.__table__.columns
        if column.name not in keys
    }
    return statement.on_conflict_do_update(index_elements=keys, set_=updatable)


async def write_rows(
    snapshot_rows: list[dict[str, Any]], capture_rows: list[dict[str, Any]]
) -> None:
    """Écrit les deux tables dans UNE transaction.

    Tout ou rien : une capture qui survivrait à des lignes perdues affirmerait
    « on a regardé et voici ce qu'on a écrit » sur une table qui ne les porte
    pas.
    """
    from app.db.database import AsyncSessionLocal

    if AsyncSessionLocal is None:
        raise NoDatabase("DATABASE_URL absente : snapshot impossible")
    async with AsyncSessionLocal() as session:
        async with session.begin():
            if snapshot_rows:
                await session.execute(
                    _upsert(
                        AnalystEstimatesSnapshot,
                        snapshot_rows,
                        ["source", "symbol", "period_type", "period_end", "snapshot_date"],
                    )
                )
            if capture_rows:
                await session.execute(
                    _upsert(
                        AnalystEstimatesCapture,
                        capture_rows,
                        ["source", "symbol", "snapshot_date"],
                    )
                )


# --------------------------------------------------------------------------
# Le job
# --------------------------------------------------------------------------


async def snapshot(
    *,
    snapshot_day: date,
    yf_symbols: list[str] | None,
    fmp_symbols: list[str] | None,
    probe_limit: int,
    skip_yfinance: bool,
    skip_fmp: bool,
    dry_run: bool,
) -> dict[str, Any]:
    """Un passage complet. Rend le compte-rendu servi au log et aux tests."""
    if engine is None and not dry_run:
        raise NoDatabase("DATABASE_URL absente : snapshot impossible")

    rows: list[dict[str, Any]] = []
    captures: list[dict[str, Any]] = []
    report: dict[str, Any] = {
        "snapshot_date": snapshot_day.isoformat(),
        "yfinance": {"symbols": 0, "rows": 0, "ok": 0, "failed": 0},
        "fmp": {"symbols": 0, "rows": 0, "ok": 0, "refused": 0, "empty": 0, "probed": 0},
    }

    # --- série positions et titres suivis, yfinance -----------------------
    if not skip_yfinance:
        if yf_symbols is not None:
            symbols = yf_symbols
        else:
            held = await portfolio_symbols()
            # Les positions d'abord : un passage interrompu les a déjà lues.
            symbols = capture_symbols(
                held, await watchlist_symbols(), cash_ticker=CASH_TICKER
            )
            report["yfinance"]["watched_added"] = len(symbols) - len(held)
        report["yfinance"]["symbols"] = len(symbols)
        for symbol in symbols:
            quote_symbol = resolve_quote_ticker(symbol)
            fetched_at = datetime.now(timezone.utc)
            try:
                payload = await asyncio.to_thread(fetch_yfinance_payload, quote_symbol)
            except Exception as exc:  # noqa: BLE001 — toute panne devient une capture
                logger.warning("yfinance %s : %s", quote_symbol, exc)
                captures.append(
                    {
                        "source": SOURCE_YFINANCE,
                        "symbol": symbol,
                        "snapshot_date": snapshot_day,
                        "status": STATUS_ERROR,
                        "rows_written": 0,
                        "http_status": None,
                        "error_message": f"{type(exc).__name__}: {exc}"[:500],
                        "symbol_returned": None,
                        "fetched_at": fetched_at,
                    }
                )
                report["yfinance"]["failed"] += 1
                continue
            new_rows, capture = rows_from_yfinance(
                symbol,
                payload,
                snapshot_date=snapshot_day,
                fetched_at=fetched_at,
                # Le symbole DEMANDÉ, pas le ticker de portefeuille : `AIXA`
                # est demandé sous `AIXA.DE`, et la divergence détectée doit
                # rester celle de la SOURCE, pas celle de notre mapping.
                requested_symbol=quote_symbol,
            )
            rows.extend(new_rows)
            captures.append(capture)
            report["yfinance"]["rows"] += len(new_rows)
            if capture["status"] == STATUS_OK:
                report["yfinance"]["ok"] += 1
            else:
                report["yfinance"]["failed"] += 1

    # --- série univers, FMP ------------------------------------------------
    if not skip_fmp:
        if fmp_symbols is not None:
            targets, probed = list(fmp_symbols), []
        else:
            known, seen = await fmp_known_and_seen(snapshot_day)
            probed = await probe_candidates(probe_limit, seen)
            targets = known + probed
        report["fmp"]["symbols"] = len(targets)
        report["fmp"]["probed"] = len(probed)

        from app.services.fmp import FMPService

        # Le cache est CONNECTÉ, et ce n'est pas une formalité : `bypass_cache`
        # saute la lecture mais conserve l'écriture, donc c'est cette connexion
        # qui réchauffe Redis pour les autres appelants. Un cache non connecté
        # ferait un `set` no-op et perdrait silencieusement ce bénéfice.
        # REDIS_URL absente ⇒ no-op, comme partout ailleurs dans le dépôt.
        cache = Cache()
        await cache.connect()
        service = FMPService(config.FMP_API_KEY, cache)
        try:
            for symbol in targets:
                fetched_at = datetime.now(timezone.utc)
                try:
                    # bypass_cache : lecture sautée, écriture conservée. Sans
                    # lui, le TTL de 7 jours ferait écrire six copies
                    # identiques sous six dates différentes.
                    data = await service.get_analyst_estimates(
                        symbol, bypass_cache=True
                    )
                except DataIncompleteError as exc:
                    # Réponse RÉUSSIE et vide : la source ne couvre pas ce
                    # titre. Ce n'est PAS un refus, et les confondre ferait
                    # re-sonder mensuellement un symbole hors plan comme un
                    # symbole non couvert.
                    captures.append(
                        capture_row(
                            source=SOURCE_FMP,
                            symbol=symbol,
                            snapshot_date=snapshot_day,
                            fetched_at=fetched_at,
                            status=STATUS_EMPTY,
                            http_status=getattr(exc, "http_status", None),
                            error_message=f"{type(exc).__name__}: {exc}"[:500],
                        )
                    )
                    report["fmp"]["empty"] += 1
                    continue
                except (
                    TickerNotFoundError,
                    SourceUnavailableError,
                    RateLimitError,
                ) as exc:
                    # `http_status` vient de LA SOURCE. `None` quand il n'y en
                    # a pas — panne réseau, clé absente — et un `None` honnête
                    # vaut mieux qu'un code inventé : c'est le défaut mesuré au
                    # §11.2, où 50 refus servis en 402 ont été enregistrés 503.
                    captures.append(
                        refusal(
                            source=SOURCE_FMP,
                            symbol=symbol,
                            snapshot_date=snapshot_day,
                            fetched_at=fetched_at,
                            http_status=getattr(exc, "http_status", None),
                            error_message=f"{type(exc).__name__}: {exc}"[:500],
                        )
                    )
                    report["fmp"]["refused"] += 1
                    continue
                new_rows, capture = rows_from_fmp(
                    symbol, data, snapshot_date=snapshot_day, fetched_at=fetched_at
                )
                rows.extend(new_rows)
                captures.append(capture)
                report["fmp"]["rows"] += len(new_rows)
                if capture["status"] == STATUS_OK:
                    report["fmp"]["ok"] += 1
        finally:
            await service.close()
            await cache.close()

    report["rows_total"] = len(rows)
    report["captures_total"] = len(captures)

    if dry_run:
        report["written"] = False
        return report

    await write_rows(rows, captures)
    report["written"] = True
    return report


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Snapshot quotidien des estimations d'analystes"
    )
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        help="jour logique de capture (défaut : aujourd'hui, UTC). Sert au rattrapage.",
    )
    parser.add_argument("--yf-symbols", default=None, help="liste séparée par des virgules")
    parser.add_argument("--fmp-symbols", default=None, help="liste séparée par des virgules")
    parser.add_argument("--probe-limit", type=int, default=DEFAULT_PROBE_LIMIT)
    parser.add_argument("--skip-yfinance", action="store_true")
    parser.add_argument("--skip-fmp", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="n'écrit rien")
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # Le job n'importe pas `app.main` : sans cet appel, le chemin cron
    # resterait le seul à journaliser la clé FMP en clair — et c'est justement
    # celui qui émet le plus d'appels FMP.
    install_secret_redaction()

    def _split(value: str | None) -> list[str] | None:
        if value is None:
            return None
        return [s.strip().upper() for s in value.split(",") if s.strip()]

    snapshot_day = args.date or datetime.now(timezone.utc).date()

    try:
        report = asyncio.run(
            snapshot(
                snapshot_day=snapshot_day,
                yf_symbols=_split(args.yf_symbols),
                fmp_symbols=_split(args.fmp_symbols),
                probe_limit=args.probe_limit,
                skip_yfinance=args.skip_yfinance,
                skip_fmp=args.skip_fmp,
                dry_run=args.dry_run,
            )
        )
    except NoDatabase as exc:
        logger.error("ÉCHEC : %s", exc)
        return 2

    logger.info(
        "snapshot %s : yfinance %d lignes (%d ok, %d en échec) | "
        "fmp %d lignes (%d ok, %d refusés, %d vides, %d sondés) | écrit=%s",
        report["snapshot_date"],
        report["yfinance"]["rows"],
        report["yfinance"]["ok"],
        report["yfinance"]["failed"],
        report["fmp"]["rows"],
        report["fmp"]["ok"],
        report["fmp"]["refused"],
        report["fmp"]["empty"],
        report["fmp"]["probed"],
        report["written"],
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
