"""L'écran de consentement : la seule porte par laquelle un code est émis.

C'est la PR qui répond à la question que la Phase 0 avait laissée ouverte —
**comment un humain prouve qu'il a le droit**. Les huit autres méthodes du
provider sont du stockage ; celle-ci est une décision, et elle se teste comme
telle.

Ce que ce fichier verrouille, dans l'ordre d'importance :

1. **Aucune preuve, aucun code.** Une clé fausse, absente, ou glissée dans
   l'URL ne produit jamais de redirection porteuse d'un `code`.
2. **La clé ne transite jamais par l'URL** — le formulaire est en POST, et une
   clé passée en query string n'est pas seulement inutile : elle est ignorée.
3. **La clé n'apparaît dans aucun journal**, ni en succès, ni en échec. Les
   logs de Railway sont consultables plus largement que la variable
   d'environnement qui porte la clé.
4. **Le `state` survit à l'écran.** Mesuré dans le SDK : sur le chemin de
   SUCCÈS, `mcp==1.12.4` redirige vers l'URL que le provider rend et n'y
   ajoute rien — il ne propage `state` que sur le chemin d'ERREUR. Le
   propager est donc entièrement notre travail, et un client conforme rejette
   un rappel dont le `state` ne revient pas.

Postgres et schéma isolé, comme `test_oauth_provider.py` : la doctrine du
dépôt est « zéro mock », et un mock de base masquerait exactement ce qu'on
veut voir — qu'une demande consommée ne se retrouve plus.
"""

import asyncio
import logging
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import config
from app.db.database import Base
from app.db.models import OAuthAuthorizationCode, OAuthToken
from app.services.oauth_provider import (
    CONSENT_PATH,
    FinTerminalOAuthProvider,
)
from tests.db_guard import make_engine

SCHEMA = "oauth_consent_test"
CLIENT_ID = "finterminal-connector-de-test"
CLIENT_SECRET = "secret-de-test"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
ISSUER = "https://finterminal-back-production.up.railway.app"
RESOURCE = f"{ISSUER}/mcp"
STATE = "etat-opaque-du-client"
# D245 : `authorize()` refuse un défi que `/token` ne saurait vérifier. Celui-ci
# est le vrai haché S256 d'un vérificateur, pas une chaîne qui en a l'air.
CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

# Longue et distinctive : les tests de non-fuite cherchent cette chaîne dans
# les journaux et dans les URL, et un mot court y produirait des coïncidences.
KEY = "cle-partagee-de-test-XyZ9-jamais-dans-un-log-ni-dans-une-url"


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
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
def provider(monkeypatch: pytest.MonkeyPatch):
    """Un provider sur un schéma vierge, recréé à chaque test."""
    monkeypatch.setattr(config, "OAUTH_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(config, "OAUTH_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setattr(config, "OAUTH_REDIRECT_URIS", [REDIRECT])
    monkeypatch.setattr(config, "API_SHARED_KEY", KEY)
    # D245 : `authorize()` compare `resource` à l'URL MCP, qui en dérive.
    monkeypatch.setattr(config, "OAUTH_ISSUER_URL", ISSUER)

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
    yield FinTerminalOAuthProvider(session_factory=factory)
    run(_teardown())


@pytest.fixture
def client(provider):
    """Application jetable portant le seul routeur de consentement.

    Jetable et pas l'application réelle : reconfigurer le singleton global le
    laisserait modifié pour les fichiers suivants, et le diagnostic accuserait
    l'innocent — le motif s'est déjà produit deux fois dans ce dépôt.
    """
    from app.routes.oauth_consent import router

    app = FastAPI()
    app.include_router(router)
    app.state.oauth_provider = provider
    # `follow_redirects=False` : la redirection est l'objet même du test. La
    # suivre partirait interroger claude.ai depuis la suite de tests.
    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client


def _pending(provider, **overrides) -> str:
    """Ouvre une demande d'autorisation et rend sa référence opaque.

    On passe par `authorize()` plutôt que d'insérer une ligne à la main : c'est
    le seul producteur légitime de demandes, et le test resterait vert si son
    format changeait sous nos pieds.
    """
    from mcp.server.auth.provider import AuthorizationParams

    base = dict(
        state=STATE,
        scopes=["finterminal:read"],
        code_challenge=CHALLENGE,
        redirect_uri=REDIRECT,
        redirect_uri_provided_explicitly=True,
        resource=RESOURCE,
    )
    base.update(overrides)

    async def _go():
        oauth_client = await provider.get_client(CLIENT_ID)
        target = await provider.authorize(
            oauth_client, AuthorizationParams(**base)
        )
        return parse_qs(urlparse(target).query)["request"][0]

    return run(_go())


def _stored_past_the_bounds(provider, **overrides) -> str:
    """Range une demande SANS passer par les bornes de D245.

    Depuis D245, `authorize()` refuse une ressource autre que l'URL MCP : la
    ressource hostile de D247 n'atteint plus l'écran par ce chemin. L'échappement
    de l'écran reste la seconde barrière — une ligne rangée avant le
    déploiement, ou une borne relâchée un jour — et c'est elle que ces tests
    gardent, donc on range la ligne derrière la première.
    """
    import secrets

    from mcp.server.auth.provider import AuthorizationParams

    base = dict(
        state=STATE,
        scopes=["finterminal:read"],
        code_challenge=CHALLENGE,
        redirect_uri=REDIRECT,
        redirect_uri_provided_explicitly=True,
        resource=RESOURCE,
    )
    base.update(overrides)
    reference = secrets.token_urlsafe(32)
    run(provider._store_pending(CLIENT_ID, reference, AuthorizationParams(**base)))
    return reference


def _query_of(location: str) -> dict[str, list[str]]:
    return parse_qs(urlparse(location).query)


# --- Ce que l'écran montre ----------------------------------------------------


def test_the_consent_screen_serves_a_form_that_posts(client, provider):
    """Un formulaire en POST, et rien d'autre : pas de code à l'affichage."""
    response = client.get(CONSENT_PATH, params={"request": _pending(provider)})

    assert response.status_code == 200
    body = response.text.lower()
    assert 'method="post"' in body
    # `type="password"` : la clé ne doit pas s'afficher en clair par-dessus
    # l'épaule de qui que ce soit, ni être proposée à l'autocomplétion.
    assert 'type="password"' in body
    assert "code=" not in body


def test_the_screen_never_echoes_the_key_it_asks_for(client, provider):
    """Le champ est vide à l'affichage. Le pré-remplir le recopierait en HTML."""
    response = client.get(CONSENT_PATH, params={"request": _pending(provider)})

    assert KEY not in response.text


def test_an_unknown_request_reference_never_shows_a_form(client):
    """Une référence inventée n'ouvre rien — pas même le formulaire."""
    response = client.get(CONSENT_PATH, params={"request": "reference-inventee"})

    assert response.status_code == 400
    assert 'method="post"' not in response.text.lower()


def test_an_expired_request_reference_never_shows_a_form(client, provider):
    """Une demande abandonnée puis reprise trop tard ne se rouvre pas."""
    pending = _pending(provider)
    _expire(provider, pending)

    response = client.get(CONSENT_PATH, params={"request": pending})

    assert response.status_code == 400


def test_a_missing_request_reference_is_refused(client):
    response = client.get(CONSENT_PATH)

    assert response.status_code == 400


# --- La preuve, et l'absence de preuve ----------------------------------------


def test_a_wrong_key_never_issues_a_code(client, provider):
    """LE test de sécurité du fichier.

    Ni redirection, ni code : un échec ne doit rien laisser derrière lui que
    l'utilisateur puisse rejouer.
    """
    pending = _pending(provider)

    response = client.post(
        CONSENT_PATH, data={"request": pending, "key": "pas-la-bonne-cle"}
    )

    assert response.status_code == 401
    assert "location" not in response.headers
    assert "code=" not in response.text
    # La demande reste ouverte : c'est un refus, pas une consommation.
    codes, tokens = run(provider.count_rows())
    assert (codes, tokens) == (1, 0)


def test_an_absent_key_never_issues_a_code(client, provider):
    response = client.post(CONSENT_PATH, data={"request": _pending(provider), "key": ""})

    assert response.status_code == 401
    assert "location" not in response.headers


def test_a_key_that_is_a_prefix_of_the_real_one_is_refused(client, provider):
    """`compare_digest` compare la totalité, jamais un préfixe."""
    response = client.post(
        CONSENT_PATH, data={"request": _pending(provider), "key": KEY[:-1]}
    )

    assert response.status_code == 401


def test_the_right_key_redirects_to_the_client_with_a_code(client, provider):
    pending = _pending(provider)

    response = client.post(CONSENT_PATH, data={"request": pending, "key": KEY})

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(REDIRECT)
    assert _query_of(location)["code"][0]


def test_the_state_survives_the_consent_screen(client, provider):
    """Mesuré : sur le succès, le SDK n'ajoute rien à l'URL qu'on lui rend.

    Un client conforme rejette un rappel dont le `state` ne revient pas — c'est
    sa protection contre le CSRF. Le propager est donc notre travail, et rien
    dans le SDK ne le fera à notre place.
    """
    response = client.post(
        CONSENT_PATH, data={"request": _pending(provider), "key": KEY}
    )

    assert _query_of(response.headers["location"])["state"] == [STATE]


def test_a_request_without_state_redirects_without_one(client, provider):
    """`state` est optionnel. Absent, on n'en invente pas."""
    response = client.post(
        CONSENT_PATH,
        data={"request": _pending(provider, state=None), "key": KEY},
    )

    assert "state" not in _query_of(response.headers["location"])


# --- Le code émis -------------------------------------------------------------


def test_the_issued_code_is_not_the_reference_shown_in_the_url(client, provider):
    """La référence a circulé dans une URL ; le code est frappé au consentement.

    Les deux sont des secrets, mais pas de la même nature : la référence est un
    identifiant de demande, que l'historique du navigateur retient et qu'un
    `Referer` peut laisser filer. Le code, lui, est une monnaie échangeable
    contre des jetons. Les confondre laisserait quiconque a vu l'URL de l'écran
    courir après l'utilisateur pour dépenser son code à sa place.
    """
    pending = _pending(provider)

    response = client.post(CONSENT_PATH, data={"request": pending, "key": KEY})

    assert _query_of(response.headers["location"])["code"][0] != pending


def test_the_issued_code_is_redeemable_and_carries_the_pkce_challenge(
    client, provider
):
    """Le code émis doit être celui que le SDK saura relire, PKCE compris."""
    response = client.post(
        CONSENT_PATH, data={"request": _pending(provider), "key": KEY}
    )
    code = _query_of(response.headers["location"])["code"][0]

    async def _reload():
        oauth_client = await provider.get_client(CLIENT_ID)
        return await provider.load_authorization_code(oauth_client, code)

    loaded = run(_reload())
    assert loaded is not None
    assert loaded.code_challenge == CHALLENGE
    # `str(...)` : le SDK type `redirect_uri` en `AnyUrl` pydantic, qui n'est
    # pas égal à la chaîne dont il vient.
    assert str(loaded.redirect_uri) == REDIRECT
    assert loaded.resource == RESOURCE
    assert loaded.scopes == ["finterminal:read"]


def test_a_consent_is_single_use(client, provider):
    """Rejouer la même référence ne frappe pas un second code.

    La demande est consommée à l'émission : rejouée, elle ne se trouve plus,
    sans qu'aucun compteur n'ait à être juste.
    """
    pending = _pending(provider)
    first = client.post(CONSENT_PATH, data={"request": pending, "key": KEY})
    assert first.status_code == 302

    second = client.post(CONSENT_PATH, data={"request": pending, "key": KEY})

    assert second.status_code == 400
    assert "location" not in second.headers


def test_an_expired_request_is_never_granted(client, provider):
    pending = _pending(provider)
    _expire(provider, pending)

    response = client.post(CONSENT_PATH, data={"request": pending, "key": KEY})

    assert response.status_code == 400
    assert "location" not in response.headers


# --- La clé ne passe jamais par l'URL ------------------------------------------


def test_a_key_in_the_query_string_is_never_accepted(client, provider):
    """Une clé glissée dans l'URL ne raccourcit rien : elle est ignorée.

    L'accepter la ferait entrer dans l'historique du navigateur, dans le
    `Referer` de la page suivante et dans les journaux d'accès de Railway —
    trois endroits où elle n'a rien à faire, et dont aucun ne s'efface.
    """
    pending = _pending(provider)

    response = client.get(CONSENT_PATH, params={"request": pending, "key": KEY})

    assert response.status_code == 200
    assert "location" not in response.headers
    assert "code=" not in response.text
    # Rien n'a été consommé : la demande est toujours en attente.
    codes, _ = run(provider.count_rows())
    assert codes == 1


def test_the_redirect_url_never_carries_the_key(client, provider):
    """Ce qui part vers claude.ai porte un code, jamais la preuve qui l'a ouvert."""
    response = client.post(
        CONSENT_PATH, data={"request": _pending(provider), "key": KEY}
    )

    assert KEY not in response.headers["location"]


# --- La clé n'apparaît dans aucun journal --------------------------------------


def test_a_successful_consent_never_logs_the_key(
    client, provider, caplog: pytest.LogCaptureFixture
):
    with caplog.at_level(logging.DEBUG):
        client.post(CONSENT_PATH, data={"request": _pending(provider), "key": KEY})

    assert KEY not in caplog.text


def test_a_refused_consent_never_logs_the_key(
    client, provider, caplog: pytest.LogCaptureFixture
):
    """L'échec est le cas où l'on est tenté de journaliser « ce qu'il a envoyé ».

    C'est précisément là qu'il ne faut pas : une clé presque juste, recopiée
    dans un log, est une clé publiée.
    """
    presented = KEY[:-3] + "zzz"

    with caplog.at_level(logging.DEBUG):
        client.post(
            CONSENT_PATH,
            data={"request": _pending(provider), "key": presented},
        )

    assert KEY not in caplog.text
    assert presented not in caplog.text


def test_a_refusal_is_still_traceable(
    client, provider, caplog: pytest.LogCaptureFixture
):
    """Ne rien journaliser du tout serait l'autre erreur.

    Un refus doit se voir dans les journaux — sans la valeur. « invalide »
    suffit à diagnostiquer un client ; la valeur ne sert qu'à celui qui lit
    les logs sans y avoir droit.
    """
    with caplog.at_level(logging.INFO):
        client.post(
            CONSENT_PATH,
            data={"request": _pending(provider), "key": "pas-la-bonne-cle"},
        )

    assert "invalide" in caplog.text.lower()


# --- L'exemption, et le contrat avec le middleware -----------------------------


def test_the_consent_path_is_exempt_from_the_shared_key_middleware():
    """L'écran est la porte d'entrée d'un navigateur qui n'a aucun en-tête.

    Le contrôler par `SharedKeyMiddleware` exigerait la clé dans un en-tête
    pour atteindre l'écran qui demande la clé dans un formulaire — la porte
    serait fermée par la serrure qu'elle est censée ouvrir.
    """
    from app.mcp_server import OAUTH_FLOW_PATHS

    assert CONSENT_PATH in OAUTH_FLOW_PATHS


def test_the_screen_is_mounted_on_the_real_application():
    """Les tests ci-dessus montent un routeur jetable : ils ne prouvent pas le câblage.

    Sans ce test, l'écran pourrait être parfaitement correct et parfaitement
    injoignable — vert au test, 404 en production.
    """
    from app.main import app as real_app

    mounted = {
        (route.path, method)
        for route in real_app.routes
        for method in getattr(route, "methods", set())
    }
    assert (CONSENT_PATH, "GET") in mounted
    assert (CONSENT_PATH, "POST") in mounted


def test_the_screen_forbids_caching_and_referrer_leaks(client, provider):
    """La référence de demande est dans l'URL : elle ne doit pas voyager.

    `no-store` la tient hors du cache du navigateur et des proxies ;
    `no-referrer` l'empêche de partir dans l'en-tête `Referer` de la page
    suivante, qui est un domaine tiers.
    """
    response = client.get(CONSENT_PATH, params={"request": _pending(provider)})

    assert "no-store" in response.headers["cache-control"]
    assert response.headers["referrer-policy"] == "no-referrer"


# --- Dégradation gracieuse -----------------------------------------------------


def test_without_a_configured_key_the_screen_grants_nothing(
    client, provider, monkeypatch: pytest.MonkeyPatch
):
    """Sans clé configurée, l'écran refuse — il n'auto-approuve JAMAIS.

    C'est la seule dégradation du dépôt qui va vers le refus et non vers le
    laisser-passer. Partout ailleurs, une variable absente désactive une
    fonction ; ici, l'absence de la variable rendrait l'auto-approbation
    indiscernable de la dégradation gracieuse, et ouvrirait l'API à quiconque
    connaît un `client_id` qui n'est pas un secret.
    """
    monkeypatch.setattr(config, "API_SHARED_KEY", None)

    response = client.post(
        CONSENT_PATH, data={"request": _pending(provider), "key": ""}
    )

    assert response.status_code == 503
    assert "location" not in response.headers


def test_without_a_database_the_screen_refuses_instead_of_crashing(
    monkeypatch: pytest.MonkeyPatch,
):
    """`DATABASE_URL` absente : 503, jamais 500, et jamais 302.

    La règle du dépôt est qu'une variable absente désactive une fonction sans
    mettre l'application par terre. Sans elle, la fabrique de sessions vaut
    `None` et l'appeler lèverait un `TypeError` — donc un 500, qui annonce un
    bug là où il n'y a qu'une configuration absente, et que le front retenterait
    trois fois.
    """
    from app.db import database as db_module
    from app.routes.oauth_consent import router

    monkeypatch.setattr(config, "API_SHARED_KEY", KEY)
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)

    app = FastAPI()
    app.include_router(router)
    with TestClient(app, follow_redirects=False) as test_client:
        shown = test_client.get(CONSENT_PATH, params={"request": "peu-importe"})
        granted = test_client.post(
            CONSENT_PATH, data={"request": "peu-importe", "key": KEY}
        )

    assert shown.status_code == 503
    assert granted.status_code == 503
    assert "location" not in granted.headers


# --- Outil de test -------------------------------------------------------------


def _expire(provider, pending: str) -> None:
    """Recule l'expiration d'une demande dans le passé.

    On modifie la ligne plutôt que d'attendre cinq minutes, et on la modifie en
    base plutôt que de figer l'horloge : c'est bien la comparaison de dates du
    provider qu'on veut voir s'exercer.
    """
    from app.services.oauth_provider import _now

    async def _go():
        async with provider._sessions()() as session:
            row = await session.get(OAuthAuthorizationCode, pending)
            row.expires_at = _now() - timedelta(seconds=1)
            await session.commit()

    run(_go())


# --- D247 : ce que la page recopie, et ce qu'elle autorise --------------------
#
# `resource` arrive dans la query string de /authorize, traverse
# `AuthorizationParams` puis la ligne en attente, et ressortait TEL QUEL dans la
# page. MESURÉ le 2026-12-25 avant de corriger, parce que l'exploitabilité
# dépendait d'une question à laquelle il fallait répondre et non supposer :
# pydantic normalise-t-il l'URL ? **Non.** `<`, `>`, `"` et `'` survivent tous
# intacts à `str(params.resource)`.
#
# Ce n'est donc pas un XSS de principe. Et la page vaut la peine : elle porte un
# `<input type="password">` qui reçoit la clé d'accès du terminal — un script
# injecté y lit la frappe.

HOSTILE = 'https://x.test/"><script>alert(1)</script>'


def test_d247_the_resource_is_escaped_in_the_page_that_asks_for_the_key(
    client, provider
):
    """La mesure d'abord : ces caractères arrivent vraiment jusqu'ici."""
    reference = _stored_past_the_bounds(provider, resource=HOSTILE)

    response = client.get(CONSENT_PATH, params={"request": reference})

    assert response.status_code == 200
    assert "<script>alert(1)</script>" not in response.text
    # Échappée, pas supprimée : la valeur doit rester LISIBLE par la personne
    # qui autorise — c'est elle qui décide, et on lui cacherait la ressource.
    assert "&lt;script&gt;" in response.text
    assert "x.test" in response.text


def test_d247_the_hostile_resource_survives_pydantic_untouched(provider):
    """Le test qui justifie le précédent, et qui tombera si pydantic change.

    Si une version future normalise l'URL, l'échappement reste juste — mais la
    raison écrite dans le code deviendrait fausse, et c'est ça qu'on verrouille.
    """
    from mcp.server.auth.provider import AuthorizationParams

    params = AuthorizationParams(
        state=STATE,
        scopes=["finterminal:read"],
        code_challenge="challenge-pkce",
        redirect_uri=REDIRECT,
        redirect_uri_provided_explicitly=True,
        resource=HOSTILE,
    )
    assert '"' in str(params.resource)
    assert "<script>" in str(params.resource)


def test_d247_an_error_page_still_shows_the_resource_escaped(client, provider):
    """Le second chemin : après une clé refusée, la page est REBÂTIE."""
    reference = _stored_past_the_bounds(provider, resource=HOSTILE)

    response = client.post(
        CONSENT_PATH, data={"request": reference, "key": "mauvaise"}
    )

    assert response.status_code == 401
    assert "<script>alert(1)</script>" not in response.text
    assert "&lt;script&gt;" in response.text


def test_d247_the_page_forbids_scripts_and_framing(client, provider):
    """La page PROMET déjà « ni script, ni feuille de style, ni image distante ».

    Une politique de sécurité de contenu ne fait qu'IMPOSER cette promesse, donc
    elle ne coûte rien : il n'y a rien à casser. Et `frame-ancestors` ferme le
    détournement de clic sur le seul écran du terminal qui reçoive une clé.
    """
    response = client.get(CONSENT_PATH, params={"request": _pending(provider)})

    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "script-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "form-action 'self'" in csp
    assert response.headers["x-frame-options"] == "DENY"


def test_d247_every_refusal_page_carries_the_same_headers(client):
    """Un refus est servi par le même `_page` : il ne doit pas être moins gardé."""
    response = client.get(CONSENT_PATH, params={"request": "inconnue"})

    assert response.status_code == 400
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"


def test_d247_the_style_stays_allowed_because_the_page_is_self_contained():
    """`style-src 'unsafe-inline'` est VOULU, et c'est le seul relâchement.

    La feuille de style est en ligne par décision — une ressource externe sur la
    page qui reçoit la clé serait un tiers de plus dans la confidence. Il faut
    donc l'autoriser explicitement, et ce test dit que c'est un choix.
    """
    from app.routes.oauth_consent import _NO_LEAK_HEADERS

    csp = _NO_LEAK_HEADERS["Content-Security-Policy"]
    assert "style-src 'unsafe-inline'" in csp
    assert "unsafe-eval" not in csp
    assert "script-src 'none'" in csp


# --- D247, sans base : `_form` et `_page` sont des fonctions PURES ------------
#
# Les six tests ci-dessus passent par le provider, donc par un Postgres jetable,
# donc ils SAUTENT sur un poste qui n'en a pas — et un test sauté ne prouve
# rien. Ceux-ci couvrent exactement le même correctif sans aucune base : c'est
# le rendu qui est en cause, pas la persistance.


def test_d247_pure_the_resource_cannot_close_the_tag_it_sits_in():
    from app.routes.oauth_consent import _form

    page = _form("ref", ["finterminal:read"], HOSTILE, "")

    assert "<script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_d247_pure_the_pending_reference_cannot_escape_its_attribute():
    """`value="{pending}"` : un guillemet y ouvrirait un attribut à l'attaquant.

    La référence est frappée par le serveur aujourd'hui, donc le cas n'est pas
    atteignable — c'est précisément pourquoi il est verrouillé ici plutôt que
    laissé à la bonne volonté du producteur suivant.
    """
    from app.routes.oauth_consent import _form

    page = _form('x" onfocus="alert(1)', [], None, "")

    assert 'onfocus="alert(1)"' not in page
    assert "&quot;" in page


@pytest.mark.parametrize("portee", ['a"><script>alert(1)</script>', "<b>x</b>"])
def test_d247_pure_the_scopes_are_escaped_too(portee):
    """Trois valeurs étaient interpolées ; l'audit n'en nommait qu'une.

    Corriger la seule ligne citée par le rapport aurait laissé deux portes.
    """
    from app.routes.oauth_consent import _form

    page = _form("ref", [portee], None, "")

    assert "<script>" not in page
    assert "<b>" not in page


def test_d247_pure_the_error_block_stays_markup_on_purpose():
    """`error` est un littéral du CODE, pas une entrée : l'échapper l'afficherait.

    La distinction est le fond du lot : on échappe ce qui vient de l'appelant,
    jamais le balisage qu'on écrit soi-même.
    """
    from app.routes.oauth_consent import _form

    page = _form("ref", [], None, '<p class="err">Clé refusée.</p>')

    assert '<p class="err">Clé refusée.</p>' in page


def test_d247_pure_a_legitimate_resource_is_served_UNCHANGED():
    """L'échappement ne doit rien changer à une ressource normale."""
    from app.routes.oauth_consent import _form

    page = _form("ref", ["finterminal:read"], "https://finterminal.app/mcp", "")

    assert "<dd>https://finterminal.app/mcp</dd>" in page
    assert "&" not in page.split("<dd>https")[1][:40]


def test_d247_pure_every_page_carries_the_csp_and_the_frame_denial():
    from app.routes.oauth_consent import _page

    reponse = _page("<h1>x</h1>", 200)

    csp = reponse.headers["content-security-policy"]
    for directive in ("default-src 'none'", "script-src 'none'",
                     "form-action 'self'", "frame-ancestors 'none'",
                     "base-uri 'none'"):
        assert directive in csp, f"{directive} absente de la CSP"
    assert reponse.headers["x-frame-options"] == "DENY"
    assert reponse.headers["cache-control"] == "no-store"
