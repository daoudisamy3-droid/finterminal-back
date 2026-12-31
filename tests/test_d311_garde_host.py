"""D311-1 — les gardes décident sur le chemin ROUTÉ, jamais sur l'en-tête `Host`.

Mesuré par R141 (`docs/phase0/analyse-statique.md`, avis Starlette
GHSA-86qp-5c8j-p5mr), hors réseau, clé factice : `request.url` est RECONSTRUITE
depuis `Host`, donc `Host: api.example/health?` fait lire `/health` à
`request.url.path` alors que Starlette route `/api/v1/protege`. La garde de la
clé croyait voir un chemin exempté : **401 avec un `Host` normal, 200 avec
celui-là.** La même lecture effaçait la trace D244 des routes personnelles.

Décision de Daoudi, ticket `#1551` (2026-12-31) : les gardes de
`app/middleware.py` et `app/owner_access.py` lisent `scope["path"]`, et un test
rejoue le cas 401 → 200 en exigeant 401. Aucun essai sur la production.

Le `Host` est choisi en appelant l'ASGI à la main : `TestClient` le recalcule
depuis l'URL et ne laisse pas passer une valeur malformée.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI
from starlette.requests import Request

from app import owner_access
from app.middleware import SharedKeyMiddleware

CLE = "cle-factice-d311"
EN_TETE = "X-FinTerminal-Key"
CHEMIN_PROTEGE = "/api/v1/protege"

#: Un `Host` sain, puis un par porte que la garde ouvre sur un CHEMIN : les
#: deux exemptions, le préfixe `.well-known` du flux OAuth, et `/mcp`, seul
#: chemin où un jeton Bearer est examiné.
HOSTS_PIEGES = (
    "api.example/health?",
    "api.example/api/v1/health?",
    "api.example/.well-known/oauth-protected-resource?",
    "api.example/mcp?",
)


def _scope(chemin: str, host: str, en_tetes: list[tuple[bytes, bytes]] = ()) -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": chemin,
        "raw_path": chemin.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", host.encode()), *en_tetes],
        "client": ("192.0.2.1", 1234),
        "server": ("x", 443),
    }


def _statut(app, scope: dict) -> int:
    statut: dict[str, int] = {}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            statut["code"] = message["status"]

    asyncio.run(app(scope, receive, send))
    return statut["code"]


def _app_protegee() -> FastAPI:
    app = FastAPI()

    @app.get(CHEMIN_PROTEGE)
    async def protege() -> dict:
        return {"ok": True}

    app.add_middleware(SharedKeyMiddleware, expected_key=CLE, header_name=EN_TETE)
    return app


def test_d311_temoin_un_host_normal_sort_en_401() -> None:
    assert _statut(_app_protegee(), _scope(CHEMIN_PROTEGE, "api.example")) == 401


def test_d311_temoin_la_bonne_cle_passe_quel_que_soit_le_host() -> None:
    scope = _scope(CHEMIN_PROTEGE, "api.example/health?", [(EN_TETE.lower().encode(), CLE.encode())])

    assert _statut(_app_protegee(), scope) == 200


@pytest.mark.parametrize("host", HOSTS_PIEGES)
def test_d311_un_host_piege_ne_fait_PAS_passer_la_garde_de_la_cle(host: str) -> None:
    """Le cas de R141 : 200 avant le correctif, 401 exigé."""
    assert _statut(_app_protegee(), _scope(CHEMIN_PROTEGE, host)) == 401


@pytest.mark.parametrize("host", HOSTS_PIEGES)
def test_d311_un_host_piege_n_efface_PAS_la_trace_D244(host: str) -> None:
    """La route personnelle reste reconnue comme telle : la trace de l'étape 1
    s'écrit, et le refus de l'étape 3 tombera sur elle."""
    from app.main import app

    requete = Request(_scope("/api/v1/portfolio/summary", host))
    requete.scope["app"] = app

    assert owner_access.est_chemin_personnel(requete) is True


def test_d311_temoin_une_route_publique_reste_publique_quel_que_soit_le_host() -> None:
    from app.main import app

    requete = Request(_scope("/api/v1/ticker/RIO/quote", "api.example/api/v1/portfolio/summary?"))
    requete.scope["app"] = app

    assert owner_access.est_chemin_personnel(requete) is False
