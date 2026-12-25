"""L'écran de consentement : la seule porte par laquelle un code est émis.

C'est la réponse à la question que la Phase 0 avait laissée ouverte —
**comment un humain prouve qu'il a le droit**. Les huit autres méthodes du
provider sont du stockage ; celle-ci est une décision.

Arbitrage rendu : la preuve est la **clé partagée existante**, saisie dans un
formulaire. Pas de nouveau secret, pas de base d'utilisateurs, pas de mot de
passe à gérer. Un utilisateur, une clé.

---

## Ce que cette PR monte, et ce qu'elle NE monte pas

Elle monte `/authorize/consent`, et rien d'autre. `/authorize`, `/token` et
les métadonnées sont des routes du SDK, câblées à la PR suivante.

Conséquence directe, et c'est ce qui rend cette PR sûre à déployer seule :
**rien ne peut créer de demande en attente**. Le seul producteur est
`provider.authorize()`, que seule la route `/authorize` du SDK appelle, et
elle n'existe pas encore. L'écran est donc joignable et n'a rien à consentir —
toute référence présentée est inconnue, donc refusée. Vérifiable au `curl` :
l'écran répond, et n'émet jamais de code.

## Trois règles sur la clé, et pourquoi chacune

**Jamais dans l'URL.** Le formulaire est en POST. Une clé en query string
entrerait dans l'historique du navigateur, dans le `Referer` envoyé au domaine
suivant — qui est claude.ai — et dans les journaux d'accès de Railway. Aucun
de ces trois endroits ne s'efface, et l'un d'eux est un tiers. Une clé glissée
malgré tout dans l'URL n'est pas seulement inutile ici : elle est **ignorée**,
sans quoi la règle ne serait qu'une convention.

**Jamais dans un journal.** Ni en succès, ni en échec — et l'échec est le cas
où l'on est tenté de journaliser « ce qu'il a envoyé ». Une clé presque juste,
recopiée dans un log, est une clé publiée. On journalise l'ÉTAT
(« absente », « invalide », « valide »), jamais la valeur, par le même helper
que le middleware.

**Comparée par `compare_digest`.** Le `==` naïf s'arrête au premier octet
différent, et le temps qu'il met fuit la longueur du préfixe correct. Le
risque est théorique sur un lien Internet bruité ; le coût de s'en prémunir
est nul.

## La dégradation va vers le REFUS, à rebours du reste du dépôt

Partout ailleurs, une variable absente désactive une fonction et laisse
l'application tourner. Ici, `FINTERMINAL_API_KEY` absente fait répondre 503,
et surtout jamais 302. Auto-approuver faute de clé rendrait l'ouverture
indiscernable de la dégradation gracieuse, et l'API serait offerte à quiconque
connaît le `client_id` — qui n'est pas un secret, il circule dans l'URL
d'autorisation.
"""

from __future__ import annotations

import logging
from html import escape

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import config
from app.middleware import presented_key_state
from app.services.oauth_provider import CONSENT_PATH, FinTerminalOAuthProvider

logger = logging.getLogger(__name__)

router = APIRouter(tags=["oauth"])

# En-têtes posés sur TOUTE réponse de l'écran, y compris les refus.
#
# `no-store` : l'URL porte la référence de demande, et la page porte un champ
# de mot de passe. Ni l'une ni l'autre n'a sa place dans le cache d'un
# navigateur ou d'un proxy.
#
# `no-referrer` : sans lui, la référence de demande partirait dans l'en-tête
# `Referer` de la requête suivante — c'est-à-dire vers claude.ai, un domaine
# tiers, qui n'a pas à connaître autre chose que le code qu'on lui rend.
# D247. La CSP n'ajoute aucune contrainte : elle IMPOSE ce que `_page`
# promet déjà dans sa docstring — ni script, ni feuille de style, ni image
# distante. Il n'y a donc rien à casser. `style-src 'unsafe-inline'` est le
# seul relâchement, et il est VOULU : la feuille est en ligne par décision,
# une ressource externe sur la page qui reçoit la clé serait un tiers de
# plus dans la confidence. `frame-ancestors` ferme le détournement de clic
# sur le seul écran du terminal qui reçoive une clé ; `X-Frame-Options`
# double la garde pour les lecteurs qui ignorent la première.
_NO_LEAK_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
    "X-Frame-Options": "DENY",
}


def _provider(request: Request) -> FinTerminalOAuthProvider:
    """Le provider de l'application, ou un neuf à défaut.

    Lu sur `app.state` quand le cycle de vie l'y a posé (ce que fera la PR de
    câblage), construit sinon. Il est sans état — sa fabrique de sessions est
    lue à l'appel — donc en construire un ne coûte rien et n'ouvre aucun
    risque de divergence.
    """
    existing = getattr(request.app.state, "oauth_provider", None)
    return existing or FinTerminalOAuthProvider()


def _page(body: str, status_code: int) -> HTMLResponse:
    """Une page autonome : ni script, ni feuille de style, ni image distante.

    Tout est en ligne. Une ressource externe sur la page qui reçoit la clé
    serait un tiers de plus dans la confidence, pour de la mise en forme.
    """
    return HTMLResponse(
        status_code=status_code,
        headers=_NO_LEAK_HEADERS,
        content=(
            "<!doctype html><html lang=fr><head><meta charset=utf-8>"
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="referrer" content="no-referrer">'
            "<title>FinTerminal — autorisation</title><style>"
            "body{font:16px/1.5 system-ui,sans-serif;max-width:34rem;"
            "margin:4rem auto;padding:0 1.5rem;color:#111}"
            "h1{font-size:1.3rem}"
            "dl{background:#f5f5f5;padding:1rem;border-radius:6px}"
            "dt{font-weight:600;font-size:.85rem;color:#555}"
            "dd{margin:0 0 .75rem;word-break:break-all;font-family:monospace}"
            "dd:last-child{margin-bottom:0}"
            "input{width:100%;padding:.6rem;font-size:1rem;box-sizing:border-box;"
            "border:1px solid #bbb;border-radius:4px}"
            "button{margin-top:1rem;padding:.6rem 1.2rem;font-size:1rem;"
            "background:#111;color:#fff;border:0;border-radius:4px;cursor:pointer}"
            ".err{color:#b00020;font-weight:600}"
            "</style></head><body>" + body + "</body></html>"
        ),
    )


def _refusal(title: str, detail: str, status_code: int) -> HTMLResponse:
    return _page(f"<h1>{title}</h1><p>{detail}</p>", status_code)


_UNKNOWN_REQUEST = (
    "Demande inconnue ou expirée",
    "Cette demande d'autorisation n'existe pas, a expiré, ou a déjà été "
    "utilisée. Relancez la connexion depuis Claude.",
)

_NO_STORAGE = (
    "Autorisation indisponible",
    "Le serveur n'a pas de stockage configuré : aucune autorisation ne peut "
    "être accordée.",
)


def _unavailable(request: Request) -> HTMLResponse | None:
    """Refus propre quand le stockage manque — 503, jamais 500.

    Sans `DATABASE_URL`, la fabrique de sessions vaut `None` et l'appeler
    lèverait un `TypeError`. Un 500 annoncerait un bug là où il n'y a qu'une
    variable absente, et le front le retenterait trois fois.
    """
    if _provider(request).storage_available():
        return None
    logger.error(
        "Consentement OAuth impossible : DATABASE_URL absente — "
        "les codes n'ont nulle part où être rangés"
    )
    return _refusal(*_NO_STORAGE, status_code=503)


def _form(pending: str, scopes: list[str], resource: str | None, error: str) -> str:
    """Le formulaire. Le champ de clé est TOUJOURS vide.

    Le re-remplir après un échec recopierait la valeur présentée dans le HTML
    servi — c'est-à-dire dans la page, dans le cache, et dans la mémoire du
    navigateur — pour économiser une frappe.
    """
    # D247 : `resource` vient de la query string de /authorize et traverse
    # `AuthorizationParams` SANS être normalisée — mesuré le 2026-12-25 :
    # `<`, `>`, `"` et `'` survivent tous intacts à `str(params.resource)`.
    # Échappée et non supprimée : la personne qui autorise doit LIRE la
    # ressource, c'est elle qui décide.
    resource_row = (
        f"<dt>Ressource</dt><dd>{escape(resource)}</dd>" if resource else ""
    )
    return (
        "<h1>Autoriser l'accès à FinTerminal</h1>"
        "<p>Claude demande l'accès aux outils FinTerminal en lecture seule.</p>"
        f"<dl><dt>Portée</dt><dd>{escape(' '.join(scopes)) or '—'}</dd>{resource_row}</dl>"
        f"{error}"
        f'<form method="post" action="{CONSENT_PATH}">'
        f'<input type="hidden" name="request" value="{escape(pending)}">'
        '<label for="key">Clé d\'accès FinTerminal</label>'
        '<input id="key" name="key" type="password" autocomplete="off" '
        'autofocus required>'
        "<button type=submit>Autoriser</button>"
        "</form>"
    )


@router.get(CONSENT_PATH, response_class=HTMLResponse, include_in_schema=False)
async def consent_form(request: Request) -> HTMLResponse:
    """Affiche le formulaire, et n'émet jamais rien.

    Aucune clé n'est lue ici, y compris si l'appelant en glisse une dans la
    query string : un GET ne consent pas. C'est ce qui rend la règle « jamais
    dans l'URL » vérifiable au lieu d'être une convention d'écriture.
    """
    if (unavailable := _unavailable(request)) is not None:
        return unavailable

    pending = request.query_params.get("request")
    if not pending:
        return _refusal(*_UNKNOWN_REQUEST, status_code=400)

    demande = await _provider(request).load_pending(pending)
    if demande is None:
        return _refusal(*_UNKNOWN_REQUEST, status_code=400)

    return _page(_form(pending, demande.scopes, demande.resource, ""), 200)


# `response_model=None` : la route rend soit une page, soit une redirection, et
# FastAPI tenterait sinon de bâtir un modèle Pydantic sur cette union de
# réponses — ce qui échoue à l'import, donc au boot.
@router.post(CONSENT_PATH, include_in_schema=False, response_model=None)
async def consent_submit(
    request: Request,
    key: str = Form(default=""),
    pending: str = Form(default="", alias="request"),
) -> HTMLResponse | RedirectResponse:
    """Vérifie la preuve, puis frappe le code — dans cet ordre, jamais l'inverse.

    Le provider n'est appelé qu'une fois la clé validée : ce qui atteint
    `grant_consent` est déjà approuvé. Un échec ne consomme rien et ne laisse
    rien derrière lui que l'utilisateur puisse rejouer.
    """
    if (unavailable := _unavailable(request)) is not None:
        return unavailable

    expected = config.API_SHARED_KEY
    if expected is None:
        # Refus, et non laisser-passer : cf. l'en-tête du module.
        logger.error(
            "Consentement OAuth impossible : FINTERMINAL_API_KEY absente — "
            "aucune preuve n'est vérifiable, donc rien n'est autorisé"
        )
        return _refusal(
            "Autorisation indisponible",
            "Le serveur n'a pas de clé d'accès configurée : aucune "
            "autorisation ne peut être accordée.",
            status_code=503,
        )

    state = presented_key_state(key, expected)
    if state != "valide":
        # L'état, jamais la valeur. Ni celle attendue, ni celle présentée.
        logger.warning(
            "Consentement OAuth refusé : clé %s (client=%s)",
            state,
            request.client.host if request.client else "inconnu",
        )
        if not pending:
            return _refusal(*_UNKNOWN_REQUEST, status_code=400)
        demande = await _provider(request).load_pending(pending)
        if demande is None:
            return _refusal(*_UNKNOWN_REQUEST, status_code=400)
        return _page(
            _form(
                pending,
                demande.scopes,
                demande.resource,
                '<p class="err">Clé refusée.</p>',
            ),
            401,
        )

    target = await _provider(request).grant_consent(pending)
    if target is None:
        return _refusal(*_UNKNOWN_REQUEST, status_code=400)

    logger.info("Consentement OAuth accordé, code émis")
    # 302 et pas 307 : le rappel du client est un GET, et 307 rejouerait le
    # POST — donc la clé — vers claude.ai.
    return RedirectResponse(target, status_code=302, headers=_NO_LEAK_HEADERS)
