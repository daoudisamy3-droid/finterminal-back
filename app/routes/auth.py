"""D244, etape 1 — la connexion du proprietaire.

`app/owner_access.py` porte la doctrine, la bascule en trois temps et les deux
formes d'identifiant. Ce module n'est que la porte d'entree du navigateur.

**Ce module n'est PAS dans `MODULES_PERSONNELS`, et c'est volontaire** : une
route de connexion rangee parmi les routes personnelles exigerait d'etre deja
connecte pour pouvoir se connecter.
"""

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import owner_access

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class ConnexionIn(BaseModel):
    """Le mot de passe du proprietaire, et rien d'autre.

    Pas de nom d'utilisateur : il n'y en a qu'un. Un champ `username` donnerait
    l'illusion d'un annuaire et inviterait a l'enumerer.
    """

    password: str = Field(min_length=1, max_length=512)


@router.post("/login")
async def login(corps: ConnexionIn, request: Request, response: Response) -> dict[str, Any]:
    """Echange le mot de passe du proprietaire contre un cookie de session.

    429 avant 401 : le debit est borne AVANT que le mot de passe ne soit
    compare, sinon la limite ne limiterait rien.

    Le meme 401 pour << aucun mot de passe configure >> et << mot de passe
    faux >> : la distinction ne renseignerait que l'appelant, et un appelant
    legitime la lit deja dans `access_control` de `/api/v1/health`.
    """
    if not owner_access.tentative_acceptable():
        raise HTTPException(
            status_code=429,
            detail={
                "error": "too_many_attempts",
                "detail": (
                    f"Plus de {owner_access.MAX_TENTATIVES} tentatives en "
                    f"{owner_access.FENETRE_TENTATIVES_SECONDES // 60} minutes."
                ),
            },
        )

    if not owner_access.mot_de_passe_correct(corps.password):
        raise HTTPException(
            status_code=401,
            detail={"error": "invalid_credentials", "detail": "Mot de passe refuse."},
        )

    owner_access.reinitialiser_tentatives()
    response.set_cookie(
        owner_access.NOM_COOKIE,
        owner_access.emettre_jeton(),
        max_age=owner_access.DUREE_SESSION_SECONDES,
        # `HttpOnly` : hors de portee de tout script de page. C'est ce qui
        # distingue ce cookie de la cle partagee, qu'un script lit dans le
        # bundle.
        httponly=True,
        # `Strict` : aucune requete inter-site ne le porte, donc les ecritures
        # du portefeuille ne sont pas rejouables depuis une autre page.
        samesite="strict",
        # `Secure` seulement en HTTPS : impose en clair, il rendrait la
        # connexion impossible en developpement local, ou l'app tourne en HTTP.
        secure=request.url.scheme == "https",
        path="/",
    )
    return {"status": "ok", "expires_in": owner_access.DUREE_SESSION_SECONDES}


@router.post("/logout")
async def logout(response: Response) -> dict[str, Any]:
    """Efface le cookie. Toujours 200, meme sans session.

    Un 401 sur une deconnexion dirait a l'appelant s'il etait connecte, et
    n'aurait rien ferme de plus.
    """
    response.delete_cookie(owner_access.NOM_COOKIE, path="/")
    return {"status": "ok"}
