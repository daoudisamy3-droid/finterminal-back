"""La porte de découverte OAuth : exemptions et `WWW-Authenticate`.

**Aucun OAuth n'est servi par cette PR.** Elle ouvre la porte que notre propre
garde fermait, et rien de plus. Les chemins exemptés rendent donc un **404
franc** — pas encore de routes derrière — et c'est exactement ce qu'on veut
vérifier : l'exemption fonctionne (sinon ce serait 401), et rien n'est servi
(sinon ce serait 200).

Ce que la mesure de la Phase 0 avait établi, sur les sept chemins que sonde le
client claude.ai :

    /mcp                                             401
    /.well-known/oauth-protected-resource            401
    /.well-known/oauth-protected-resource/mcp        401
    /.well-known/oauth-authorization-server          401
    /register  /authorize  /token                    401
    WWW-Authenticate sur le 401 :                    (aucun)

Deux causes, et aucune n'est OAuth : `SharedKeyMiddleware` rejetait les chemins
de découverte, et notre 401 ne disait pas où chercher. **Un serveur OAuth
complet derrière ce middleware aurait échoué identiquement.**

Le test le plus important du fichier n'est aucun de ceux-là : c'est
`test_the_cli_path_is_untouched`. Cette PR élargit une exemption dans le
contrôle d'accès, et la seule chose qui ne doit surtout pas bouger est le
chemin qui fonctionne déjà.
"""

import pytest
from fastapi.testclient import TestClient

from app import config
from app.mcp_server import (
    MCP_PATH,
    OAUTH_FLOW_PATHS,
    PROTECTED_RESOURCE_METADATA_PATH,
    WELL_KNOWN_PREFIX,
)
from app.middleware import EXEMPT_PATHS, SharedKeyMiddleware

KEY = "cle-de-test-de-la-porte-oauth"
HEADER = "X-FinTerminal-Key"

# Les sept chemins mesurés en production le 2026-08-21, plus la variante par
# ressource de RFC 9728.
DISCOVERY_PATHS = [
    "/.well-known/oauth-protected-resource",
    "/.well-known/oauth-protected-resource/mcp",
    "/.well-known/oauth-authorization-server",
    "/authorize",
    "/token",
]


@pytest.fixture(scope="module")
def guarded():
    """Une application jetable portant le middleware avec une clé configurée.

    Jetable et pas l'application réelle : reconfigurer le singleton global le
    laisserait modifié pour les fichiers suivants, et le diagnostic accuserait
    l'innocent — le motif s'est déjà produit deux fois dans ce dépôt.
    """
    from fastapi import FastAPI

    app = FastAPI()

    @app.get(MCP_PATH)
    @app.post(MCP_PATH)
    async def _mcp() -> dict:
        return {"jsonrpc": "2.0"}

    @app.get("/api/v1/ticker/{symbol}/quote")
    async def _quote(symbol: str) -> dict:
        return {"source": "yfinance", "symbol": symbol}

    app.add_middleware(
        SharedKeyMiddleware, expected_key=KEY, header_name=HEADER
    )
    with TestClient(app) as client:
        yield client


# --- Les exemptions ----------------------------------------------------------


@pytest.mark.parametrize("path", DISCOVERY_PATHS)
def test_the_discovery_paths_are_no_longer_rejected(guarded: TestClient, path: str):
    """404 et non 401 : l'exemption passe, et rien n'est encore servi.

    Les deux moitiés comptent. Un 401 dirait que la porte est toujours fermée ;
    un 200 dirait que cette PR sert déjà de l'OAuth, ce qu'elle ne doit pas.
    """
    response = guarded.get(path)

    assert response.status_code != 401, f"{path} toujours rejeté"
    assert response.status_code == 404, f"{path} sert déjà quelque chose"


def test_the_registration_endpoint_is_not_exempt(guarded: TestClient):
    """`/register` reste sous contrôle, et il n'existera pas.

    C'est l'endpoint le plus risqué du flux — un inconnu y enregistrerait son
    propre client. L'enregistrement dynamique est désactivé, donc le SDK ne le
    montera pas : il disparaît par construction, pas par atténuation.
    L'exempter maintenant préparerait une porte qu'on a décidé de ne pas
    ouvrir.
    """
    assert "/register" not in OAUTH_FLOW_PATHS
    assert guarded.get("/register").status_code == 401


def test_the_well_known_exemption_is_a_prefix_and_only_that(guarded: TestClient):
    """Le seul motif non exact du middleware, et il est étroit.

    RFC 9728 autorise une URL de métadonnées PAR ressource, donc un chemin
    exact en raterait la moitié. Mais le préfixe ne doit couvrir que
    `.well-known` — un motif plus large exempterait des routes réelles.
    """
    assert WELL_KNOWN_PREFIX == "/.well-known/"
    assert guarded.get("/.well-known/n-importe-quoi").status_code == 404
    assert guarded.get("/api/v1/ticker/AAPL/quote").status_code == 401


def test_the_previous_exemptions_are_untouched(guarded: TestClient):
    """`/health` et `/api/v1/health` gardent leur exemption structurelle."""
    assert EXEMPT_PATHS == frozenset({"/health", "/api/v1/health"})


# --- Le défi d'authentification ---------------------------------------------


def test_the_mcp_401_now_carries_a_challenge(guarded: TestClient):
    """RFC 9728 §5.1 : le 401 doit dire OÙ trouver les métadonnées.

    Sans lui, un client conforme ne sait pas quel serveur d'autorisation
    interroger. C'est la seconde des deux causes mesurées.
    """
    response = guarded.post(MCP_PATH, json={})

    assert response.status_code == 401
    challenge = response.headers["WWW-Authenticate"]
    assert challenge.startswith("Bearer ")
    assert 'resource_metadata="' in challenge


def test_the_challenge_points_at_an_absolute_url(guarded: TestClient):
    """Une URL relative n'apprendrait rien à un client distant.

    Elle est construite depuis la requête plutôt que codée en dur : le même
    code sert en local, en test et derrière le domaine de production.
    """
    url = _challenge_url(guarded.post(MCP_PATH, json={}))

    assert "://" in url
    assert url.endswith(PROTECTED_RESOURCE_METADATA_PATH)


def _challenge_url(response) -> str:
    return response.headers["WWW-Authenticate"].split(
        'resource_metadata="', 1
    )[1].rstrip('"')


def _deployed_trusted_hosts() -> str:
    """Lit `--forwarded-allow-ips` dans le Procfile RÉELLEMENT déployé.

    Le test ne réinvente pas la configuration, il la lit — sinon il serait
    vert quoi que contienne le Procfile, et ne prouverait rien de la
    production. C'est aussi ce qui le rend rouge tant que le drapeau est
    absent.
    """
    marker = "--forwarded-allow-ips="
    command = _deployed_web_command()
    if marker not in command:
        return "127.0.0.1"  # le défaut d'uvicorn
    return command.split(marker, 1)[1].split()[0].strip("'\"")


def _deployed_web_command() -> str:
    """La ligne `web:` du Procfile, et elle seule.

    Lire le fichier entier ferait tomber le parseur sur la première mention du
    drapeau — y compris dans un commentaire qui l'explique. Le test aurait
    alors mesuré la documentation au lieu de la commande.
    """
    from pathlib import Path

    procfile = (Path(__file__).resolve().parent.parent / "Procfile").read_text()
    for line in procfile.splitlines():
        if line.strip().startswith("web:"):
            return line
    return ""


def _behind_railway_edge(app):
    """Enveloppe l'app comme uvicorn le fera, avec la config du Procfile.

    `ProxyHeadersMiddleware` est le composant exact qu'uvicorn monte : c'est
    lui qui réécrit `scope["scheme"]` depuis `X-Forwarded-Proto`, et il ne le
    fait que si le client est dans ses hôtes de confiance.
    """
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    return ProxyHeadersMiddleware(app, trusted_hosts=_deployed_trusted_hosts())


def test_the_challenge_is_https_behind_the_railway_edge():
    """LE test que le premier jet n'a pas su faire.

    Railway termine TLS à son bord et transmet en clair au process : sans
    configuration, `request.url.scheme` vaut `http`, et le défi sortait en
    production avec une URL `http://`. La spec MCP est explicite — « All
    authorization server endpoints **MUST** be served over HTTPS » — donc un
    client conforme aurait refusé cette URL.

    L'assertion précédente vérifiait `url.startswith("http")`, **vrai pour
    `http://` comme pour `https://`** : elle ne pouvait pas distinguer la
    bonne réponse de la mauvaise. C'est la classe de défaut que ce test
    corrige, autant que le schéma lui-même.

    La configuration est LUE dans le Procfile, pas réécrite ici : sans le
    drapeau, ce test est rouge.
    """
    from fastapi import FastAPI

    app = FastAPI()

    @app.post(MCP_PATH)
    async def _mcp() -> dict:
        return {"jsonrpc": "2.0"}

    app.add_middleware(SharedKeyMiddleware, expected_key=KEY, header_name=HEADER)

    with TestClient(_behind_railway_edge(app), base_url="http://testserver") as client:
        response = client.post(
            MCP_PATH, json={}, headers={"X-Forwarded-Proto": "https"}
        )

    assert response.status_code == 401
    url = _challenge_url(response)
    assert url.startswith("https://"), f"schéma non sécurisé : {url}"
    assert not url.startswith("http://"), f"schéma non sécurisé : {url}"


def test_the_procfile_trusts_the_platform_proxy():
    """Le correctif vit dans un fichier de configuration, donc il se teste ici.

    Sans ce test, le drapeau disparaîtrait à la première édition du Procfile
    et le défi repasserait silencieusement en `http://` — invisible tant que
    personne ne suit le lien, exactement comme la première fois.

    Il lit la ligne `web:` et pas le fichier : le premier jet lisait tout, et
    tombait sur la mention du drapeau dans le commentaire qui l'explique. Il
    mesurait la documentation au lieu de la commande — un vert qui ne prouvait
    rien.

    `--forwarded-allow-ips` et non un correctif local dans `_challenge_header` :
    le défaut n'est pas dans la construction de l'URL, c'est la vue que le
    PROCESS a de son propre schéma. Le corriger à un endroit laisserait faux
    tous les autres lecteurs de `request.url` — et `request.client.host`, que
    le journal de ce middleware utilise, resterait l'IP du bord Railway au lieu
    de celle de l'appelant.
    """
    assert "--forwarded-allow-ips" in _deployed_web_command()
    assert _deployed_trusted_hosts() == "*"


def test_the_scheme_is_never_hardcoded():
    """En local, sans bord, le défi doit rester `http://`.

    Forcer `https` en dur ferait mentir le défi en développement et masquerait
    la prochaine régression de configuration.
    """
    from fastapi import FastAPI

    app = FastAPI()

    @app.post(MCP_PATH)
    async def _mcp() -> dict:
        return {"jsonrpc": "2.0"}

    app.add_middleware(SharedKeyMiddleware, expected_key=KEY, header_name=HEADER)

    with TestClient(app) as client:
        url = _challenge_url(client.post(MCP_PATH, json={}))

    assert url.startswith("http://")


def test_the_challenge_points_where_the_route_will_actually_be(guarded: TestClient):
    """Le chemin annoncé et le chemin monté viennent de la MÊME constante.

    Un `WWW-Authenticate` qui pointerait à côté enverrait le client chercher au
    mauvais endroit, et l'erreur resterait invisible tant que personne ne suit
    le lien. Le lien, ici, est vérifié : le chemin annoncé est bien celui que
    le middleware laisse passer.
    """
    challenge = guarded.post(MCP_PATH, json={}).headers["WWW-Authenticate"]

    assert PROTECTED_RESOURCE_METADATA_PATH in challenge
    assert PROTECTED_RESOURCE_METADATA_PATH.startswith(WELL_KNOWN_PREFIX)
    assert guarded.get(PROTECTED_RESOURCE_METADATA_PATH).status_code != 401


def test_the_rest_api_401_does_not_advertise_oauth(guarded: TestClient):
    """Le défi est émis sur le SEUL chemin MCP, pas sur toute l'API.

    Le poser sur `/api/v1/...` annoncerait un flux OAuth pour des endpoints
    REST qui ne sont pas des ressources MCP : un client conforme partirait
    négocier un jeton pour une ressource qui n'en attend aucun.
    """
    response = guarded.get("/api/v1/ticker/AAPL/quote")

    assert response.status_code == 401
    assert "WWW-Authenticate" not in response.headers


# --- La non-régression qui compte le plus ------------------------------------


def test_the_cli_path_is_untouched(guarded: TestClient):
    """LE test de cette PR. Le CLI est la voie de secours : il ne bouge pas.

    Cette PR élargit une exemption dans le contrôle d'accès. La seule chose
    qui ne doit surtout pas changer est le chemin qui fonctionne déjà.
    """
    with_key = guarded.post(MCP_PATH, headers={HEADER: KEY}, json={})

    assert with_key.status_code == 200
    assert "WWW-Authenticate" not in with_key.headers


def test_a_wrong_key_is_still_rejected_on_the_mcp_path(guarded: TestClient):
    """L'exemption ne doit pas déborder sur `/mcp` lui-même."""
    response = guarded.post(MCP_PATH, headers={HEADER: "faux"}, json={})

    assert response.status_code == 401
    assert response.json()["error"] == "unauthorized"


def test_no_key_configured_still_disables_everything():
    """Dégradation gracieuse inchangée, et pas de défi émis pour rien."""
    from fastapi import FastAPI

    app = FastAPI()

    @app.post(MCP_PATH)
    async def _mcp() -> dict:
        return {"ok": True}

    app.add_middleware(
        SharedKeyMiddleware, expected_key=None, header_name=HEADER
    )
    with TestClient(app) as client:
        response = client.post(MCP_PATH, json={})

    assert response.status_code == 200
    assert "WWW-Authenticate" not in response.headers


def test_the_real_app_serves_the_mcp_tools_behind_the_key():
    """Bout en bout sur l'application RÉELLE : les 40 outils répondent encore.

    Les tests ci-dessus tournent sur une application jetable pour ne pas
    laisser d'état derrière eux. Celui-ci vérifie que le vrai montage n'a pas
    bougé — sans clé configurée en local, le middleware est inerte, donc c'est
    le chemin MCP lui-même qui est éprouvé.
    """
    import app.routes.health as health_module
    from app.main import app

    original = health_module.engine
    health_module.engine = None
    try:
        with TestClient(app) as client:
            response = client.post(
                MCP_PATH,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "tests", "version": "0"},
                    },
                },
            )
    finally:
        health_module.engine = original

    assert response.status_code == 200
    assert "protocolVersion" in response.json()["result"]


def test_the_shared_key_is_never_echoed_in_the_challenge(guarded: TestClient):
    """Le défi est public : il ne doit rien apprendre sur la clé."""
    body_and_headers = guarded.post(MCP_PATH, json={})

    assert KEY not in body_and_headers.text
    assert KEY not in str(dict(body_and_headers.headers))


def test_the_oauth_client_is_configured_but_not_wired_yet():
    """Le compteur de la PR précédente a fait son travail, et il est déplacé.

    Il affirmait qu'aucune variable OAuth n'existait — vrai tant que seule la
    porte était ouverte. La PR du provider les introduit, et ce test bascule
    délibérément plutôt que d'être supprimé : ce qu'il garde, c'est qu'elles
    ne SERVENT encore à rien.

    Second basculement, avec l'écran de consentement : « aucune route du flux »
    devient « aucune route qui DÉLIVRE ».

    Troisième et dernier, avec le câblage : les routes existent maintenant, et
    l'affirmation qui survit à toutes les configurations est l'**exemption** —
    tout chemin du flux doit rester joignable sans en-tête partagé, monté ou
    non. C'est elle que ce fichier a toujours eu pour objet, et elle ne dépend
    d'aucune variable d'environnement.

    Ce qui est monté ou pas selon la configuration est vérifié ailleurs, là où
    la configuration peut être forcée : `test_oauth_wiring.py`.
    """
    from app.middleware import _is_oauth_path

    assert hasattr(config, "OAUTH_CLIENT_ID")
    assert hasattr(config, "OAUTH_CLIENT_SECRET")
    assert hasattr(config, "OAUTH_ISSUER_URL")
    assert config.OAUTH_SCOPES == ["finterminal:read"]

    for path in DISCOVERY_PATHS + ["/authorize/consent"]:
        assert _is_oauth_path(path), f"{path} doit rester exempté"
