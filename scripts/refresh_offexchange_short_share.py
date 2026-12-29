"""R72-2a — chaque soir, la part du volume hors bourse déclarée vendue à découvert, S&P 500.

    python -m scripts.refresh_offexchange_short_share
    python -m scripts.refresh_offexchange_short_share --dry-run
    python -m scripts.refresh_offexchange_short_share --date 2026-12-28 --dry-run

**Seconde étape du job `discovery_market`** (`0 23 * * 1-5`, service
`cron-discovery-market`) : **aucun service Railway neuf**, la règle de la file
quand Daoudi n'a pas donné de go pour un cron. 23:00 UTC est 42 minutes après
la publication du fichier FINRA, mesurée à 22:18 UTC trois séances de suite
(`reg_sho_daily.MEASURED_PUBLICATION_HOUR_UTC`), et après la clôture de New
York dans les deux régimes d'heure. Placée APRÈS l'étape `market` : `run_steps`
s'arrête au premier échec, donc une panne ici ne peut pas priver le dépôt de
ses cours du soir.

La formule et ses seuils sont dans `app/services/offexchange_short_share.py`,
mesurés avant d'être écrits (`docs/phase0/indice-achats-hors-bourse.md`, R72
et R72-1). Ce script ne décide rien : il lit, il calcule, il écrit, il compte.

**Ce qui est lu, en mémoire, sans un octet sur le disque** : les deux pages
Wikipédia de la composition (la liste et ses changements datés), un fichier
FINRA de ~520 Ko par séance, les clôtures non ajustées d'environ 503 titres.

**Ce qui est écrit** : une ligne par séance des dix derniers jours de semaine
(jamais avant le 14/12/2026, première séance mesurée). Une séance tenue n'est
jamais réécrite ; une séance absente ou restée `null` est (re)calculée — un
soir manqué ou une clôture pas encore servie se rattrapent au passage suivant.
Un jour sans fichier FINRA (403 : férié) n'écrit rien.

| code | sens |
|---|---|
| **0** | passage fait (séances `null` comprises, ou rien à calculer) |
| **1** | composition illisible, aucune clôture lue, panne FINRA autre qu'un 403, ou base absente |
| **2** | argument illisible |
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import urllib.error
import urllib.request
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Callable

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db.models import OffExchangeShortShare
from app.log_redaction import install_secret_redaction
from app.services import offexchange_short_share as oss

logger = logging.getLogger("refresh_offexchange_short_share")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_BAD_ARGUMENT = 2

USER_AGENT = "finterminal-scheduled-refresh"


class IngestionError(RuntimeError):
    """Une source dont on ne peut rien conclure : le passage s'arrête, rien d'écrit."""


# --- Lecture des sources ---------------------------------------------------


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def read_composition() -> tuple[set[str], list[dict[str, Any]]]:
    try:
        current = oss.parse_composition(_get(oss.COMPOSITION_URL).decode("utf-8"))
        changes = oss.parse_changes(_get(oss.CHANGES_URL).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, StopIteration) as exc:
        raise IngestionError(f"composition illisible : {type(exc).__name__} {exc}") from exc
    # Le contrôle C1 de R72 : une liste hors de 500 à 506 titres n'est pas le
    # S&P 500 que la mesure a vu (page refondue, tableau déplacé).
    if not 500 <= len(current) <= 506:
        raise IngestionError(f"composition à {len(current)} titres, hors de 500 à 506")
    return current, changes


def read_finra(day: date) -> dict[str, tuple[float, float]] | None:
    """``None`` sur 403 : le fichier n'existe pas (férié), mesuré, jamais un refus."""
    url = oss.FINRA_URL.format(day=day.strftime("%Y%m%d"))
    try:
        body = _get(url)
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            return None
        raise IngestionError(f"FINRA {day} : HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise IngestionError(f"FINRA {day} : {type(exc).__name__} {exc}") from exc
    return oss.parse_finra(body.decode("utf-8"))


def read_closes(symbols: Iterable[str], start: date, end: date) -> dict[str, dict[str, float]]:
    """``{symbole de la liste: {séance ISO: clôture non ajustée}}``, par lots de 100.

    Jusqu'à AUJOURD'HUI et non jusqu'à la dernière séance voulue : Yahoo
    ajuste aussi sur les divisions postérieures, que `unadjusted` ne verrait
    pas sinon. Deux passages : un lot rend parfois une erreur passagère, qui
    se lirait sinon « titre sans cours » (R72).
    """
    import warnings

    import yfinance as yf

    stored: dict[str, dict[str, float]] = {}
    for _ in range(2):
        todo = sorted(s for s in set(symbols) if not stored.get(s))
        for i in range(0, len(todo), 100):
            batch = {s: oss.yahoo_symbol(s) for s in todo[i : i + 100]}
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                frame = yf.download(
                    list(batch.values()), start=start.isoformat(), end=end.isoformat(),
                    auto_adjust=False, actions=True, group_by="ticker",
                    progress=False, threads=4,
                )
            if frame is None or frame.empty:
                continue
            for symbol, name in batch.items():
                if name not in frame.columns.get_level_values(0):
                    continue
                one = frame[name].dropna(subset=["Close"])
                if one.empty:
                    continue
                raw = oss.unadjusted(one["Close"], one["Stock Splits"].fillna(0.0))
                stored[symbol] = {d.date().isoformat(): float(v) for d, v in raw.items()}
    return stored


# --- Base ------------------------------------------------------------------


def _factory(session_factory: Any) -> Any:
    if session_factory is None:
        from app.db.database import AsyncSessionLocal as session_factory
    if session_factory is None:
        raise IngestionError("base indisponible : DATABASE_URL absente")
    return session_factory


async def held_sessions(days: list[date], session_factory: Any = None) -> set[date]:
    """Les séances déjà TENUES (valeur non nulle) : elles ne se réécrivent pas."""
    from sqlalchemy import select

    table = OffExchangeShortShare
    async with _factory(session_factory)() as session:
        result = await session.execute(
            select(table.session_date).where(
                table.session_date.in_(days), table.value.is_not(None)
            )
        )
        return set(result.scalars())


async def write(rows: list[dict[str, Any]], session_factory: Any = None) -> None:
    """Remplace les séances calculées, dans UNE transaction."""
    from sqlalchemy import delete, insert

    table = OffExchangeShortShare.__table__
    async with _factory(session_factory)() as session:
        async with session.begin():
            await session.execute(
                delete(table).where(table.c.session_date.in_([r["session_date"] for r in rows]))
            )
            await session.execute(insert(table), rows)


# --- Le passage --------------------------------------------------------------


async def run(
    *,
    today: date,
    dry_run: bool,
    session_factory: Any = None,
    composition: Callable[[], tuple[set[str], list[dict[str, Any]]]] = read_composition,
    finra: Callable[[date], dict[str, tuple[float, float]] | None] = read_finra,
    closes: Callable[[Iterable[str], date, date], dict[str, dict[str, float]]] = read_closes,
) -> dict[str, Any]:
    days = oss.weekdays(today)
    report: dict[str, Any] = {"jours": [d.isoformat() for d in days], "ecrit": False}
    held = set() if dry_run and session_factory is None else await held_sessions(days, session_factory)
    todo = [d for d in days if d not in held]
    report["deja_tenues"] = len(held)
    if not todo:
        logger.info("rien à calculer : %d séances déjà tenues", len(held))
        return report

    current, changes = composition()
    files: dict[date, dict[str, tuple[float, float]]] = {}
    for day in todo:
        rows = finra(day)
        if rows is None:
            logger.info("FINRA %s : pas de fichier (férié ?), rien écrit", day)
            continue
        files[day] = rows
    report["sans_fichier"] = [d.isoformat() for d in todo if d not in files]
    if not files:
        return report

    members = {d: oss.members_on(d.isoformat(), current, changes) for d in files}
    wanted = set().union(*members.values())
    prices = closes(wanted, min(files), today + timedelta(days=1))
    if not prices:
        raise IngestionError(f"aucune clôture lue sur {len(wanted)} titres")

    computed_at = datetime.now(UTC)
    out: list[dict[str, Any]] = []
    for day in sorted(files):
        iso = day.isoformat()
        by_symbol = {s: prices[s][iso] for s in members[day] if iso in prices.get(s, {})}
        result = oss.compute_session(files[day], by_symbol, members[day])
        out.append({
            "session_date": day,
            **{k: result[k] for k in (
                "value", "null_reason", "members", "covered", "coverage",
                "short_dollar_volume", "total_dollar_volume",
            )},
            "missing_finra": json.dumps(result["missing_finra"]),
            "missing_close": json.dumps(result["missing_close"]),
            "computed_at": computed_at,
        })
        logger.info(
            "%s | part %s | %d/%d titres%s%s",
            iso,
            "null (" + result["null_reason"] + ")" if result["value"] is None
            else f"{result['value']:.4f}",
            result["covered"], result["members"],
            f" | sans ligne FINRA : {', '.join(result['missing_finra'])}" if result["missing_finra"] else "",
            f" | sans clôture : {', '.join(result['missing_close'])}" if result["missing_close"] else "",
        )
    report["seances"] = {
        r["session_date"].isoformat(): {
            "part": None if r["value"] is None else round(r["value"], 6),
            "couverture": round(r["coverage"], 5),
        }
        for r in out
    }
    if not dry_run:
        await write(out, session_factory)
        report["ecrit"] = True
    return report


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", help="jour du passage (ISO), pour rejouer")
    parser.add_argument("--dry-run", action="store_true", help="lit et calcule, n'écrit rien")
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    install_secret_redaction()
    today = datetime.now(UTC).date()
    if args.date:
        try:
            today = date.fromisoformat(args.date)
        except ValueError:
            logger.error("--date illisible : %s", args.date)
            return EXIT_BAD_ARGUMENT
    try:
        report = asyncio.run(run(today=today, dry_run=args.dry_run))
    except IngestionError as exc:
        logger.error("ÉCHEC : %s", exc)
        return EXIT_FAILED
    logger.info("COMPTEURS offexchange_short_share %s", json.dumps(report, ensure_ascii=True))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
