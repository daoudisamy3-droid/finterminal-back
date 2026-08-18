"""Holders v1 — Smart Money brique 2.

Composite : agrégat institutionnel FMP (positions-summary 13F) + signal breadth
QoQ calculé en interne (variation du nombre d'institutions détentrices) + top
détenteurs via yfinance.

Discipline (miroir insiders PR#15) :
- null ≠ 0 : 0 = variation nulle (NEUTRE) ; null = donnée manquante (verdict null).
- Seuil de matérialité anti-bruit megacap : max(plancher absolu, % de last).
- Signal v1 = BREADTH (nb d'institutions), PAS net flow en actions. Le `basis`
  doit le dire littéralement.
- Decimal pour tout monétaire, sérialisé en float en sortie.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.cache import Cache
from app.config import CACHE_TTL
from app.exceptions import (
    DataIncompleteError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services.fmp import FMPService
from app.services.yfinance_service import YFinanceService

logger = logging.getLogger(__name__)

# Constantes tunables (signal v1)
HOLDERS_MIN_ABS_CHANGE = 10        # plancher absolu de matérialité (nb d'institutions)
HOLDERS_REL_CHANGE = 0.01          # 1% de lastInvestorsHolding

# Garde-fous résolution trimestre 13F (45j de lag entre fin de Q et deadline filing)
QUARTER_LAG_DAYS = 45
MAX_QUARTER_ATTEMPTS = 3

# Limites top holders côté yfinance
TOP_INSTITUTIONAL_LIMIT = 15
TOP_MUTUALFUND_LIMIT = 10

_BASIS_VALID = (
    "variation QoQ du nombre d'institutions détentrices (13F), "
    "breadth — pas un net flow en actions"
)
_BASIS_NULL = "données QoQ 13F indisponibles"

# Version de FORME du payload caché, à incrémenter à chaque changement de
# structure. Le TTL holders est de 7 jours : sans bump, un correctif de payload
# reste invisible une semaine sur tout ticker déjà en cache. C'est exactement ce
# qui est arrivé au correctif `signal.source` — d'où cette note.
_CACHE_KEY_VERSION = "v2"


# ---------------------------------------------------------------------------
# Pure logic
# ---------------------------------------------------------------------------


def compute_holders_signal(
    investors_change: int | None,
    last_investors_holding: int | None,
    source: str = "fmp",
) -> dict[str, Any]:
    """Signal breadth QoQ. null si données absentes ; sinon ACCUMULATION/DISTRIBUTION/NEUTRE.

    `source` doit nommer la source qui a RÉELLEMENT fourni les entrées du
    signal. En dégradation (FMP muet), c'est yfinance — et yfinance ne publie
    pas de QoQ 13F, d'où un verdict null. Annoncer "fmp" dans ce cas ferait
    passer une absence de données pour un calcul FMP.
    """
    if investors_change is None or last_investors_holding in (None, 0):
        return {
            "verdict": None,
            "basis": _BASIS_NULL,
            "value": investors_change,
            "materiality_threshold": None,
            "source": source,
        }
    threshold = max(
        HOLDERS_MIN_ABS_CHANGE,
        round(HOLDERS_REL_CHANGE * last_investors_holding),
    )
    if investors_change > threshold:
        verdict = "ACCUMULATION"
    elif investors_change < -threshold:
        verdict = "DISTRIBUTION"
    else:
        # 0 inclus : variation présente mais sous le seuil → NEUTRE (PAS null).
        verdict = "NEUTRE"
    return {
        "verdict": verdict,
        "basis": _BASIS_VALID,
        "value": investors_change,
        "materiality_threshold": threshold,
        "source": source,
    }


# ---------------------------------------------------------------------------
# Helpers trimestre 13F
# ---------------------------------------------------------------------------


def _quarter_end_date(year: int, quarter: int) -> date:
    if quarter == 1:
        return date(year, 3, 31)
    if quarter == 2:
        return date(year, 6, 30)
    if quarter == 3:
        return date(year, 9, 30)
    if quarter == 4:
        return date(year, 12, 31)
    raise ValueError(f"Quarter invalide : {quarter}")


def _previous_quarter(year: int, quarter: int) -> tuple[int, int]:
    if quarter == 1:
        return year - 1, 4
    return year, quarter - 1


def _current_quarter_of(today: date) -> tuple[int, int]:
    return today.year, (today.month - 1) // 3 + 1


def _resolve_quarter_candidates(
    today: date, max_attempts: int = MAX_QUARTER_ATTEMPTS
) -> list[tuple[int, int]]:
    """Liste ordonnée de (year, quarter) à tester, du plus récent FILED au plus ancien.

    Skippe le trimestre courant et tout trimestre qui n'a pas dépassé le lag de 45j
    depuis sa fin.
    """
    cy, cq = _current_quarter_of(today)
    py, pq = _previous_quarter(cy, cq)
    prev_end = _quarter_end_date(py, pq)
    days_since = (today - prev_end).days
    if days_since >= QUARTER_LAG_DAYS:
        start_y, start_q = py, pq
    else:
        start_y, start_q = _previous_quarter(py, pq)

    candidates: list[tuple[int, int]] = []
    y, q = start_y, start_q
    for _ in range(max_attempts):
        candidates.append((y, q))
        y, q = _previous_quarter(y, q)
    return candidates


# ---------------------------------------------------------------------------
# Fetchers
# ---------------------------------------------------------------------------


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _money_to_float(value: Any) -> float | None:
    """Decimal-safe pour les montants ; float final pour sérialisation JSON."""
    if value is None:
        return None
    try:
        return float(Decimal(str(value)))
    except Exception:  # noqa: BLE001
        return None


async def _fetch_fmp_aggregate(
    symbol: str, fmp: FMPService, today: date
) -> tuple[dict[str, Any] | None, str | None]:
    """Tente jusqu'à MAX_QUARTER_ATTEMPTS trimestres. None,None si tout échoue."""
    candidates = _resolve_quarter_candidates(today)
    for year, quarter in candidates:
        try:
            raw = await fmp.get_institutional_positions_summary(
                symbol, year=year, quarter=quarter
            )
        except (DataIncompleteError, TickerNotFoundError):
            continue
        except (SourceUnavailableError, RateLimitError) as e:
            logger.info(
                "holders FMP %s Q%d-%d indispo : %s", symbol, quarter, year, e
            )
            return None, None
        # FMP renvoie une liste d'1 dict (ou parfois plusieurs records).
        if isinstance(raw, list) and raw:
            entry = raw[0]
        elif isinstance(raw, dict):
            entry = raw
        else:
            continue
        as_of = f"{year}-Q{quarter}"
        return entry, as_of
    return None, None


async def _fetch_yfinance_block(
    symbol: str, yfinance: YFinanceService
) -> dict[str, Any]:
    """Récupère l'agrégat yfinance + top institutional + top mutualfund en parallèle.

    Robuste aux exceptions : champ par champ, jamais d'exception remontée.
    """

    async def _info_pct() -> float | None:
        try:
            info = await yfinance.get_info(symbol)
            held = info.get("heldPercentInstitutions") if info else None
            return _to_float(held) * 100.0 if held is not None else None
        except Exception as e:  # noqa: BLE001
            logger.info("holders yfinance info %s indispo : %s", symbol, e)
            return None

    async def _top_inst() -> list[dict[str, Any]]:
        try:
            rows = await yfinance.get_institutional_holders(symbol)
        except Exception as e:  # noqa: BLE001
            logger.info("holders yfinance inst %s indispo : %s", symbol, e)
            return []
        return _normalize_yf_holders(rows, TOP_INSTITUTIONAL_LIMIT)

    async def _top_mf() -> list[dict[str, Any]]:
        try:
            rows = await yfinance.get_mutualfund_holders(symbol)
        except Exception as e:  # noqa: BLE001
            logger.info("holders yfinance mf %s indispo : %s", symbol, e)
            return []
        return _normalize_yf_holders(rows, TOP_MUTUALFUND_LIMIT)

    pct, inst, mf = await asyncio.gather(_info_pct(), _top_inst(), _top_mf())
    return {
        "institutional_ownership_pct": pct,
        "top_institutional": inst,
        "top_mutualfund": mf,
    }


def _normalize_yf_holders(rows: Any, limit: int) -> list[dict[str, Any]]:
    """yfinance retourne une liste de dicts (déjà aplatie par yfinance_service)."""
    if not rows:
        return []
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        out.append(
            {
                "holder": row.get("Holder") or row.get("holder"),
                "shares": _to_int(row.get("Shares") or row.get("shares")),
                "pct_out": _to_float(row.get("pctHeld") or row.get("% Out")),
                "value_usd": _money_to_float(row.get("Value") or row.get("value")),
                "date_reported": _stringify_date(
                    row.get("Date Reported") or row.get("dateReported")
                ),
                "source": "yfinance",
            }
        )
    return out


def _stringify_date(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()[:10]
        except Exception:  # noqa: BLE001
            return str(value)[:10]
    return str(value)[:10] or None


# ---------------------------------------------------------------------------
# Orchestrateur
# ---------------------------------------------------------------------------


async def get_holders(
    symbol: str,
    cache: Cache,
    fmp: FMPService,
    yfinance: YFinanceService,
    today: date | None = None,
) -> dict[str, Any]:
    """Construit l'enveloppe holders complète {source, data, symbol, family, cached}.

    Stratégie :
    1. cache hit → renvoie avec `cached: True`
    2. tente FMP agrégat (jusqu'à 3 trimestres) en parallèle avec yfinance
    3. assemble payload, cache 7j, renvoie `cached: False`
    """
    symbol = symbol.upper()
    today = today or date.today()

    cache_key = Cache.build_key("holders", symbol, _CACHE_KEY_VERSION)
    cached_payload = await cache.get(cache_key)
    if cached_payload is not None:
        # Flip cached flag à True (le payload stocké a cached:false).
        return {**cached_payload, "cached": True}

    # Fetch parallèles : FMP (avec backoff trimestre) + yfinance.
    fmp_result, yf_block = await asyncio.gather(
        _fetch_fmp_aggregate(symbol, fmp, today),
        _fetch_yfinance_block(symbol, yfinance),
        return_exceptions=False,
    )
    fmp_entry, as_of_quarter = fmp_result

    if fmp_entry is not None:
        envelope_source = "fmp"
        investors_change = _to_int(fmp_entry.get("investorsHoldingChange"))
        last_holding = _to_int(fmp_entry.get("lastInvestorsHolding"))
        aggregate = {
            "institutional_ownership_pct": _to_float(fmp_entry.get("ownershipPercent")),
            "investors_holding": _to_int(fmp_entry.get("investorsHolding")),
            "investors_holding_change_qoq": investors_change,
            "total_invested_usd": _money_to_float(fmp_entry.get("totalInvested")),
            "put_call_ratio": _to_float(fmp_entry.get("putCallRatio")),
            "source": "fmp",
        }
        signal = compute_holders_signal(
            investors_change, last_holding, source="fmp"
        )
    else:
        envelope_source = "yfinance"
        as_of_quarter = None
        aggregate = {
            "institutional_ownership_pct": yf_block["institutional_ownership_pct"],
            "investors_holding": None,
            "investors_holding_change_qoq": None,
            "total_invested_usd": None,
            "put_call_ratio": None,
            "source": "yfinance",
        }
        signal = compute_holders_signal(None, None, source="yfinance")

    payload = {
        "source": envelope_source,
        "symbol": symbol,
        "family": "holders",
        "cached": False,
        "data": {
            "as_of_quarter": as_of_quarter,
            "aggregate": aggregate,
            "signal": signal,
            "top_holders": yf_block["top_institutional"],
            "top_mutual_funds": yf_block["top_mutualfund"],
        },
    }

    await cache.set(cache_key, payload, CACHE_TTL["holders"])
    logger.info(
        "holders %s résolu via %s (as_of=%s, top_inst=%d, top_mf=%d)",
        symbol,
        envelope_source,
        as_of_quarter,
        len(yf_block["top_institutional"]),
        len(yf_block["top_mutualfund"]),
    )
    return payload
