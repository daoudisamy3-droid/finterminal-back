"""Endpoints REST de la watchlist (préfixe /api/v1/portfolio/watchlist).

Trois routes, et pas une de plus : lister, ajouter, retirer.

## Une route d'ÉCRITURE derrière la clé partagée — et pourquoi c'est justifié ici

`app/routes/halal.py` refuse toute écriture derrière `FINTERMINAL_API_KEY`, et
l'argument y est juste : la clé part en clair dans le bundle du front, elle
n'est donc pas une authentification, et le coût d'une écriture fausse sur
`halal_status` serait un **verdict religieux faux**.

Le coût d'une écriture fausse ici est une **ligne de trop dans une liste de
favoris**, effaçable en un clic, sans conséquence sur aucun chiffre servi
ailleurs. Ce ne sont pas deux réponses contradictoires à la même question,
ce sont deux réponses à deux questions.

Le précédent exact est `PUT /api/v1/portfolio/dca/target` : écriture derrière la
clé partagée, **volontairement hors MCP**. Cette route suit la même règle, et
pour la même raison — un agent ne décide pas de ce que l'utilisateur suit.

## Ce que ces routes NE FONT PAS

- Elles ne lisent ni n'écrivent `transactions`, et ne la joignent jamais.
  Mesuré en Phase 0 (`docs/phase0/watchlist.md` §2.4) : `AIXA`, une position
  réellement détenue, n'existe pas dans `universe`. Les deux espaces de tickers
  ne se rencontrent pas, et un marquage « déjà détenu » serait faux sur cette
  ligne sans que rien ne le signale.
- Elles ne servent AUCUNE colonne halal. Le champ existe en base, il n'est pas
  rendu : `halal_status` contient 0 ligne en production, et une colonne
  « jamais vérifié » sur 100 % des lignes serait du bruit.
- Elles n'exposent aucun outil MCP, en lecture comme en écriture. La lecture
  viendra avec la PR qui aura une colonne de plus à montrer.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import Universe, WatchlistItem
from app.models.universe import SEARCH_MAX_LENGTH
from app.services.watchlist import (
    WATCHLIST_MAX_SYMBOLS,
    build_payload,
    build_row,
    load_series,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/portfolio/watchlist", tags=["watchlist"])

# Longueur maximale d'un symbole accepté. `SEARCH_MAX_LENGTH` (64) est celle de
# la barre de recherche ; le plus long symbole RÉEL de l'univers fait
# **19 caractères** (mesuré le 2026-09-13 sur 112 671 lignes). On garde la borne
# large de la recherche plutôt qu'une borne serrée à 19 : l'univers est un
# instantané rafraîchi à la main, et refuser demain un symbole de 20 caractères
# ferait dépendre la saisie de la fraîcheur d'un CSV.
SYMBOL_MAX_LENGTH = SEARCH_MAX_LENGTH

# Longueur maximale d'une note. Du texte libre borné, parce qu'une colonne
# `Text` sans borne applicative accepte un fichier entier par `POST`.
NOTES_MAX_LENGTH = 2000


class WatchlistItemIn(BaseModel):
    """Corps du `POST`. Le symbole est normalisé en MAJUSCULES à la saisie.

    C'est la même normalisation que `Cache.build_key` et que le reste du
    dépôt : sans elle, `aixa.de` et `AIXA.DE` seraient deux favoris distincts
    et la contrainte d'unicité ne verrait rien à refuser.
    """

    symbol: str = Field(..., min_length=1, max_length=SYMBOL_MAX_LENGTH)
    notes: str | None = Field(None, max_length=NOTES_MAX_LENGTH)

    @field_validator("symbol")
    @classmethod
    def _normalise(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("le symbole ne peut pas être vide")
        return cleaned

    @field_validator("notes")
    @classmethod
    def _blank_note_is_absent(cls, value: str | None) -> str | None:
        """Une note vide est `null`, jamais `""`.

        `null` ≠ chaîne vide, exactement comme `null` ≠ 0 : une note absente et
        une note effacée sont la même chose, et en garder deux écritures ferait
        deux états pour un seul fait.
        """
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


async def _read_items(db: AsyncSession) -> list[dict[str, Any]]:
    """Les favoris, du plus récemment ajouté au plus ancien.

    `added_at DESC` puis `symbol` : le départage par symbole n'est pas
    décoratif. Deux favoris ajoutés dans la même transaction partagent
    l'horodatage à la microseconde près, et sans départage stable l'ordre
    changerait d'un appel à l'autre — le même défaut que `SYMBOL_ORDER` corrige
    sur la pagination du screener.
    """
    rows = (
        (
            await db.execute(
                select(WatchlistItem).order_by(
                    WatchlistItem.added_at.desc(), WatchlistItem.symbol.asc()
                )
            )
        )
        .scalars()
        .all()
    )
    return [row.to_dict() for row in rows]


async def _read_universe(db: AsyncSession, symbols: list[str]) -> dict[str, dict[str, Any]]:
    """L'identité d'univers des symboles suivis, en UNE requête.

    `IN (...)` et non une requête par symbole : la Phase 0 a mesuré 43 ms pour
    une page du screener, et vingt-cinq allers-retours coûteraient plus que
    l'appel réseau qu'on cherche à amortir.

    Un symbole absent de l'univers n'a simplement pas de clé. L'appelant en
    déduit `in_universe: false`, ce qui est un fait — pas un trou.
    """
    if not symbols:
        return {}
    rows = (
        (
            await db.execute(
                select(Universe.symbol, Universe.name, Universe.mic, Universe.exchange)
                .where(Universe.symbol.in_(symbols))
            )
        )
        .mappings()
        .all()
    )
    return {row["symbol"]: dict(row) for row in rows}


@router.get("")
async def list_watchlist(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """La watchlist et ses six colonnes, un appel réseau par titre.

    **200 avec `items: []` quand elle est vide, jamais 404** : une watchlist
    sans titre n'est pas une ressource absente, c'est l'état du premier jour.
    Même règle que `/portfolio/history`, qui rend `points: []` et une raison.

    Une ligne dont la source est muette sort quand même, avec ses six colonnes
    à `null` et `unavailable_reason: "no_price_series"`. Elle ne disparaît pas :
    un favori qu'on ne voit plus est indiscernable d'un favori qu'on a perdu.
    Mesuré le 2026-09-13, **12 symboles sur 60 tirés de l'univers** ne rendent
    aucune séance — ce n'est pas un cas de bord.

    Coût : un `history(1y)` par titre, caché 24 h sous `ohlcv_daily`. Mesuré en
    Phase 0 : **0,44 s à froid pour 25 titres**, et quasiment rien à chaud.
    """
    items = await _read_items(db)
    if not items:
        return build_payload([], total=0)

    # Le plafond TRONQUE, et le payload le DIT (`total` contre `count`). Une
    # troncature muette ferait disparaître un favori de l'écran sans que rien
    # ne l'explique — exactement ce qu'on refuse à une ligne muette.
    kept = items[:WATCHLIST_MAX_SYMBOLS]
    symbols = [item["symbol"] for item in kept]

    universe = await _read_universe(db, symbols)
    series = await load_series(getattr(request.app.state, "yfinance", None), symbols)

    rows = [
        build_row(
            item,
            universe.get(item["symbol"]),
            *series.get(item["symbol"], ("none", None)),
        )
        for item in kept
    ]
    return build_payload(rows, total=len(items))


@router.post("", status_code=201)
async def add_to_watchlist(
    payload: WatchlistItemIn, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Ajoute un symbole aux favoris. **201**, et **409** sur un doublon.

    409 et non 200 : ajouter deux fois le même titre n'est pas un ajout réussi,
    et rendre 200 laisserait croire à un second favori. Ce n'est pas non plus
    une erreur de saisie (422) — la requête est valide, l'état ne permet
    simplement pas de la satisfaire.

    Le doublon est détecté par une LECTURE avant insertion, et non attrapé sur
    la violation de contrainte. La contrainte reste le garde-fou de dernier
    recours — c'est elle qui garantit l'unicité — mais la lecture permet de
    rendre l'existant dans le corps du 409, ce qu'une `IntegrityError` ne sait
    pas faire sans relire de toute façon.

    **Le symbole n'est PAS vérifié contre l'univers.** Même raison que
    `SymbolAutocomplete` côté front : l'univers est un instantané rafraîchi à
    la main, et refuser ce qu'il ignore ferait dépendre les favoris de la
    fraîcheur d'un CSV. `in_universe` dit ensuite ce qu'il en est, sans
    interdire.
    """
    existing = await db.get(WatchlistItem, payload.symbol)
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{payload.symbol} est déjà suivi "
                f"(ajouté le {existing.added_at.date().isoformat()})."
            ),
        )

    item = WatchlistItem(symbol=payload.symbol, notes=payload.notes)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    logger.info("watchlist : %s ajouté", item.symbol)
    return item.to_dict()


@router.delete("/{symbol}")
async def remove_from_watchlist(
    symbol: str, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Retire un symbole des favoris. **404** s'il n'y était pas.

    404 et non 204 sur un symbole absent : « retiré » et « n'y était pas » ne
    disent pas la même chose, et un front qui les confond n'affiche jamais la
    différence entre un retrait réussi et un retrait qui a porté à côté. C'est
    la même exigence que partout ailleurs dans le dépôt — une réponse ne doit
    pas laisser croire à une action qui n'a pas eu lieu.

    Le corps rend le symbole réellement supprimé, sous sa forme normalisée.
    """
    cleaned = symbol.strip().upper()
    result = await db.execute(
        delete(WatchlistItem).where(WatchlistItem.symbol == cleaned)
    )
    await db.commit()
    if result.rowcount == 0:
        raise HTTPException(
            status_code=404, detail=f"{cleaned} n'est pas dans la watchlist."
        )
    logger.info("watchlist : %s retiré", cleaned)
    return {"symbol": cleaned, "removed": True}
