"""Serveur MCP FinTerminal — socle.

Permet à une session Claude d'interroger les endpoints FinTerminal en direct,
au lieu qu'on lui copie-colle des chiffres. Étude de faisabilité et mesures :
`docs/phase0/phase0_mcp.md`.

**Le MCP est un TRANSPORT. Il ne calcule rien, n'interprète rien, ne résume
rien.** Un outil construit une URL, appelle l'application, et rend le couple
(statut HTTP, corps) tel quel. Toute règle du genre « si `data` est vide, dire
que le ticker n'existe pas » serait une inférence, et elle serait fausse pour
un titre réel sans dividende.

Cette PR pose la plomberie et **un seul outil**, `health`. Les 38 autres
viennent ensuite, une fois que ce chemin-là est prouvé en production.

---

## Pourquoi `mcp` et pas le paquet `fastmcp`

`mcp.server.fastmcp.FastMCP` **est** FastMCP : c'est la même API, dans le SDK
officiel. Le paquet `fastmcp` publié à part est le projet amont, dont le SDK
reprend le cœur.

Le choix n'est pas idéologique, il est mesuré. Sous les épingles du dépôt
(`fastapi==0.115.0`, `starlette==0.38.6`, `pydantic==2.9.2`), pip résout :

    pip install --dry-run -c <épingles> "fastmcp>=2.3"
      -> ResolutionImpossible
         « fastmcp 2.14.7 depends on pydantic>=2.11.7 »  (et ainsi de suite
           pour les 60 versions de 2.3.0 à 3.2.4)

    pip install --dry-run -c <épingles> "mcp<2"
      -> mcp-1.12.4 + 10 paquets, AUCUNE épingle existante déplacée

Autrement dit : **tout `fastmcp >= 2.3` exige `pydantic >= 2.11.7`**, que le
dépôt épingle à 2.9.2. Les seules portes de sortie étaient `fastmcp==2.2.0`
(18 paquets, une version d'avril 2025) ou remonter pydantic — un changement
qui traverse 751 tests et qui n'a rien à faire dans une PR de plomberie MCP.
Le SDK officiel donne le même service pour 11 paquets et zéro déplacement.

Ce qu'on perd : les extras du paquet amont (proxy, montage OpenAPI
automatique, client). Aucun n'est au périmètre v1 — la Phase 0 a d'ailleurs
écarté la génération d'outils depuis l'OpenAPI (§3 du rapport : 44 opérations
sur 47 y déclarent une réponse vide).

## Pourquoi l'appel passe par `ASGITransport` et non par la fonction de route

L'outil rappelle l'application **par son propre transport ASGI**, sans socket
et sans réseau. Ce n'est pas un détail de performance : c'est ce qui garantit
que l'agent voit **exactement** ce que le front voit.

Appeler `get_filings(...)` directement court-circuiterait les handlers
d'exception applicatifs — `OutOfCoverageError` est enregistrée sur
`app/main.py`, pas dans la route — et il faudrait réécrire la traduction en
404 `out_of_coverage`. Deux implémentations du même contrat d'erreur divergent
toujours ; celle qui diverge en silence est celle qu'on ne teste pas.

## Le contrôle d'accès n'est pas contourné

Le chemin `/mcp` n'est **pas** exempté de `SharedKeyMiddleware` : même clé,
même contrôle que le reste de l'API. Un client MCP la présente par
`claude mcp add --transport http … --header "X-FinTerminal-Key: …"`.

Et l'appel de boucle interne la présente aussi : il retraverse la pile
complète, middleware compris, donc il doit s'authentifier comme n'importe quel
appelant. C'est voulu — un chemin d'appel qui échapperait au contrôle serait
un chemin d'appel dont le contrat d'erreur n'est plus le même.
"""

# PAS de `from __future__ import annotations` dans ce module, et c'est la
# seule exception du dépôt à la convention posée dans `CLAUDE.md`.
#
# L'import diffère l'évaluation des annotations : elles deviennent des
# CHAÎNES. Or `mcp` construit le schéma d'un outil en inspectant sa signature
# et fait `issubclass(param.annotation, Context)` — sur une chaîne, ça lève
# `TypeError: issubclass() arg 1 must be a class`, au moment de l'import du
# module, donc l'application ne démarre plus du tout.
#
# Le piège est silencieux à l'écriture et fatal au boot. Un futur outil ajouté
# ici n'a pas besoin de le savoir tant que la ligne reste absente ; la remettre
# « pour la cohérence » casse tout.
#
# Python 3.13 gère nativement `dict[str, Any]` et `X | None` : l'import
# n'apportait rien d'autre ici.

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from app import config

logger = logging.getLogger(__name__)

# Chemin exposé. `claude mcp add --transport http finterminal <base>/mcp`.
MCP_PATH = "/mcp"

# Hôte fictif de l'appel de boucle : aucun DNS n'est résolu, aucun socket
# ouvert — `ASGITransport` passe le scope directement à l'application. Le nom
# ne sert qu'à construire une URL absolue valide.
_INTERNAL_BASE_URL = "http://finterminal.internal"

# Plafond de temps de l'appel interne. Les deux endpoints les plus lents du
# dépôt s'auto-limitent à 18 s (`OWNERSHIP_HARD_TIMEOUT_SECONDS`,
# `GOVERNANCE_HARD_TIMEOUT_SECONDS`) ; 30 s laisse leur garde interne rendre
# son 503 propre plutôt que de couper au-dessus d'elle.
_INTERNAL_TIMEOUT_SECONDS = 30.0


async def relay_get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Appelle l'API par son transport ASGI et relaie (statut, corps) BRUTS.

    Le contrat de sortie est celui du §7.2 du rapport de Phase 0 :

        succès  ->  {"http_status": 200, "body": <corps servi tel quel>}
        échec   ->  {"http_status": 404, "error": "out_of_coverage",
                     "detail": "…", "symbol": "RIO"}

    Trois interdits, et ils sont la raison d'être de cette fonction :

    1. **Ne jamais traduire en prose.** « Pas de données pour RIO » confond un
       404 `out_of_coverage` — permanent, la SEC ne couvrira jamais RIO en
       us-gaap — et un 503 transitoire. L'agent qui lit le premier doit cesser
       de chercher ; celui qui lit le second peut retenter.
    2. **Ne jamais réduire un échec HTTP à un booléen d'erreur MCP.**
       L'étiquette machine doit survivre au transport.
    3. **Ne jamais inventer `error` quand il est absent.** Le 404 « ticker
       introuvable » n'en porte pas — c'est une information, pas un oubli.
    """
    # Import paresseux : `app.main` importe ce module, l'inverse au niveau du
    # module ferait une boucle. Au moment où un outil s'exécute, l'application
    # est construite et son `lifespan` a peuplé `app.state`.
    from app.main import app as fastapi_app

    headers: dict[str, str] = {}
    if config.API_SHARED_KEY is not None:
        headers[config.API_KEY_HEADER] = config.API_SHARED_KEY

    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url=_INTERNAL_BASE_URL,
        timeout=_INTERNAL_TIMEOUT_SECONDS,
    ) as client:
        response = await client.get(path, params=params, headers=headers)

    try:
        body = response.json()
    except ValueError:
        # Corps non JSON : on rend le texte plutôt que de lever. Un agent doit
        # pouvoir lire ce qui s'est réellement passé, pas une trace Python.
        logger.warning("MCP : corps non JSON sur %s (HTTP %s)", path, response.status_code)
        return {"http_status": response.status_code, "detail": response.text}

    if response.status_code == 200:
        return {"http_status": 200, "body": body}
    if isinstance(body, dict):
        return {"http_status": response.status_code, **body}
    return {"http_status": response.status_code, "detail": body}


def build_server() -> FastMCP:
    """Construit le serveur et ses outils. Un seul outil dans cette PR.

    `stateless_http=True` : aucune session côté serveur, donc aucune affinité
    d'instance à garantir. C'est ce qui rend le montage compatible Railway,
    où rien ne promet que deux requêtes atteignent le même process.

    `json_response=True` : la réponse est un corps JSON simple plutôt qu'un
    flux SSE. Sans état à pousser, un flux n'apporte rien et coûte une
    connexion tenue ouverte.
    """
    server = FastMCP(
        "finterminal",
        instructions=(
            "API d'analyse financière multi-source. Les réponses portent "
            "toujours le champ `source`, qui nomme la source ayant réellement "
            "répondu — la forme de `data` en dépend pour certaines familles. "
            "Les erreurs sont relayées telles quelles : `http_status` et, "
            "quand le back en pose une, l'étiquette `error`."
        ),
        stateless_http=True,
        json_response=True,
    )

    @server.tool()
    async def health(deep: bool = False) -> dict[str, Any]:
        """État du service FinTerminal et de ses sources de données.

        Sans argument : présence des clés, Redis, Postgres, et le bloc
        `access_control` qui dit si le contrôle d'accès est configuré.

        `deep=true` interroge réellement chaque source (FMP, yfinance,
        Finnhub, FRED, TwelveData, ECB) et rend leur latence. Utile pour
        savoir POURQUOI une famille dégrade : une source à `ok: false`
        explique qu'une réponse sorte avec `source: "yfinance"` là où on
        attendait `"fmp"`.
        """
        return await relay_get("/api/v1/health", {"deep": "true" if deep else "false"})

    return server


# Serveur actif, posé par `running()` pour la durée du `lifespan`.
#
# Pourquoi une variable de module plutôt qu'un serveur construit à l'import :
# `StreamableHTTPSessionManager.run()` refuse d'être appelé deux fois sur la
# même instance — « can only be called once per instance ». Un serveur
# singleton rendrait donc l'application démarrable UNE SEULE FOIS par
# processus. C'est vrai en production, où uvicorn ne la démarre qu'une fois,
# mais faux partout ailleurs : mesuré, chaque `TestClient(app)` d'un autre
# fichier de test tombait au SETUP dès que le premier avait tourné — 66
# erreurs, aucune dans le fichier fautif.
#
# Un serveur par cycle de vie corrige la cause plutôt que le symptôme, et
# suit ce que le SDK demande explicitement : « create a new instance if you
# need to run again ».
_active_server: FastMCP | None = None


@asynccontextmanager
async def running() -> AsyncIterator[FastMCP]:
    """Construit un serveur neuf et le tient actif le temps du `lifespan`."""
    global _active_server

    server = build_server()
    # Effet de bord voulu : le `session_manager` est créé paresseusement et y
    # accéder avant lève un `RuntimeError` explicite. L'application rendue
    # n'est pas montée — on ne garde que le gestionnaire.
    server.streamable_http_app()
    # On restaure le serveur PRÉCÉDENT à la sortie, pas `None`. Remettre `None`
    # ferait qu'un usage imbriqué — un test qui ouvre un second cycle pendant
    # qu'un premier tourne — laisserait la route en 503 après sa sortie, en
    # cassant des tests qui n'ont rien demandé. Restaurer ce qu'on a trouvé est
    # la seule sortie qui ne dépende pas de l'ordre d'appel.
    previous = _active_server
    async with server.session_manager.run():
        _active_server = server
        try:
            yield server
        finally:
            _active_server = previous


class _MCPEndpoint:
    """Point d'entrée ASGI brut du transport Streamable HTTP.

    Instance appelable, et **pas** une fonction : Starlette n'enveloppe dans
    son cycle requête/réponse que les *fonctions* passées à `Route`. Une
    instance est traitée comme une application ASGI, ce qu'attend
    `handle_request`.

    `Route` plutôt que `Mount` : mesuré, un `Mount("/mcp", …)` fait répondre
    307 à `POST /mcp` pour rediriger vers `/mcp/`. Le client suit et tout
    fonctionne, mais c'est un aller-retour de plus à chaque appel JSON-RPC,
    pour rien.
    """

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        server = _active_server
        if server is None:
            # Ne peut arriver qu'en dehors du cycle de vie de l'application.
            # 503 et un message net valent mieux qu'un `AttributeError` nu.
            await JSONResponse(
                {
                    "error": "mcp_not_running",
                    "detail": "Le serveur MCP n'est pas démarré.",
                },
                status_code=503,
            )(scope, receive, send)
            return
        await server.session_manager.handle_request(scope, receive, send)


def attach(app: Any) -> None:
    """Enregistre la route MCP sur l'application FastAPI."""
    app.router.routes.append(
        Route(MCP_PATH, endpoint=_MCPEndpoint(), methods=["GET", "POST", "DELETE"])
    )
