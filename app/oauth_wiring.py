"""Câblage du serveur d'autorisation : les routes du SDK, montées ou pas du tout.

Dernière pièce du chantier OAuth. Les trois PR précédentes ont ouvert la porte
de découverte, écrit le provider et son écran de consentement ; celle-ci
branche les routes qui les rendent joignables.

Étude, mesures et arbitrages : `docs/phase0/phase0_mcp_oauth.md`.

---

## Ce que le SDK monte, et ce qu'il ne monte pas

`create_auth_routes` rend **trois** routes sous notre configuration :
`/.well-known/oauth-authorization-server`, `/authorize` et `/token`. Relu dans
son code : `/register` n'est ajouté que si l'enregistrement dynamique est
activé, et `/revoke` que si la révocation l'est. Les deux restent désactivés.

C'est ce qui rend le risque principal du flux — un inconnu enregistrant son
propre client — **supprimé par construction plutôt qu'atténué**. Il n'y a pas
de garde à écrire, ni de test à maintenir : l'endpoint n'existe pas.

## La variante par ressource, ajoutée à la main

RFC 9728 autorise une URL de métadonnées PAR ressource, et le client claude.ai
sonde les deux — mesuré en Phase 0 sur les sept chemins qu'il essaie. Le SDK
ne monte que la racine. La variante `/.well-known/oauth-protected-resource/mcp`
est donc ajoutée ici, servant les mêmes métadonnées : sans elle, la moitié des
sondages rendrait 404.

## Tout ou rien

`attach_oauth` rend `False` et ne monte **aucune** route si l'une des quatre
variables manque. Monter un flux à moitié configuré est pire que ne rien
monter : les métadonnées seraient servies, le client les suivrait, et l'échec
arriverait au dernier échange — là où il ne dit plus rien d'utile.
"""

from __future__ import annotations

import logging
from typing import Any

from mcp.server.auth.routes import (
    create_auth_routes,
    create_protected_resource_routes,
)
from pydantic import AnyHttpUrl
from starlette.routing import Route

from app import config
from app.mcp_server import MCP_PATH, PROTECTED_RESOURCE_METADATA_PATH
from app.services.oauth_provider import FinTerminalOAuthProvider

logger = logging.getLogger(__name__)


def mcp_resource_url() -> str | None:
    """L'audience des jetons : l'URL absolue du serveur MCP.

    Une seule définition, partagée par les métadonnées servies et par la
    validation d'audience du middleware. Deux calculs séparés finiraient par
    diverger d'une barre oblique, et l'écart se verrait sous la forme de
    jetons refusés sans raison lisible.
    """
    if config.OAUTH_ISSUER_URL is None:
        return None
    return f"{config.OAUTH_ISSUER_URL}{MCP_PATH}"


def is_mcp_audience(resource: object) -> bool:
    """`resource` désigne-t-elle CE serveur MCP ? Égalité stricte, rien d'autre.

    Une seule comparaison pour les deux portes : `/authorize` (D245) refuse
    une demande dont le jeton serait de toute façon refusé, et le middleware
    refuse le jeton. Deux comparaisons écrites à part finiraient par accepter
    à l'entrée ce que la sortie refuse — une ligne rangée pour rien.
    """
    expected = mcp_resource_url()
    return expected is not None and bool(resource) and str(resource) == expected


def attach_oauth(app: Any) -> bool:
    """Monte les routes du flux OAuth. Rend `False` si la configuration est incomplète.

    Le provider est posé sur `app.state.oauth_provider` s'il n'y est pas déjà —
    les tests y branchent le leur, sur un schéma isolé.
    """
    missing = [
        name
        for name, value in (
            ("OAUTH_ISSUER_URL", config.OAUTH_ISSUER_URL),
            ("OAUTH_CLIENT_ID", config.OAUTH_CLIENT_ID),
            ("OAUTH_CLIENT_SECRET", config.OAUTH_CLIENT_SECRET),
            ("OAUTH_REDIRECT_URIS", config.OAUTH_REDIRECT_URIS),
        )
        if not value
    ]
    if missing:
        logger.warning(
            "Connecteur OAuth désactivé : %s absente(s) — l'API se comporte "
            "comme avant, le CLI par en-tête partagé n'est pas concerné",
            ", ".join(missing),
        )
        return False

    issuer = AnyHttpUrl(config.OAUTH_ISSUER_URL)
    resource = AnyHttpUrl(mcp_resource_url())

    provider = getattr(app.state, "oauth_provider", None)
    if provider is None:
        provider = FinTerminalOAuthProvider()
        app.state.oauth_provider = provider

    routes: list[Route] = list(
        create_auth_routes(
            provider=provider,
            issuer_url=issuer,
            # Les deux options restent à leur défaut, c'est-à-dire DÉSACTIVÉES.
            # Passer un objet ici les activerait — `/register` et `/revoke`
            # apparaîtraient sans que personne ne l'ait décidé.
            client_registration_options=None,
            revocation_options=None,
        )
    )

    resource_routes = create_protected_resource_routes(
        resource_url=resource,
        authorization_servers=[issuer],
        scopes_supported=list(config.OAUTH_SCOPES),
        resource_name="FinTerminal MCP",
    )
    routes.extend(resource_routes)

    # La variante par ressource, que le SDK ne monte pas. On réutilise son
    # endpoint plutôt que de reconstruire les métadonnées : deux constructions
    # pourraient servir deux réponses différentes sous deux URL censées être
    # équivalentes.
    served_by_sdk = resource_routes[0]
    routes.append(
        Route(
            f"{PROTECTED_RESOURCE_METADATA_PATH}{MCP_PATH}",
            endpoint=served_by_sdk.endpoint,
            methods=["GET", "OPTIONS"],
        )
    )

    app.router.routes.extend(routes)
    logger.info(
        "Connecteur OAuth activé : %d routes montées, issuer=%s",
        len(routes),
        config.OAUTH_ISSUER_URL,
    )
    return True
