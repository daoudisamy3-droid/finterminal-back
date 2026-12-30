"""D244, etape 3 - LE RELAIS MCP DOIT PRESENTER L'IDENTIFIANT PROPRIETAIRE.

Le defaut que ce fichier verrouille ne casse rien aujourd'hui et casserait
TOUT a l'etape 3, sans qu'une ligne de code le dise.

`relay_get` rappelle l'application par son propre transport ASGI, donc il
retraverse la pile complete de middlewares - c'est ce qui garantit que l'agent
voit exactement ce que le front voit. Il ne presentait qu'un seul en-tete,
`X-FinTerminal-Key`. Le jour ou l'etape 3 exige l'identifiant proprietaire sur
les 43 routes personnelles, les outils `portfolio_*`, `watchlist*`, `fund_*` et
`halal` se font donc refuser par leur PROPRE application, en 401, alors que la
cle existe dans l'environnement du meme processus.

C'est le symetrique exact du piege de la cle partagee (`CLAUDE.md`, section
cle partagee) : le lecteur devient tolerant avant que l'ecrivain ne change. Ici
l'ecrivain, c'est ce relais, et il doit ecrire AVANT que la route n'exige.

Le toy app est la meme technique que la mesure D254 : une application jouet
passee par `app=`, qui rapporte ce qu'elle a RECU. On ne mesure pas le dict
`headers` construit dans le relais - on mesure ce qui arrive au bout.
"""

from __future__ import annotations

import asyncio

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from app import mcp_server, owner_access


def _temoin() -> Starlette:
    """Une application jouet qui rapporte l'identite qu'on lui a presentee."""

    async def recu(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "en_tete_proprietaire": request.headers.get(
                    owner_access.EN_TETE_PROPRIETAIRE
                ),
                # LA garantie : ce n'est pas la presence de l'en-tete qui
                # compte, c'est que l'application le RECONNAISSE. Un en-tete
                # present mais non reconnu serait un 401 a l'etape 3.
                "authentifiee": owner_access.requete_authentifiee(request),
            }
        )

    return Starlette(routes=[Route("/api/v1/portfolio/summary", recu)])


def _appel() -> dict:
    return asyncio.run(
        mcp_server.relay_get("/api/v1/portfolio/summary", app=_temoin())
    )["body"]


def test_le_relais_presente_la_cle_proprietaire_quand_elle_est_posee(monkeypatch):
    monkeypatch.setenv("FINTERMINAL_OWNER_KEY", "cle-de-l-agent")

    corps = _appel()

    assert corps["en_tete_proprietaire"] == "cle-de-l-agent"
    assert corps["authentifiee"] is True


def test_le_relais_N_INVENTE_RIEN_quand_la_cle_est_absente(monkeypatch):
    """Degradation gracieuse : pas de variable, pas d'en-tete, pas de panne.

    Un en-tete vide ou fabrique serait pire que pas d'en-tete : il se lirait
    comme une tentative d'authentification refusee, et l'etape 1 le
    journaliserait comme tel.
    """
    monkeypatch.delenv("FINTERMINAL_OWNER_KEY", raising=False)
    monkeypatch.delenv("FINTERMINAL_SESSION_SECRET", raising=False)

    corps = _appel()

    assert corps["en_tete_proprietaire"] is None
    assert corps["authentifiee"] is False


def test_la_cle_est_lue_A_L_APPEL_et_pas_a_l_import(monkeypatch):
    """Une variable posee sur Railway doit valoir sans redeploiement du code.

    `config.API_SHARED_KEY` est lue a l'import du module : c'est tenable pour
    une variable posee depuis des mois, ca ne l'est pas pour celle qu'on vient
    de poser. Deux appels successifs sous deux valeurs differentes le disent.
    """
    monkeypatch.setenv("FINTERMINAL_OWNER_KEY", "premiere")
    assert _appel()["en_tete_proprietaire"] == "premiere"

    monkeypatch.setenv("FINTERMINAL_OWNER_KEY", "seconde")
    assert _appel()["en_tete_proprietaire"] == "seconde"


def test_une_cle_faite_d_espaces_ne_compte_pas(monkeypatch):
    """`"   "` est une variable POSEE mais VIDE - le cas le plus traitre.

    Railway accepte une valeur blanche. Sans `strip`, le relais presenterait
    un en-tete d'espaces, que l'application refuserait : on chercherait la
    panne dans le code alors qu'elle est dans la valeur.
    """
    monkeypatch.setenv("FINTERMINAL_OWNER_KEY", "   ")

    assert _appel()["en_tete_proprietaire"] is None
