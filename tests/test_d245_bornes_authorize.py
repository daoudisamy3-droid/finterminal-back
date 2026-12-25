"""D245 (F61) — `/authorize` borne ce qu'il range, et les routes OAuth leur corps.

Mesures : `docs/phase0/d245-bornes-authorize.md`, rejouables par
`python -m scripts.measure_d245_bornes_authorize`. Aucun test ici ne demande
de base : les bornes tombent AVANT le stockage, et c'est ce qu'on vérifie.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest
from mcp.server.auth.provider import AuthorizationParams, AuthorizeError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app import config
from app.middleware import OAUTH_BODY_MAX_BYTES, OAuthBodyLimitMiddleware
from app.services.oauth_provider import (
    STATE_MAX_BYTES,
    FinTerminalOAuthProvider,
    _check_bounds,
)

ISSUER = "https://finterminal-back-production.up.railway.app"
RESOURCE = f"{ISSUER}/mcp"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
CLIENT_ID = "finterminal-connector-de-test"
# RFC 7636, annexe B : le vérificateur et son défi S256 publiés.
VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


@pytest.fixture(autouse=True)
def _issuer(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "OAUTH_ISSUER_URL", ISSUER)


def _params(**overrides) -> AuthorizationParams:
    base = dict(
        state="etat-opaque",
        scopes=["finterminal:read"],
        code_challenge=CHALLENGE,
        redirect_uri=REDIRECT,
        redirect_uri_provided_explicitly=True,
        resource=RESOURCE,
    )
    base.update(overrides)
    return AuthorizationParams(**base)


def _refused(**overrides) -> AuthorizeError:
    with pytest.raises(AuthorizeError) as caught:
        _check_bounds(_params(**overrides))
    assert caught.value.error == "invalid_request"
    return caught.value


# --- Ce qui passe : un flux conforme n'est pas touché ------------------------


def test_le_defi_de_la_rfc_est_bien_le_hache_de_son_verificateur():
    """La constante n'est pas « une chaîne qui en a l'air » : c'est le calcul du SDK."""
    digest = hashlib.sha256(VERIFIER.encode()).digest()
    assert base64.urlsafe_b64encode(digest).decode().rstrip("=") == CHALLENGE


def test_une_demande_conforme_passe():
    _check_bounds(_params())


def test_un_state_absent_passe():
    """`state` est optionnel côté client ; on n'en exige pas un."""
    _check_bounds(_params(state=None))


def test_un_state_a_la_borne_exacte_passe():
    _check_bounds(_params(state="s" * STATE_MAX_BYTES))


# --- Ce qui est refusé ---------------------------------------------------------


def test_un_state_au_dela_de_1_ko_est_refuse():
    _refused(state="s" * (STATE_MAX_BYTES + 1))


def test_la_borne_du_state_se_compte_en_octets_et_non_en_caracteres():
    """513 « é » font 513 caractères mais 1 026 octets : c'est l'octet qu'on range."""
    _refused(state="é" * 513)


@pytest.mark.parametrize(
    "challenge",
    [
        "challenge-pkce",  # l'ancienne valeur des tests : jamais vérifiable
        CHALLENGE + "=",  # remplissage : le SDK compare sans
        CHALLENGE[:-1],  # 42 caractères
        CHALLENGE + "A",  # 44 caractères
        CHALLENGE[:-1] + "+",  # alphabet base64 standard, pas base64url
        "c" * (1024 * 1024),  # le cas mesuré : 1 Mo accepté par le SDK
    ],
    # Des IDENTIFIANTS COURTS, et ce n'est pas cosmétique : pytest écrit le
    # nodeid dans la variable d'environnement `PYTEST_CURRENT_TEST`, et Windows
    # plafonne une variable à 32 767 caractères. Sans `ids`, le défi d'1 Mo
    # fabrique un nodeid d'1 Mo et le test sort en ERROR
    # (`ValueError: the environment variable is longer than 32767 characters`)
    # — sur ce poste seulement, donc la CI Linux reste verte et ne le dit pas.
    ids=[
        "placeholder-14-caracteres",
        "remplissage-base64",
        "42-caracteres",
        "44-caracteres",
        "alphabet-base64-standard",
        "un-megaoctet",
    ],
)
def test_un_defi_que_token_ne_saurait_verifier_est_refuse(challenge):
    _refused(code_challenge=challenge)


@pytest.mark.parametrize(
    "resource",
    [
        None,  # un jeton sans audience est refusé par le middleware
        "https://autre-service.example/mcp",
        f"{RESOURCE}/",  # une barre de trop : le middleware compare à l'égalité
        ISSUER,  # le serveur, pas la ressource MCP
        "https://x.test/" + "r" * (1024 * 1024),  # le cas mesuré : 1 Mo
    ],
    ids=[  # cf. le commentaire ci-dessus : un nodeid d'1 Mo sort en ERROR
        "aucune-audience",
        "autre-service",
        "une-barre-de-trop",
        "l-emetteur-pas-la-ressource",
        "un-megaoctet",
    ],
)
def test_une_ressource_autre_que_l_url_mcp_est_refusee(resource):
    _refused(resource=resource)


def test_sans_issuer_aucune_ressource_n_est_acceptee(monkeypatch):
    """Pas d'URL MCP connue : rien à quoi comparer, donc refus, jamais laisser-passer."""
    monkeypatch.setattr(config, "OAUTH_ISSUER_URL", None)
    _refused()


def test_l_entree_et_la_sortie_comparent_la_meme_audience():
    """`/authorize` et le middleware passent par UNE fonction, pas deux copies."""
    import inspect

    from app import middleware

    assert "is_mcp_audience(token.resource)" in inspect.getsource(middleware.verify_bearer)


# --- À travers le SDK : le refus revient au client, et rien n'est rangé --------


@pytest.fixture
def sdk_client(monkeypatch):
    """Les routes du SDK sur un provider SANS base.

    Si une borne laissait passer, `_store_pending` appellerait une fabrique
    `None` et le SDK rendrait `server_error` : le refus attendu ne peut donc
    venir que des bornes, avant tout stockage.
    """
    from mcp.server.auth.routes import create_auth_routes
    from pydantic import AnyHttpUrl

    monkeypatch.setattr(config, "OAUTH_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(config, "OAUTH_CLIENT_SECRET", "secret-de-test")
    monkeypatch.setattr(config, "OAUTH_REDIRECT_URIS", [REDIRECT])
    provider = FinTerminalOAuthProvider(session_factory=None)
    app = Starlette(
        routes=create_auth_routes(provider=provider, issuer_url=AnyHttpUrl(ISSUER))
    )
    with TestClient(app, follow_redirects=False) as client:
        yield client


def _authorize_query(**overrides) -> dict[str, str]:
    query = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "code_challenge": CHALLENGE,
        "code_challenge_method": "S256",
        "state": "etat",
        "resource": RESOURCE,
    }
    query.update(overrides)
    return query


@pytest.mark.parametrize(
    "overrides",
    [
        {"resource": "https://autre-service.example/mcp"},
        {"code_challenge": "challenge-pkce"},
        {"state": "s" * (STATE_MAX_BYTES + 1)},
    ],
)
def test_le_refus_revient_au_client_par_son_rappel(sdk_client, overrides):
    """RFC 6749 §4.1.2.1 : client et rappel valides, donc l'erreur part en redirection."""
    response = sdk_client.get("/authorize", params=_authorize_query(**overrides))

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(REDIRECT)
    query = parse_qs(urlparse(location).query)
    assert query["error"] == ["invalid_request"]
    assert "code" not in query


# --- Le plafond de corps des trois routes OAuth --------------------------------


def _limited_app() -> TestClient:
    async def lit(request: Request) -> JSONResponse:
        return JSONResponse({"octets": len(await request.body())})

    app = Starlette(
        routes=[
            Route("/token", lit, methods=["POST"]),
            Route("/authorize", lit, methods=["GET", "POST"]),
            Route("/authorize/consent", lit, methods=["POST"]),
            Route("/api/v1/autre", lit, methods=["POST"]),
        ]
    )
    app.add_middleware(OAuthBodyLimitMiddleware)
    return TestClient(app)


@pytest.mark.parametrize("path", ["/token", "/authorize", "/authorize/consent"])
def test_un_corps_a_la_borne_est_rejoue_entier_a_la_route(path):
    response = _limited_app().post(path, content=b"x" * OAUTH_BODY_MAX_BYTES)

    assert response.status_code == 200
    assert response.json() == {"octets": OAUTH_BODY_MAX_BYTES}


@pytest.mark.parametrize("path", ["/token", "/authorize", "/authorize/consent"])
def test_un_corps_au_dela_de_la_borne_est_refuse_en_413(path):
    response = _limited_app().post(path, content=b"x" * (OAUTH_BODY_MAX_BYTES + 1))

    assert response.status_code == 413
    assert response.json()["error"] == "invalid_request"
    assert response.headers["cache-control"] == "no-store"


def test_un_envoi_par_morceaux_sans_longueur_declaree_est_compte_aussi():
    """Sans `Content-Length`, seul le compte au fil de `receive` arrête le corps."""

    def morceaux():
        for _ in range(20):
            yield b"x" * 1024

    response = _limited_app().post("/token", content=morceaux())

    assert response.status_code == 413


def test_les_autres_routes_ne_sont_pas_bornees_par_ce_plafond():
    response = _limited_app().post("/api/v1/autre", content=b"x" * (1024 * 1024))

    assert response.status_code == 200
    assert response.json() == {"octets": 1024 * 1024}


def test_un_get_sans_corps_passe():
    assert _limited_app().get("/authorize").status_code == 200


def test_le_plafond_garde_douze_fois_le_plus_lourd_corps_legitime():
    """Le plus lourd corps légitime mesuré : 1 351 o (`/authorize`, state à 1 Ko)."""
    assert OAUTH_BODY_MAX_BYTES >= 12 * 1351


def test_l_application_monte_le_plafond():
    from app.main import app

    assert any(m.cls is OAuthBodyLimitMiddleware for m in app.user_middleware)


def test_le_rejeu_ne_lit_pas_deux_fois_le_corps():
    """Après le rejeu, `receive` rend la main au client (déconnexion), pas le corps une 2e fois."""
    messages = [
        {"type": "http.request", "body": b"abc", "more_body": False},
        {"type": "http.disconnect"},
    ]
    seen: list[dict] = []

    async def receive():
        return messages.pop(0)

    async def inner(scope, receive_, send):
        seen.append(await receive_())
        seen.append(await receive_())

    async def send(_message):
        pass

    scope = {"type": "http", "path": "/token", "headers": [], "method": "POST"}
    asyncio.run(OAuthBodyLimitMiddleware(inner)(scope, receive, send))

    assert seen[0]["body"] == b"abc"
    assert seen[1]["type"] == "http.disconnect"
