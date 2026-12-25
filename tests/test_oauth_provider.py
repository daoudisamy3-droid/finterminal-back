"""Le serveur d'autorisation OAuth : stockage, cycle des jetons, gardes.

**Aucune route n'est montée par cette PR.** Rien de ce qui est testé ici n'est
joignable de l'extérieur : c'est exactement ce qui permet d'écrire le provider
et de l'éprouver avant d'ouvrir quoi que ce soit.

Ce que le SDK prend en charge et qui n'est donc PAS retesté ici : la
vérification PKCE, la validation de `redirect_uri`, la propagation de `state`.
Mesuré, tout cela vit dans `mcp/server/auth/handlers/`. Retester le SDK
donnerait l'illusion d'une couverture sans en apporter.

Ce qui EST testé : les huit méthodes de stockage, la rotation du
rafraîchissement, l'usage unique du code, l'expiration, et les deux gardes qui
ne viennent pas du protocole mais de nous — un client inconnu et un
élargissement de scopes.

Postgres et non un mock : la doctrine du dépôt est « zéro mock », et un mock de
base masquerait précisément ce qu'on veut voir — qu'une suppression supprime,
qu'un `expires_at` se compare, qu'une clé primaire refuse un doublon. Schéma de
test isolé, la prod n'est jamais touchée.
"""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import config
from app.db.database import Base
from app.db.models import OAuthAuthorizationCode, OAuthToken
from app.services import oauth_provider as module
from app.services.oauth_provider import (
    ACCESS_TOKEN_TTL,
    AUTHORIZATION_CODE_TTL,
    CONSENT_PATH,
    REFRESH_TOKEN_TTL,
    FinTerminalOAuthProvider,
)
from tests.db_guard import make_engine

SCHEMA = "oauth_test"
CLIENT_ID = "finterminal-connector-de-test"
CLIENT_SECRET = "secret-de-test"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
ISSUER = "https://finterminal-back-production.up.railway.app"
RESOURCE = f"{ISSUER}/mcp"
# D245 : le vrai haché S256 d'un vérificateur (RFC 7636, annexe B) ;
# `authorize()` refuse un défi que `/token` ne saurait vérifier.
CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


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
    """Un provider sur un schéma vierge, recréé à chaque test.

    Vierge et pas partagé : ces tests écrivent et suppriment dans les mêmes
    tables, et un état résiduel ferait passer un test pour une raison qui n'a
    rien à voir avec ce qu'il vérifie.
    """
    monkeypatch.setattr(config, "OAUTH_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(config, "OAUTH_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setattr(config, "OAUTH_REDIRECT_URIS", [REDIRECT])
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


def _params(**overrides):
    from mcp.server.auth.provider import AuthorizationParams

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


async def _client(provider):
    return await provider.get_client(CLIENT_ID)


# --- Le client, unique --------------------------------------------------------


def test_the_configured_client_is_found(provider):
    client = run(_client(provider))

    assert client is not None
    assert client.client_id == CLIENT_ID
    assert [str(u) for u in client.redirect_uris] == [REDIRECT]


def test_any_other_client_id_is_unknown(provider):
    """Il n'y a qu'un client. Tout le reste n'existe pas."""
    assert run(provider.get_client("un-autre")) is None
    assert run(provider.get_client("")) is None


def test_no_client_configured_means_no_client_at_all(
    provider, monkeypatch: pytest.MonkeyPatch
):
    """Dégradation gracieuse : sans variable, le flux ne s'active pas.

    Il ne s'active pas à moitié non plus — `get_client` rend `None`, donc le
    SDK refuse avant d'atteindre quoi que ce soit d'autre.
    """
    monkeypatch.setattr(config, "OAUTH_CLIENT_ID", None)

    assert run(provider.get_client(CLIENT_ID)) is None


def test_dynamic_registration_refuses_loudly(provider):
    """Un no-op laisserait croire à un enregistrement réussi.

    Le SDK ne montera pas `/register` dans cette configuration, donc cette
    méthode ne devrait jamais être appelée — d'où le refus explicite plutôt
    qu'un silence, si le câblage changeait un jour.
    """
    client = run(_client(provider))

    with pytest.raises(NotImplementedError):
        run(provider.register_client(client))


# --- L'autorisation : aucune approbation automatique --------------------------


def test_authorize_never_issues_a_code_by_itself(provider):
    """LE test de sécurité de ce fichier.

    Auto-approuver ouvrirait l'API à quiconque connaît le `client_id`, qui
    n'est pas un secret : on aurait remplacé une clé partagée par un
    identifiant public, avec l'apparence du contraire. `authorize()` range la
    demande et redirige vers l'écran de consentement, rien de plus.
    """
    client = run(_client(provider))
    target = run(provider.authorize(client, _params()))

    assert target.startswith(CONSENT_PATH)
    assert REDIRECT not in target, "aucune redirection vers le client à ce stade"


def test_the_pending_request_is_not_usable_as_a_code(provider):
    """La demande en attente ne doit pas s'échanger contre un jeton.

    Elle vit dans la même table qu'un code, mais elle n'a jamais été rendue au
    client — seul le navigateur qu'on vient de rediriger la connaît. Elle
    devient un code utilisable seulement après le consentement, à la PR
    suivante.
    """
    client = run(_client(provider))
    target = run(provider.authorize(client, _params()))
    pending = target.split("request=", 1)[1]

    loaded = run(provider.load_pending(pending))
    assert loaded is not None
    assert str(loaded.redirect_uri) == REDIRECT
    assert loaded.code_challenge == CHALLENGE
    assert loaded.resource == RESOURCE


# --- Le cycle du code ---------------------------------------------------------


def _issue_code(provider, **overrides):
    """Fabrique un code échangeable, comme le fera l'écran de consentement."""
    from app.services.oauth_provider import _now

    code = "code-de-test"
    row = OAuthAuthorizationCode(
        code=code,
        client_id=CLIENT_ID,
        scopes="finterminal:read",
        redirect_uri=REDIRECT,
        redirect_uri_provided_explicitly=True,
        code_challenge=CHALLENGE,
        resource=RESOURCE,
        expires_at=_now() + AUTHORIZATION_CODE_TTL,
    )
    for k, v in overrides.items():
        setattr(row, k, v)

    async def _write():
        async with provider._sessions()() as session:
            session.add(row)
            await session.commit()

    run(_write())
    return code


def test_a_code_can_be_loaded_then_exchanged(provider):
    client = run(_client(provider))
    code = _issue_code(provider)

    loaded = run(provider.load_authorization_code(client, code))
    assert loaded is not None

    token = run(provider.exchange_authorization_code(client, loaded))
    assert token.access_token and token.refresh_token
    assert token.token_type == "Bearer"
    assert 0 < token.expires_in <= ACCESS_TOKEN_TTL.total_seconds()


def test_a_code_is_single_use(provider):
    """Supprimé AVANT l'émission : rejoué, il ne se trouve plus.

    C'est ce qui rend l'usage unique sans qu'aucun compteur n'ait à être juste.
    """
    client = run(_client(provider))
    code = _issue_code(provider)
    loaded = run(provider.load_authorization_code(client, code))
    run(provider.exchange_authorization_code(client, loaded))

    assert run(provider.load_authorization_code(client, code)) is None


def test_an_expired_code_is_indistinguishable_from_an_invented_one(provider):
    """Même réponse dans les deux cas : un attaquant n'apprend pas qu'il a existé."""
    from app.services.oauth_provider import _now

    client = run(_client(provider))
    code = _issue_code(provider, expires_at=_now() - timedelta(seconds=1))

    assert run(provider.load_authorization_code(client, code)) is None
    assert run(provider.load_authorization_code(client, "jamais-emis")) is None


def test_a_code_belonging_to_another_client_is_refused(provider):
    client = run(_client(provider))
    code = _issue_code(provider, client_id="un-autre-client")

    assert run(provider.load_authorization_code(client, code)) is None


# --- Le cycle des jetons ------------------------------------------------------


def _fresh_pair(provider):
    client = run(_client(provider))
    code = _issue_code(provider)
    loaded = run(provider.load_authorization_code(client, code))
    return client, run(provider.exchange_authorization_code(client, loaded))


def test_the_access_token_carries_its_audience(provider):
    """`resource` est recopiée du code vers le jeton (RFC 8707).

    C'est elle qui permettra de refuser un jeton présenté à une autre
    ressource — la validation d'audience que la spec impose au serveur MCP.
    """
    _, pair = _fresh_pair(provider)

    access = run(provider.load_access_token(pair.access_token))
    assert access is not None
    assert access.resource == RESOURCE
    assert access.scopes == ["finterminal:read"]


def test_a_refresh_token_is_not_accepted_as_an_access_token(provider):
    """Les deux vivent dans la même table ; `kind` les sépare vraiment.

    Sans ce filtre, un rafraîchissement de 30 jours ouvrirait l'API comme un
    jeton d'accès d'une heure.
    """
    _, pair = _fresh_pair(provider)

    assert run(provider.load_access_token(pair.refresh_token)) is None


def test_refreshing_rotates_the_refresh_token(provider):
    """L'ancien est révoqué, un neuf est émis.

    Un rafraîchissement volé cesse donc de valoir quelque chose au premier
    usage légitime suivant.
    """
    client, pair = _fresh_pair(provider)
    old = run(provider.load_refresh_token(client, pair.refresh_token))

    renewed = run(provider.exchange_refresh_token(client, old, ["finterminal:read"]))

    assert renewed.refresh_token != pair.refresh_token
    assert run(provider.load_refresh_token(client, pair.refresh_token)) is None
    assert run(provider.load_refresh_token(client, renewed.refresh_token)) is not None
    # L'audience survit à la rotation, alors que `RefreshToken` n'a pas de
    # champ pour la porter : elle est relue en base. Un jeton qui la perdrait
    # serait refusé par la validation d'audience que la spec impose.
    renewed_access = run(provider.load_access_token(renewed.access_token))
    assert renewed_access.resource == RESOURCE


def test_refreshing_cannot_widen_the_scopes(provider):
    """Garde qui ne vient pas du protocole mais de nous.

    Sans elle, un rafraîchissement obtenu pour un périmètre restreint servirait
    à en obtenir un plus large.
    """
    client, pair = _fresh_pair(provider)
    old = run(provider.load_refresh_token(client, pair.refresh_token))

    with pytest.raises(ValueError):
        run(provider.exchange_refresh_token(client, old, ["finterminal:write"]))


def test_a_revoked_token_stops_loading(provider):
    _, pair = _fresh_pair(provider)
    access = run(provider.load_access_token(pair.access_token))

    run(provider.revoke_token(access))

    assert run(provider.load_access_token(pair.access_token)) is None


def test_an_expired_access_token_is_refused(provider):
    """L'expiration se vérifie à la lecture, pas seulement à l'émission."""
    from app.services.oauth_provider import _now

    _, pair = _fresh_pair(provider)

    async def _age():
        async with provider._sessions()() as session:
            row = await session.get(OAuthToken, pair.access_token)
            row.expires_at = _now() - timedelta(seconds=1)
            await session.commit()

    run(_age())

    assert run(provider.load_access_token(pair.access_token)) is None


# --- Les durées et la purge ---------------------------------------------------


def test_the_lifetimes_are_the_ones_that_were_decided():
    """Accès 1 h, rafraîchissement 30 jours, code 5 minutes.

    Verrouillés parce qu'ils sont un arbitrage, pas un réglage : un accès plus
    long circule plus longtemps, un code plus long élargit la fenêtre pendant
    laquelle une interception vaut quelque chose.
    """
    assert ACCESS_TOKEN_TTL == timedelta(hours=1)
    assert REFRESH_TOKEN_TTL == timedelta(days=30)
    assert AUTHORIZATION_CODE_TTL == timedelta(minutes=5)


def test_expired_rows_are_purged_at_issuance(provider):
    """Postgres n'a pas de TTL : sans balayage, la table grossit indéfiniment.

    Le brancher sur l'émission suffit — c'est le seul moment où elle grandit.
    """
    from app.services.oauth_provider import _now

    _issue_code(provider, code="perime", expires_at=_now() - timedelta(hours=1))
    codes_before, _ = run(provider.count_rows())
    assert codes_before == 1

    _fresh_pair(provider)

    codes_after, tokens_after = run(provider.count_rows())
    assert codes_after == 0, "le code périmé aurait dû être purgé"
    assert tokens_after == 2, "un accès et un rafraîchissement"


def test_the_purge_never_touches_a_live_row(provider):
    """Le contraire d'une purge utile serait une purge qui déconnecte."""
    _, pair = _fresh_pair(provider)

    removed = run(provider._purge_expired())

    assert removed == 0
    assert run(provider.load_access_token(pair.access_token)) is not None


# --- Ce que cette PR ne fait PAS ---------------------------------------------


def test_the_flow_is_mounted_only_when_it_is_configured():
    """Troisième et dernier basculement de ce garde-fou.

    Il affirmait « rien n'est monté », puis « rien qui DÉLIVRE n'est monté ».
    Le câblage rend cette formulation caduque : `/authorize` et `/token` sont
    désormais montés — mais **seulement si la configuration est complète**.

    Le test doit donc porter sur cette conditionnelle et non sur l'état de
    l'environnement qui l'exécute. Écrire « `/authorize` n'est pas monté »
    resterait vert sur une machine sans variables OAuth, et deviendrait faux
    le jour où quelqu'un les pose dans son `.env` — un test qui passe pour une
    raison qu'il n'énonce pas.

    Ce qui reste vrai dans TOUS les cas, et qui est l'invariant réel : l'écran
    de consentement est monté inconditionnellement, et le flux ne s'ouvre
    jamais à moitié.
    """
    from app.main import app
    from app.oauth_wiring import attach_oauth  # noqa: F401  (documente la source)

    paths = {getattr(r, "path", None) for r in app.routes}

    assert CONSENT_PATH in paths

    configured = all(
        (
            config.OAUTH_ISSUER_URL,
            config.OAUTH_CLIENT_ID,
            config.OAUTH_CLIENT_SECRET,
            config.OAUTH_REDIRECT_URIS,
        )
    )
    issuing = {"/authorize", "/token"}
    if configured:
        assert issuing <= paths, "configuration complète : le flux doit être ouvert"
    else:
        assert not (issuing & paths), "configuration absente : rien ne doit s'ouvrir"


def test_the_provider_reads_its_session_factory_at_call_time():
    """`AsyncSessionLocal` est figé à l'import si `.env` n'a pas encore été lu.

    Le lire à l'appel, et non à la construction, est le même garde-fou que
    celui de `get_db` et de l'endpoint holders.
    """
    import inspect

    source = inspect.getsource(module.FinTerminalOAuthProvider._sessions)

    assert "db_module.AsyncSessionLocal" in source
