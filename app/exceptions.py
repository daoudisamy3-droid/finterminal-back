"""Exceptions custom de FinTerminal."""

from __future__ import annotations


class TickerNotFoundError(Exception):
    """Aucune source n'a trouvé le ticker."""


class RateLimitError(Exception):
    """Rate limit atteint sur une source de données."""

    def __init__(self, source: str) -> None:
        self.source = source
        super().__init__(f"Rate limit atteint sur {source}")


class SourceUnavailableError(Exception):
    """Source de données indisponible (clé manquante, réseau, HTTP 5xx, etc.)."""

    def __init__(self, source: str, reason: str) -> None:
        self.source = source
        self.reason = reason
        super().__init__(f"Source {source} indisponible : {reason}")


class DataIncompleteError(Exception):
    """Données partielles mais utilisables, ou réponse vide."""
