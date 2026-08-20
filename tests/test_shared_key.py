"""Clé partagée d'accès, étape 1 : on OBSERVE, on ne rejette pas.

Le fait qui a ouvert ce chantier, mesuré le 2026-08-20 contre la production :

    curl -s -D - https://finterminal-back-production.up.railway.app/api/v1/portfolio/transactions
    HTTP/1.1 200 OK
    [{"id":1,"date":"2026-03-03","ticker":"CRWD","quantity":0.06466465, …

Aucun en-tête envoyé, portefeuille nominatif servi. `grep` sur `app/` ne
trouvait aucune dépendance d'authentification : l'API était ouverte, mutations
comprises.

Ce fichier verrouille l'étape d'OBSERVATION. Le middleware lit l'en-tête,
journalise ce qu'il voit, et **laisse passer dans tous les cas**. Exiger
l'en-tête avant que le front ne l'envoie mettrait l'application hors service
entre deux déploiements ; le rejet en 401 arrive une fois le front à jour.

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


# --- Étape 1 : rien n'est rejeté ---------------------------------------------


def test_a_request_without_the_header_is_still_served():
    """L'invariant de cette étape, et la raison d'être des trois PRs.

    Tant que le front n'envoie pas l'en-tête, rejeter reviendrait à couper
    l'application. Le contrôle observe d'abord.
    """
    response = _app().get("/api/v1/portfolio/transactions")

    assert response.status_code == 200
    assert response.json() == [{"id": 1, "ticker": "CRWD"}]


def test_a_request_with_a_wrong_header_is_still_served():
    response = _app().get(
        "/api/v1/portfolio/transactions", headers={HEADER: "pas-la-bonne"}
    )

    assert response.status_code == 200


def test_a_request_with_the_right_header_is_served_too():
    response = _app().get("/api/v1/portfolio/transactions", headers={HEADER: KEY})

    assert response.status_code == 200


def test_a_mutation_without_the_header_is_still_served_at_this_stage():
    """Dit explicitement ce que l'étape 1 NE protège pas encore.

    Les mutations restent ouvertes jusqu'à l'étape 3. Le noter ici évite de
    lire la suite de tests verte comme une preuve que la porte est fermée.
    """
    assert _app().post("/api/v1/portfolio/transactions").status_code == 200


# --- Ce que le journal doit dire ---------------------------------------------


def test_a_missing_header_is_logged_as_a_warning(caplog: pytest.LogCaptureFixture):
    """WARNING et pas INFO : c'est la seule mesure de QUI appelle l'API.

    Avant de fermer la porte, il faut voir passer les appelants. Cette ligne
    doit être visible dans les logs Railway sans baisser le niveau global.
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


def test_health_is_never_controlled(caplog: pytest.LogCaptureFixture):
    """Exemption structurelle : c'est le healthcheck de Railway.

    Railway ne peut pas y joindre d'en-tête, et un healthcheck qui échoue
    fait redémarrer le service en boucle. À l'étape 3, cette exemption est ce
    qui empêche le déploiement de se saborder lui-même.
    """
    with caplog.at_level(logging.WARNING, logger="app.middleware"):
        response = _app().get("/health")

    assert response.status_code == 200
    assert caplog.records == []
    assert "/health" in EXEMPT_PATHS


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


# --- CORS --------------------------------------------------------------------


def test_the_allowed_origin_gets_its_cors_header():
    response = _app().get(
        "/api/v1/portfolio/transactions", headers={"Origin": ORIGIN_ALLOWED}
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
        "/api/v1/portfolio/transactions", headers={"Origin": ORIGIN_REJECTED}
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


def test_credentials_are_no_longer_advertised():
    """Le front n'envoie aucun cookie — vérifié, aucun `withCredentials`.

    Les autoriser n'apportait rien et élargissait la surface.
    """
    response = _app().get(
        "/api/v1/portfolio/transactions", headers={"Origin": ORIGIN_ALLOWED}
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
