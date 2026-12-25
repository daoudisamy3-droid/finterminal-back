"""D245 (F61) — ce que `/authorize` accepte aujourd'hui, et ce qu'un flux légitime envoie.

Rejouable, sans réseau, sans base, sans production. Quatre sections :

1. **Ce que le SDK laisse passer** : `AuthorizationRequest` (mcp 1.12.4) n'a
   aucune borne sur `state`, `code_challenge` ni `resource`. Chaque valeur
   acceptée ici est rangée telle quelle par `_store_pending`.
2. **Ce que Starlette lit d'un corps `x-www-form-urlencoded`** : le plafond
   de 1 Mo de Starlette ne vise que le multipart ; un corps urlencodé est lu
   en entier, quelle que soit sa taille.
3. **Pourquoi deux bornes sur trois ne retirent rien à un flux qui marche** :
   le SDK compare au `/token` le haché du vérificateur, encodé base64url SANS
   remplissage, au défi rangé — ce haché fait toujours 43 caractères de
   l'alphabet base64url. Et le middleware compare l'audience du jeton, à
   l'égalité stricte, à l'URL MCP.
4. **La taille des corps légitimes**, pour fixer le plafond de corps sur les
   trois routes OAuth avec une marge écrite.

    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
        -m scripts.measure_d245_bornes_authorize
"""

from __future__ import annotations

import base64
import hashlib
import random
import re
import string
from urllib.parse import urlencode

from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from mcp.server.auth.handlers.authorize import AuthorizationRequest

# Valeurs de production, lues dans la configuration servie et non inventées :
# l'URL du service est celle des tests OAuth du dépôt, le rappel est celui
# que claude.ai déclare pour un connecteur.
ISSUER = "https://finterminal-back-production.up.railway.app"
RESOURCE = f"{ISSUER}/mcp"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"

UN_MO = 1024 * 1024
BASE64URL_43 = re.compile(r"^[A-Za-z0-9_-]{43}$")


def _challenge(verifier: str) -> str:
    """Le calcul exact de `mcp/server/auth/handlers/token.py:173`."""
    sha256 = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(sha256).decode().rstrip("=")


def mesure_ce_que_le_sdk_accepte() -> None:
    print("=== 1. Ce que AuthorizationRequest (mcp 1.12.4) laisse passer ===")
    cas = {
        "state de 1 Mo": {"state": "s" * UN_MO},
        "code_challenge de 1 Mo": {"code_challenge": "c" * UN_MO},
        "code_challenge d'un caractere": {"code_challenge": "c"},
        "resource etrangere": {"resource": "https://autre.example/x"},
        "resource de 1 Mo": {"resource": "https://x.test/" + "r" * UN_MO},
    }
    base = {
        "client_id": "client",
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "code_challenge": _challenge("v" * 43),
    }
    for nom, surcharge in cas.items():
        try:
            AuthorizationRequest.model_validate({**base, **surcharge})
            verdict = "ACCEPTE"
        except ValidationError:
            verdict = "refuse"
        print(f"  {nom:<34}{verdict}")
    print()


def mesure_le_corps_urlencode() -> None:
    print("=== 2. Starlette lit-il un corps urlencode sans plafond ? ===")

    async def lit(request: Request) -> JSONResponse:
        form = await request.form()
        return JSONResponse({"octets_lus": len(form.get("state", ""))})

    client = TestClient(Starlette(routes=[Route("/f", lit, methods=["POST"])]))
    for taille in (UN_MO, 4 * UN_MO):
        corps = urlencode({"state": "s" * taille})
        reponse = client.post(
            "/f",
            content=corps,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        print(
            f"  corps de {len(corps) // 1024:>5} Ko : HTTP {reponse.status_code}, "
            f"{reponse.json().get('octets_lus')} octets de state lus"
        )
    print()


def mesure_la_forme_du_defi() -> None:
    print("=== 3. Le defi que /token peut verifier : toujours 43 car. base64url ===")
    rng = random.Random(20261225)
    alphabet = string.ascii_letters + string.digits + "-._~"
    tirages = 10_000
    conformes = 0
    longueurs: set[int] = set()
    for _ in range(tirages):
        # RFC 7636 4.1 : vérificateur de 43 à 128 caractères non réservés.
        verifier = "".join(rng.choice(alphabet) for _ in range(rng.randint(43, 128)))
        defi = _challenge(verifier)
        longueurs.add(len(defi))
        conformes += bool(BASE64URL_43.match(defi))
    print(f"  {tirages} verificateurs tires (graine 20261225) : {conformes} defis conformes")
    print(f"  longueurs observees : {sorted(longueurs)}")
    print("  => un defi range d'une autre forme ne peut JAMAIS etre verifie au /token")
    print()


def mesure_les_corps_legitimes() -> None:
    print("=== 4. La taille des corps legitimes (state borne a 1 Ko) ===")
    secret43 = "A" * 43
    corps = {
        "POST /authorize (state 1 Ko)": {
            "client_id": secret43,
            "redirect_uri": REDIRECT,
            "response_type": "code",
            "code_challenge": secret43,
            "code_challenge_method": "S256",
            "state": "s" * 1024,
            "scope": "finterminal:read",
            "resource": RESOURCE,
        },
        "POST /token (code, verificateur 128)": {
            "grant_type": "authorization_code",
            "code": secret43,
            "redirect_uri": REDIRECT,
            "client_id": secret43,
            "client_secret": secret43,
            "code_verifier": "v" * 128,
            "resource": RESOURCE,
        },
        "POST /token (rafraichissement)": {
            "grant_type": "refresh_token",
            "refresh_token": secret43,
            "client_id": secret43,
            "client_secret": secret43,
            "scope": "finterminal:read",
            "resource": RESOURCE,
        },
        "POST /authorize/consent": {"request": secret43, "key": secret43},
    }
    plus_lourd = 0
    for nom, champs in corps.items():
        octets = len(urlencode(champs).encode())
        plus_lourd = max(plus_lourd, octets)
        print(f"  {nom:<40}{octets:>6} o")
    print(f"  plus lourd : {plus_lourd} o ; plafond retenu 16 384 o = x{16384 / plus_lourd:.1f}")
    print()


if __name__ == "__main__":
    mesure_ce_que_le_sdk_accepte()
    mesure_le_corps_urlencode()
    mesure_la_forme_du_defi()
    mesure_les_corps_legitimes()
