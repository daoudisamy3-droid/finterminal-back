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


class OutOfCoverageError(Exception):
    """Le ticker existe, mais la donnée demandée n'est pas couverte pour lui.

    Cas type : filings SEC ou 13F pour un émetteur non-US. Ce n'est ni une
    panne (la source va très bien) ni une requête malformée : la ressource
    n'existe simplement pas pour ce symbole, et n'existera jamais. D'où un 404,
    aligné sur la convention posée par `/peers` (404 + `ErrorResponse`).
    """

    def __init__(self, symbol: str, detail: str) -> None:
        self.symbol = symbol
        self.detail = detail
        super().__init__(f"{symbol} hors couverture : {detail}")
