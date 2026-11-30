"""Le ticker d'un ISIN : ce qui a déjà été saisi répond, l'univers propose.

`docs/phase0/isin-ticker.md` §4 : l'univers ne résout pas un ISIN — RIO, ADR,
n'y figure pas sous le sien (la ligne de New York porte celui de l'action
londonienne), et AIXA.DE s'y partage entre Xetra et Vienne. La règle interne,
elle, aurait servi 15 lignes sur 23 sans une erreur.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Transaction, Universe

PROPOSALS_NOTE = (
    "Cotations de l'univers portant cet ISIN : des propositions, aucune n'est "
    "choisie. Pour un certificat de dépôt (ADR), la liste peut ne pas contenir "
    "le bon ticker."
)


async def entered_tickers(
    db: AsyncSession, isin: str, exclude_id: int | None = None
) -> list[str]:
    """Les tickers sous lesquels cet ISIN est déjà saisi.

    Plusieurs est possible tant que la contrainte du lot 22-2 n'est pas posée.
    `exclude_id` retire la ligne en cours de modification : sans cela la seule
    ligne d'un ISIN ne pourrait plus corriger son ticker.
    """
    query = select(Transaction.ticker).where(
        Transaction.isin == isin,
        # Un versement porte `CASH`, qui n'est le ticker d'aucun titre.
        Transaction.transaction_type.in_(("BUY", "SELL", "DIVIDEND")),
    )
    if exclude_id is not None:
        query = query.where(Transaction.id != exclude_id)
    result = await db.execute(query.distinct().order_by(Transaction.ticker))
    return list(result.scalars().all())


async def universe_proposals(db: AsyncSession, isin: str) -> list[dict[str, Any]]:
    """Les cotations vivantes de l'univers sous cet ISIN, aucune choisie."""
    result = await db.execute(
        select(Universe.symbol, Universe.name, Universe.exchange, Universe.mic)
        .where(Universe.isin == isin, Universe.delisted.is_(False))
        .order_by(Universe.symbol)
    )
    return [{**row, "chosen": False} for row in result.mappings().all()]
