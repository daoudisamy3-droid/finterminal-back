"""Clé partagée d'accès : le contrôle, ses exemptions, et son observabilité.

Le fait qui a ouvert ce chantier, mesuré le 2026-08-20 contre la production :

    curl -s -D - https://finterminal-back-production.up.railway.app/api/v1/portfolio/transactions
    HTTP/1.1 200 OK
    [{"id":1,"date":"2026-03-03","ticker":"CRWD","quantity":0.06466465, …

Aucun en-tête envoyé, portefeuille nominatif servi. `grep` sur `app/` ne
trouvait aucune dépendance d'authentification : l'API était ouverte, mutations
comprises.

Le chantier s'est déployé en trois temps, et l'ordre était une contrainte de
sûreté : le back a d'abord ACCEPTÉ l'en-tête sans l'exiger, le front s'est mis
à l'ENVOYER, puis le back l'a EXIGÉ. Inverser les deux derniers aurait mis
l'application hors service entre deux déploiements.

Ce fichier verrouille l'état final : **401 quand l'en-tête manque ou qu'il est
faux**, et trois cas où rien n'est rejeté — clé non configurée, préflight
`OPTIONS`, chemin exempté.

Le troisième sujet du fichier est l'observabilité de la bascule. Sans clé
configurée, le middleware est inerte ; or de l'extérieur, « clé posée, tout le
monde l'envoie » et « clé jamais posée, contrôle éteint » servent tous deux
200. `/api/v1/health` porte donc deux booléens qui tranchent — et jamais la
valeur de la clé.

Le second sujet du fichier est le CORS. L'ancienne configuration
(`allow_origins=["*"]` + `allow_credentials=True`) passait pour inoffensive au
motif que les navigateurs refusent ce couple. **Mesuré, c'est faux** :

    curl -X OPTIONS -H "Origin: https://evil.example.com" \
         -H "Access-Control-Request-Method: GET" …/api/v1/ticker/AAPL/quote
    access-control-allow-origin: https://evil.example.com
    access-control-allow-credentials: true

Starlette renvoie l'origine DEMANDÉE dès lors qu'il les accepte toutes. Le
préflight validait donc n'importe quelle page web, qui pouvait lire l'API
depuis le navigateur de son visiteur.
"""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.testclient import TestClient

from app.middleware import EXEMPT_PATHS, SharedKeyMiddleware

@pytest.fixture(autouse=True)
def _no_postgres(monkeypatch: pytest.MonkeyPatch):
    """Neutralise le moteur Postgres pour toute la durée du fichier.

    `/api/v1/health` sonde la base, et ces tests-là parlent de contrôle
    d'accès, pas de Postgres. Sans ce garde-fou, le `TestClient` ouvre une
    connexion asyncpg sur SA boucle d'événements puis la referme : la
    connexion survit dans le pool du moteur GLOBAL, attachée à une boucle
    morte, et fait tomber au SETUP les tests de `test_universe_endpoints`
    exécutés plus tard dans le même processus. Mesuré : 38 erreurs, toutes
    en `RuntimeError: Event loop is closed`, et aucune dans ce fichier-ci.

    Un test qui casse un autre fichier est pire qu'un test manquant : le
    diagnostic pointe l'innocent.
    """
    import app.routes.health as health_module

    monkeypatch.setattr(health_module, "engine", None)


KEY = "cle-de-test-suffisamment-longue-pour-etre-realiste"
HEADER = "X-FinTerminal-Key"
ORIGIN_ALLOWED = "https://finterminal-front-production.up.railway.app"
ORIGIN_REJECTED = "https://evil.example.com"


def _app(expected_key: str | None = KEY, cors_origins: list[str] | None = None):
    """Une app minimale montée comme `app/main.py` monte la vraie.

    L'ordre des deux `add_middleware` reproduit celui de `main.py` — c'est
    lui qu'on teste dans `test_a_preflight_is_answered...`, pas seulement le
    contenu de chaque middleware pris isolément.
    """
    app = FastAPI()

    # Le VRAI routeur health : c'est son bloc `access_control` qu'on teste,
    # pas une imitation. Il fonctionne isolé — `engine` vaut None hors prod et
    # les services absents d'`app.state` sont lus par `getattr(..., None)`.
    from app.routes.health import router as health_router

    app.include_router(health_router)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "healthy"}

    @app.get("/api/v1/portfolio/transactions")
    async def transactions() -> list:
        return [{"id": 1, "ticker": "CRWD"}]

    @app.post("/api/v1/portfolio/transactions")
    async def create() -> dict:
        return {"id": 2}

    app.add_middleware(
        SharedKeyMiddleware, expected_key=expected_key, header_name=HEADER
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins if cors_origins is not None else [ORIGIN_ALLOWED],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", HEADER],
    )
    return TestClient(app)


# --- La porte : ce qui passe et ce qui ne passe pas --------------------------


def test_a_request_without_the_header_is_rejected():
    """Le point d'arrivée du chantier.

    Le corps est plat et étiqueté comme les autres erreurs du dépôt
    (`out_of_coverage`, `data_unavailable`) : une machine lit `error`, un
    humain lit `detail`.
    """
    response = _app().get("/api/v1/portfolio/transactions")

    assert response.status_code == 401
    assert response.json()["error"] == "unauthorized"
    assert HEADER in response.json()["detail"]


def test_a_request_with_a_wrong_header_is_rejected():
    response = _app().get(
        "/api/v1/portfolio/transactions", headers={HEADER: "pas-la-bonne"}
    )

    assert response.status_code == 401


def test_a_request_with_the_right_header_is_served():
    response = _app().get("/api/v1/portfolio/transactions", headers={HEADER: KEY})

    assert response.status_code == 200
    assert response.json() == [{"id": 1, "ticker": "CRWD"}]


def test_a_mutation_without_the_header_is_rejected_too():
    """Le point de départ du chantier : les mutations étaient ouvertes.

    `POST`, `PUT` et `DELETE` sur `/transactions` écrivent dans la seule table
    non reconstructible du dépôt, et n'importe qui pouvait les appeler.
    """
    assert _app().post("/api/v1/portfolio/transactions").status_code == 401


def test_the_rejection_never_repeats_the_key_it_received():
    """Le corps de la réponse ne doit rien apprendre sur la clé attendue."""
    presented = "une-cle-qui-ne-doit-pas-etre-renvoyee"
    body = _app().get(
        "/api/v1/portfolio/transactions", headers={HEADER: presented}
    ).text

    assert presented not in body
    assert KEY not in body


def test_the_body_does_not_say_which_of_the_two_failures_it_was():
    """`detail` ne tranche pas entre absente et invalide — le JOURNAL, si.

    Ce n'est pas de la prudence contre un attaquant, qui sait ce qu'il a
    envoyé. C'est que la distinction sert à diagnostiquer un CLIENT, et qu'un
    client se diagnostique depuis les logs du serveur.
    """
    missing = _app().get("/api/v1/portfolio/transactions").json()["detail"]
    wrong = _app().get(
        "/api/v1/portfolio/transactions", headers={HEADER: "faux"}
    ).json()["detail"]

    assert missing == wrong


# --- Ce que le journal doit dire ---------------------------------------------


def test_a_missing_header_is_logged_as_a_warning(caplog: pytest.LogCaptureFixture):
    """WARNING et pas INFO : un appel rejeté doit se voir sans effort.

    C'est la ligne qui dira si un client légitime a été coupé par erreur, et
    elle doit être visible dans les logs Railway sans baisser le niveau
    global de journalisation.
    """
    with caplog.at_level(logging.WARNING, logger="app.middleware"):
        _app().get("/api/v1/portfolio/transactions")

    assert any("absente" in r.getMessage() for r in caplog.records)


def test_a_wrong_header_is_logged_as_invalid_not_as_missing(
    caplog: pytest.LogCaptureFixture,
):
    """Deux diagnostics différents : « client pas à jour » vs « client fautif »."""
    with caplog.at_level(logging.WARNING, logger="app.middleware"):
        _app().get("/api/v1/portfolio/transactions", headers={HEADER: "faux"})

    messages = [r.getMessage() for r in caplog.records]
    assert any("invalide" in m for m in messages)
    assert not any("absente" in m for m in messages)


def test_the_log_never_repeats_the_key_it_received(caplog: pytest.LogCaptureFixture):
    """Les logs Railway se consultent plus largement qu'une variable d'env.

    Recopier la clé reçue dans le journal la sortirait du seul endroit où
    elle est censée vivre — et une clé postée par erreur au mauvais endroit
    est exactement ce qu'on ne veut pas archiver.
    """
    presented = "une-cle-qui-ne-doit-jamais-apparaitre-dans-le-journal"
    with caplog.at_level(logging.WARNING, logger="app.middleware"):
        _app().get("/api/v1/portfolio/transactions", headers={HEADER: presented})

    for record in caplog.records:
        rendered = record.getMessage()
        assert presented not in rendered
        assert KEY not in rendered


def test_a_valid_header_is_not_logged_at_all(caplog: pytest.LogCaptureFixture):
    """Le nominal est silencieux, sinon le signal se noie dans le trafic."""
    with caplog.at_level(logging.WARNING, logger="app.middleware"):
        _app().get("/api/v1/portfolio/transactions", headers={HEADER: KEY})

    assert caplog.records == []


# --- Les trois exemptions ----------------------------------------------------


def test_the_railway_healthcheck_is_never_controlled(caplog: pytest.LogCaptureFixture):
    """Exemption structurelle : Railway ne peut pas joindre d'en-tête.

    Un healthcheck qui échoue fait redémarrer le service en boucle. Sans
    cette exemption, le déploiement qui ferme la porte se saborderait
    lui-même.
    """
    with caplog.at_level(logging.WARNING, logger="app.middleware"):
        response = _app().get("/health")

    assert response.status_code == 200
    assert caplog.records == []
    assert "/health" in EXEMPT_PATHS


def test_the_api_health_endpoint_is_reachable_without_a_key():
    """L'exemption qui rend la bascule vérifiable au lieu d'être un pari.

    Sans clé configurée le middleware est inerte : de l'extérieur, « clé
    posée, tout le monde l'envoie » et « clé jamais posée, contrôle éteint »
    servent tous deux 200. Il faut un endroit joignable sans clé qui tranche.
    """
    response = _app().get("/api/v1/health")

    assert response.status_code == 200
    assert "/api/v1/health" in EXEMPT_PATHS


def test_a_preflight_is_never_controlled(caplog: pytest.LogCaptureFixture):
    """Le préflight est émis par le navigateur, sans en-tête applicatif.

    Le contrôler reviendrait à refuser tout appel navigateur porteur d'un
    en-tête personnalisé — c'est-à-dire précisément ceux que ce middleware
    existe pour reconnaître. Le serpent se mordrait la queue à l'étape 3.
    """
    with caplog.at_level(logging.WARNING, logger="app.middleware"):
        response = _app().options(
            "/api/v1/portfolio/transactions",
            headers={
                "Origin": ORIGIN_ALLOWED,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": HEADER,
            },
        )

    assert response.status_code == 200
    assert caplog.records == []


def test_no_key_configured_disables_the_control_entirely(
    caplog: pytest.LogCaptureFixture,
):
    """Dégradation gracieuse : une variable absente désactive une fonction.

    Elle n'empêche jamais le démarrage, et elle ne doit pas non plus remplir
    le journal d'avertissements sur une fonction que personne n'a activée.
    """
    with caplog.at_level(logging.WARNING, logger="app.middleware"):
        response = _app(expected_key=None).get("/api/v1/portfolio/transactions")

    assert response.status_code == 200
    assert caplog.records == []


# --- Ce que /api/v1/health rend mesurable ------------------------------------


def test_health_says_the_control_is_configured():
    """Le booléen qui distingue « porte fermée » de « contrôle éteint ».

    Sans lui, un déploiement où la variable d'environnement aurait été
    oubliée servirait 200 partout et se lirait comme un succès.
    """
    body = _app().get("/api/v1/health").json()

    assert body["access_control"]["configured"] is True
    assert body["access_control"]["request_authenticated"] is False


def test_health_says_when_the_presented_key_is_valid():
    """Permet de valider une clé sans provoquer un 401 sur un vrai endpoint."""
    body = _app().get("/api/v1/health", headers={HEADER: KEY}).json()

    assert body["access_control"]["request_authenticated"] is True


def test_health_says_when_no_key_is_configured_at_all():
    body = _app(expected_key=None).get("/api/v1/health").json()

    assert body["access_control"]["configured"] is False
    assert body["access_control"]["request_authenticated"] is False


def test_health_never_leaks_the_key_or_any_fragment_of_it():
    """Deux booléens, jamais la valeur — y compris un préfixe ou une longueur.

    C'est la contrepartie de l'exemption : cet endpoint est joignable sans
    clé, donc tout ce qu'il dit est public.
    """
    body = _app().get("/api/v1/health", headers={HEADER: KEY}).text

    assert KEY not in body
    assert KEY[:8] not in body


def test_the_deep_probe_requires_a_valid_key():
    """L'état est public, la sonde ne l'est pas.

    `?deep=true` émet six appels sortants vers nos fournisseurs. Anonyme,
    elle laisserait un inconnu consommer nos quotas.
    """
    assert _app().get("/api/v1/health?deep=true").status_code == 401


def test_the_deep_probe_runs_with_a_valid_key():
    response = _app().get("/api/v1/health?deep=true", headers={HEADER: KEY})

    assert response.status_code == 200
    assert "deep_checks" in response.json()


def test_the_deep_probe_stays_open_when_no_key_is_configured():
    """Dégradation gracieuse jusqu'au bout : sans clé, rien ne se ferme."""
    assert _app(expected_key=None).get("/api/v1/health?deep=true").status_code == 200


# --- CORS --------------------------------------------------------------------


def test_the_allowed_origin_gets_its_cors_header():
    response = _app().get(
        "/api/v1/portfolio/transactions",
        headers={"Origin": ORIGIN_ALLOWED, HEADER: KEY},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN_ALLOWED


def test_an_unknown_origin_gets_no_cors_header():
    """Le défaut mesuré en prod : le préflight validait n'importe quelle origine.

    Sans en-tête `access-control-allow-origin`, le navigateur refuse de
    remettre le corps à la page appelante. La réponse part quand même — CORS
    protège le lecteur, pas le serveur — d'où l'existence de la clé partagée
    à côté.
    """
    response = _app().get(
        "/api/v1/portfolio/transactions",
        headers={"Origin": ORIGIN_REJECTED, HEADER: KEY},
    )

    assert "access-control-allow-origin" not in response.headers


def test_the_preflight_refuses_an_unknown_origin():
    response = _app().options(
        "/api/v1/portfolio/transactions",
        headers={
            "Origin": ORIGIN_REJECTED,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": HEADER,
        },
    )

    assert response.headers.get("access-control-allow-origin") != ORIGIN_REJECTED


def test_the_preflight_announces_the_custom_header():
    """`X-FinTerminal-Key` n'est pas dans la liste blanche CORS du navigateur.

    Sans annonce explicite, le préflight du front échouerait à l'étape 2 et
    l'application tomberait — pour une raison qui s'afficherait comme une
    erreur CORS, à mille lieues de la vraie cause.
    """
    response = _app().options(
        "/api/v1/portfolio/transactions",
        headers={
            "Origin": ORIGIN_ALLOWED,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": HEADER,
        },
    )

    assert response.status_code == 200
    allowed = response.headers.get("access-control-allow-headers", "").lower()
    assert HEADER.lower() in allowed


def test_the_401_still_carries_the_cors_header_for_the_front():
    """La raison d'être de l'ordre des middlewares, vérifiée sur le 401.

    `CORSMiddleware` enveloppe le contrôle de clé. À l'intérieur, ce 401
    sortirait sans en-tête CORS et le navigateur l'afficherait comme une
    erreur CORS — en envoyant chercher la panne au mauvais endroit, sur une
    clé mal recopiée.
    """
    response = _app().get(
        "/api/v1/portfolio/transactions", headers={"Origin": ORIGIN_ALLOWED}
    )

    assert response.status_code == 401
    assert response.headers["access-control-allow-origin"] == ORIGIN_ALLOWED


def test_credentials_are_no_longer_advertised():
    """Le front n'envoie aucun cookie — vérifié, aucun `withCredentials`.

    Les autoriser n'apportait rien et élargissait la surface.
    """
    response = _app().get(
        "/api/v1/portfolio/transactions",
        headers={"Origin": ORIGIN_ALLOWED, HEADER: KEY},
    )

    assert "access-control-allow-credentials" not in response.headers


# --- La vraie application ----------------------------------------------------


def test_the_real_app_wires_both_middlewares_in_the_right_order():
    """L'ordre compte, et il est l'inverse de l'intuition.

    Starlette empile en sens inverse de la déclaration : le dernier ajouté
    est le plus externe. `CORSMiddleware` doit envelopper le contrôle de clé,
    sinon le 401 de l'étape 3 sortirait sans en-tête CORS et un navigateur
    l'afficherait comme une erreur CORS — en envoyant chercher la panne au
    mauvais endroit.
    """
    from app.main import app

    classes = [m.cls for m in app.user_middleware]

    assert CORSMiddleware in classes
    assert SharedKeyMiddleware in classes
    assert classes.index(CORSMiddleware) < classes.index(SharedKeyMiddleware)


def test_the_real_app_no_longer_allows_every_origin():
    from app import config

    assert "*" not in config.CORS_ALLOWED_ORIGINS
    assert ORIGIN_ALLOWED in config.CORS_ALLOWED_ORIGINS


# --- D249 : ce que /api/v1/health sert SANS clé ------------------------------
#
# Arbitré par Daoudi le 2026-12-25, sur la demande F20 de l'audit du
# 2026-12-19. Je m'en étais abstenu la veille parce que cela change ce qu'un
# lecteur ANONYME reçoit, et que sa surveillance pouvait en dépendre ; elle
# n'en dépend pas.
#
# La règle est celle de `?deep`, pas une nouvelle : `configured and not
# authenticated`. Sans clé POSÉE sur le service, tout est servi — c'est la
# dégradation gracieuse de tout ce dépôt, et c'est ce qui laisse un poste de
# développement fonctionner sans rien configurer.


def test_d249_un_anonyme_ne_recoit_que_l_etat_et_les_deux_booleens() -> None:
    body = _app().get("/api/v1/health").json()

    assert body["status"] == "ok"
    assert set(body) == {"status", "access_control", "restricted", "timestamp"}
    assert body["restricted"] == "shared_key_required"


def test_d249_le_bloc_qui_rend_la_fermeture_VERIFIABLE_reste_public() -> None:
    """Le restreindre aurait supprimé le moyen de constater qu'elle est en place.

    C'est tout l'objet de ce bloc, et son docstring le dit : sans clé posée, le
    middleware est inerte, et « clé posée, tout le monde l'envoie » ne se
    distingue pas de « clé jamais posée » — les deux servent 200.
    """
    body = _app().get("/api/v1/health").json()
    bloc = body["access_control"]

    assert bloc["configured"] is True
    assert bloc["request_authenticated"] is False

    # D244 a ajouté deux booléens pour sa propre bascule. L'égalité stricte
    # d'origine les refusait : elle épinglait la LISTE des clés, quand la
    # garantie porte sur leur NATURE — aucune valeur, jamais un fragment. On
    # vérifie donc cela, qui reste vrai quand un chantier légitime en ajoute.
    assert all(isinstance(v, bool) for v in bloc.values()), bloc
    assert not any(isinstance(v, str) for v in bloc.values()), bloc


def test_d249_un_porteur_de_cle_recoit_TOUT() -> None:
    body = _app().get("/api/v1/health", headers={HEADER: KEY}).json()

    for bloc in ("sources", "cache", "db", "freshness", "watchdog"):
        assert bloc in body, f"le bloc {bloc} doit rester servi à un porteur de clé"


def test_d249_SANS_cle_configuree_tout_est_servi() -> None:
    """La dégradation gracieuse, et le poste de développement avec elle.

    Si la restriction s'appliquait aussi quand aucune clé n'est posée, une
    variable d'environnement absente suffirait à aveugler l'exploitant — alors
    que ce dépôt tient qu'une variable absente désactive un contrôle, jamais
    qu'elle met l'application par terre.
    """
    body = _app(expected_key=None).get("/api/v1/health").json()

    assert "freshness" in body
    assert body["access_control"]["configured"] is False
    assert "restricted" not in body


def test_d249_le_refus_de_deep_passe_AVANT_la_restriction() -> None:
    """Un anonyme qui demande la sonde reçoit 401, pas un payload court.

    L'ordre compte : répondre 200 avec un payload restreint à `?deep=true`
    laisserait croire que la sonde a tourné.
    """
    assert _app().get("/api/v1/health?deep=true").status_code == 401


def test_d249_un_anonyme_ne_declenche_AUCUNE_requete_SQL(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """LA mesure du lot, et un meilleur correctif de F20 que le plafond.

    L'audit a mesuré une trentaine de requêtes SQL par appel anonyme, dont
    plusieurs parcours complets d'`universe`. Un anonyme n'en déclenche plus
    aucune — au lieu d'en déclencher trente une fois par minute.
    """
    import contextlib

    import app.routes.health as health_module

    connexions = []

    class _Resultat:
        def scalar(self):
            return None

        def first(self):
            return None

        def fetchall(self):
            return []

        def mappings(self):
            return self

        def all(self):
            return []

        def __iter__(self):
            return iter([])

    class _Conn:
        async def execute(self, *a, **k):
            return _Resultat()

    class _Moteur:
        @contextlib.asynccontextmanager
        async def connect(self):
            connexions.append(1)
            yield _Conn()

    monkeypatch.setattr(health_module, "engine", _Moteur())
    health_module.vider_cache_freshness()

    _app().get("/api/v1/health")
    sans_cle = len(connexions)
    connexions.clear()
    _app().get("/api/v1/health", headers={HEADER: KEY})
    avec_cle = len(connexions)

    assert sans_cle == 0, f"un anonyme a ouvert {sans_cle} connexion(s)"
    assert avec_cle > 0, (
        "le test ne prouverait rien si le porteur de clé n'en ouvrait aucune "
        "non plus : c'est l'ÉCART qu'on mesure"
    )
