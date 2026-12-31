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

from app import owner_access
from starlette.types import ASGIApp

from app import config
from app.mcp_server import (
    MCP_PATH,
    OAUTH_FLOW_PATHS,
    PROTECTED_RESOURCE_METADATA_PATH,
    WELL_KNOWN_PREFIX,
)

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

# --- Le flux OAuth du connecteur claude.ai ----------------------------------
#
# Ces chemins sont exemptés parce qu'AUCUN client ne peut les atteindre
# autrement. Mesuré avant ce correctif : les sept chemins que sonde le client
# claude.ai rendaient tous 401, y compris `/.well-known/*` — notre propre garde
# fermait la porte d'entrée du protocole, avant même qu'il ne commence. Un
# serveur OAuth complet derrière ce middleware aurait échoué exactement pareil.
#
# Ce qu'ils exposeront : des métadonnées publiques par nature (l'adresse de
# notre serveur d'autorisation, les scopes), puis un écran de consentement qui
# exige la clé partagée. Rien qui soit un secret. `/register` n'est PAS de la
# partie : l'enregistrement dynamique reste désactivé, et l'endpoint qui
# laisserait un inconnu enregistrer son client n'existe pas.
#
# Le préfixe `.well-known` est le seul motif non exact du fichier. Il est
# volontairement étroit : RFC 9728 autorise une URL de métadonnées PAR
# ressource — `/.well-known/oauth-protected-resource/mcp` autant que la racine —
# et le client sonde les deux. Un chemin exact en raterait la moitié.
_OAUTH_EXEMPT_PATHS: frozenset[str] = OAUTH_FLOW_PATHS


def _chemin_route(request: Request) -> str:
    """Le chemin que Starlette ROUTE, seul juge d'une garde.

    Jamais `request.url.path` : `request.url` est reconstruite depuis l'en-tête
    `Host`, que le client choisit. Mesuré par R141 (avis GHSA-86qp-5c8j-p5mr),
    hors réseau, clé factice : `Host: api.example/health?` y fait lire
    `/health` pendant que `/api/v1/protege` est servie — 401 devenait 200.
    """
    return request.scope["path"]


def _is_oauth_path(path: str) -> bool:
    """Vrai pour les chemins du flux OAuth, qui doivent rester joignables."""
    return path in _OAUTH_EXEMPT_PATHS or path.startswith(WELL_KNOWN_PREFIX)


def _challenge_header(request: Request) -> dict[str, str]:
    """`WWW-Authenticate` du 401, exigé par la spec MCP sur le serveur MCP.

    RFC 9728 §5.1 : le 401 doit indiquer OÙ trouver les métadonnées de la
    ressource. Sans lui, un client conforme ne sait pas quel serveur
    d'autorisation interroger — et c'est exactement ce qui manquait, mesuré :
    notre 401 ne portait aucun en-tête.

    **Émis sur le seul chemin MCP, pas sur toute l'API.** Le poser sur
    `/api/v1/...` annoncerait un flux OAuth pour des endpoints REST qui ne sont
    pas des ressources MCP — un client conforme partirait négocier un jeton
    pour une ressource qui n'en attend aucun.

    L'URL est construite depuis la requête plutôt que codée en dur : le même
    code sert en local, en test et derrière le domaine de production.
    """
    if _chemin_route(request) != MCP_PATH:
        return {}
    metadata_url = str(
        request.url.replace(path=PROTECTED_RESOURCE_METADATA_PATH, query="")
    )
    return {"WWW-Authenticate": f'Bearer resource_metadata="{metadata_url}"'}


def presented_key_state(presented: str | None, expected: str) -> str:
    """« absente » / « invalide » / « valide » — jamais la valeur elle-même.

    Public, et partagé avec l'écran de consentement : c'est la MÊME clé qui y
    est comparée, et deux comparaisons écrites deux fois finiraient par
    diverger — l'une gardant `compare_digest`, l'autre revenant au `==` qui
    semble équivalent. Une seule comparaison dans le dépôt, un seul endroit
    où vérifier qu'elle ne journalise rien.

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


# --- La seconde preuve : le jeton Bearer du connecteur web -------------------
#
# `/mcp` accepte DEUX mécanismes — l'en-tête partagé du CLI, ou un jeton OAuth.
# La Phase 0 le dit sans détour : deux portes valent moins qu'une, celle qu'on
# teste le moins est celle qui cède. D'où trois règles d'écriture ici :
#
# 1. **Les deux vérifications sont indépendantes et complètes.** Aucune ne
#    « rattrape » l'autre : on vérifie la clé, puis on vérifie le jeton, et
#    deux échecs restent deux échecs. Un `or` posé sur des valeurs plutôt que
#    sur des vérifications ferait qu'une preuve présente mais fausse compte
#    comme une preuve.
# 2. **Le Bearer n'ouvre QUE `/mcp`.** `/api/v1/*` n'est pas une ressource MCP
#    — c'est déjà la raison pour laquelle `WWW-Authenticate` n'y est pas émis.
#    La réciproque doit tenir : un jeton négocié pour `/mcp` n'ouvre que `/mcp`.
# 3. **L'audience et la portée sont vérifiées ICI.** Mesuré dans
#    `mcp/server/auth/middleware/bearer_auth.py` : `BearerAuthBackend` contrôle
#    l'existence et l'expiration du jeton, **et rien d'autre**. Un jeton émis
#    pour une autre ressource y passerait. La PR du provider avait recopié
#    l'audience jusque dans le jeton en laissant sa validation à ce niveau.

_BEARER_PREFIX = "bearer "


class _BearerVerdict:
    """Résultat d'un contrôle de jeton : ouvert, refusé, ou portée insuffisante.

    Trois états et non deux, parce que 401 et 403 ne disent pas la même chose
    à un client conforme : il retente après un 401 — le jeton a pu expirer —
    et abandonne sur un 403. Les confondre le ferait boucler sur un refus
    définitif.
    """

    GRANTED = "granted"
    DENIED = "denied"
    INSUFFICIENT_SCOPE = "insufficient_scope"


async def verify_bearer(request: Request) -> str:
    """Contrôle le jeton d'accès présenté, s'il y en a un. Rend un `_BearerVerdict`.

    Ne lève jamais : une base indisponible, un provider absent ou un en-tête
    malformé rendent `DENIED`. Un refus est la bonne réponse à « je ne peux pas
    vérifier » — c'est l'inverse qui serait une faille.
    """
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith(_BEARER_PREFIX):
        return _BearerVerdict.DENIED

    provider = getattr(request.app.state, "oauth_provider", None)
    if provider is None or not provider.storage_available():
        return _BearerVerdict.DENIED

    from app.oauth_wiring import is_mcp_audience, mcp_resource_url

    expected_audience = mcp_resource_url()
    if expected_audience is None:
        # Pas d'issuer configuré : aucune audience à laquelle comparer, donc
        # rien à accepter. Le flux n'est pas activé.
        return _BearerVerdict.DENIED

    raw = header[len(_BEARER_PREFIX) :].strip()
    try:
        token = await provider.load_access_token(raw)
    except Exception:  # noqa: BLE001 — une panne de stockage refuse, jamais n'ouvre
        logger.exception("Vérification du jeton OAuth impossible — accès refusé")
        return _BearerVerdict.DENIED

    if token is None:
        return _BearerVerdict.DENIED

    # RFC 8707. Un jeton sans audience n'est PAS un jeton « pour tout le
    # monde » : sans elle, rien ne le rattache à cette ressource plutôt qu'à
    # une autre, et c'est précisément ce que la spec interdit d'accepter.
    if not is_mcp_audience(token.resource):
        logger.warning(
            "Jeton OAuth refusé : audience %r, attendue %r",
            token.resource,
            expected_audience,
        )
        return _BearerVerdict.DENIED

    required = set(config.OAUTH_SCOPES)
    if not required.issubset(set(token.scopes or [])):
        return _BearerVerdict.INSUFFICIENT_SCOPE

    return _BearerVerdict.GRANTED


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
        # D244, étape 1 — ON JOURNALISE, ON NE REFUSE PAS ENCORE.
        #
        # Les 43 routes personnelles (DÉRIVÉES du module qui les sert, cf.
        # `app/owner_access.py`) n'ont aujourd'hui que la clé partagée pour
        # barrière, et le dépôt dit lui-même qu'elle part dans le bundle du
        # front. L'étape 3 les refusera ; refuser DÈS MAINTENANT mettrait le
        # terminal hors service jusqu'au déploiement du front, qui n'envoie
        # pas encore l'identifiant.
        #
        # Cette trace est le seul livrable de l'étape 1, et elle a un usage
        # précis : après le déploiement du front, un journal SILENCIEUX est ce
        # qui autorise l'étape 3. Un journal encore bavard dira que le front
        # n'envoie rien — le défaut exact qui avait fait valider à tort
        # l'étape 2 de la clé partagée.
        #
        # **EN TÊTE, AVANT TOUTE SORTIE ANTICIPÉE, et c'est un test qui l'a
        # imposé.** Placée à la fin de `dispatch`, la trace ne s'écrivait pas
        # quand `FINTERMINAL_API_KEY` est absente : le `return` de la ligne
        # « not configured » passe avant. Donc rien n'était journalisé
        # PRÉCISÉMENT dans le cas où tout est ouvert — l'inverse de ce qu'on
        # veut voir.
        if owner_access.est_chemin_personnel(
            request
        ) and not owner_access.requete_authentifiee(request):
            logger.warning(
                "D244 : %s %s servie SANS identifiant propriétaire "
                "(configuré=%s)",
                request.method,
                _chemin_route(request),
                owner_access.configure(),
            )

        configured = self.expected_key is not None
        state = (
            presented_key_state(
                request.headers.get(self.header_name), self.expected_key or ""
            )
            if configured
            else "absente"
        )

        request.state.api_key_configured = configured
        request.state.api_key_valid = state == "valide"
        # Posé dans TOUS les cas, comme les deux au-dessus : une route qui le
        # lit ne doit pas avoir à distinguer « faux » d'« attribut absent ».
        request.state.oauth_authenticated = False

        if not configured or request.method == "OPTIONS":
            return await call_next(request)
        chemin = _chemin_route(request)
        if chemin in EXEMPT_PATHS or _is_oauth_path(chemin):
            return await call_next(request)

        # Seconde preuve, et seulement sur le chemin MCP. La vérification de
        # la clé est ENTIÈREMENT faite au-dessus : on n'arrive ici que parce
        # qu'elle a échoué, et le jeton est vérifié de son côté tout aussi
        # complètement. Deux échecs restent deux échecs.
        if state != "valide" and chemin == MCP_PATH:
            verdict = await verify_bearer(request)
            if verdict == _BearerVerdict.GRANTED:
                request.state.oauth_authenticated = True
                return await call_next(request)
            if verdict == _BearerVerdict.INSUFFICIENT_SCOPE:
                logger.warning("Jeton OAuth refusé : portée insuffisante")
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": "insufficient_scope",
                        "detail": (
                            "Ce jeton n'a pas la portée requise : "
                            f"{' '.join(config.OAUTH_SCOPES)}."
                        ),
                    },
                    headers=_challenge_header(request),
                )

        if state != "valide":
            logger.warning(
                "Clé partagée %s sur %s %s (client=%s) — requête rejetée",
                state,
                request.method,
                chemin,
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
                headers=_challenge_header(request),
            )

        return await call_next(request)


# --- D245 (F61) : un plafond de corps sur les trois routes du flux OAuth -----
#
# Mesuré (`docs/phase0/d245-bornes-authorize.md`) : le plafond de 1 Mo de
# Starlette ne vise que le multipart ; un corps urlencodé de 4 Mo est lu en
# entier, et ces trois routes sont anonymes par nature. Le plus lourd corps
# légitime pèse 1 351 o (`/authorize` en POST, `state` à sa borne de 1 Ko) :
# 16 Ko laissent douze fois cette marge.
OAUTH_BODY_MAX_BYTES = 16 * 1024


class OAuthBodyLimitMiddleware:
    """Refuse en 413 un corps au-delà du plafond, AVANT que la route ne le lise.

    ASGI pur, pas `BaseHTTPMiddleware` : il faut compter les octets au fil de
    `receive`, y compris sans `Content-Length` (envoi par morceaux), et ne
    jamais garder plus que le plafond en mémoire. Le corps accepté est rejoué
    tel quel à la route.
    """

    paths: frozenset[str] = OAUTH_FLOW_PATHS

    def __init__(self, app: ASGIApp, max_bytes: int = OAUTH_BODY_MAX_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["path"] not in self.paths:
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and (
            not declared.isdigit() or int(declared) > self.max_bytes
        ):
            await self._refuse(scope, receive, send)
            return

        chunks: list[bytes] = []
        size = 0
        more = True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                # Le client est parti : rien à servir.
                return
            body = message.get("body", b"")
            size += len(body)
            if size > self.max_bytes:
                await self._refuse(scope, receive, send)
                return
            chunks.append(body)
            more = message.get("more_body", False)

        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {
                    "type": "http.request",
                    "body": b"".join(chunks),
                    "more_body": False,
                }
            return await receive()

        await self.app(scope, replay, send)

    async def _refuse(self, scope, receive, send) -> None:
        # La forme d'erreur d'OAuth (RFC 6749 §5.2), que le client lit au
        # `/token` comme au `/authorize`.
        response = JSONResponse(
            status_code=413,
            content={
                "error": "invalid_request",
                "error_description": f"corps au-delà de {self.max_bytes} octets",
            },
            headers={"Cache-Control": "no-store"},
        )
        await response(scope, receive, send)


# --- D311-2 : un plafond de taille sur l'import du classeur --------------------
#
# Avis GHSA-2c2j-9gv5-cj73 : sous Starlette < 0.47.2, un gros fichier de
# formulaire bloque la boucle. La montée de version ferme l'avis, pas la taille :
# la route lit tout le fichier en mémoire (`await file.read()`) puis pandas le
# décompresse. Mesuré (`docs/phase0/d311-2-poids-import.json`) : le plus lourd
# classeur que l'import accepte — 10 000 lignes (`MAX_IMPORT_ROWS`), toutes les
# colonnes lues, valeurs toutes distinctes — pèse 1,03 Mo ; le portefeuille réel
# (46 lignes) 10 Ko. 5 Mo laissent cinq fois cette marge à un classeur qui porte
# d'autres feuilles que `Transactions`.
IMPORT_PATHS: frozenset[str] = frozenset({"/api/v1/portfolio/import"})
IMPORT_BODY_MAX_BYTES = 5 * 1024 * 1024


class ImportBodyLimitMiddleware(OAuthBodyLimitMiddleware):
    """Même compteur au fil de `receive`, sur la route d'import, refus étiqueté.

    Le corps plat du dépôt (`error`, `detail`), pas la forme OAuth : c'est le
    front qui lit ce refus, comme `import_aborted`.
    """

    paths = IMPORT_PATHS

    def __init__(self, app: ASGIApp, max_bytes: int = IMPORT_BODY_MAX_BYTES) -> None:
        super().__init__(app, max_bytes)

    async def _refuse(self, scope, receive, send) -> None:
        response = JSONResponse(
            status_code=413,
            content={
                "error": "payload_too_large",
                "detail": (
                    f"Fichier au-delà de {self.max_bytes // (1024 * 1024)} Mo : "
                    "l'import ne l'a pas lu."
                ),
                "max_bytes": self.max_bytes,
            },
        )
        await response(scope, receive, send)
