"""D310-1 — compter les appels et les échecs de chaque source, servis dans `/health`.

Phase 0 : `docs/phase0/d310-echecs-sources.md`. Le compteur se pose sur le
transport que httpx a CHOISI (C5 : fournir `transport=` perd le proxy
d'environnement), une ligne par module, et une source jamais appelée sort
`null`, jamais `0`.
"""

import asyncio
import re
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services import source_calls as sc

ROOT = Path(__file__).resolve().parent.parent


def _client(handler, registry, module="fmp") -> httpx.AsyncClient:
    return sc.count_calls(
        httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        module,
        registry=registry,
    )


def _get(client: httpx.AsyncClient, url: str = "https://example.test/x"):
    async def run():
        async with client:
            return await client.get(url)

    return asyncio.run(run())


def test_un_succes_compte_un_appel_et_aucun_echec():
    reg = sc.SourceCalls()
    _get(_client(lambda r: httpx.Response(200), reg))
    ligne = reg.snapshot()["counted"]["fmp"]
    assert ligne == {
        "calls": 1,
        "failures": 0,
        "rate_limited": 0,
        "last_failure_at": None,
        "last_failure_kind": None,
    }


def test_un_http_500_est_un_echec_date_et_nomme():
    reg = sc.SourceCalls()
    _get(_client(lambda r: httpx.Response(503), reg))
    ligne = reg.snapshot()["counted"]["fmp"]
    assert ligne["calls"] == 1
    assert ligne["failures"] == 1
    assert ligne["rate_limited"] == 0
    assert ligne["last_failure_kind"] == "http_503"
    assert ligne["last_failure_at"] is not None


def test_un_429_se_compte_a_part_et_pas_en_echec():
    reg = sc.SourceCalls()
    _get(_client(lambda r: httpx.Response(429), reg))
    ligne = reg.snapshot()["counted"]["fmp"]
    assert (ligne["calls"], ligne["failures"], ligne["rate_limited"]) == (1, 0, 1)
    assert ligne["last_failure_at"] is None


def test_un_404_n_est_pas_un_echec_de_source():
    # Une absence servie par la source est une réponse, pas une panne.
    reg = sc.SourceCalls()
    _get(_client(lambda r: httpx.Response(404), reg))
    ligne = reg.snapshot()["counted"]["fmp"]
    assert (ligne["calls"], ligne["failures"]) == (1, 0)


def test_une_exception_de_transport_est_un_echec_et_remonte_telle_quelle():
    reg = sc.SourceCalls()

    def boom(request):
        raise httpx.ConnectError("refusé", request=request)

    with pytest.raises(httpx.ConnectError):
        _get(_client(boom, reg))
    ligne = reg.snapshot()["counted"]["fmp"]
    assert (ligne["calls"], ligne["failures"]) == (1, 1)
    assert ligne["last_failure_kind"] == "ConnectError"


def test_ni_l_url_ni_le_message_ne_sortent_jamais():
    # FMP passe sa clé dans l'URL : seul le NOM de la classe sort.
    reg = sc.SourceCalls()

    def boom(request):
        raise httpx.ReadTimeout(f"délai sur {request.url}", request=request)

    with pytest.raises(httpx.ReadTimeout):
        _get(_client(boom, reg), "https://example.test/q?apikey=valeur-secrete")
    assert "valeur-secrete" not in repr(reg.snapshot())


def test_une_source_jamais_appelee_sort_null_pas_zero():
    reg = sc.SourceCalls()
    snap = reg.snapshot()
    assert set(snap["counted"]) == set(sc.COUNTED_MODULES)
    assert all(v is None for v in snap["counted"].values())
    assert snap["since"]


def test_un_module_inconnu_est_refuse():
    # La clé du compteur est bornée par la liste : jamais une clé libre.
    with pytest.raises(ValueError):
        sc.count_calls(httpx.AsyncClient(), "inconnu", registry=sc.SourceCalls())


def test_envelopper_deux_fois_ne_compte_pas_deux_fois():
    reg = sc.SourceCalls()
    client = _client(lambda r: httpx.Response(200), reg)
    sc.count_calls(client, "fmp", registry=reg)
    _get(client)
    assert reg.snapshot()["counted"]["fmp"]["calls"] == 1


def test_le_proxy_d_environnement_est_conserve_et_compte(monkeypatch):
    # C5 de D310-0 : `AsyncClient(transport=...)` perd `HTTPS_PROXY`. On
    # enveloppe le transport choisi, donc le proxy reste celui de httpx.
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    reg = sc.SourceCalls()
    client = sc.count_calls(httpx.AsyncClient(), "fmp", registry=reg)
    choisi = client._transport_for_url(httpx.URL("https://example.test/"))
    assert isinstance(choisi, sc.CountingTransport)
    assert "Proxy" in type(choisi.inner._pool).__name__
    asyncio.run(client.aclose())


def test_chaque_client_httpx_sortant_des_services_est_compte():
    # Un module qui construit un client httpx sans le compter rendrait le
    # bloc muet sur lui sans que rien ne rougisse.
    construits = set()
    for path in sorted((ROOT / "app" / "services").glob("*.py")):
        texte = path.read_text(encoding="utf-8")
        if re.search(r"httpx\.AsyncClient\(", texte):
            construits.add(path.stem)
            assert texte.count("httpx.AsyncClient(") == len(
                re.findall(r"count_calls\(\s*httpx\.AsyncClient\(", texte)
            ), path.name
            assert f'"{path.stem}"' in texte, path.name
    assert construits == set(sc.COUNTED_MODULES)


def test_les_modules_hors_httpx_sont_nommes_pas_tus():
    nommes = {m for mods in sc.NOT_COUNTED.values() for m in mods}
    assert {"yfinance_service", "edgar", "fx", "b3_listed"} <= nommes


def test_health_sert_le_bloc_source_calls(monkeypatch):
    import app.routes.health as health_module
    from app.routes.health import router as health_router

    monkeypatch.setattr(health_module, "engine", None)
    app = FastAPI()
    app.include_router(health_router)
    bloc = TestClient(app).get("/api/v1/health").json()["source_calls"]
    assert set(bloc["counted"]) == set(sc.COUNTED_MODULES)
    assert bloc["not_counted"] == sc.NOT_COUNTED
    assert bloc["since"]
    assert "rule" in bloc
