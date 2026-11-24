"""Les courses aux procurations, LUES dans le jeu de R42-1b — jamais à la SEC (R42-1c).

Sert le bloc `proxy_contests` de `/ticker/{symbol}/governance`. Le job du jeudi
(`scripts/refresh_proxy_contests.py`) a lu l'index des dépôts de chaque titre
suivi et l'en-tête de ceux qu'il ne connaissait pas ; la route n'ouvre aucun
document SEC (84 s pour les 122 en-têtes de DIS, R42-0).

Trois états, et c'est tout le lot :

- **des dépôts** : les formulaires de contestation qui visent l'émetteur, tels
  que l'en-tête les écrit (formulaire, date, déposants, `by_issuer`) ;
- **un zéro CITÉ** : le titre a une ligne de contrôle et aucun dépôt →
  `total: 0`, avec le jour de la vérification et le début de la fenêtre. C'est
  une mesure : la SEC a été relue ce jour-là et rien ne visait l'émetteur ;
- **une absence** : pas de ligne de contrôle (titre non suivi, ou qui ne dépose
  pas à la SEC) → `null` et une raison. Ce n'est PAS un zéro : il n'a pas été lu.

Aucune issue, aucun jugement, aucun « activiste » : le formulaire et ses
déposants, rien d'autre. Le bloc ne touche pas au cache du proxy (7 jours) : il
est relu dans la base à chaque requête.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db import database as db_module
from app.db.models import ProxyContestCheck, ProxyContestFiling

logger = logging.getLogger(__name__)

FAMILY = "proxy_contests"

#: Les dépôts servis, du plus récent au plus ancien. DIS en porte 122 sur trois
#: ans (R42-0 C4) : tous les servir ajouterait ≈ 25 Ko à une réponse déjà
#: bornée à 26 Ko. Le total et le décompte par formulaire portent sur TOUS.
MAX_FILINGS_SERVED = 25

ZERO_MEANING = (
    "total 0 = l'index des dépôts de la SEC a été relu pour ce titre à `checked_on` "
    "et aucun formulaire de contestation ne visait l'émetteur depuis `window_start`. "
    "Ce n'est pas une absence de lecture."
)

NOT_IN_DATASET_DETAIL = (
    "Le jeu ne couvre que la watchlist et les positions ouvertes, relues chaque "
    "jeudi à 05:00 UTC : ce titre n'y est pas encore, ou ne dépose pas à la SEC. "
    "Aucune course n'est affirmée ni écartée."
)


def today_utc() -> date:
    """Jour de référence des âges servis. UTC, comme `checked_on` écrit par le job."""
    return datetime.now(timezone.utc).date()


def build_block(
    check: ProxyContestCheck, filings: list[ProxyContestFiling], *, today: date
) -> dict[str, Any]:
    """Le bloc servi pour un titre qui a une ligne de contrôle."""
    ordered = sorted(filings, key=lambda f: (f.filing_date, f.accession_no), reverse=True)
    by_form: dict[str, int] = {}
    for f in ordered:
        by_form[f.form] = by_form.get(f.form, 0) + 1
    served = [
        {
            "accession_no": f.accession_no,
            "form": f.form,
            "filing_date": f.filing_date.isoformat(),
            "filers": json.loads(f.filers),
            "by_issuer": bool(f.by_issuer),
        }
        for f in ordered[:MAX_FILINGS_SERVED]
    ]
    threshold = FRESHNESS_MAX_AGE_DAYS[FAMILY]
    age = (today - check.checked_on).days
    block: dict[str, Any] = {
        "total": len(ordered),
        "by_form": dict(sorted(by_form.items())),
        "filings": served,
        "truncated": len(ordered) > len(served),
        "window_start": check.window_start.isoformat(),
        "checked_on": check.checked_on.isoformat(),
        "checked_age_days": age,
        "read_on": check.read_on.isoformat(),
        "stale": age > threshold,
        "stale_after_days": threshold,
    }
    if not ordered:
        block["zero_meaning"] = ZERO_MEANING
    return block


async def read_block(
    symbol: str, *, today: date | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    """`(bloc, None)` ou `(None, raison)` : `not_in_dataset`, `store_unreachable`.

    Ne lève jamais : une base muette ne doit pas coûter la gouvernance
    entière, et le bloc dit lui-même pourquoi il manque.
    """
    # Lu SUR LE MODULE à la requête : `AsyncSessionLocal` est figé à l'import.
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return None, "store_unreachable"
    try:
        async with factory() as session:
            check = (await session.execute(
                select(ProxyContestCheck).where(ProxyContestCheck.symbol == symbol)
            )).scalar_one_or_none()
            filings = list((await session.execute(
                select(ProxyContestFiling).where(ProxyContestFiling.symbol == symbol)
            )).scalars()) if check is not None else []
    except Exception as e:  # noqa: BLE001
        logger.warning("proxy_contests %s : lecture impossible : %s", symbol, type(e).__name__)
        return None, "store_unreachable"
    if check is None:
        return None, "not_in_dataset"
    return build_block(check, filings, today=today or today_utc()), None
