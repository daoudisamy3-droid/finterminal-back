"""D311-2 — `POST /portfolio/import` refuse en 413 un fichier au-delà de 5 Mo.

Mesure : `docs/phase0/d311-2-poids-import.json`, rejouable par
`python -m scripts.measure_d311_2_poids_import`. Aucun test ici ne demande de
base, et aucun ne touche `transactions` : le refus tombe AVANT la route.
"""

from __future__ import annotations

import json
import pathlib

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.middleware import (
    IMPORT_BODY_MAX_BYTES,
    IMPORT_PATHS,
    ImportBodyLimitMiddleware,
    OAuthBodyLimitMiddleware,
)

ROUTE = "/api/v1/portfolio/import"
MESURE = pathlib.Path(__file__).resolve().parents[1] / "docs" / "phase0" / "d311-2-poids-import.json"


def _limited_app() -> TestClient:
    async def lit(request: Request) -> JSONResponse:
        return JSONResponse({"octets": len(await request.body())})

    app = Starlette(
        routes=[
            Route(ROUTE, lit, methods=["POST"]),
            Route("/api/v1/portfolio/transactions/bulk", lit, methods=["POST"]),
        ]
    )
    app.add_middleware(ImportBodyLimitMiddleware)
    return TestClient(app)


def test_la_route_bornee_est_celle_de_l_import():
    assert IMPORT_PATHS == frozenset({ROUTE})


def test_un_corps_a_la_borne_est_rejoue_entier_a_la_route():
    response = _limited_app().post(ROUTE, content=b"x" * IMPORT_BODY_MAX_BYTES)

    assert response.status_code == 200
    assert response.json() == {"octets": IMPORT_BODY_MAX_BYTES}


def test_un_corps_au_dela_est_refuse_en_413_etiquete_et_plat():
    response = _limited_app().post(ROUTE, content=b"x" * (IMPORT_BODY_MAX_BYTES + 1))

    assert response.status_code == 413
    corps = response.json()
    assert corps["error"] == "payload_too_large"
    assert corps["max_bytes"] == IMPORT_BODY_MAX_BYTES
    assert "5 Mo" in corps["detail"]


def test_un_envoi_par_morceaux_sans_longueur_declaree_est_compte_aussi():
    def morceaux():
        for _ in range(6):
            yield b"x" * (1024 * 1024)

    response = _limited_app().post(ROUTE, content=morceaux())

    assert response.status_code == 413
    assert response.json()["error"] == "payload_too_large"


def test_une_longueur_declaree_illisible_est_refusee():
    response = _limited_app().post(
        ROUTE, content=b"abc", headers={"content-length": "trois"}
    )

    assert response.status_code == 413


def test_les_autres_routes_ne_sont_pas_bornees_par_ce_plafond():
    corps = b"x" * (IMPORT_BODY_MAX_BYTES + 1)
    response = _limited_app().post("/api/v1/portfolio/transactions/bulk", content=corps)

    assert response.status_code == 200


def test_le_plafond_garde_quatre_fois_le_plus_lourd_classeur_mesure():
    """Mesuré : 10 000 lignes (`MAX_IMPORT_ROWS`), toutes colonnes, ~1,03 Mo."""
    mesures = json.loads(MESURE.read_text(encoding="utf-8"))["mesures"]
    plus_lourd = max(m["octets"] for m in mesures)

    assert plus_lourd > 1_000_000
    assert IMPORT_BODY_MAX_BYTES >= 4 * plus_lourd


def test_le_plafond_oauth_reste_le_sien():
    """La sous-classe n'a pas déplacé les chemins ni la borne du parent."""
    assert OAuthBodyLimitMiddleware.paths != ImportBodyLimitMiddleware.paths
    assert ROUTE not in OAuthBodyLimitMiddleware.paths


def test_l_application_monte_le_plafond():
    from app.main import app

    assert any(m.cls is ImportBodyLimitMiddleware for m in app.user_middleware)


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("FINTERMINAL_API_KEY", raising=False)
    from app.main import app

    with TestClient(app) as c:
        yield c


def test_la_vraie_application_refuse_un_classeur_de_6_mo(client):
    fichier = ("gros.xlsx", b"x" * (6 * 1024 * 1024), "application/octet-stream")
    response = client.post(ROUTE, files={"file": fichier})

    assert response.status_code == 413
    assert response.json()["error"] == "payload_too_large"


class _RouteAtteinte(Exception):
    pass


def test_la_vraie_application_laisse_passer_un_petit_classeur(client):
    """Sous le plafond, la route est atteinte : sa dépendance de base est appelée.

    Elle est remplacée par une sentinelle qui lève : aucune session ouverte,
    aucune table lue ni écrite, avec ou sans Postgres (la CI en a un).
    """
    from app.db.database import get_db
    from app.main import app

    async def _sentinelle():
        raise _RouteAtteinte
        yield  # pragma: no cover - fait de la fonction un générateur

    app.dependency_overrides[get_db] = _sentinelle
    try:
        fichier = ("petit.xlsx", b"x" * 1024, "application/octet-stream")
        with pytest.raises(_RouteAtteinte):
            client.post(ROUTE, files={"file": fichier})
    finally:
        app.dependency_overrides.pop(get_db, None)
