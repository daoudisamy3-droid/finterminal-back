"""Scores de qualité : récupération des entrées et cache (`/ticker/{s}/quality`).

La logique des scores est pure et vit dans `quality_scores`. Ce module ne fait
que rassembler ses trois entrées, toutes déjà servies ailleurs :

1. **`EDGARService.get_fundamentals_long`** — même gate de couverture (un
   émetteur hors `us-gaap`/`ifrs-full` lève `OutOfCoverageError`), même devise
   de présentation, même cache parsé. Aucune série n'est recalculée ici.
2. **`EDGARService.get_submissions`** — le code SIC, pour savoir si le Z
   d'origine (estimé sur des industriels) s'applique. Document déjà caché
   24 h pour `/filings`. Une panne rend `sic: null`, jamais une erreur.
3. **yfinance** — la clôture à la fin d'exercice et le plan de splits, pour la
   capitalisation du Z d'origine et le critère d'émission d'actions du
   Piotroski. Demandés SEULEMENT pour un émetteur domestique (10-K) : un 20-F
   cote en ADR, et prix × actions n'y a pas de sens. Une panne rend
   `market_data.status: "unavailable"` et ces deux entrées à null — le reste
   des scores est servi.

Le prix est la série `auto_adjust=False` : ajustée des splits, PAS des
dividendes. Un prix de capitalisation est un prix coté, pas un rendement total
(même arbitrage que `/portfolio/history`).
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from app.cache import Cache
from app.config import CACHE_TTL
from app.services import quality_scores

logger = logging.getLogger(__name__)

# Version de FORME du payload `/quality`, dans la clé de cache. Toute
# évolution de forme OU de contenu servi (formule, borne, garde) la bumpe :
# sans ça, un ticker déjà chaud servirait l'ancien calcul pendant tout le TTL.
QUALITY_CACHE_VERSION = "v1"

PRICE_SOURCE = "yfinance"
PRICE_SERIES = "close_split_adjusted_only"


def _domestic_filer(fundamentals: dict[str, Any]) -> bool:
    """Vrai si le dernier point d'actions en circulation vient d'un 10-K."""
    series = (
        ((fundamentals or {}).get("concepts") or {}).get("shares_outstanding_end") or {}
    ).get("series") or []
    if not series:
        return False
    return str(series[0].get("form") or "") in quality_scores.DOMESTIC_ANNUAL_FORMS


def _closes(records: Any) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for rec in records or []:
        when = rec.get("Date") or rec.get("Datetime") or rec.get("index")
        close = rec.get("Close")
        if when is None or close is None:
            continue
        try:
            close = float(close)
        except (TypeError, ValueError):
            continue
        if close != close or close <= 0:  # NaN ou prix absurde
            continue
        out.append((str(when)[:10], close))
    return out


def _splits(raw: Any) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for when, ratio in (raw or {}).items():
        try:
            out.append((str(when)[:10], float(ratio)))
        except (TypeError, ValueError):
            continue
    return out


def _classified(fundamentals: dict[str, Any]) -> bool:
    concepts = (fundamentals or {}).get("concepts") or {}
    return any(
        ((concepts.get(name) or {}).get("series") or [])
        for name in ("assets_current", "liabilities_current")
    )


async def load_market(symbol: str, fundamentals: dict[str, Any], yfsvc: Any) -> dict[str, Any]:
    """Bloc de marché pour `quality_scores`. Ne lève jamais.

    Deux cas sans aucun appel : un bilan non classé (banque, assureur — ni Z
    ni Piotroski ne leur sont servis, JPM chargeait 46 ans de cours pour rien)
    et un émetteur sans nombre d'actions domestique.
    """
    if not _classified(fundamentals):
        return {"status": "not_requested", "reason": "unclassified_balance_sheet",
                "source": PRICE_SOURCE}
    if not _domestic_filer(fundamentals):
        return {"status": "not_requested", "reason": "no_domestic_share_count",
                "source": PRICE_SOURCE}
    if yfsvc is None:
        return {"status": "unavailable", "reason": "price_source_not_configured",
                "source": PRICE_SOURCE}
    try:
        info = await yfsvc.get_info(symbol)
        history = await yfsvc.get_history(symbol, period="max", auto_adjust=False)
        splits = await yfsvc.get_splits(symbol)
    except Exception as e:  # noqa: BLE001
        logger.info("Prix de fin d'exercice indisponibles pour %s : %s", symbol, e)
        return {"status": "unavailable", "reason": "price_source_unavailable",
                "source": PRICE_SOURCE}
    closes = _closes(history)
    if not closes:
        return {"status": "unavailable", "reason": "no_price_history",
                "source": PRICE_SOURCE}
    return {
        "status": "loaded",
        "reason": None,
        "source": PRICE_SOURCE,
        "price_series": PRICE_SERIES,
        "quote_currency": (info or {}).get("currency"),
        "history_start": closes[0][0],
        "history_end": closes[-1][0],
        "closes": closes,
        "splits": _splits(splits),
    }


async def load_issuer(symbol: str, edgar: Any) -> dict[str, Any]:
    """Code SIC depuis `submissions`. Ne lève jamais."""
    try:
        submissions = await edgar.get_submissions(symbol)
    except Exception as e:  # noqa: BLE001
        logger.info("SIC indisponible pour %s : %s", symbol, e)
        return {"sic": None, "sic_description": None}
    raw = (submissions or {}).get("sic")
    try:
        sic = int(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        sic = None
    return {"sic": sic, "sic_description": (submissions or {}).get("sicDescription") or None}


async def get_quality(
    symbol: str,
    edgar: Any,
    yfsvc: Any,
    years: int | None = None,
) -> dict[str, Any]:
    """Payload `/quality` d'un ticker, caché `quality` (24 h).

    Le payload COMPLET est caché ; `years` ne fait que le couper à la sortie,
    pour ne pas multiplier les clés.
    """
    cache: Cache = edgar.cache
    key = Cache.build_key("quality", symbol.upper(), QUALITY_CACHE_VERSION)
    payload = await cache.get(key)
    if payload is None:
        fundamentals = await edgar.get_fundamentals_long(symbol)
        market = await load_market(symbol.upper(), fundamentals, yfsvc)
        issuer = await load_issuer(symbol, edgar)
        payload = quality_scores.compute_quality(fundamentals, market, issuer)
        payload["computed_at"] = date.today().isoformat()
        await cache.set(key, payload, CACHE_TTL["quality"])
    if years is not None:
        served = payload["years"][: max(years, 0)]
        payload = {
            **payload,
            "years": served,
            "coverage": {**payload["coverage"], "years_served": len(served)},
        }
    return payload
