"""D254 — le serveur MCP relayait trop, et n'exigeait rien du `Host`.

F63 et F52 de l'audit du 2026-12-19.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from app import config
from app.mcp_server import build_server


# --- F63 : l'exception de l'application ne traverse plus ---------------------


def _app_qui_leve() -> FastAPI:
    app = FastAPI()

    @app.get("/boum")
    async def boum():  # pragma: no cover - levee volontaire
        from sqlalchemy.exc import ProgrammingError

        raise ProgrammingError(
            "SELECT transactions.id, transactions.ticker FROM transactions "
            "WHERE transactions.ticker = %(ticker_1)s",
            {"ticker_1": "RIO", "montant": 1234.56},
            Exception('relation "transactions" does not exist'),
        )

    return app


async def _relayer(raise_app_exceptions: bool) -> str:
    transport = httpx.ASGITransport(
        app=_app_qui_leve(), raise_app_exceptions=raise_app_exceptions
    )
    async with httpx.AsyncClient(transport=transport, base_url="http://interne") as c:
        try:
            r = await c.get("/boum")
        except Exception as exc:  # noqa: BLE001
            return f"EXCEPTION {type(exc).__name__}: {exc}"
        return f"HTTP {r.status_code} {r.text}"


def test_d254_le_defaut_de_httpx_FUITE_le_sql_et_les_valeurs() -> None:
    """La mesure qui a dicté le correctif, gardée comme témoin.

    Si une version de httpx cessait un jour de relever l'exception, ce test
    tomberait — et c'est voulu : il dit ce qu'on corrige, pas ce qu'on espère.
    """
    fuite = asyncio.run(_relayer(raise_app_exceptions=True))

    assert "EXCEPTION" in fuite
    # Le schéma…
    assert "transactions.ticker" in fuite
    assert "FROM transactions" in fuite
    # …ET les valeurs liées, ce qui est le pire des deux.
    assert "RIO" in fuite
    assert "1234.56" in fuite


def test_d254_avec_le_correctif_il_ne_reste_qu_un_500_muet() -> None:
    rendu = asyncio.run(_relayer(raise_app_exceptions=False))

    assert rendu.startswith("HTTP 500")
    for secret in ("transactions.ticker", "FROM transactions", "RIO", "1234.56"):
        assert secret not in rendu


def test_d254_le_relais_du_depot_pose_bien_le_drapeau() -> None:
    """Le correctif est au bon endroit, pas seulement démontrable ailleurs."""
    from pathlib import Path

    src = Path("app/mcp_server.py").read_text(encoding="utf-8")

    assert "ASGITransport(app=fastapi_app, raise_app_exceptions=False)" in src
    assert "ASGITransport(app=fastapi_app)" not in src


# --- F52 : le contrôle de l'en-tête Host -------------------------------------


@pytest.fixture(scope="module")
def securite():
    return build_server().settings.transport_security


def test_d254_la_protection_est_ACTIVE(securite) -> None:
    assert securite.enable_dns_rebinding_protection is True


def test_d254_un_Host_etranger_est_refuse(securite) -> None:
    """Le scénario du rebinding : le navigateur envoie le domaine de l'attaquant."""
    from mcp.server.transport_security import TransportSecurityMiddleware

    valideur = TransportSecurityMiddleware(securite)

    assert valideur._validate_host("attaquant.example") is False
    assert valideur._validate_host("attaquant.example:8000") is False


@pytest.mark.parametrize(
    "hote",
    [
        "finterminal-back-production.up.railway.app",
        "localhost",
        "localhost:8000",
        "127.0.0.1:8000",
        "testserver",  # le `TestClient` de Starlette, donc la suite elle-même
    ],
)
def test_d254_les_hotes_LEGITIMES_passent(securite, hote: str) -> None:
    """Un correctif qui coupe le connecteur ou la suite n'est pas un correctif."""
    from mcp.server.transport_security import TransportSecurityMiddleware

    assert TransportSecurityMiddleware(securite)._validate_host(hote) is True


def test_d254_un_Origin_ABSENT_passe_et_c_est_ce_qui_sauve_le_connecteur(
    securite,
) -> None:
    """Mesuré dans la bibliothèque avant de choisir les listes.

    claude.ai appelle de serveur à serveur, donc sans `Origin`. Si la
    bibliothèque refusait l'absence d'`Origin` comme elle refuse l'absence de
    `Host`, activer la protection couperait le connecteur de Daoudi.
    """
    from mcp.server.transport_security import TransportSecurityMiddleware

    valideur = TransportSecurityMiddleware(securite)

    assert valideur._validate_origin(None) is True
    assert valideur._validate_origin("") is True
    assert valideur._validate_origin("https://attaquant.example") is False


def test_d254_la_liste_est_surchargeable_sans_deploiement(monkeypatch) -> None:
    """La panne se répare par une variable, pas par un déploiement de code.

    Je ne peux PAS joindre la production depuis un script (`CONNECT 403`,
    `docs/doctrine-agent.md`). Donc je ne peux pas vérifier que l'hôte servi
    par Railway est bien celui que je permets. La soupape est le vrai filet.
    """
    import importlib

    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "autre.exemple, deuxieme.exemple")
    recharge = importlib.reload(config)
    try:
        assert recharge.MCP_ALLOWED_HOSTS == ["autre.exemple", "deuxieme.exemple"]
    finally:
        monkeypatch.delenv("MCP_ALLOWED_HOSTS")
        importlib.reload(config)


def test_d254_le_domaine_injecte_par_railway_est_lu_en_premier(monkeypatch) -> None:
    """Pour ne pas avoir à deviner le domaine servi."""
    import importlib

    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "finterminal-back-neuf.up.railway.app")
    recharge = importlib.reload(config)
    try:
        assert recharge.MCP_ALLOWED_HOSTS[0] == "finterminal-back-neuf.up.railway.app"
        # Le littéral de secours reste, il ne remplace pas le domaine injecté.
        assert "finterminal-back-production.up.railway.app" in recharge.MCP_ALLOWED_HOSTS
    finally:
        monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN")
        importlib.reload(config)
