"""Observabilité légère (préfixe /api/v1/health).

Par défaut : ne ping PAS les API externes (économie de quota). Vérifie la
présence des clés, Redis et Postgres. Mode ?deep=true : ping réel de chaque
source (à la demande, pour debug).

## Le bloc `freshness` — dire l'âge des jeux RECONSTRUITS

`AUDIT_DATA.md` §5 ligne 15 : « refreshes manuels (univers, 13F, bulk) et cron
d'estimations non confirmé ; **pas d'alerte de péremption** ». Quatre jeux sont
rebâtis par des scripts lancés à la main (ou par un cron Railway qui n'a jamais
été confirmé), et rien n'avertissait qu'ils dataient. La seule trace était la
`snapshot_date` servie au fond d'un payload de screener — visible par celui qui
la cherche, invisible par celui qui ne sait pas qu'il faut la chercher.

**Lecture seule, aucune écriture, aucun cron.** Un `SELECT max(snapshot_date)`
par table, quatre requêtes, exécutées à la demande. L'alternative — un booléen
de péremption stocké — serait fausse dès le lendemain et demanderait un job
pour la retourner : c'est exactement l'arbitrage de `halal_status`, où l'état
est DÉRIVÉ à la lecture et jamais stocké.

**Le seuil est SERVI à côté de l'âge**, jamais seulement le verdict. Un lecteur
qui ne partage pas notre choix de 90 ou 165 jours doit pouvoir juger lui-même ;
servir « périmé » sans dire à partir de quand, ce serait un verdict, et le
dépôt sert des mesures.

**`stale` peut valoir `null`**, et ce n'est pas un `false` timide : une table
vide ou une base injoignable ne dit pas qu'un jeu est frais, elle dit qu'on n'a
pas pu regarder. Même distinction que `source: "none"` et
`unavailable_reason: "store_unreachable"` sur `/halal`.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy import text

from app import config
from app.db.database import engine
from app.db.models import (
    AnalystEstimatesCapture,
    FinancialMetrics,
    ThirteenFBreadth,
    Universe,
)
from app.services.fred import FredClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/health", tags=["health"])

# Les quatre jeux RECONSTRUCTIBLES et la colonne qui les date. `transactions`
# n'y est PAS : c'est la seule table non reconstructible du dépôt, elle n'a pas
# de `snapshot_date` et son âge ne veut rien dire — une transaction ancienne
# n'est pas une transaction périmée.
_FRESHNESS_SOURCES: dict[str, Any] = {
    "universe": Universe.snapshot_date,
    "thirteenf_breadth": ThirteenFBreadth.snapshot_date,
    "financial_metrics": FinancialMetrics.snapshot_date,
    "analyst_estimates_capture": AnalystEstimatesCapture.snapshot_date,
}


def _freshness_entry(
    name: str, newest: date | None, today: date
) -> dict[str, Any]:
    """Une ligne du bloc : l'âge mesuré, le seuil, et le verdict qui en découle.

    `age_days` se compte en jours CALENDAIRES depuis la date d'instantané. Pas
    en jours ouvrés : ces jeux sont rafraîchis à la main, et une main ne suit
    pas le calendrier boursier.
    """
    threshold = config.FRESHNESS_MAX_AGE_DAYS[name]
    if newest is None:
        return {
            "snapshot_date": None,
            "age_days": None,
            "max_age_days": threshold,
            "stale": None,
            "unavailable_reason": "no_rows",
        }
    age = (today - newest).days
    return {
        "snapshot_date": newest.isoformat(),
        "age_days": age,
        "max_age_days": threshold,
        "stale": age > threshold,
        "unavailable_reason": None,
    }


async def _freshness() -> dict[str, Any]:
    """Âge des quatre jeux reconstruits. Ne lève jamais.

    Base absente ou injoignable ⇒ les quatre lignes sortent à `null` avec
    `database_unreachable`, et `/health` répond quand même. Un bloc
    d'observabilité qui fait tomber le healthcheck serait le contraire de ce
    qu'il est là pour faire — et Railway redémarre en boucle un service dont le
    healthcheck échoue.
    """
    today = datetime.now(timezone.utc).date()
    if engine is None:
        return {
            name: {
                "snapshot_date": None,
                "age_days": None,
                "max_age_days": config.FRESHNESS_MAX_AGE_DAYS[name],
                "stale": None,
                "unavailable_reason": "database_unreachable",
            }
            for name in _FRESHNESS_SOURCES
        }
    out: dict[str, Any] = {}
    try:
        async with engine.connect() as conn:
            for name, column in _FRESHNESS_SOURCES.items():
                try:
                    newest = (
                        await conn.execute(select(func.max(column)))
                    ).scalar_one_or_none()
                except Exception as e:  # noqa: BLE001
                    logger.warning("health freshness %s KO : %s", name, e)
                    newest = None
                    out[name] = {
                        "snapshot_date": None,
                        "age_days": None,
                        "max_age_days": config.FRESHNESS_MAX_AGE_DAYS[name],
                        "stale": None,
                        "unavailable_reason": "table_unreadable",
                    }
                    continue
                out[name] = _freshness_entry(name, newest, today)
    except Exception as e:  # noqa: BLE001
        logger.warning("health freshness : base injoignable (%s)", e)
        return {
            name: {
                "snapshot_date": None,
                "age_days": None,
                "max_age_days": config.FRESHNESS_MAX_AGE_DAYS[name],
                "stale": None,
                "unavailable_reason": "database_unreachable",
            }
            for name in _FRESHNESS_SOURCES
        }
    return out


async def _postgres_connected() -> bool:
    if engine is None:
        return False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("health: postgres KO : %s", e)
        return False


async def _ping(label: str, coro_factory) -> dict[str, Any]:
    started = time.monotonic()
    try:
        result = await asyncio.wait_for(coro_factory(), timeout=5.0)
        ok = result is not None
    except Exception as e:  # noqa: BLE001
        logger.info("health deep %s KO : %s", label, e)
        ok = False
    return {"ok": ok, "latency_ms": round((time.monotonic() - started) * 1000, 1)}


@router.get("")
async def health(request: Request, deep: bool = Query(False)) -> dict[str, Any]:
    """Statut du service. Sans deep : pas de hit des API externes.

    **Cet endpoint est joignable sans clé, et c'est délibéré.** Il porte le
    bloc `access_control`, qui rend la fermeture de l'API vérifiable de
    l'extérieur :

    - `configured` — une clé partagée est-elle posée sur ce service ? Sans
      elle le middleware est inerte, et rien d'autre ne distingue de
      l'extérieur « clé posée, tout le monde l'envoie » de « clé jamais posée,
      contrôle éteint » : les deux servent 200.
    - `request_authenticated` — la requête COURANTE portait-elle une clé
      valide ? C'est le seul moyen de valider une clé avant de s'en servir
      ailleurs, sans avoir à provoquer un 401 sur un vrai endpoint.

    Deux booléens, jamais la valeur, jamais un fragment de la valeur.

    `?deep=true` en revanche EXIGE une clé valide : il émet six appels
    sortants vers nos fournisseurs, et une sonde anonyme laisse un inconnu
    consommer nos quotas. L'état est public, la sonde ne l'est pas.
    """
    configured = bool(getattr(request.state, "api_key_configured", False))
    authenticated = bool(getattr(request.state, "api_key_valid", False))

    if deep and configured and not authenticated:
        logger.warning("health deep refusé : clé partagée absente ou invalide")
        raise HTTPException(
            status_code=401,
            detail=(
                "La sonde ?deep=true exige une clé valide : elle émet des "
                "appels vers les fournisseurs. L'état du service, lui, est "
                "servi sans clé."
            ),
        )

    cache = getattr(request.app.state, "cache", None)
    cache_connected = bool(getattr(cache, "enabled", False))
    pg_connected = await _postgres_connected()

    sources: dict[str, Any] = {
        "fmp": {"configured": True, "key_present": config.FMP_API_KEY is not None},
        "yfinance": {"configured": True},
        "finnhub": {"configured": True, "key_present": config.FINNHUB_API_KEY is not None},
        "fred": {"configured": True, "key_present": config.FRED_API_KEY is not None},
        "twelvedata": {
            "configured": True,
            "key_present": config.TWELVEDATA_API_KEY is not None,
        },
        "ecb": {"configured": True, "key_required": False},
    }

    payload: dict[str, Any] = {
        "status": "ok",
        # Deux booléens, jamais la valeur. C'est ce bloc qui rend la
        # fermeture de l'API mesurable de l'extérieur.
        "access_control": {
            "configured": configured,
            "request_authenticated": authenticated,
        },
        "sources": sources,
        "cache": {"redis_connected": cache_connected},
        "db": {"postgres_connected": pg_connected},
        # Âge des jeux RECONSTRUITS, servi sans `?deep` : il ne coûte aucun
        # appel sortant, seulement quatre `max()` sur notre propre base. C'est
        # la ligne 15 de `AUDIT_DATA.md` §5, et elle n'avait aucune réponse.
        "freshness": await _freshness(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    if deep:
        state = request.app.state
        fmp = getattr(state, "fmp", None)
        yfsvc = getattr(state, "yfinance", None)
        finnhub = getattr(state, "finnhub", None)
        fred = getattr(state, "fred", None)
        twelvedata = getattr(state, "twelvedata", None)

        checks: dict[str, Any] = {}
        if fmp is not None:
            checks["fmp"] = await _ping("fmp", lambda: fmp.get_quote("AAPL"))
        if yfsvc is not None:
            checks["yfinance"] = await _ping("yfinance", lambda: yfsvc.get_info("AAPL"))
        if finnhub is not None:
            checks["finnhub"] = await _ping("finnhub", lambda: finnhub.get_quote("AAPL"))
        if fred is not None:
            checks["fred"] = await _ping(
                "fred", lambda: fred.get_series_latest(FredClient.SERIES["FED_FUNDS_RATE"])
            )
        if twelvedata is not None:
            checks["twelvedata"] = await _ping(
                "twelvedata", lambda: twelvedata.get_quote("AAPL")
            )
        ecb = getattr(state, "ecb", None)
        if ecb is not None:
            # `ECB_MAIN_RATE` = facilité de dépôt (DFR) depuis le 2026-09-16 :
            # la sonde interroge la série que le tableau de bord sert en tête.
            checks["ecb"] = await _ping(
                "ecb", lambda: ecb.get_series_latest("ECB_MAIN_RATE")
            )
        payload["deep_checks"] = checks

    return payload
