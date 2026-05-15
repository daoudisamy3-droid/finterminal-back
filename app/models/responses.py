"""Modèles Pydantic des réponses de l'API.

Volontairement souples (data: Any) pour absorber les variations de schéma
entre les différentes sources de données.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class SourceInfo(BaseModel):
    """Indique quelle source a répondu et si la donnée provient du cache."""

    source: str
    cached: bool = False


class TickerResponse(BaseModel):
    """Réponse standard pour les endpoints /api/v1/ticker/{symbol}/*."""

    symbol: str
    family: str
    source: str
    data: Any


class ErrorResponse(BaseModel):
    """Réponse d'erreur normalisée."""

    error: str
    detail: str
    symbol: str | None = None
