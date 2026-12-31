"""D244, 2e moitie — un identifiant reserve au proprietaire.

F1, F3 a F6, F8, F9, F18, F44, F49, F56 et F58 de l'audit du 2026-12-19 : sept
des neuf HIGH. La seule barriere des 43 routes personnelles est
`X-FinTerminal-Key`, et `CLAUDE.md` dit lui-meme qu'elle part dans le bundle
JavaScript servi au navigateur. La barriere reelle est donc << ouvrir les
devtools >>, et elle protege aussi bien la LECTURE du portefeuille que les deux
routes qui peuvent vider `transactions`, la seule table non reconstructible.

CE MODULE EST L'ETAPE 1 D'UNE BASCULE EN TROIS TEMPS, et l'ordre est une
contrainte de surete, pas une preference (`CLAUDE.md`, section cle partagee) :

  1. le back ACCEPTE l'identifiant proprietaire sans l'exiger, et journalise
     les appels personnels qui n'en portent pas ;          <-- CE LOT
  2. le front l'ENVOIE, apres que son proprietaire s'est connecte ;
  3. le back l'EXIGE, et refuse les routes personnelles quand rien n'est
     configure.

Inverser 2 et 3 met le terminal hors service entre deux deploiements. C'est
exactement ce qui a failli arriver a la cle partagee, et l'etape 2 avait alors
ete validee a tort parce que la variable etait posee mais le bundle pas deploye.

DEUX FORMES D'IDENTIFIANT, et il en faut deux :

  - un COOKIE de session, pose par `/auth/login` contre le mot de passe du
    proprietaire. C'est la forme du navigateur : le secret ne descend jamais
    dans le bundle, il reste dans la tete du proprietaire et dans l'env.
  - un EN-TETE `X-FinTerminal-Owner`, pour le serveur MCP, les scripts et le
    pilote, qui n'ont pas de navigateur et ne peuvent pas se connecter.

**Pourquoi l'en-tete ne ruine pas le correctif** : il n'est PAS servi au
navigateur. La cle partagee partait dans le bundle parce que le front en avait
besoin a chaque appel ; ici le front n'a besoin que du cookie, que le serveur
lui pose. Rien dans le JavaScript ne porte l'identifiant proprietaire.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import time
from dataclasses import dataclass

from starlette.requests import Request

logger = logging.getLogger(__name__)

#: Les modules qui servent de la donnee du proprietaire. **La liste des chemins
#: en est DERIVEE au demarrage, jamais ecrite a la main** : une route
#: personnelle ajoutee demain est couverte sans que personne s'en souvienne.
#: Meme raison que `test_every_ticker_route_is_classified_exactly_once`.
MODULES_PERSONNELS: frozenset[str] = frozenset(
    {
        "app.routes.portfolio",
        "app.routes.watchlist",
        "app.routes.fund",
        "app.routes.halal",
    }
)

EN_TETE_PROPRIETAIRE = "X-FinTerminal-Owner"
NOM_COOKIE = "finterminal_session"

#: 30 jours. C'est un terminal personnel a un seul utilisateur : une expiration
#: courte ferait retaper le mot de passe sans rien fermer de plus, le cookie
#: etant `HttpOnly` et donc hors de portee d'un script de page.
DUREE_SESSION_SECONDES = 30 * 24 * 3600

#: Fenetre et plafond des tentatives de connexion. Un mot de passe sans
#: limitation se devine hors ligne de toute facon, mais rien n'oblige a offrir
#: le debit : 10 essais par 15 minutes, par processus.
MAX_TENTATIVES = 10
FENETRE_TENTATIVES_SECONDES = 15 * 60


def _mot_de_passe_configure() -> str | None:
    valeur = os.getenv("FINTERMINAL_OWNER_PASSWORD", "").strip()
    return valeur or None


def _jeton_configure() -> str | None:
    """L'identifiant d'en-tete, pour le MCP, les scripts et le pilote."""
    valeur = os.getenv("FINTERMINAL_OWNER_KEY", "").strip()
    return valeur or None


def cle_statique() -> str | None:
    """La cle d'en-tete, telle qu'un appelant SANS NAVIGATEUR la presente.

    Publique parce qu'elle a un consommateur HORS de ce module, et que ce
    consommateur est le plus facile a oublier : le relais du serveur MCP
    (`app/mcp_server.py`) rappelle l'application par son propre transport
    ASGI, donc il retraverse la pile de middlewares et doit s'authentifier
    aupres d'elle comme n'importe quel autre client. Les dix scripts de
    mesure qui appellent une route personnelle sont dans le meme cas.

    Lue a CHAQUE appel, jamais figee a l'import : une variable posee sur
    Railway doit valoir au redemarrage du service, pas au redeploiement du
    code. C'est ce que `config.API_SHARED_KEY` ne fait pas, et c'est
    tenable pour une variable posee depuis des mois seulement.
    """
    return _jeton_configure()


def _secret_de_signature() -> bytes:
    """Le secret qui signe les cookies de session.

    Absent, on en tire un AU HASARD pour la duree du processus plutot que de
    retomber sur une valeur par defaut. Une valeur par defaut serait un secret
    public ; un secret ephemere ne fait qu'invalider les sessions au
    redemarrage, ce qui est benin pour un service a un seul utilisateur. Le
    demarrage le DIT, pour qu'on ne cherche pas la cause ailleurs.
    """
    configure = os.getenv("FINTERMINAL_SESSION_SECRET", "").strip()
    if configure:
        return configure.encode("utf-8")
    global _SECRET_EPHEMERE
    if _SECRET_EPHEMERE is None:
        _SECRET_EPHEMERE = secrets.token_bytes(32)
        logger.warning(
            "FINTERMINAL_SESSION_SECRET absente : les sessions ne survivront "
            "pas a un redemarrage du service."
        )
    return _SECRET_EPHEMERE


_SECRET_EPHEMERE: bytes | None = None


def configure() -> bool:
    """Un identifiant proprietaire est-il configure, sous l'une des deux formes ?"""
    return _mot_de_passe_configure() is not None or _jeton_configure() is not None


# --- le jeton de session -----------------------------------------------------


def _signer(charge: bytes) -> str:
    signature = hmac.new(_secret_de_signature(), charge, hashlib.sha256).digest()
    return (
        base64.urlsafe_b64encode(charge).decode("ascii").rstrip("=")
        + "."
        + base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    )


def _decoder(fragment: str) -> bytes:
    rembourrage = "=" * (-len(fragment) % 4)
    return base64.urlsafe_b64decode(fragment + rembourrage)


def emettre_jeton(maintenant: float | None = None) -> str:
    """Un jeton qui ne porte QUE sa date d'expiration.

    Rien d'autre n'a de sens ici : il n'y a qu'un seul utilisateur, donc aucun
    identifiant a transporter. Un jeton qui ne porte pas d'identite ne peut pas
    en divulguer une.
    """
    expiration = int((maintenant if maintenant is not None else time.time())
                     + DUREE_SESSION_SECONDES)
    return _signer(str(expiration).encode("ascii"))


def jeton_valide(jeton: str, maintenant: float | None = None) -> bool:
    """Signature d'abord, expiration ensuite — et jamais l'inverse.

    Lire l'expiration d'un jeton non verifie reviendrait a faire confiance a
    une valeur que l'appelant a choisie.
    """
    if not jeton or jeton.count(".") != 1:
        return False
    part_charge, part_signature = jeton.split(".", 1)
    try:
        charge = _decoder(part_charge)
        signature = _decoder(part_signature)
    except Exception:  # noqa: BLE001 - un jeton mal forme est un refus, pas une panne
        return False

    attendue = hmac.new(_secret_de_signature(), charge, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, attendue):
        return False

    try:
        expiration = int(charge.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return False
    return expiration > (maintenant if maintenant is not None else time.time())


# --- la verification d'une requete -------------------------------------------


def requete_authentifiee(request: Request) -> bool:
    """Trois porteurs possibles, et il en faut bien trois.

    1. le COOKIE de session, pour le developpement local et tout deploiement
       ou front et back partagent un domaine ;
    2. un JETON DE SESSION dans l'en-tete, c'est-a-dire ce que
       `/auth/login` rend dans son corps. **C'est la forme que le front
       emploie en production**, parce que `up.railway.app` est sur la Public
       Suffix List (mesure du 2026-12-25) : front et back y sont deux sites
       distincts, donc aucun cookie `SameSite` ne traverse ;
    3. la CLE STATIQUE `FINTERMINAL_OWNER_KEY` dans le meme en-tete, pour le
       serveur MCP, les scripts et le pilote, qui ne se connectent pas.

    **L'en-tete accepte donc DEUX choses, et l'oublier aurait rendu tout
    l'edifice inerte** : le front se serait connecte, aurait recu un jeton, et
    se serait vu refuser a chaque appel parce que seule la cle statique etait
    reconnue. Le defaut n'aurait eclate qu'a l'etape 3.

    L'ordre des deux essais d'en-tete n'a aucune importance pour la surete : la
    comparaison de la cle statique est a temps constant, et un jeton de session
    est verifie par sa signature.
    """
    cookie = request.cookies.get(NOM_COOKIE)
    if cookie and jeton_valide(cookie):
        return True

    presente = request.headers.get(EN_TETE_PROPRIETAIRE)
    if not presente:
        return False

    if jeton_valide(presente):
        return True

    attendu = _jeton_configure()
    return bool(attendu) and hmac.compare_digest(presente, attendu)


# --- les tentatives de connexion ---------------------------------------------


@dataclass
class _Tentatives:
    debut: float = 0.0
    compte: int = 0


_TENTATIVES = _Tentatives()


def tentative_acceptable(maintenant: float | None = None) -> bool:
    """Borne le DEBIT des essais, sans jamais bloquer definitivement.

    Un verrou definitif serait un deni de service que n'importe qui pourrait
    declencher contre le proprietaire en echouant dix fois.
    """
    instant = maintenant if maintenant is not None else time.time()
    if instant - _TENTATIVES.debut > FENETRE_TENTATIVES_SECONDES:
        _TENTATIVES.debut = instant
        _TENTATIVES.compte = 0
    _TENTATIVES.compte += 1
    return _TENTATIVES.compte <= MAX_TENTATIVES


def reinitialiser_tentatives() -> None:
    _TENTATIVES.debut = 0.0
    _TENTATIVES.compte = 0


def mot_de_passe_correct(propose: str) -> bool:
    attendu = _mot_de_passe_configure()
    if attendu is None:
        return False
    return hmac.compare_digest(propose, attendu)


# --- quels chemins sont personnels : DERIVE, jamais ecrit a la main ----------


def motifs_personnels(app) -> tuple:
    """Les expressions de chemin des routes servies par un module personnel.

    Derivees de la table de routes au PREMIER appel, puis gardees sur
    `app.state`. Deriver plutot que lister est tout l'interet : au 2026-12-25 il
    y a **43 routes personnelles sur 168**, et `/api/v1/ticker/{symbol}/halal`
    en fait partie -- elle ne partage le prefixe d'aucune autre. Un filtre par
    prefixe l'aurait manquee, et c'est F56.
    """
    en_cache = getattr(app.state, "_motifs_personnels", None)
    if en_cache is not None:
        return en_cache

    motifs = []
    for route in app.routes:
        point = getattr(route, "endpoint", None)
        regex = getattr(route, "path_regex", None)
        if point is None or regex is None:
            continue
        if getattr(point, "__module__", "") in MODULES_PERSONNELS:
            motifs.append(regex)
    resultat = tuple(motifs)
    app.state._motifs_personnels = resultat
    return resultat


def est_chemin_personnel(request: Request) -> bool:
    try:
        motifs = motifs_personnels(request.app)
    except Exception:  # noqa: BLE001 - jamais au prix de la requete
        return False
    # Le chemin ROUTE, pas `request.url.path` : celle-ci est reconstruite depuis
    # `Host`, et `Host: x/health?` y faisait lire `/health` (D311-1, R141).
    chemin = request.scope["path"]
    return any(m.match(chemin) for m in motifs)
