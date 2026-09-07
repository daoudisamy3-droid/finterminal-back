"""Endpoint de LECTURE du statut halal — `GET /api/v1/ticker/{symbol}/halal`.

Un seul endpoint, et il ne sait que lire. **Aucun PUT, aucun POST, aucun
DELETE ici, et il ne faut pas en ajouter** : la saisie se fait par
`python -m scripts.set_halal_status`, à la main, par le product owner.

Le raisonnement, en une phrase : la clé partagée n'est pas une
authentification — elle part en clair dans le bundle du SPA
(`app/middleware.py`), et le `CLAUDE.md` interdit de la présenter autrement.
Une route d'écriture derrière elle serait donc ouverte à quiconque ouvre les
devtools, sur la donnée la plus conséquente de l'application pour son
utilisateur. Un verdict de conformité faux n'est pas un défaut d'affichage.

Mesures et arbitrages : `docs/phase0/halal_status_manuel.md`.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.db import database as db_module
from app.db.models import HalalStatus
from app.exceptions import SourceUnavailableError
from app.routing import try_sources_chain
from app.services.halal_status import (
    FAMILY,
    SOURCE_MANUAL_ENTRY,
    build_payload,
    store_unreachable_payload,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ticker", tags=["halal"])


async def _read_row(symbol: str, session_factory: Any) -> dict[str, Any] | None:
    """La ligne `halal_status` du symbole, ou `None` si elle n'existe pas.

    Lève `SourceUnavailableError` — jamais `None` — quand la BASE est
    injoignable. C'est la distinction qui porte tout l'endpoint : « la table
    ne contient rien pour ce symbole » et « je n'ai pas pu ouvrir la table »
    sont deux faits différents, et les confondre servirait « jamais vérifié »
    à quelqu'un dont la ligne existe peut-être.

    C'est aussi pourquoi ce module ne recopie pas le `except: return None` de
    `holders._fetch_breadth` : là-bas une breadth absente dégrade un signal,
    ici une absence est elle-même l'information.
    """
    if session_factory is None:
        raise SourceUnavailableError("postgres", "DATABASE_URL absente")
    try:
        async with session_factory() as session:
            row = (
                await session.execute(
                    select(HalalStatus).where(HalalStatus.symbol == symbol)
                )
            ).scalar_one_or_none()
    except Exception as e:  # noqa: BLE001
        logger.warning("halal %s : lecture impossible : %s", symbol, e)
        raise SourceUnavailableError("postgres", str(e)) from e
    return row.to_dict() if row is not None else None


@router.get("/{symbol}/halal")
async def get_halal_status(symbol: str) -> dict[str, Any]:
    """Statut halal d'un titre — **saisie manuelle du product owner**, pas une source de marché.

    Aucun appel réseau, aucun calcul, aucun verdict maison : la valeur servie
    est celle qu'un humain a lue chez son certificateur et recopiée, avec la
    date à laquelle il l'a fait.

    **TROIS ÉTATS, jamais confondus**, portés par `state` :

    - `never_verified` — aucune ligne. On n'a pas regardé ce titre.
      `verdict` vaut `null`, et c'est le SEUL état où il le vaut.
    - `verified` — une ligne, dont la péremption n'est pas atteinte.
    - `expired` — une ligne périmée. **`verdict` est CONSERVÉ**, jamais effacé :
      un verdict périmé reste le meilleur fait disponible, et le seul mensonge
      possible serait de le présenter comme frais. `age_days` et
      `expired_since_days` disent exactement de combien il l'est.

    **200 dans les trois cas, jamais 404.** Ne pas avoir vérifié un titre est
    un fait sur notre propre travail, pas une ressource absente — un 404 se
    confondrait avec « symbole inconnu », et un titre jamais vérifié n'est ni
    inexistant ni non conforme. Même arbitrage que `no_proxy_filed` en
    gouvernance.

    **Pas de gate `_require_us_coverage`** : la conformité AAOIFI n'a rien à
    voir avec la couverture SEC, et opposer une gate US servirait une
    justification fausse dans une réponse d'API.

    Enveloppe habituelle `{source, data, symbol, family}`. `source` vaut
    `manual_entry` — jamais le nom d'un fournisseur, qui laisserait croire à un
    appel sortant qui n'existe pas.

    Base injoignable -> `source: "none"`, `state: null` et
    `unavailable_reason: "store_unreachable"`. Ce n'est pas un quatrième état :
    les trois disent ce qu'on sait, celui-là dit qu'on n'a pas pu regarder.
    """
    symbol_u = symbol.upper()
    today = date.today()

    async def _fetch() -> dict[str, Any]:
        # `AsyncSessionLocal` est lu SUR LE MODULE à la requête, pas importé
        # par valeur : il est construit à l'import de `app.db.database`, donc
        # figé à `None` si ce module est chargé avant que `.env` ne soit lu.
        # `get_db` et `/holders` font déjà exactement pareil.
        row = await _read_row(symbol_u, db_module.AsyncSessionLocal)
        return build_payload(symbol_u, row, today)

    # `try_sources_chain` et non `try_sources` : cette famille dégrade en 200
    # avec une raison, elle ne lève jamais. Une seule source dans la chaîne,
    # et c'est volontairement une chaîne quand même — le jour où une ingestion
    # automatique s'ajoute, elle vient DERRIÈRE la saisie manuelle, sans
    # réécrire l'endpoint.
    name, data = await try_sources_chain([(SOURCE_MANUAL_ENTRY, _fetch)], symbol_u)

    if data is None:
        return {
            "source": "none",
            "data": store_unreachable_payload(symbol_u),
            "symbol": symbol_u,
            "family": FAMILY,
        }
    return {"source": name, "data": data, "symbol": symbol_u, "family": FAMILY}
