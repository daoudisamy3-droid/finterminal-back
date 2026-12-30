"""L'identifiant proprietaire, pour les scripts qui appellent une route perso.

D244 etape 3 : sept scripts de mesure appellent `/portfolio/*`, `/fund/*` ou
`/watchlist`, chacun avec sa propre construction d'en-tetes -- un dict inline
ici, un `headers.update` la, une cle venue d'un argument ailleurs. Le jour ou
le back EXIGE l'identifiant proprietaire, ils se font tous refuser en 401.

Ce module ne refait pas leur plomberie locale : il rend **le seul morceau
commun**, l'en-tete proprietaire, sous une forme qui se fusionne dans n'importe
lequel de leurs dicts. Une valeur, une seule lecture d'environnement, zero
abstraction par-dessus sept conventions differentes.

    headers = {"X-FinTerminal-Key": cle, **en_tete_proprietaire()}

La cle n'est JAMAIS journalisee ni rendue par ces scripts, comme la cle
partagee : seule sa presence se voit, par le fait que l'appel passe.
"""

from __future__ import annotations

from app import owner_access


def en_tete_proprietaire() -> dict[str, str]:
    """L'en-tete proprietaire, ou un dict VIDE si la cle n'est pas posee.

    Vide et pas `{"X-FinTerminal-Owner": ""}` : un en-tete vide se lit comme
    une authentification refusee, et l'etape 1 du chantier le journalise comme
    telle. Pas de cle, pas d'en-tete, pas de fausse piste dans les traces.
    """
    cle = owner_access.cle_statique()
    if not cle:
        return {}
    return {owner_access.EN_TETE_PROPRIETAIRE: cle}
