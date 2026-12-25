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
    jeton = owner_access.emettre_jeton()

    # LE JETON EST RENDU DANS LE CORPS, et c'est une MESURE qui l'impose.
    #
    # Le cookie seul ne peut pas marcher sur ce deploiement, pour DEUX raisons
    # independantes, verifiees le 2026-12-25 plutot que supposees :
    #
    #  1. **`up.railway.app` est sur la Public Suffix List** (ligne 16045 du
    #     `public_suffix_list.dat`, 17 290 lignes, telecharge et verifie). Donc
    #     `finterminal-front-production.up.railway.app` et
    #     `finterminal-back-production.up.railway.app` sont DEUX SITES
    #     DISTINCTS pour le navigateur, et un cookie `SameSite=Strict` -- ou
    #     meme `Lax` -- n'est JAMAIS envoye sur un appel inter-sites.
    #  2. `app/main.py` pose **`allow_credentials=False`**, par une decision
    #     documentee dans `CLAUDE.md` : sans elle, le navigateur refuserait de
    #     toute facon de porter un cookie inter-origines.
    #
    # Basculer `allow_credentials` a `True` et passer le cookie en
    # `SameSite=None` marcherait, mais toucherait une decision de securite
    # deja arbitree et ouvrirait une surface CSRF a raisonner. Le jeton en
    # en-tete n'ouvre rien : un en-tete personnalise ne peut pas etre pose par
    # un site tiers sans un prevol CORS que ce serveur refuse.
    #
    # **LA LIMITE, DITE PLUTOT QUE TUE** : un jeton que le JavaScript peut lire
    # est exposé a une injection de script dans le front. Mais `HttpOnly`
    # n'aurait pas protege de grand-chose de plus -- une page compromise peut
    # APPELER l'API au nom de la victime avec le cookie, sans jamais le lire.
    # Ce que `HttpOnly` empeche, c'est l'exfiltration pour un usage ulterieur,
    # pas l'usage immediat. Le gain reel est donc modeste, et le cout -- une
    # decision CORS retournee -- ne l'est pas.
    #
    # Le cookie est POSE QUAND MEME : il sert le developpement local (meme
    # site, donc `Strict` fonctionne) et tout deploiement futur ou front et
    # back partageraient un domaine.
    response.set_cookie(
        owner_access.NOM_COOKIE,
        jeton,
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
    return {
        "status": "ok",
        "expires_in": owner_access.DUREE_SESSION_SECONDES,
        # À renvoyer dans `X-FinTerminal-Owner`. Cf. le commentaire ci-dessus
        # pour la mesure qui impose cette forme plutôt que le seul cookie.
        "token": jeton,
        "header": owner_access.EN_TETE_PROPRIETAIRE,
    }


@router.post("/logout")
async def logout(response: Response) -> dict[str, Any]:
    """Efface le cookie. Toujours 200, meme sans session.

    Un 401 sur une deconnexion dirait a l'appelant s'il etait connecte, et
    n'aurait rien ferme de plus.
    """
    response.delete_cookie(owner_access.NOM_COOKIE, path="/")
    return {"status": "ok"}
