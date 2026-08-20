"""Contrôle de la clé partagée d'accès à l'API.

**Étape 2 sur 2 : on REJETTE.** Une requête sans en-tête valide reçoit 401.
L'étape d'observation, où toute requête passait et où l'écart n'était que
journalisé, a servi à vérifier que le front envoyait bien l'en-tête avant de
fermer la porte : l'inverse aurait mis l'application hors service entre deux
déploiements.

Ce que la clé protège, et ce qu'elle ne protège pas : cf. le commentaire
d'`app/config.py`. En résumé, le front est un SPA statique, donc la clé part
dans le bundle — vérifié sur le bundle réellement servi en production, où elle
apparaît en clair à un identifiant de l'en-tête. C'est une gêne, pas un
secret. Ne jamais la présenter comme une authentification.
"""

from __future__ import annotations

import logging
import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

logger = logging.getLogger(__name__)

# Chemins jamais rejetés. Les deux exemptions sont porteuses, et les retirer
# casse quelque chose de précis.
#
# `/health` — healthcheck de Railway, qui ne peut pas y joindre d'en-tête. Un
# healthcheck qui échoue fait redémarrer le service en boucle : sans cette
# exemption, le déploiement de cette étape se saborderait lui-même.
#
# `/api/v1/health` — c'est ce qui rend la bascule VÉRIFIABLE de l'extérieur au
# lieu d'être un pari. Sans clé configurée le middleware est inerte, et de
# l'extérieur rien ne distingue « clé posée, tout le monde l'envoie » de
# « clé jamais posée, contrôle éteint » : les deux servent 200. Le bloc
# `access_control` de cet endpoint répond à la question, à condition d'être
# joignable sans clé. Il n'expose que deux booléens, jamais la valeur.
#
# Le prix de la seconde exemption est nommé plutôt que masqué : `/api/v1/health`
# reste lisible anonymement. Sa sonde `?deep=true`, elle, émet six appels
# sortants vers nos fournisseurs — celle-là exige une clé valide, contrôlée
# dans la route. L'ÉTAT est public, la SONDE ne l'est pas.
EXEMPT_PATHS: frozenset[str] = frozenset({"/health", "/api/v1/health"})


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
    """Exige l'en-tête partagé. Rejette en 401 quand il manque ou qu'il est faux.

    Trois cas où rien n'est rejeté :

    - **aucune clé configurée** (`FINTERMINAL_API_KEY` absente) — dégradation
      gracieuse, même règle que toutes les autres variables du dépôt : une
      configuration manquante désactive une fonction, elle ne met jamais
      l'application par terre. C'est aussi le filet de sécurité de ce
      déploiement : livrer cette étape sans la variable ne casse rien, ça ne
      fait rien. `/api/v1/health` dit lequel des deux cas on est ;
    - **requête `OPTIONS`** — le préflight CORS est émis par le navigateur, qui
      n'y joint aucun en-tête applicatif. Le contrôler reviendrait à refuser
      tout appel navigateur porteur d'un en-tête personnalisé, c'est-à-dire
      exactement ceux que ce middleware existe pour reconnaître ;
    - **chemin exempté** (`EXEMPT_PATHS`).

    Dans TOUS les cas, y compris ceux-là, `request.state.api_key_valid` et
    `request.state.api_key_configured` sont posés : la route health les lit,
    et une route future pourra durcir un traitement sans réimplémenter la
    comparaison.
    """

    def __init__(self, app: ASGIApp, expected_key: str | None, header_name: str) -> None:
        super().__init__(app)
        self.expected_key = expected_key
        self.header_name = header_name

    async def dispatch(self, request: Request, call_next) -> Response:
        configured = self.expected_key is not None
        state = (
            _presented_key_state(
                request.headers.get(self.header_name), self.expected_key or ""
            )
            if configured
            else "absente"
        )

        request.state.api_key_configured = configured
        request.state.api_key_valid = state == "valide"

        if not configured or request.method == "OPTIONS":
            return await call_next(request)
        if request.url.path in EXEMPT_PATHS:
            return await call_next(request)

        if state != "valide":
            logger.warning(
                "Clé partagée %s sur %s %s (client=%s) — requête rejetée",
                state,
                request.method,
                request.url.path,
                request.client.host if request.client else "inconnu",
            )
            # Corps plat et étiqueté, comme les autres erreurs du dépôt
            # (`out_of_coverage`, `data_unavailable`) : un appelant machine lit
            # `error`, un humain lit `detail`.
            #
            # `detail` dit « absent ou invalide » sans trancher, alors que le
            # journal, lui, tranche. Ce n'est pas de la prudence contre un
            # attaquant — il sait très bien ce qu'il a envoyé — c'est que la
            # distinction sert à diagnostiquer un CLIENT, et qu'un client se
            # diagnostique depuis les logs du serveur, pas depuis la réponse.
            return JSONResponse(
                status_code=401,
                content={
                    "error": "unauthorized",
                    "detail": (
                        f"En-tête {self.header_name} absent ou invalide. "
                        "Cette API n'est pas publique."
                    ),
                },
            )

        return await call_next(request)
