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
RESOURCE = "https://finterminal-back-production.up.railway.app/mcp"
STATE = "etat-opaque-du-client"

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
        code_challenge="challenge-pkce",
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
    assert loaded.code_challenge == "challenge-pkce"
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
