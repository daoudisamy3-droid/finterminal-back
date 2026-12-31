"""D311-2 — la montée de FastAPI ne change pas un octet de ce que les routes servent.

FastAPI >= 0.130 écrit par Pydantic toute route au type de retour déclaré dont
la classe de réponse est celle PAR DÉFAUT. Mesuré
(`python -m scripts.measure_d311_2_octets_servis`) : 21 gels sur 770 changent
d'octets (`1e-07` -> `1e-7`), et l'empreinte du journal MCP ne se recalcule
plus. `app/main.py` déclare donc `default_response_class=JSONResponse` ; ces
tests le tiennent.
"""

from __future__ import annotations

import math
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.datastructures import DefaultPlaceholder
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient


def test_aucune_route_de_l_application_ne_garde_la_classe_par_defaut():
    from app.main import app

    routes = [r for r in app.routes if isinstance(r, APIRoute)]
    assert len(routes) > 100
    par_defaut = [r.path for r in routes if isinstance(r.response_class, DefaultPlaceholder)]
    assert par_defaut == []


def _client(**kwargs: Any) -> TestClient:
    app = FastAPI(**kwargs)

    @app.get("/petit")
    async def petit() -> dict[str, Any]:
        return {"x": 1e-07, "grand": 1e16, "société": "Nestlé"}

    @app.get("/nan")
    async def nan() -> dict[str, Any]:
        return {"x": math.nan}

    return TestClient(app, raise_server_exceptions=False)


def test_avec_la_classe_declaree_les_octets_sont_ceux_de_json_dumps():
    r = _client(default_response_class=JSONResponse).get("/petit")

    assert r.content == '{"x":1e-07,"grand":1e+16,"société":"Nestlé"}'.encode("utf-8")


def test_un_nan_sur_une_route_typee_sort_comme_avant_la_montee():
    """Mesuré le 2026-12-31 sous FastAPI 0.115.14 ET 0.133.1 : `{"x":null}`, 200.

    La validation du type de retour le rendait déjà `null` avant la montée :
    rien ne change ici, et ce test le dit pour qu'on ne l'impute pas à D311-2.
    """
    r = _client(default_response_class=JSONResponse).get("/nan")

    assert r.status_code == 200
    assert r.content == b'{"x":null}'


def test_temoin_sans_la_classe_declaree_les_octets_changeraient():
    """Si ce témoin tombe, FastAPI est revenu à `json.dumps` : la garde est à relire."""
    r = _client().get("/petit")
    if r.content == '{"x":1e-07,"grand":1e+16,"société":"Nestlé"}'.encode("utf-8"):
        pytest.skip("FastAPI installée sans l'écriture Pydantic (< 0.130)")
    assert r.content != '{"x":1e-07,"grand":1e+16,"société":"Nestlé"}'.encode("utf-8")
