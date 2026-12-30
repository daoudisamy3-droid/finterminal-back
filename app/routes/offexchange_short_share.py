"""`GET /api/v1/markets/offexchange-short-share` — LECTURE seule du jeu (R72-2b).

Sert ce que la seconde étape du job `discovery_market` a écrit (R72-2a) : une
ligne par séance, la part du volume hors bourse DÉCLARÉE vendue à découvert sur
le S&P 500, pondérée en dollars. **La route ne lit jamais FINRA ni Yahoo** : il
faut un fichier de ~520 Ko et environ 503 clôtures par séance.

Ce que la route NE sert pas, et c'est voulu :

- **aucun « achat »** : FINRA publie un volume déclaré vendu à découvert ; y lire
  des achats de teneurs de marché est l'interprétation du livre blanc, pas une
  mesure (`LABEL` du module, repris tel quel) ;
- **aucune valeur de SqueezeMetrics** : le chiffre est le nôtre, recalculé sur les
  fichiers gratuits de FINRA. Leur livre blanc n'est cité que pour la formule, et
  la mesure qui la valide n'est servie qu'en écarts agrégés (R72, § 4) ;
- **aucun seuil ni verdict** : une part haute ou basse n'est classée nulle part.

Table vide → 200, `no_rows` ; base injoignable → 200, `store_unreachable`. Un
jeu PÉRIMÉ est servi, avec `stale: true`, au seuil de `/health` sur la dernière
séance. Pas de cache Redis, même arbitrage que `/fails-to-deliver` : lecture
dans notre propre base, une ligne par séance.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import OffExchangeShortShare
from app.exceptions import SourceUnavailableError
from app.services import offexchange_short_share as oss

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/markets", tags=["markets"])

FAMILY = "offexchange_short_share"
SOURCE = "offexchange_short_share_store"

FORMULA = (
    "part = Σ (ShortVolume × clôture) / Σ (TotalVolume × clôture), sur la "
    "composition du S&P 500 le jour de la séance ; volume exempté ignoré ; "
    "clôture du jour non ajustée, comme le volume FINRA"
)

#: D'où viennent la formule et les données. Le livre blanc est cité pour la
#: formule seulement : aucune de ses valeurs, ni de celles du site qui le
#: publie, n'est lue par le jeu ni servie ici.
SOURCES = {
    "volumes": {
        "publisher": "FINRA",
        "dataset": "Reg SHO Daily Short Sale Volume, fichier consolidé CNMSshvol",
        "url_pattern": oss.FINRA_URL,
    },
    "composition": {
        "publisher": "Wikipédia",
        "urls": [oss.COMPOSITION_URL, oss.CHANGES_URL],
    },
    "closes": {"publisher": "Yahoo Finance", "adjusted": False},
    "formula": {
        "document": "Short is Long (SqueezeMetrics, mars 2018)",
        "pages": [5, 7],
        "quoted": [
            "p. 5 : « in dollar-weighted terms [...] volume is multiplied by share value »",
            "p. 7 : « We ignore \"short-exempt\" volume for our analysis. »",
        ],
    },
}

#: La mesure R72 qui a validé la formule, en écarts AGRÉGÉS seulement
#: (`docs/phase0/indice-achats-hors-bourse.md` § 4) : la série publiée qu'elle
#: compare n'est ni gardée ni servie.
VALIDATION = {
    "sessions": 250,
    "window": {"from": "2025-12-15", "to": "2026-12-11"},
    "median_abs_gap_points": 0.04,
    "max_abs_gap_points": 0.86,
    "level_correlation": 0.9989,
    "change_correlation": 0.9982,
    "measured_on": "2026-12-12",
    "document": "docs/phase0/indice-achats-hors-bourse.md",
}

NOT_A_PURCHASE = (
    "FINRA publie un volume DÉCLARÉ vendu à découvert hors bourse. Ce chiffre "
    "n'est ni un volume d'achat ni un signal : aucun seuil, aucun verdict."
)


def today_utc() -> date:
    """Jour de référence de l'âge servi. UTC, comme le passage du job (23:00 UTC)."""
    return datetime.now(timezone.utc).date()


async def _read() -> list[OffExchangeShortShare]:
    """Toutes les séances, de la plus ancienne à la plus récente. Lève si la base manque."""
    # Lu SUR LE MODULE à la requête : `AsyncSessionLocal` est figé à l'import.
    factory = db_module.AsyncSessionLocal
    if factory is None:
        raise SourceUnavailableError("postgres", "DATABASE_URL absente")
    try:
        async with factory() as session:
            return list((await session.execute(
                select(OffExchangeShortShare).order_by(OffExchangeShortShare.session_date)
            )).scalars())
    except Exception as e:  # noqa: BLE001
        logger.warning("offexchange-short-share : lecture impossible : %s", type(e).__name__)
        raise SourceUnavailableError("postgres", type(e).__name__) from e


def _session(row: OffExchangeShortShare) -> dict[str, Any]:
    return {
        "session_date": row.session_date.isoformat(),
        "value": row.value,
        "null_reason": row.null_reason,
        "members": row.members,
        "covered": row.covered,
        "coverage": row.coverage,
        "missing_finra": json.loads(row.missing_finra),
        "missing_close": json.loads(row.missing_close),
        "short_dollar_volume": row.short_dollar_volume,
        "total_dollar_volume": row.total_dollar_volume,
        "computed_at": row.computed_at.isoformat(),
    }


def build_payload(rows: list[OffExchangeShortShare], *, today: date) -> dict[str, Any]:
    """La série par séance, et ce qu'il faut pour la lire sans la surinterpréter.

    `value` est une FRACTION (0,413 = 41,3 %), `null` seulement avec sa raison
    (couverture sous 98 %, ou aucun volume en dollars). Une séance fériée n'a
    pas de ligne : c'est le fichier FINRA absent qui le dit.
    """
    threshold = FRESHNESS_MAX_AGE_DAYS[FAMILY]
    last = rows[-1].session_date
    age = (today - last).days
    return {
        "label": oss.LABEL,
        "unit": "fraction",
        "formula": FORMULA,
        "coverage_threshold": oss.COVERAGE_THRESHOLD,
        "first_session": rows[0].session_date.isoformat(),
        "last_session": last.isoformat(),
        "sessions_count": len(rows),
        "sessions_null": sum(1 for r in rows if r.value is None),
        "age_days": age,
        "stale": age > threshold,
        "stale_after_days": threshold,
        "not_a_purchase": NOT_A_PURCHASE,
        "sources": SOURCES,
        "validation": VALIDATION,
        "sessions": [_session(r) for r in rows],
    }


@router.get("/offexchange-short-share")
async def get_offexchange_short_share() -> dict[str, Any]:
    """La part hors bourse déclarée vendue à découvert du S&P 500, une entrée par séance.

    Lue dans le jeu calculé chaque soir de semaine à 23:00 UTC, jamais chez
    FINRA à la requête. Table vide → 200, `unavailable_reason: "no_rows"` ;
    base injoignable → 200, `unavailable_reason: "store_unreachable"`.
    """
    try:
        rows = await _read()
    except SourceUnavailableError:
        return {"source": "none", "data": None, "unavailable_reason": "store_unreachable", "family": FAMILY}
    if not rows:
        return {"source": "none", "data": None, "unavailable_reason": "no_rows", "family": FAMILY}
    return {"source": SOURCE, "data": build_payload(rows, today=today_utc()), "family": FAMILY}
