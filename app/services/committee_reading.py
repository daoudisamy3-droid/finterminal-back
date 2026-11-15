"""Comité noté — la LECTURE des affirmations et de leurs verdicts (lot 11c-2c).

Rien ici n'écrit. Une ligne servie par affirmation : l'affirmation telle
qu'inscrite, son verdict FIGÉ s'il existe, et sinon son état calculé à la
lecture avec sa raison. Décision : `docs/comite-verdicts.md` §« La lecture ».

## Quatre états, et un seul porte un verdict

- `frozen` — le passage du soir a figé la ligne `committee_verdict` : c'est
  le SEUL verdict, celui que la notation de 11c-3 comptera ;
- `pending` — la règle attend (`no_session_after_recorded_at`,
  `maturity_not_reached`), dates connues servies à côté ;
- `unresolved` — l'échéance est passée et la série n'a plus de séance : rien
  ne viendra, et ce n'est pas un faux ;
- `awaiting_pass` — la règle trancherait déjà, mais le passage du soir n'a pas
  encore figé. **Le rendement et `claim_holds` ne sont PAS servis** : un
  verdict lu à 15 h sur une série que la source peut encore réviser avant
  23:30 ne serait pas celui qui sera compté, et deux verdicts pour une même
  affirmation, c'est exactement ce que la contrainte UNIQUE interdit ;
- `unknown` — la lecture n'a pas pu calculer (série muette, devise absente,
  affirmation que la règle refuse), raison nommée. Jamais `pending` par
  défaut : « je n'ai pas pu regarder » n'est pas « ça attend ».

## Le calcul à la lecture suit le passage, pas une copie

Même série (`committee_pass.read_series`), même règle
(`resolve_total_return`), même refus d'une devise absente. Une série par
symbole et par requête, et SEULEMENT pour les affirmations sans verdict : une
ligne figée ne relit jamais la source.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import func, select

from app.db.models import CommitteeClaim, CommitteeVerdict
from app.services.committee_pass import CURRENCY_UNKNOWN, SERIES_UNAVAILABLE, read_series
from app.services.committee_resolution import (
    CommitteeResolutionError,
    resolve_total_return,
)
from app.services.fund_book import as_utc
from app.services.ticker_mapping import resolve_quote_ticker

__all__ = [
    "AWAITING_EVENING_PASS",
    "STATES",
    "build_entry",
    "read_committee",
]

logger = logging.getLogger(__name__)

STATES: tuple[str, ...] = ("frozen", "pending", "unresolved", "awaiting_pass", "unknown")

#: La règle tranche, le passage n'a pas encore figé.
AWAITING_EVENING_PASS = "awaiting_evening_pass"
#: La règle refuse l'affirmation (variable fermée, base de rendement autre).
RULE_REFUSED = "rule_refused"

_SIDES = ("BULL", "BEAR")


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def build_entry(
    claim: dict[str, Any],
    verdict: dict[str, Any] | None,
    resolution: dict[str, Any] | None = None,
    unknown_reason: str | None = None,
) -> dict[str, Any]:
    """Une ligne servie. Pur : l'affirmation, et ce qu'on sait de son verdict.

    `verdict` : la ligne figée (`CommitteeVerdict.to_dict`), ou `None`.
    `resolution` : ce que la règle rend à la lecture, pour une ligne non figée.
    `unknown_reason` : pourquoi la lecture n'a pas pu calculer.
    """
    if verdict is not None:
        return {"claim": claim, "state": "frozen", "state_reason": None,
                "verdict": verdict, "schedule": None}

    if resolution is None:
        return {"claim": claim, "state": "unknown",
                "state_reason": unknown_reason or SERIES_UNAVAILABLE,
                "verdict": None, "schedule": None}

    # Les dates que la règle connaît déjà — jamais le rendement d'une ligne
    # non figée (cf. la docstring : `awaiting_pass`).
    schedule = {
        "base_session": _iso(resolution.get("base_session")),
        "maturity_date": _iso(resolution.get("maturity_date")),
    }
    status = resolution.get("status")
    if status == "resolved":
        return {"claim": claim, "state": "awaiting_pass",
                "state_reason": AWAITING_EVENING_PASS, "verdict": None,
                "schedule": schedule}
    return {"claim": claim, "state": status, "state_reason": resolution.get("reason"),
            "verdict": None, "schedule": schedule}


async def _rows(
    session_factory: Any,
    *,
    symbol: str | None,
    agent: str | None,
    side: str | None,
    limit: int,
) -> tuple[list[tuple[Any, Any]], int]:
    filters = []
    if symbol is not None:
        filters.append(CommitteeClaim.symbol == symbol)
    if agent is not None:
        filters.append(CommitteeClaim.agent == agent)
    if side is not None:
        filters.append(CommitteeClaim.side == side)
    async with session_factory() as session:
        total = (
            await session.execute(select(func.count(CommitteeClaim.id)).where(*filters))
        ).scalar_one()
        rows = (
            await session.execute(
                select(CommitteeClaim, CommitteeVerdict)
                .outerjoin(CommitteeVerdict, CommitteeVerdict.claim_id == CommitteeClaim.id)
                .where(*filters)
                .order_by(CommitteeClaim.id.desc())
                .limit(limit)
            )
        ).all()
    return [(c, v) for c, v in rows], int(total)


async def read_committee(
    session_factory: Any,
    yfinance: Any,
    *,
    symbol: str | None = None,
    agent: str | None = None,
    side: str | None = None,
    limit: int = 50,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Les affirmations, de la plus récente à la plus ancienne, et leur état.

    Lève si la base est muette : la route le traduit en `store_unreachable`.
    `yfinance` absent → les lignes non figées sortent en `unknown`, nommées.
    """
    if session_factory is None:
        raise RuntimeError("DATABASE_URL absente")
    if side is not None and side not in _SIDES:
        raise ValueError(f"side {side!r} : BULL ou BEAR")
    moment = now or datetime.now(tz=timezone.utc)
    rows, total = await _rows(session_factory, symbol=symbol, agent=agent, side=side, limit=limit)

    cache: dict[str, Any] = {}
    entries = []
    for claim_row, verdict_row in rows:
        claim = claim_row.to_dict()
        if verdict_row is not None:
            entries.append(build_entry(claim, verdict_row.to_dict()))
            continue

        quote = resolve_quote_ticker(claim_row.symbol)
        if quote not in cache:
            if yfinance is None:
                cache[quote] = None
            else:
                try:
                    cache[quote] = await read_series(yfinance, quote, moment)
                except Exception as e:  # noqa: BLE001 — une ligne tombe, les autres vivent
                    logger.warning("comite/lecture : serie %s indisponible (%s)", quote, e)
                    cache[quote] = None
        series = cache[quote]
        if series is None:
            entries.append(build_entry(claim, None, unknown_reason=SERIES_UNAVAILABLE))
            continue
        closes, cutoff, currency, tz_name = series
        if not currency:
            # Même refus que le passage : sans devise, la règle d'ajustement
            # n'est pas nommable, et le passage n'écrira rien non plus.
            entries.append(build_entry(claim, None, unknown_reason=CURRENCY_UNKNOWN))
            continue
        rule_claim = dict(claim, recorded_at=as_utc(claim_row.recorded_at))
        try:
            resolution = resolve_total_return(rule_claim, closes, cutoff, tz_name)
        except CommitteeResolutionError:
            entries.append(build_entry(claim, None, unknown_reason=RULE_REFUSED))
            continue
        entries.append(build_entry(claim, None, resolution))

    counts = {state: 0 for state in STATES}
    for entry in entries:
        counts[entry["state"]] += 1
    return {
        "entries": entries,
        "counts": counts,
        "window": {
            "limit": limit,
            "rows_returned": len(entries),
            "rows_available": total,
            "truncated": total > len(entries),
        },
        "filters": {"symbol": symbol, "agent": agent, "side": side},
        "write_path": {
            "claims": "python -m scripts.record_claim",
            "verdicts": "python -m scripts.resolve_claims (job fund_valuation, 23:30 UTC)",
            "api_or_mcp_write": None,
        },
    }
