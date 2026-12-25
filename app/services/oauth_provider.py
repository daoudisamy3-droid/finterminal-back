"""Serveur d'autorisation OAuth 2.1 du connecteur claude.ai.

**Cette PR ne monte AUCUNE route.** Elle écrit le provider et son stockage, et
rien d'autre : `/authorize`, `/token` et les métadonnées arrivent au câblage.
Rien de ce fichier n'est joignable de l'extérieur tant que ce câblage n'est pas
fait.

Étude, mesures et arbitrages : `docs/phase0/phase0_mcp_oauth.md`.

---

## Pourquoi ce fichier existe, alors que le SDK fait presque tout

Mesuré : sous nos épingles, `mcp==1.12.4` génère **4 des 5 routes** —
métadonnées de ressource, métadonnées de serveur d'autorisation, `/authorize`,
`/token` — vérifie **PKCE** lui-même et valide `redirect_uri`.

Une correction à ce qu'affirmait la PR précédente : le SDK **ne propage PAS**
`state` sur le chemin de succès. Mesuré dans `mcp/server/auth/handlers/
authorize.py`, il ne le rend que dans ses réponses d'ERREUR ; en cas de succès
il redirige vers l'URL que `authorize()` rend, sans rien y ajouter. Le `state`
doit donc être stocké, traverser l'écran de consentement et être réinjecté par
nous — cf. `grant_consent`. Un client conforme rejette un rappel dont le
`state` ne revient pas, si bien que l'oubli n'aurait pas dégradé le flux : il
l'aurait cassé.

Ce qu'il ne fournit pas, et qu'il n'a aucun moyen de fournir : **où l'on range
les codes et les jetons**, et **comment un humain prouve qu'il a le droit**.
C'est le contenu des neuf méthodes ci-dessous. Huit sont du stockage pur. Une
seule porte une décision — `authorize()`, traitée à la PR suivante.

## Ce que « mono-utilisateur » change, et ce qu'il ne change pas

Il n'y a **qu'un client**, dont l'identifiant et le secret viennent de
l'environnement et sont saisis dans « Paramètres avancés » de claude.ai.
L'enregistrement dynamique reste désactivé : `register_client` refuse, et le
SDK ne montera pas `/register` — l'endpoint où un inconnu enregistrerait son
propre client **n'existera pas**.

Ce que ça ne change pas : les jetons se vérifient quand même, l'audience se
valide quand même, et un code reste à usage unique. Un seul utilisateur n'est
pas une raison de relâcher le protocole ; c'en est une de ne pas construire de
base d'utilisateurs.
"""

from __future__ import annotations

import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken as OAuthTokenPayload
from sqlalchemy import delete, select

from app import config
from app.db import database as db_module
from app.db.models import OAuthAuthorizationCode, OAuthToken

logger = logging.getLogger(__name__)

# Durées arrêtées. L'accès est court parce qu'il circule à chaque requête ; le
# rafraîchissement est long parce qu'il ne circule qu'à l'expiration, et il est
# ROTATIF, donc un vol se referme au premier usage légitime suivant.
ACCESS_TOKEN_TTL = timedelta(hours=1)
REFRESH_TOKEN_TTL = timedelta(days=30)

# Un code d'autorisation ne traverse qu'une redirection de navigateur. Le
# garder plus longtemps n'ajoute aucune tolérance utile et allonge la fenêtre
# pendant laquelle un code intercepté vaut quelque chose.
AUTHORIZATION_CODE_TTL = timedelta(minutes=5)

# Chemin de l'écran de consentement, servi à la PR suivante. Déclaré ici parce
# que c'est `authorize()` qui y redirige : si les deux divergeaient, le client
# arriverait sur un 404 après avoir cru commencer.
CONSENT_PATH = "/authorize/consent"

# Entropie des secrets émis. 32 octets url-safe, comme la clé partagée.
_TOKEN_BYTES = 32


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    """Postgres peut rendre un datetime naïf selon le pilote — on le recale.

    Comparer un naïf à un aware lève `TypeError`, et ça lèverait au pire
    moment : pendant la validation d'un jeton, donc sur chaque requête.
    """
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _expired(value: datetime) -> bool:
    return _aware(value) <= _now()


def _seconds_left(value: datetime) -> int:
    return max(0, int((_aware(value) - _now()).total_seconds()))


_BASE64URL = re.compile(r"\A[A-Za-z0-9_-]+\Z")


def _defi_normalise(defi: str) -> str:
    """Retire le bourrage `=`, que la RFC 7636 interdit mais qu'on tolère.

    Le refuser ne gagnerait aucune sûreté et couperait un client conforme à une
    virgule près. Cf. `OAUTH_CODE_CHALLENGE_LENGTH` dans `app/config.py`.
    """
    return defi.rstrip("=")


def _refuser_hors_bornes(params: AuthorizationParams) -> None:
    """Refuse une demande d'autorisation dont un champ n'est pas borné — D245 (F61).

    **Le SDK n'en borne aucun**, mesuré : ses champs ne portent ni `max_length`
    ni motif, et nos colonnes sont des `VARCHAR` nus. Un `state` sans borne est
    donc stocké en entier PUIS recopié dans l'URL de redirection.

    Le refus passe par `AuthorizeError`, que le SDK traduit en redirection
    d'erreur RFC 6749 § 4.1.2.1 — jamais en 500. Lever autre chose ici sortirait
    en erreur serveur et dirait au client qu'il a cassé quelque chose.

    **L'ordre n'est pas indifférent : le défi d'abord.** C'est le seul champ
    dont la borne est DÉRIVÉE et non budgétée, donc le seul dont le refus dit
    « malformé » plutôt que « trop long ».
    """
    defi = _defi_normalise(params.code_challenge or "")
    if len(defi) != config.OAUTH_CODE_CHALLENGE_LENGTH or not _BASE64URL.match(defi):
        raise AuthorizeError(
            "invalid_request",
            "code_challenge invalide : avec code_challenge_method=S256 le défi "
            f"vaut BASE64URL(SHA256(verifier)), soit "
            f"{config.OAUTH_CODE_CHALLENGE_LENGTH} caractères base64url.",
        )
    if params.state is not None and len(params.state) > config.OAUTH_STATE_MAX_LENGTH:
        raise AuthorizeError(
            "invalid_request",
            f"state trop long : {len(params.state)} caractères pour un "
            f"plafond de {config.OAUTH_STATE_MAX_LENGTH}.",
        )
    scopes = " ".join(params.scopes or [])
    if len(scopes) > config.OAUTH_SCOPE_MAX_LENGTH:
        raise AuthorizeError(
            "invalid_scope",
            f"scope trop long : {len(scopes)} caractères pour un plafond de "
            f"{config.OAUTH_SCOPE_MAX_LENGTH}.",
        )
    if (
        params.resource is not None
        and len(str(params.resource)) > config.OAUTH_RESOURCE_MAX_LENGTH
    ):
        raise AuthorizeError(
            "invalid_request",
            f"resource trop longue : {len(str(params.resource))} caractères "
            f"pour un plafond de {config.OAUTH_RESOURCE_MAX_LENGTH}.",
        )


def _canonique(url: str) -> str:
    """Forme comparable d'une URL d'audience.

    On ne normalise que ce qui NE CHANGE PAS l'audience : la casse du schéma et
    de l'hôte (insensible à la casse par la RFC 3986 § 3.1 et § 3.2.2) et la
    barre oblique finale. **Le chemin, lui, n'est jamais touché** : `/mcp` et
    `/mcp/autre` sont deux ressources.
    """
    url = url.strip().rstrip("/")
    scheme, sep, reste = url.partition("://")
    if not sep:
        return url
    hote, barre, chemin = reste.partition("/")
    return f"{scheme.lower()}://{hote.lower()}{barre}{chemin}"


def _refuser_audience_etrangere(params: AuthorizationParams) -> None:
    """Refuse un `resource` qui n'est pas notre serveur MCP — D245 (F61), RFC 8707 § 2.2.

    **Mesuré : le SDK ne compare RIEN.** Son gestionnaire recopie
    `auth_request.resource` tel quel dans les paramètres, et notre provider le
    recopie du code vers le jeton. N'importe quelle chaîne devenait donc
    l'audience d'un jeton émis — exactement la confusion d'audience que
    l'indicateur de ressource existe pour empêcher. Le middleware valide déjà
    l'audience **à l'usage** ; ce qui manquait est le refus **à l'émission**,
    parce qu'un jeton d'audience étrangère est un identifiant qui n'aurait
    jamais dû exister.

    **LE CODE D'ERREUR EXACT DE LA RFC N'EST PAS DISPONIBLE, et on le dit** :
    `invalid_target` (RFC 8707 § 2.2) ne figure pas dans les sept valeurs que
    `AuthorizeError` accepte, relu dans le SDK. D'où `invalid_request`, avec
    une description qui nomme la cause. Inventer le code sortirait du contrat
    du SDK et finirait en 500.

    **La comparaison est tolérante de ce qui ne change pas l'audience**, et
    seulement de cela. Rien n'a jamais relevé la forme exacte qu'envoie
    claude.ai : un refus trop strict couperait le connecteur réel pour une
    barre oblique. Un hôte ou un chemin différents, eux, sont bien une autre
    ressource.
    """
    if params.resource is None:
        return
    # Import local : `app.oauth_wiring` importe ce module. Même procédé que
    # l'import d'edgartools dans la fonction plutôt qu'au boot — et il garde
    # UNE SEULE définition de l'audience, que son docstring exige.
    from app.oauth_wiring import mcp_resource_url

    attendue = mcp_resource_url()
    if attendue is None:
        # Pas d'émetteur configuré : le flux OAuth n'est pas monté. Rien à
        # comparer, et refuser ici serait refuser pour une absence de config.
        return
    if _canonique(str(params.resource)) != _canonique(attendue):
        raise AuthorizeError(
            "invalid_request",
            "resource inconnue de ce serveur d'autorisation : il n'émet de "
            f"jetons que pour {attendue}. (RFC 8707 § 2.2 ; le code "
            "invalid_target n'existe pas dans ce SDK.)",
        )


class FinTerminalOAuthProvider(
    OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]
):
    """Les neuf méthodes du protocole, adossées à Postgres."""

    def __init__(self, session_factory: Any = None) -> None:
        # Fabrique injectable, comme le limiteur d'`EDGARService` : les tests
        # branchent leur propre base sans toucher au module global.
        self._session_factory = session_factory

    def _sessions(self) -> Any:
        # Lu à l'appel et non à la construction : `AsyncSessionLocal` est bâti
        # à l'import d'`app.db.database`, donc figé à `None` si ce module est
        # chargé avant que `.env` ne soit lu. `get_db` fait déjà pareil.
        return self._session_factory or db_module.AsyncSessionLocal

    def storage_available(self) -> bool:
        """Y a-t-il une base derrière ce provider ?

        `DATABASE_URL` absente ⇒ la fabrique vaut `None`, et l'appeler lèverait
        un `TypeError` — donc un 500, qui annoncerait un bug là où il n'y a
        qu'une configuration absente. L'appelant demande d'abord, et refuse
        proprement.
        """
        return self._sessions() is not None

    # --- Le client, unique et configuré ------------------------------------

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        """Un seul client existe, et il vient de l'environnement.

        `secrets.compare_digest` plutôt qu'une égalité : la comparaison naïve
        s'arrête au premier octet différent et son temps fuit la longueur du
        préfixe correct.
        """
        expected = config.OAUTH_CLIENT_ID
        if not expected or not secrets.compare_digest(client_id, expected):
            return None
        return OAuthClientInformationFull(
            client_id=expected,
            client_secret=config.OAUTH_CLIENT_SECRET,
            redirect_uris=list(config.OAUTH_REDIRECT_URIS),
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method="client_secret_post",
            scope=" ".join(config.OAUTH_SCOPES),
        )

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        """Refus explicite : l'enregistrement dynamique est désactivé.

        Le SDK ne monte pas `/register` dans cette configuration, donc cette
        méthode ne devrait jamais être appelée. Elle lève quand même plutôt que
        de ne rien faire : un no-op laisserait croire à un enregistrement
        réussi si le câblage changeait un jour.
        """
        raise NotImplementedError(
            "Enregistrement dynamique désactivé : le client est configuré par "
            "variables d'environnement et saisi dans claude.ai."
        )

    # --- L'autorisation -----------------------------------------------------

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        """Rend l'URL vers laquelle rediriger l'utilisateur.

        **Aucun code n'est émis ici.** On range la demande, puis on envoie
        l'utilisateur vers l'écran de consentement — c'est lui qui exigera la
        clé partagée, et lui seul qui appellera `issue_authorization_code`.

        Auto-approuver ici ouvrirait l'API à quiconque connaît le `client_id`,
        qui n'est pas un secret : on aurait remplacé une clé partagée par un
        identifiant public, avec l'apparence du contraire.
        """
        _refuser_hors_bornes(params)
        _refuser_audience_etrangere(params)
        pending = secrets.token_urlsafe(_TOKEN_BYTES)
        await self._store_pending(client.client_id, pending, params)
        return construct_redirect_uri(CONSENT_PATH, request=pending)

    async def _store_pending(
        self, client_id: str, pending: str, params: AuthorizationParams
    ) -> None:
        """Range la demande sous une référence opaque, en attente du consentement.

        Elle vit dans la même table que les codes, avec la même expiration :
        une demande abandonnée disparaît d'elle-même. Ce qui la distingue d'un
        code utilisable, c'est qu'elle n'a jamais été rendue au client — le
        seul à la connaître est le navigateur qu'on vient de rediriger.
        """
        await self._purge_expired()
        async with self._sessions()() as session:
            session.add(
                OAuthAuthorizationCode(
                    code=pending,
                    client_id=client_id,
                    scopes=" ".join(params.scopes or []),
                    redirect_uri=str(params.redirect_uri),
                    redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
                    code_challenge=params.code_challenge,
                    resource=str(params.resource) if params.resource else None,
                    state=params.state,
                    expires_at=_now() + AUTHORIZATION_CODE_TTL,
                )
            )
            await session.commit()

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        """Relit un code, en vérifiant qu'il appartient bien à CE client.

        Un code expiré est traité comme absent : le SDK rendra la même erreur
        que pour un code inventé, et un attaquant n'apprend pas qu'il a existé.
        """
        async with self._sessions()() as session:
            row = await session.get(OAuthAuthorizationCode, authorization_code)
            if row is None or row.client_id != client.client_id:
                return None
            if _expired(row.expires_at):
                return None
            return AuthorizationCode(
                code=row.code,
                scopes=row.scopes.split() if row.scopes else [],
                expires_at=_aware(row.expires_at).timestamp(),
                client_id=row.client_id,
                code_challenge=row.code_challenge,
                redirect_uri=row.redirect_uri,
                redirect_uri_provided_explicitly=row.redirect_uri_provided_explicitly,
                resource=row.resource,
            )

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthTokenPayload:
        """Échange un code contre un couple accès + rafraîchissement.

        **Le code est SUPPRIMÉ avant l'émission**, et c'est ce qui le rend à
        usage unique : rejoué, il ne se trouve plus, sans qu'aucun compteur
        n'ait à être juste. PKCE, lui, a déjà été vérifié par le SDK.

        `resource` est recopiée du code vers les jetons : c'est elle qui
        permettra de refuser un jeton présenté à une autre ressource.
        """
        async with self._sessions()() as session:
            await session.execute(
                delete(OAuthAuthorizationCode).where(
                    OAuthAuthorizationCode.code == authorization_code.code
                )
            )
            await session.commit()

        return await self._issue_pair(
            client_id=client.client_id,
            scopes=authorization_code.scopes,
            resource=authorization_code.resource,
        )

    # --- Les jetons ---------------------------------------------------------

    async def load_access_token(self, token: str) -> AccessToken | None:
        """Appelée à CHAQUE requête MCP : c'est le chemin chaud du flux.

        Un `SELECT` sur clé primaire, de l'ordre de la milliseconde face à des
        endpoints qui vont de 70 ms à 10 s.
        """
        return await self._load(token, kind="access", model=AccessToken)

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        loaded = await self._load(refresh_token, kind="refresh", model=RefreshToken)
        if loaded is None or loaded.client_id != client.client_id:
            return None
        return loaded

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthTokenPayload:
        """Rotation : l'ancien rafraîchissement est révoqué, un neuf est émis.

        La spec l'exige pour un client public, donc on est aligné plutôt
        qu'au-delà. L'intérêt concret : un rafraîchissement volé cesse de
        valoir quelque chose au premier usage légitime suivant.

        Les scopes demandés ne peuvent pas ÉLARGIR ceux du jeton présenté. Sans
        cette garde, un rafraîchissement obtenu pour un périmètre restreint
        servirait à en obtenir un plus large.
        """
        granted = refresh_token.scopes
        asked = scopes or granted
        if not set(asked).issubset(set(granted)):
            raise ValueError("scopes élargis au rafraîchissement")

        resource = await self._resource_of(refresh_token.token)
        await self.revoke_token(refresh_token)
        return await self._issue_pair(
            client_id=client.client_id, scopes=asked, resource=resource
        )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        async with self._sessions()() as session:
            await session.execute(
                delete(OAuthToken).where(OAuthToken.token == token.token)
            )
            await session.commit()

    # --- Émission et purge --------------------------------------------------

    async def _issue_pair(
        self, client_id: str, scopes: list[str], resource: str | None
    ) -> OAuthTokenPayload:
        await self._purge_expired()
        access = secrets.token_urlsafe(_TOKEN_BYTES)
        refresh = secrets.token_urlsafe(_TOKEN_BYTES)
        joined = " ".join(scopes)
        access_expiry = _now() + ACCESS_TOKEN_TTL

        async with self._sessions()() as session:
            session.add_all(
                [
                    OAuthToken(
                        token=access,
                        kind="access",
                        client_id=client_id,
                        scopes=joined,
                        resource=resource,
                        expires_at=access_expiry,
                    ),
                    OAuthToken(
                        token=refresh,
                        kind="refresh",
                        client_id=client_id,
                        scopes=joined,
                        resource=resource,
                        expires_at=_now() + REFRESH_TOKEN_TTL,
                    ),
                ]
            )
            await session.commit()

        return OAuthTokenPayload(
            access_token=access,
            token_type="Bearer",
            expires_in=_seconds_left(access_expiry),
            scope=joined or None,
            refresh_token=refresh,
        )

    async def _load(self, token: str, kind: str, model: Any) -> Any | None:
        async with self._sessions()() as session:
            row = await session.get(OAuthToken, token)
        if row is None or row.kind != kind or _expired(row.expires_at):
            return None
        fields: dict[str, Any] = {
            "token": row.token,
            "client_id": row.client_id,
            "scopes": row.scopes.split() if row.scopes else [],
            "expires_at": int(_aware(row.expires_at).timestamp()),
        }
        # `AccessToken` porte `resource`, `RefreshToken` NON — vérifié sur les
        # modèles du SDK. Le passer quand même le ferait silencieusement
        # ignorer, et `token.resource` lèverait plus tard un `AttributeError`
        # au moment d'émettre le couple suivant. On lit donc l'audience en
        # base au rafraîchissement plutôt que de la porter sur un modèle qui
        # n'a pas de champ pour elle.
        if "resource" in model.model_fields:
            fields["resource"] = row.resource
        return model(**fields)

    async def _resource_of(self, token: str) -> str | None:
        """Audience enregistrée pour ce jeton, relue en base.

        Nécessaire parce que `RefreshToken` n'a pas de champ `resource` : sans
        cette relecture, le couple émis au rafraîchissement perdrait son
        audience, et un jeton sans audience est précisément ce que la spec
        interdit d'accepter.
        """
        async with self._sessions()() as session:
            row = await session.get(OAuthToken, token)
        return row.resource if row is not None else None

    async def _purge_expired(self) -> int:
        """Supprime codes et jetons périmés. Appelée au démarrage et à chaque émission.

        Postgres n'a pas de TTL : sans balayage, la table grossirait
        indéfiniment de lignes que plus personne ne peut utiliser. Le brancher
        sur l'émission suffit — c'est le seul moment où la table grandit.
        """
        now = _now()
        async with self._sessions()() as session:
            codes = await session.execute(
                delete(OAuthAuthorizationCode).where(
                    OAuthAuthorizationCode.expires_at <= now
                )
            )
            tokens = await session.execute(
                delete(OAuthToken).where(OAuthToken.expires_at <= now)
            )
            await session.commit()
        removed = (codes.rowcount or 0) + (tokens.rowcount or 0)
        if removed:
            logger.info("OAuth : %s entrées expirées purgées", removed)
        return removed

    # --- Le pont vers l'écran de consentement (PR suivante) -----------------

    async def load_pending(self, pending: str) -> AuthorizationCode | None:
        """Relit une demande en attente, sans la consommer.

        L'écran de consentement l'appelle pour savoir vers où rediriger et avec
        quel `state`, AVANT que l'utilisateur n'ait rien prouvé.
        """
        async with self._sessions()() as session:
            row = await session.get(OAuthAuthorizationCode, pending)
        if row is None or _expired(row.expires_at):
            return None
        return AuthorizationCode(
            code=row.code,
            scopes=row.scopes.split() if row.scopes else [],
            expires_at=_aware(row.expires_at).timestamp(),
            client_id=row.client_id,
            code_challenge=row.code_challenge,
            redirect_uri=row.redirect_uri,
            redirect_uri_provided_explicitly=row.redirect_uri_provided_explicitly,
            resource=row.resource,
        )

    async def grant_consent(self, pending: str) -> str | None:
        """Consomme une demande approuvée et rend l'URL de rappel du client.

        **Appelée UNIQUEMENT après qu'un humain a prouvé son droit.** La preuve
        est vérifiée par la route, pas ici : ce qui arrive jusqu'à cette méthode
        est déjà approuvé. Rend `None` si la demande est inconnue, expirée ou
        déjà consommée — trois cas indiscernables de l'extérieur, à dessein.

        **Le code émis est un secret NEUF, jamais la référence de demande.**
        Les deux sont opaques mais pas de même nature : la référence a circulé
        dans l'URL de l'écran, donc dans l'historique du navigateur et
        potentiellement dans un `Referer`. Le code, lui, s'échange contre des
        jetons. Promouvoir la référence en code laisserait quiconque a vu
        l'URL de l'écran courir après l'utilisateur pour dépenser son code.

        Le `state` est réinjecté ici, et c'est le seul endroit du dépôt où il
        ressort : mesuré, le SDK ne le propage que sur le chemin d'erreur.
        Qu'il ne quitte jamais le provider est voulu — la route n'a pas à le
        manipuler, donc pas d'occasion de le perdre en chemin.
        """
        code = secrets.token_urlsafe(_TOKEN_BYTES)
        async with self._sessions()() as session:
            row = await session.get(OAuthAuthorizationCode, pending)
            if row is None or _expired(row.expires_at):
                return None
            # La demande devient un code : on ne garde pas les deux lignes. Le
            # `delete` et l'`add` sont dans la MÊME transaction — sinon une
            # coupure entre les deux laisserait une demande consommée sans
            # code émis, et l'utilisateur face à un rappel muet.
            redirect_uri, state = row.redirect_uri, row.state
            session.add(
                OAuthAuthorizationCode(
                    code=code,
                    client_id=row.client_id,
                    scopes=row.scopes,
                    redirect_uri=row.redirect_uri,
                    redirect_uri_provided_explicitly=row.redirect_uri_provided_explicitly,
                    code_challenge=row.code_challenge,
                    resource=row.resource,
                    state=row.state,
                    expires_at=_now() + AUTHORIZATION_CODE_TTL,
                )
            )
            await session.delete(row)
            await session.commit()

        return construct_redirect_uri(redirect_uri, code=code, state=state)

    async def count_rows(self) -> tuple[int, int]:
        """(codes, jetons) — sert aux tests et au diagnostic, jamais au flux."""
        async with self._sessions()() as session:
            codes = len((await session.execute(select(OAuthAuthorizationCode))).all())
            tokens = len((await session.execute(select(OAuthToken))).all())
        return codes, tokens
