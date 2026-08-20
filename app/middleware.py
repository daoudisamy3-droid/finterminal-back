"""Contrôle de la clé partagée d'accès à l'API.

**Étape 1 sur 2 : on OBSERVE, on ne rejette pas.** Le middleware lit
l'en-tête, le compare à la clé de configuration, et journalise l'écart — puis
laisse passer la requête dans tous les cas. Le rejet en 401 arrive dans un
second temps, une fois le front déployé avec l'en-tête.

L'ordre n'est pas une préférence, c'est une contrainte de sûreté : exiger
l'en-tête avant que le front ne l'envoie mettrait l'application hors service
entre les deux déploiements, et il n'y a pas de fenêtre de maintenance sur un
outil qu'on utilise soi-même.

Ce que la clé protège, et ce qu'elle ne protège pas : cf. le commentaire
d'`app/config.py`. En résumé, le front est un SPA statique, donc la clé part
dans le bundle. C'est une gêne, pas un secret.
"""

from __future__ import annotations

import logging
import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

logger = logging.getLogger(__name__)

# Chemins jamais soumis au contrôle.
#
# `/health` est le healthcheck de Railway : le sonder avec un en-tête n'est pas
# possible, et un healthcheck qui échoue fait redémarrer le service en boucle.
# C'est le seul chemin dont l'exemption est structurelle plutôt que choisie.
EXEMPT_PATHS: frozenset[str] = frozenset({"/health"})


def _presented_key_state(presented: str | None, expected: str) -> str:
    """« absente » / « invalide » / « valide » — jamais la valeur elle-même.

    Journaliser la clé reçue la recopierait dans les logs Railway, qui sont
    consultables plus largement que la variable d'environnement. Distinguer
    l'absence de l'invalidité suffit au diagnostic : l'une dit « ce client
    n'a pas encore été mis à jour », l'autre « ce client envoie autre chose ».
    """
    if not presented:
        return "absente"
    # `compare_digest` plutôt que `==` : la comparaison naïve s'arrête au
    # premier octet différent, et le temps qu'elle met fuit la longueur du
    # préfixe correct. Le risque est théorique sur un lien Internet bruité,
    # le coût de s'en prémunir est nul.
    if secrets.compare_digest(presented, expected):
        return "valide"
    return "invalide"


class SharedKeyMiddleware(BaseHTTPMiddleware):
    """Observe la présence de l'en-tête partagé. Ne rejette jamais.

    Trois cas d'inaction totale :

    - aucune clé configurée (`FINTERMINAL_API_KEY` absente) — même règle de
      dégradation gracieuse que le reste du dépôt : une variable manquante
      désactive une fonction, elle n'empêche jamais le démarrage ;
    - requête `OPTIONS` — le préflight CORS est émis par le navigateur, qui
      n'y joint aucun en-tête applicatif. Le contrôler reviendrait à refuser
      tout appel navigateur porteur d'un en-tête personnalisé, c'est-à-dire
      exactement ceux que ce middleware existe pour reconnaître ;
    - chemin exempté (`EXEMPT_PATHS`).
    """

    def __init__(self, app: ASGIApp, expected_key: str | None, header_name: str) -> None:
        super().__init__(app)
        self.expected_key = expected_key
        self.header_name = header_name

    async def dispatch(self, request: Request, call_next) -> Response:
        if self.expected_key is None or request.method == "OPTIONS":
            return await call_next(request)
        if request.url.path in EXEMPT_PATHS:
            return await call_next(request)

        state = _presented_key_state(
            request.headers.get(self.header_name), self.expected_key
        )
        if state != "valide":
            # WARNING et pas INFO : tant que le front n'envoie pas l'en-tête,
            # cette ligne est le seul moyen de mesurer QUI appelle l'API avant
            # de fermer la porte. Elle doit se voir dans les logs Railway sans
            # avoir à baisser le niveau de journalisation.
            logger.warning(
                "Clé partagée %s sur %s %s (client=%s) — requête laissée passer "
                "(étape d'observation)",
                state,
                request.method,
                request.url.path,
                request.client.host if request.client else "inconnu",
            )
        return await call_next(request)
