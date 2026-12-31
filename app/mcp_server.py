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
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from app import config, owner_access
from app.services import texte_libre

logger = logging.getLogger(__name__)

# Chemin exposé. `claude mcp add --transport http finterminal <base>/mcp`.
MCP_PATH = "/mcp"

# --- Chemins du flux OAuth (connecteur claude.ai) ---------------------------
#
# Le connecteur web n'offre AUCUN mode par jeton statique : son formulaire
# n'accepte qu'un `client_id` et un `client_secret` OAuth. Il faut donc un vrai
# flux, dont ces chemins sont l'entrée. Étude : `docs/phase0/phase0_mcp_oauth.md`.
#
# Ils sont déclarés ICI, et pas dans `app/middleware.py`, parce que c'est ce
# module qui les montera. Une seule source de vérité évite que l'exemption du
# middleware et la route réellement servie divergent — un `WWW-Authenticate`
# qui pointerait à côté enverrait le client chercher au mauvais endroit, et
# l'erreur serait invisible tant que personne ne suit le lien.

# Préfixe de découverte. PRÉFIXE et non chemin exact : RFC 9728 autorise une
# URL de métadonnées par ressource — `/.well-known/oauth-protected-resource/mcp`
# aussi bien que la racine — et le client sonde les deux.
WELL_KNOWN_PREFIX = "/.well-known/"

# Métadonnées de la ressource protégée (RFC 9728), vers lesquelles pointe le
# `WWW-Authenticate` du 401.
PROTECTED_RESOURCE_METADATA_PATH = "/.well-known/oauth-protected-resource"

# Endpoints du serveur d'autorisation. `/register` n'y figure PAS : avec
# l'enregistrement dynamique désactivé, le SDK ne le monte pas, et c'est
# l'endpoint le plus risqué du flux — un inconnu y enregistrerait son propre
# client. Il disparaît par construction, pas par atténuation.
# `/authorize/consent` est l'écran qui DEMANDE la clé partagée. Le soumettre à
# `SharedKeyMiddleware` exigerait cette clé dans un en-tête pour atteindre la
# page qui la demande dans un formulaire : la porte serait fermée par la
# serrure qu'elle est censée ouvrir, et un navigateur ne joint de toute façon
# aucun en-tête applicatif.
#
# Exempté du CONTRÔLE, pas de la PREUVE : la route vérifie la clé elle-même,
# sur le corps du POST. Le littéral est écrit ici plutôt qu'importé de
# `oauth_provider` — l'import tirerait SQLAlchemy dans un module de transport —
# et un test verrouille son égalité avec `CONSENT_PATH`, pour que les deux ne
# puissent pas diverger en silence.
OAUTH_FLOW_PATHS: frozenset[str] = frozenset(
    {"/authorize", "/authorize/consent", "/token"}
)

# Hôte fictif de l'appel de boucle : aucun DNS n'est résolu, aucun socket
# ouvert — `ASGITransport` passe le scope directement à l'application. Le nom
# ne sert qu'à construire une URL absolue valide.
_INTERNAL_BASE_URL = "http://finterminal.internal"

# Plafond de temps de l'appel interne. Les deux endpoints les plus lents du
# dépôt s'auto-limitent à 18 s (`OWNERSHIP_HARD_TIMEOUT_SECONDS`,
# `GOVERNANCE_HARD_TIMEOUT_SECONDS`) ; 30 s laisse leur garde interne rendre
# son 503 propre plutôt que de couper au-dessus d'elle.
_INTERNAL_TIMEOUT_SECONDS = 30.0

# Plafond d'octets d'une réponse transportée. **200 Ko, arbitrage rendu.**
#
# Mesuré sur les 24 familles ticker (§5.2 du rapport) : 21 tiennent ensemble
# sous 250 Ko, et trois concentrent 89 % des octets d'un balayage complet —
# `ohlcv` (1 766 445 sur EOG), `filings` (164 361 sur AAPL) et
# `filings/search` (67 437 sur RIO). 200 Ko laisse passer les 21 sans jamais
# mordre et arrête les trois seules réponses qu'aucun contexte n'absorbe.
#
# L'ordre de grandeur, lui, ne dépend pas du ratio d'estimation retenu : même
# au plus optimiste (5 caractères par token), `ohlcv` sur EOG pèse plus de
# 350 000 tokens.
PAYLOAD_LIMIT_BYTES = 200 * 1024


def too_large(
    path: str, size: int, narrow_with: str | None = None
) -> dict[str, Any] | None:
    """Refus de transport au-delà du plafond. `None` si la réponse passe.

    **On REFUSE, on ne tronque pas.** `CLAUDE.md` : « ce qui tronque ne doit
    jamais se trouver entre la mesure et sa lecture ». Une série OHLCV coupée
    ressemble trait pour trait à une série complète — l'agent la lirait comme
    telle, calculerait dessus, et rien dans le payload ne le détromperait.
    C'est le faux vert que la doctrine du dépôt proscrit.

    Ce n'est ni un calcul ni une interprétation : c'est un refus, au même titre
    qu'un `413`. Le transport reste pur.

    `http_status` reste celui que l'API a réellement rendu — **200**. Le
    masquer laisserait croire à une panne : l'API va très bien, c'est NOUS qui
    refusons de transporter. Dire les deux est la seule version honnête.

    `narrow_with` nomme le paramètre qui réduit la réponse. Seul l'appelant le
    connaît, et tous n'en ont pas : `/filings` sert l'index `submissions` brut
    sans aucun paramètre de bornage (arbitrage v1 : pas de `form`/`limit`,
    `filings/search` fait le travail). Dans ce cas le message le dit, plutôt
    que de suggérer une manœuvre qui n'existe pas.
    """
    if size <= PAYLOAD_LIMIT_BYTES:
        return None
    hint = (
        f"Réduire avec {narrow_with}."
        if narrow_with
        else "Cet endpoint n'a pas de paramètre de bornage ; passer par une "
        "famille plus étroite."
    )
    logger.warning(
        "MCP : réponse de %s octets refusée sur %s (plafond %s)",
        size,
        path,
        PAYLOAD_LIMIT_BYTES,
    )
    return {
        "http_status": 200,
        "error": "payload_too_large",
        "bytes": size,
        "limit": PAYLOAD_LIMIT_BYTES,
        "path": path,
        "detail": (
            f"L'API a répondu 200 avec {size} octets, au-dessus du plafond de "
            f"{PAYLOAD_LIMIT_BYTES}. Réponse NON transportée et NON tronquée : "
            f"un extrait ressemblerait à une réponse complète. {hint}"
        ),
    }


async def relay_get(
    path: str,
    params: dict[str, Any] | None = None,
    narrow_with: str | None = None,
    app: Any = None,
) -> dict[str, Any]:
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
    #
    # `app` injectable UNIQUEMENT pour les tests, même précédent que le
    # limiteur injectable d'`EDGARService` : sans lui, vérifier le plafond
    # exigerait une réponse de 200 Ko servie par un vrai endpoint, donc un
    # appel réseau dans une suite qui doit rester hors ligne.
    if app is None:
        from app.main import app as fastapi_app
    else:
        fastapi_app = app

    headers: dict[str, str] = {}
    if config.API_SHARED_KEY is not None:
        headers[config.API_KEY_HEADER] = config.API_SHARED_KEY

    # D244 ETAPE 3 - LE RELAIS S'AUTHENTIFIE AUPRES DE SA PROPRE APPLICATION.
    #
    # Le relais retraverse la pile complete de middlewares (c'est tout
    # l'interet de `ASGITransport`), donc il est pour elle un client comme un
    # autre. Sans cet en-tete, le jour ou l'etape 3 exige l'identifiant
    # proprietaire, les outils `portfolio_*`, `watchlist*`, `fund_*` et
    # `halal` se font refuser en 401 par l'application du MEME PROCESSUS,
    # alors que la cle est dans son environnement. **Rien dans le code ne le
    # dirait** : l'agent lirait un refus d'acces et personne ne saurait que
    # le refus vient d'ici.
    #
    # C'est le symetrique exact de la bascule en trois temps de la cle
    # partagee (`CLAUDE.md`) : le lecteur devient tolerant avant que
    # l'ecrivain ne change, et l'ecrivain change avant que la route
    # n'exige. Ici l'ecrivain c'est ce relais, et il ecrit DES MAINTENANT,
    # pendant que l'application accepte encore sans exiger.
    #
    # Lue a l'appel et non a l'import, contrairement a la cle partagee :
    # celle-ci vient d'etre posee, et un redemarrage de service ne doit pas
    # demander un redeploiement de code. Absente, on ne presente RIEN -- un
    # en-tete vide se lirait comme une authentification refusee, et l'etape 1
    # la journaliserait comme telle.
    cle_proprietaire = owner_access.cle_statique()
    if cle_proprietaire is not None:
        headers[owner_access.EN_TETE_PROPRIETAIRE] = cle_proprietaire

    # D254 (F63) — L'EXCEPTION DE L'APPLICATION NE REMONTE PLUS AU CLIENT.
    #
    # `raise_app_exceptions` vaut `True` par défaut : une exception non
    # rattrapée par l'application est RELEVÉE ICI, dans le serveur MCP, qui la
    # sérialise dans le résultat de l'outil. Mesuré le 2026-12-25 sur une
    # application jouet qui lève ce que SQLAlchemy lève réellement :
    #
    #   AVANT : ProgrammingError '(builtins.Exception) relation "transactions"
    #           does not exist [SQL: SELECT transactions.id,
    #           transactions.ticker, transactions.quantity FROM transactions…]
    #           [parameters: {...}]'
    #   APRÈS : HTTP 500, corps 'Internal Server Error'
    #
    # **Et ce ne sont pas seulement le schéma et le SQL** : le message porte
    # aussi `[parameters: ...]`, donc les VALEURS liées — des tickers et des
    # montants du portefeuille dans un message d'erreur.
    #
    # 500 et pas une forme maison : la pile d'exceptions de `main.py` traduit
    # déjà tout ce qu'elle sait nommer (404 `out_of_coverage`, 503, 422). Ce
    # qui arrive ici est, par construction, ce que personne n'a su nommer.
    transport = httpx.ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport,
        base_url=_INTERNAL_BASE_URL,
        timeout=_INTERNAL_TIMEOUT_SECONDS,
    ) as client:
        response = await client.get(path, params=params, headers=headers)

    # Le plafond se mesure sur les OCTETS SERVIS, avant toute désérialisation.
    # Compter après coup (nombre de lignes, longueur du JSON réencodé) mesurerait
    # autre chose que ce qui traverse.
    refusal = too_large(str(response.url.path), len(response.content), narrow_with)

    # Le journal des appels (lot 23-1) : empreinte des mêmes octets, corps
    # gardé seulement s'il est transporté. Il ne lève jamais et ne change rien
    # à la réponse (`docs/phase0/journal-mcp.md` §2.4). Import paresseux : il
    # tire SQLAlchemy, que ce module de transport n'importe pas.
    from app.services import mcp_call_log

    await mcp_call_log.record(
        str(response.url.path),
        params,
        response.status_code,
        response.content,
        transported=refusal is None,
    )

    if refusal is not None:
        return refusal

    try:
        body = response.json()
    except ValueError:
        # Corps non JSON : on rend le texte plutôt que de lever. Un agent doit
        # pouvoir lire ce qui s'est réellement passé, pas une trace Python.
        logger.warning("MCP : corps non JSON sur %s (HTTP %s)", path, response.status_code)
        return {"http_status": response.status_code, "detail": response.text}

    # D244 (F35, F248) — LE TEXTE SAISI À LA MAIN EST MARQUÉ COMME TEL.
    #
    # Ici et pas outil par outil : F35 nomme `watchlist` et F248
    # `portfolio_transactions`, mais ce sont deux exemples d'un défaut
    # général — toute route qui sert `notes`, `company` ou `verified_source`
    # l'a. Un marquage posé dans chaque outil serait un marquage qu'un outil
    # futur oublie.
    #
    # APRÈS le plafond, et c'est voulu : le plafond mesure les octets que
    # l'API a SERVIS, pas ce que le transport ajoute. `http_status` est déjà
    # ajouté ici, le précédent est posé. Le marquage coûte ~22 octets par
    # champ marqué, et le bloc de tête est dédoublonné pour ne pas croître
    # avec le nombre de lignes.
    body = texte_libre.marquer(body)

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
        # D254 (F52) — contrôle de l'en-tête `Host`, contre le rebinding DNS.
        # Les listes, leur origine et la mesure qui les a dictées sont dans
        # `app/config.py`. Deux points à ne pas réapprendre : un `Host` absent
        # est REFUSÉ par la bibliothèque, un `Origin` absent est ACCEPTÉ —
        # c'est ce second point qui laisse passer le connecteur claude.ai, qui
        # appelle de serveur à serveur.
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(config.MCP_ALLOWED_HOSTS),
            allowed_origins=list(config.MCP_ALLOWED_ORIGINS),
        ),
    )

    @server.tool()
    async def health(deep: bool = False) -> dict[str, Any]:
        """État du service FinTerminal et de ses sources de données.

        Sans argument : présence des clés, Redis, Postgres, et le bloc
        `access_control` qui dit si le contrôle d'accès est configuré.
        `source_calls` compte, par source, les requêtes et les échecs
        (HTTP ≥ 500 ou transport ; 429 à part) depuis `since`, le dernier
        démarrage ; `null` = aucun appel depuis.

        `deep=true` interroge réellement chaque source (FMP, yfinance,
        Finnhub, FRED, TwelveData, ECB, EIA), sans lire le cache, et rend
        leur latence. Utile pour
        savoir POURQUOI une famille dégrade : une source à `ok: false`
        explique qu'une réponse sorte avec `source: "yfinance"` là où on
        attendait `"fmp"`.
        """
        return await relay_get("/api/v1/health", {"deep": "true" if deep else "false"})

    # Import LOCAL, pas en tête de module : `mcp_tools_ticker` importe
    # `relay_get` d'ici, et l'import croisé au niveau du module ferait une
    # boucle. Le coût est nul, `build_server()` n'est appelé qu'au démarrage.
    from app.mcp_tools_data import register as register_data_tools
    from app.mcp_tools_data import register_discovery as register_discovery_tools
    from app.mcp_tools_batch import register as register_batch_tools
    from app.mcp_tools_ticker import register as register_ticker_tools

    ticker_tools = register_ticker_tools(server)
    # Lot 4 : un outil ticker sur plusieurs symboles, plafond par outil mesuré.
    register_batch_tools(server, ticker_tools)
    register_data_tools(server)
    # Découverte par le haut : secteurs, industries, distributions sectorielles,
    # valorisation historique du marché, résolution de symbole, mouvements du
    # jour. Seconde fonction du MÊME module plutôt qu'un quatrième fichier :
    # le compteur par module de `test_mcp_data_tools.py` continue de les
    # couvrir, et c'est lui qui attrape ce que le total global laisse passer.
    register_discovery_tools(server)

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
