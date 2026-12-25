"""Le câblage : les routes du SDK, et les DEUX mécanismes sur `/mcp`.

Dernière PR du chantier. Elle ouvre réellement le flux — c'est donc celle où
la question n'est plus « est-ce que ça marche » mais « est-ce que ça ne marche
que pour ceux qui ont le droit ».

## Le cœur du fichier : la non-contamination

`/mcp` accepte désormais deux preuves — l'en-tête partagé du CLI **ou** un
jeton Bearer du connecteur web. La Phase 0 le dit sans détour : « deux portes
valent toujours moins qu'une, celle qu'on teste le moins est celle qui cède »,
et « l'échec de l'une ne doit jamais ouvrir l'autre ».

Ce n'est pas une inquiétude abstraite. Les deux preuves sont des chaînes
opaques présentées dans un en-tête, et rien dans leur forme ne les distingue.
Quatre confusions sont donc possibles, et chacune a son test :

1. la clé partagée présentée en `Bearer` — refusée ;
2. un jeton d'accès présenté en `X-FinTerminal-Key` — refusé ;
3. deux preuves fausses — refusé, sans qu'aucune des deux ne « rattrape »
   l'autre ;
4. un jeton valide sur l'API REST — refusé : `/api/v1/*` n'est pas une
   ressource MCP, et le Bearer n'y ouvre rien.

S'y ajoutent les refus que la spec impose et que le SDK **ne fait pas** :
l'audience (RFC 8707) et la portée. Mesuré dans
`mcp/server/auth/middleware/bearer_auth.py`, `BearerAuthBackend` vérifie que
le jeton existe et qu'il n'a pas expiré, **et rien d'autre** — un jeton émis
pour une autre ressource y passerait. La PR du provider avait laissé cette
validation ici, en toutes lettres.

Les jetons de ce fichier sont émis par le **vrai flux** — autorisation,
consentement, échange — jamais insérés à la main. Un jeton fabriqué en base
testerait le stockage, pas le chemin qu'un client emprunte.
"""

import asyncio
import time
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import config
from app.db.database import Base
from app.db.models import OAuthAuthorizationCode, OAuthToken
from app.mcp_server import MCP_PATH
from app.middleware import SharedKeyMiddleware
from app.services.oauth_provider import FinTerminalOAuthProvider
from tests.db_guard import make_engine

SCHEMA = "oauth_wiring_test"
CLIENT_ID = "finterminal-connector-de-test"
CLIENT_SECRET = "secret-de-test"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
ISSUER = "https://finterminal-back-production.up.railway.app"
RESOURCE = f"{ISSUER}{MCP_PATH}"
# D245 : le vrai haché S256 d'un vérificateur (RFC 7636, annexe B) ;
# `authorize()` refuse un défi que `/token` ne saurait vérifier.
CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
KEY = "cle-partagee-de-test-du-cablage"
HEADER = "X-FinTerminal-Key"


def run(coro):
    return asyncio.run(coro)


def _engine():
    """Moteur de test, via le garde-fou PARTAGÉ de `tests/db_guard.py`.

    Ce module faisait auparavant `create_async_engine(app_engine.url)` avec pour
    seule garde `if app_engine is None: raise`. Autrement dit : il refusait
    l'ABSENCE de base et acceptait la PRODUCTION sans broncher, alors qu'il y
    exécute `CREATE SCHEMA` puis `DROP SCHEMA … CASCADE`. Mesuré en Phase 0 —
    trois modules dans ce cas, deux seulement passaient par le garde-fou.

    `make_engine` refuse un hôte de production, et SKIPPE proprement quand
    aucune base jetable n'est disponible. Le skip est le comportement voulu : un
    `raise` annoncerait une régression là où il manque seulement un Postgres.
    """
    return make_engine(SCHEMA)


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch):
    """Une application jetable, câblée comme la vraie, sur un schéma vierge."""
    monkeypatch.setattr(config, "OAUTH_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(config, "OAUTH_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setattr(config, "OAUTH_REDIRECT_URIS", [REDIRECT])
    monkeypatch.setattr(config, "OAUTH_ISSUER_URL", ISSUER)
    monkeypatch.setattr(config, "API_SHARED_KEY", KEY)

    engine = _engine()
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _setup():
        async with engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[OAuthAuthorizationCode.__table__, OAuthToken.__table__],
            )

    async def _teardown():
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await engine.dispose()

    run(_setup())

    from app.oauth_wiring import attach_oauth
    from app.routes.oauth_consent import router as consent_router

    app = FastAPI()

    @app.get(MCP_PATH)
    @app.post(MCP_PATH)
    async def _mcp() -> dict:
        return {"jsonrpc": "2.0", "result": "ok"}

    @app.get("/api/v1/ticker/EOG/profile")
    async def _rest() -> dict:
        return {"source": "fmp", "data": []}

    app.include_router(consent_router)
    provider = FinTerminalOAuthProvider(session_factory=factory)
    app.state.oauth_provider = provider
    attach_oauth(app)
    app.add_middleware(SharedKeyMiddleware, expected_key=KEY, header_name=HEADER)

    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client, provider

    run(_teardown())


def _mint_past_the_bounds(provider, resource: str | None) -> str:
    """Émet un jeton d'audience quelconque SANS passer par `/authorize`.

    Depuis D245, `authorize()` refuse une ressource autre que l'URL MCP : un
    tel jeton ne naît plus par le flux. Le refus du middleware reste la
    seconde barrière (jeton émis avant le déploiement, borne relâchée un
    jour), et c'est elle que ces tests gardent.
    """
    pair = run(
        provider._issue_pair(
            client_id=CLIENT_ID, scopes=list(config.OAUTH_SCOPES), resource=resource
        )
    )
    return pair.access_token


def _mint_access_token(provider, resource: str = RESOURCE) -> str:
    """Émet un jeton par le VRAI flux : autorisation, consentement, échange.

    Fabriquer une ligne en base testerait le stockage ; on veut le chemin
    qu'un client emprunte réellement, celui où l'audience et la portée sont
    recopiées d'un maillon au suivant.
    """
    from urllib.parse import parse_qs, urlparse

    from mcp.server.auth.provider import AuthorizationParams

    async def _go():
        client = await provider.get_client(CLIENT_ID)
        target = await provider.authorize(
            client,
            AuthorizationParams(
                state="etat",
                scopes=list(config.OAUTH_SCOPES),
                code_challenge=CHALLENGE,
                redirect_uri=REDIRECT,
                redirect_uri_provided_explicitly=True,
                resource=resource,
            ),
        )
        pending = parse_qs(urlparse(target).query)["request"][0]
        callback = await provider.grant_consent(pending)
        code = parse_qs(urlparse(callback).query)["code"][0]
        authorization_code = await provider.load_authorization_code(client, code)
        pair = await provider.exchange_authorization_code(client, authorization_code)
        return pair.access_token

    return run(_go())


# --- Ce qui est monté, et ce qui ne l'est pas ---------------------------------


def test_the_sdk_routes_are_mounted(wired):
    """Les trois routes du flux répondent — elles rendaient 404 jusqu'ici."""
    client, _ = wired

    assert client.get("/.well-known/oauth-authorization-server").status_code == 200
    assert client.get("/.well-known/oauth-protected-resource").status_code == 200
    # `/authorize` sans paramètre est une requête invalide, pas une route
    # absente : ce qui compte est qu'elle ne rende plus 404.
    assert client.get("/authorize").status_code != 404
    assert client.post("/token").status_code != 404


def test_dynamic_registration_is_not_mounted(wired):
    """Le plus gros risque du flux, supprimé par construction et non atténué.

    Mesuré dans `create_auth_routes` : `/register` n'est ajouté que si
    l'enregistrement dynamique est activé. L'endpoint où un inconnu
    enregistrerait son propre client n'existe pas.

    On présente une clé VALIDE pour l'affirmer. Sans elle le middleware rend
    401 avant tout routage, ce qui prouverait seulement que le chemin n'est
    pas exempté — pas qu'il est absent. Un contrôle qui peut passer pour la
    mauvaise raison ne contrôle rien.
    """
    client, _ = wired

    assert client.post("/register", headers={HEADER: KEY}).status_code == 404


def test_the_per_resource_metadata_variant_is_served(wired):
    """RFC 9728 autorise une URL de métadonnées PAR ressource, et le client sonde les deux.

    Le SDK ne monte que la racine ; la variante `/mcp` est ajoutée à la main,
    faute de quoi la moitié des sondages du client claude.ai rendrait 404.
    """
    client, _ = wired

    response = client.get(f"/.well-known/oauth-protected-resource{MCP_PATH}")

    assert response.status_code == 200
    assert response.json()["resource"] == RESOURCE


def test_the_authorization_server_metadata_points_at_us(wired):
    client, _ = wired

    body = client.get("/.well-known/oauth-authorization-server").json()

    assert body["issuer"].rstrip("/") == ISSUER
    assert body["authorization_endpoint"] == f"{ISSUER}/authorize"
    assert body["token_endpoint"] == f"{ISSUER}/token"
    # Annoncer un endpoint d'enregistrement qui n'existe pas ferait tenter au
    # client une requête vouée au 404.
    assert body.get("registration_endpoint") is None


def test_the_protected_resource_metadata_names_the_authorization_server(wired):
    client, _ = wired

    body = client.get("/.well-known/oauth-protected-resource").json()

    assert body["resource"] == RESOURCE
    assert [str(u).rstrip("/") for u in body["authorization_servers"]] == [ISSUER]
    assert body["scopes_supported"] == list(config.OAUTH_SCOPES)


def test_without_an_issuer_url_nothing_is_mounted(monkeypatch: pytest.MonkeyPatch):
    """Dégradation gracieuse : sans configuration, l'API est exactement celle d'avant.

    Le flux ne s'active pas à moitié. Monter `/authorize` sans savoir sous
    quelle URL on est joignable produirait des métadonnées fausses, donc un
    connecteur qui échoue au dernier moment plutôt qu'un flux absent.
    """
    monkeypatch.setattr(config, "OAUTH_ISSUER_URL", None)
    monkeypatch.setattr(config, "OAUTH_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(config, "OAUTH_CLIENT_SECRET", CLIENT_SECRET)

    from app.oauth_wiring import attach_oauth

    app = FastAPI()
    mounted = attach_oauth(app)

    assert mounted is False
    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/authorize" not in paths
    assert "/token" not in paths


def test_without_a_client_nothing_is_mounted(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "OAUTH_ISSUER_URL", ISSUER)
    monkeypatch.setattr(config, "OAUTH_CLIENT_ID", None)

    from app.oauth_wiring import attach_oauth

    app = FastAPI()

    assert attach_oauth(app) is False


# --- Les deux mécanismes : chacun ouvre --------------------------------------


def test_the_shared_key_alone_still_opens_mcp(wired):
    """LE test qui ne doit jamais rougir : le CLI fonctionne déjà, et continue.

    Tout ce chantier ajoute une porte. Celle qui existait ne doit pas bouger
    d'un pouce — c'est la voie de secours actée si le connecteur web casse.
    """
    client, _ = wired

    response = client.post(MCP_PATH, headers={HEADER: KEY})

    assert response.status_code == 200


def test_a_valid_bearer_alone_opens_mcp(wired):
    client, provider = wired
    token = _mint_access_token(provider)

    response = client.post(MCP_PATH, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200


def test_neither_proof_is_refused_with_the_challenge(wired):
    client, _ = wired

    response = client.post(MCP_PATH)

    assert response.status_code == 401
    assert "resource_metadata=" in response.headers["www-authenticate"]


# --- Non-contamination : les quatre confusions possibles ----------------------


def test_the_shared_key_presented_as_a_bearer_is_refused(wired):
    """Confusion 1. Les deux preuves sont des chaînes opaques dans un en-tête.

    Rien dans leur forme ne les distingue, et un client mal réglé — ou
    curieux — essaiera. La clé partagée n'est pas un jeton : elle n'existe
    dans aucune table, donc elle n'ouvre rien par cette porte.
    """
    client, _ = wired

    response = client.post(MCP_PATH, headers={"Authorization": f"Bearer {KEY}"})

    assert response.status_code == 401


def test_an_access_token_presented_as_the_shared_key_is_refused(wired):
    """Confusion 2, la symétrique.

    `compare_digest` compare à la clé attendue, et un jeton valide n'est pas
    cette clé. Un jeton reste un jeton par sa porte, et rien de plus.
    """
    client, provider = wired
    token = _mint_access_token(provider)

    response = client.post(MCP_PATH, headers={HEADER: token})

    assert response.status_code == 401


def test_two_wrong_proofs_do_not_rescue_each_other(wired):
    """Confusion 3. Deux échecs ne font pas un succès.

    C'est le risque propre au chaînage : un `if` mal écrit — un `or` sur des
    valeurs plutôt que sur des vérifications — ferait qu'une preuve présente
    mais fausse compte comme « une preuve ».
    """
    client, _ = wired

    response = client.post(
        MCP_PATH,
        headers={HEADER: "pas-la-cle", "Authorization": "Bearer pas-un-jeton"},
    )

    assert response.status_code == 401


def test_a_valid_bearer_does_not_open_the_rest_api(wired):
    """Confusion 4. `/api/v1/*` n'est pas une ressource MCP.

    C'est la raison pour laquelle `WWW-Authenticate` n'est émis que sur
    `/mcp` : annoncer un flux OAuth sur l'API REST enverrait un client
    conforme négocier un jeton pour une ressource qui n'en attend aucun. La
    réciproque doit tenir aussi — le jeton négocié pour `/mcp` n'ouvre que
    `/mcp`.
    """
    client, provider = wired
    token = _mint_access_token(provider)

    response = client.get(
        "/api/v1/ticker/EOG/profile", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401


def test_the_shared_key_still_opens_the_rest_api(wired):
    """Le pendant du précédent : la porte historique n'est pas rétrécie."""
    client, _ = wired

    response = client.get("/api/v1/ticker/EOG/profile", headers={HEADER: KEY})

    assert response.status_code == 200


# --- Ce que la spec impose et que le SDK ne fait pas ---------------------------


def test_a_token_issued_for_another_audience_is_refused(wired):
    """RFC 8707. Mesuré : `BearerAuthBackend` ne regarde PAS `resource`.

    Il vérifie l'existence et l'expiration, et rien d'autre — un jeton émis
    pour une autre ressource y passerait. La PR du provider avait recopié
    l'audience jusque dans le jeton en laissant cette validation ici.
    """
    client, provider = wired
    token = _mint_past_the_bounds(provider, resource="https://autre-service.example/mcp")

    response = client.post(MCP_PATH, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def test_a_token_without_any_audience_is_refused(wired):
    """Un jeton sans audience n'est pas un jeton « pour tout le monde ».

    C'est exactement ce que la spec interdit d'accepter : sans audience, rien
    ne le rattache à cette ressource plutôt qu'à une autre.
    """
    client, provider = wired
    token = _mint_past_the_bounds(provider, resource=None)

    response = client.post(MCP_PATH, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def test_an_expired_token_is_refused(wired):
    client, provider = wired
    token = _mint_access_token(provider)
    _expire(provider, token)

    response = client.post(MCP_PATH, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def test_a_token_lacking_the_scope_is_refused_as_insufficient(wired):
    """403 et non 401 : le jeton est authentique, sa portée ne suffit pas.

    Distinguer les deux n'est pas de la cosmétique — un client conforme
    retente après un 401 (le jeton a pu expirer) et abandonne sur un 403.
    Confondre les deux le ferait boucler sur un refus définitif.
    """
    client, provider = wired
    token = _mint_access_token(provider)
    _strip_scopes(provider, token)

    response = client.post(MCP_PATH, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403


def test_a_refresh_token_is_not_an_access_token(wired):
    """Les deux vivent dans la même table, distingués par `kind`.

    Une lecture qui oublierait le filtre rendrait le rafraîchissement — vie de
    30 jours — utilisable comme jeton d'accès, ce qui annulerait tout
    l'intérêt d'un accès court.
    """
    client, provider = wired

    async def _go():
        oauth_client = await provider.get_client(CLIENT_ID)
        from urllib.parse import parse_qs, urlparse

        from mcp.server.auth.provider import AuthorizationParams

        target = await provider.authorize(
            oauth_client,
            AuthorizationParams(
                state=None,
                scopes=list(config.OAUTH_SCOPES),
                code_challenge=CHALLENGE,
                redirect_uri=REDIRECT,
                redirect_uri_provided_explicitly=True,
                resource=RESOURCE,
            ),
        )
        pending = parse_qs(urlparse(target).query)["request"][0]
        callback = await provider.grant_consent(pending)
        code = parse_qs(urlparse(callback).query)["code"][0]
        authorization_code = await provider.load_authorization_code(oauth_client, code)
        pair = await provider.exchange_authorization_code(
            oauth_client, authorization_code
        )
        return pair.refresh_token

    refresh = run(_go())

    response = client.post(MCP_PATH, headers={"Authorization": f"Bearer {refresh}"})

    assert response.status_code == 401


# --- Le reste du contrôle d'accès n'a pas bougé -------------------------------


def test_the_health_endpoint_stays_reachable_without_any_proof(wired):
    """Deux mécanismes de plus ne doivent rien retirer aux exemptions existantes."""
    client, _ = wired

    assert client.get("/api/v1/health").status_code in (200, 404)


def test_the_bearer_path_is_inert_without_a_provider(monkeypatch: pytest.MonkeyPatch):
    """Sans provider câblé, un Bearer ne peut pas ouvrir : 401, jamais 500.

    C'est l'état de l'API quand les variables OAuth sont absentes — le mode
    par défaut, et celui dans lequel elle tournera si le chantier est un jour
    désactivé.
    """
    monkeypatch.setattr(config, "API_SHARED_KEY", KEY)

    app = FastAPI()

    @app.post(MCP_PATH)
    async def _mcp() -> dict:
        return {"jsonrpc": "2.0"}

    app.add_middleware(SharedKeyMiddleware, expected_key=KEY, header_name=HEADER)

    with TestClient(app) as test_client:
        response = test_client.post(
            MCP_PATH, headers={"Authorization": "Bearer un-jeton-quelconque"}
        )

    assert response.status_code == 401


# --- Outils de test ------------------------------------------------------------


def _expire(provider, token: str) -> None:
    from app.services.oauth_provider import _now

    async def _go():
        async with provider._sessions()() as session:
            row = await session.get(OAuthToken, token)
            row.expires_at = _now() - timedelta(seconds=1)
            await session.commit()

    run(_go())


def _strip_scopes(provider, token: str) -> None:
    async def _go():
        async with provider._sessions()() as session:
            row = await session.get(OAuthToken, token)
            row.scopes = ""
            await session.commit()

    run(_go())


def test_the_clock_used_for_expiry_is_the_real_one():
    """Garde-fou du fichier : `_expire` doit vraiment placer la date au passé.

    Un helper de test qui n'expire rien ferait passer
    `test_an_expired_token_is_refused` pour une raison sans rapport.
    """
    from app.services.oauth_provider import _expired, _now

    assert _expired(_now() - timedelta(seconds=1))
    assert not _expired(_now() + timedelta(seconds=30))
    assert time.time() > 0
