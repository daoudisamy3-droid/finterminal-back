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


class ImportAbortedError(Exception):
    """`replace=true` a purgé `transactions` sans rien importer — purge annulée.

    Levée APRÈS le `rollback`, jamais avant : la purge et les insertions
    partagent une seule session, donc tant que rien n'est committé la table est
    récupérable. Mesuré (`docs/phase0/phase0_portefeuille.md` §11.1) : un
    fichier dont la feuille s'appelle bien `Transactions` mais dont les
    en-têtes ne correspondent pas faisait sauter chaque ligne en silence, et le
    `commit` final validait une table vide en rendant `200 {"imported": 0,
    "skipped": 0, "errors": []}`.

    C'est une requête bien formée dont le CONTENU est inexploitable, d'où 400
    et non 422 (pydantic a validé le multipart) ni 500 (rien n'a échoué).
    """

    def __init__(self, existing: int, unreadable_rows: int, errors: list[str]) -> None:
        self.existing = existing
        self.unreadable_rows = unreadable_rows
        self.errors = errors
        super().__init__(
            f"Import annulé : {existing} transactions présentes, 0 importée "
            f"({unreadable_rows} lignes illisibles). La table n'a pas été modifiée."
        )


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
