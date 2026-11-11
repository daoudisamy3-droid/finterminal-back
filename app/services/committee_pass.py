"""Comité noté — le passage qui TRANCHE et FIGE les affirmations (lot 11c-2b).

Il lit les affirmations inscrites sans verdict, la série que l'outil de
résolution du catalogue sert (`ticker_ohlcv` `1day`, jambe yfinance), appelle
`committee_resolution.resolve_total_return` puis la garde
`committee_verdicts.verdict_row`, et écrit en ajout seul. Rien d'autre :
aucun prix n'est reporté, aucun verdict n'est déduit d'une absence.

## La série : `get_history` `1day`, ajustée, celle que sert la route

`auto_adjust=True` (le défaut) : c'est la série de rendement total que
`ticker_ohlcv` sert, la même fonction et le même cache. Sur une ligne cotée en
sous-unité elle est RECONSTRUITE (`total_return.rebuild_adjusted_records`) —
règle ouverte par la mesure de ce lot, `docs/phase0/comite-pence.md`. Le
contraire exact de `fund_book._series`, qui lit le prix COTÉ parce qu'un prix
d'entrée est ce que la ligne a coûté.

**La fenêtre est `max`, et c'est sans effet sur le verdict** : mesuré au lot
11c-2b, les niveaux d'une séance ne dépendent que des coupons POSTÉRIEURS,
donc `6mo` et `1y` rendent les mêmes clôtures au bit près. `max` couvre toute
affirmation, quel que soit son âge, sans calculer une fenêtre par ligne.

## La règle d'ajustement se lit dans la DEVISE, et une devise absente refuse

`get_history` ne rend pas la règle appliquée : il la décide sur la devise des
métadonnées de SA réponse. Le passage la relit par `get_info` et la nomme par
`total_return.adjustment_rule`. **Devise absente → aucun verdict** : la règle
par défaut serait `source_adj_close`, donc une ligne en pence écrirait un nom
de règle faux dans un verdict qui ne se corrige plus. Elle attend le passage
suivant, comptée et nommée.

## Idempotent par le schéma

Seules les affirmations SANS verdict sont lues, et `claim_id` est UNIQUE : une
relance ne change rien, une course entre deux passages heurte la contrainte et
se compte `exists`. `pending` et `unresolved` ne s'écrivent pas
(`docs/comite-verdicts.md`) : ils se recalculent au passage suivant.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from app.db.models import CommitteeClaim, CommitteeVerdict
from app.services.committee_resolution import (
    RESOLVABLE_VARIABLES,
    CommitteeResolutionError,
    resolve_total_return,
)
from app.services.committee_verdicts import CommitteeVerdictError, verdict_row
from app.services.fund_book import as_utc
from app.services.risk import last_closed_session_date, parse_closes
from app.services.ticker_mapping import resolve_quote_ticker
from app.services.total_return import adjustment_rule

__all__ = ["CURRENCY_UNKNOWN", "SERIES_SOURCE", "SERIES_UNAVAILABLE", "read_series", "run_pass"]

logger = logging.getLogger(__name__)

#: La jambe lue. La seule qui serve un rendement total mesuré (11c-2a).
SERIES_SOURCE = "yfinance"

#: Fenêtre de lecture — cf. la docstring : sans effet sur le verdict, mesuré.
_HISTORY_PERIOD = "max"

#: Raisons de non-écriture propres au passage (celles de la règle viennent de
#: `committee_resolution`).
SERIES_UNAVAILABLE = "series_unavailable"
CURRENCY_UNKNOWN = "currency_unknown"


async def _open_claims(session_factory: Any) -> list[dict[str, Any]]:
    """Les affirmations tranchables qui n'ont pas encore de verdict."""
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(CommitteeClaim)
                .outerjoin(CommitteeVerdict, CommitteeVerdict.claim_id == CommitteeClaim.id)
                .where(CommitteeVerdict.id.is_(None))
                .where(CommitteeClaim.variable.in_(RESOLVABLE_VARIABLES))
                .order_by(CommitteeClaim.id)
            )
        ).scalars().all()
    out = []
    for row in rows:
        claim = row.to_dict()
        # `to_dict` rend l'instant en ISO ; la règle veut l'instant lui-même.
        claim["recorded_at"] = as_utc(row.recorded_at)
        out.append(claim)
    return out


async def read_series(
    yfinance: Any, quote: str, now: datetime
) -> tuple[dict[date, float], date, str | None, str | None]:
    """Clôtures closes, dernière séance close, devise et fuseau de la place.

    Publique parce que la lecture (11c-2c) doit lire LA MÊME série que le
    passage : un état calculé sur une autre série annoncerait un autre verdict.
    """
    info = await yfinance.get_info(quote) or {}
    currency = info.get("currency")
    tz_name = info.get("exchangeTimezoneName")
    cutoff = last_closed_session_date(now, tz_name)
    rows = await yfinance.get_history(quote, period=_HISTORY_PERIOD, interval="1d")
    return parse_closes(rows or [], cutoff), cutoff, currency, tz_name


async def _append(session_factory: Any, row: dict[str, Any]) -> str:
    async with session_factory() as session:
        try:
            await session.execute(insert(CommitteeVerdict).values(**row))
            await session.commit()
        except IntegrityError:
            # Un autre passage l'a figé entre notre lecture et notre écriture :
            # c'est la contrainte qui tranche, et elle a raison.
            await session.rollback()
            return "exists"
    return "written"


async def run_pass(
    session_factory: Any, yfinance: Any, *, now: datetime | None = None
) -> dict[str, Any]:
    """Un passage. Rend un compte-rendu ; ne lève que si la base est muette."""
    if session_factory is None:
        raise RuntimeError("DATABASE_URL absente")
    moment = now or datetime.now(tz=timezone.utc)
    claims = await _open_claims(session_factory)

    report: dict[str, Any] = {
        "claims_open": len(claims),
        "verdicts_written": 0,
        "verdicts_existing": 0,
        "waiting": {},
        "refused": [],
        "symbols_without_series": [],
    }
    waiting: Counter[str] = Counter()
    cache: dict[str, tuple[dict[date, float], date, str | None, str | None] | None] = {}

    for claim in claims:
        quote = resolve_quote_ticker(claim["symbol"])
        if quote not in cache:
            try:
                cache[quote] = await read_series(yfinance, quote, moment)
            except Exception as e:  # noqa: BLE001 — une ligne tombe, les autres vivent
                logger.warning("comite : serie %s indisponible (%s)", quote, e)
                cache[quote] = None
                report["symbols_without_series"].append(quote)
        series = cache[quote]
        if series is None:
            waiting[SERIES_UNAVAILABLE] += 1
            continue
        closes, cutoff, currency, tz_name = series
        if not currency:
            waiting[CURRENCY_UNKNOWN] += 1
            continue

        try:
            resolution = resolve_total_return(claim, closes, cutoff, tz_name)
            row = verdict_row(
                claim,
                resolution,
                series_source=SERIES_SOURCE,
                adjustment_rule=adjustment_rule(currency),
            )
        except (CommitteeResolutionError, CommitteeVerdictError) as e:
            report["refused"].append({"claim_id": claim["id"], "reason": str(e)})
            continue
        if row is None:
            waiting[resolution["reason"] or resolution["status"]] += 1
            continue

        outcome = await _append(session_factory, row)
        report["verdicts_written" if outcome == "written" else "verdicts_existing"] += 1

    report["waiting"] = dict(sorted(waiting.items()))
    return report
