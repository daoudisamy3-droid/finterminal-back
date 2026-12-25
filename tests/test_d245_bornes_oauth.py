"""D245 (F61) — les bornes du serveur d'autorisation, et le refus d'audience.

**Le SDK ne borne RIEN, et ces tests le MESURENT plutôt que de le supposer** :
le premier relit son propre modèle. C'est ce qui empêche de garder ces gardes
par habitude le jour où le SDK les posera lui-même — ce jour-là, le test dira
que la raison d'être a disparu.

Trois familles :

1. **Le défi PKCE** : sa longueur est DÉRIVÉE, pas budgétée. Un test la
   RECALCULE sur toutes les longueurs de vérificateur légales.
2. **Les budgets** (`state`, `scope`, `resource`) : des plafonds, et les tests
   les désignent comme tels.
3. **L'audience** (RFC 8707) : les graphies licites passent, un autre hôte ou
   un autre chemin sont refusés. Les deux moitiés comptent — un refus trop
   strict couperait le connecteur réel.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import string

import pytest
from mcp.server.auth.provider import AuthorizationParams, AuthorizeError
from pydantic import AnyUrl

from app import config
from app.services.oauth_provider import (
    _canonique,
    _refuser_audience_etrangere,
    _refuser_hors_bornes,
)

VERIFIER_ALPHABET = string.ascii_letters + string.digits + "-._~"


def defi_de(verifier: str) -> str:
    """`BASE64URL(SHA256(verifier))`, sans bourrage — RFC 7636 § 4.2."""
    brut = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(brut).decode("ascii").rstrip("=")


def params(**kw: object) -> AuthorizationParams:
    base: dict[str, object] = {
        "state": "x",
        "scopes": ["mcp"],
        "code_challenge": defi_de("v" * 43),
        "redirect_uri": AnyUrl("https://claude.ai/api/mcp/auth_callback"),
        "redirect_uri_provided_explicitly": True,
        "resource": None,
    }
    base.update(kw)
    return AuthorizationParams(**base)  # type: ignore[arg-type]


# --- 1. La raison d'être : le SDK ne borne rien -----------------------------


def test_le_SDK_ne_borne_AUCUN_de_ces_champs_et_c_est_la_raison_de_ces_gardes():
    """Mesuré, pas supposé — et ce test est la date de péremption des gardes."""
    from mcp.server.auth.handlers.authorize import AuthorizationRequest

    for nom in ("state", "code_challenge", "scope", "resource", "client_id"):
        champ = AuthorizationRequest.model_fields[nom]
        bornes = [
            m
            for m in champ.metadata
            if getattr(m, "max_length", None) is not None
            or getattr(m, "pattern", None) is not None
        ]
        assert bornes == [], (
            f"le SDK borne maintenant {nom} ({bornes}) : relire si notre garde "
            "a encore une raison d'être"
        )


# --- 2. Le défi PKCE : une longueur DÉRIVÉE ---------------------------------


def test_la_longueur_du_defi_est_DERIVEE_et_ce_test_la_RECALCULE():
    """43, sur TOUTES les longueurs de vérificateur légales (RFC 7636 § 4.1)."""
    longueurs = set()
    for n in range(43, 129):
        verifier = "".join(secrets.choice(VERIFIER_ALPHABET) for _ in range(n))
        defi = defi_de(verifier)
        longueurs.add(len(defi))
        assert set(defi) <= set(string.ascii_letters + string.digits + "-_")
    assert longueurs == {config.OAUTH_CODE_CHALLENGE_LENGTH}, longueurs


def test_un_defi_conforme_passe_avec_ou_sans_bourrage():
    """Le bourrage est interdit par la RFC mais toléré : le refuser ne gagne rien."""
    _refuser_hors_bornes(params())
    brut = hashlib.sha256(b"v").digest()
    avec = base64.urlsafe_b64encode(brut).decode("ascii")
    assert avec.endswith("=") and len(avec) == 44
    _refuser_hors_bornes(params(code_challenge=avec))


@pytest.mark.parametrize(
    "defi",
    ["", "abc", "a" * 42, "a" * 44, "a" * 42 + "+", "a" * 42 + "/"],
    ids=["vide", "court", "42", "44", "plus", "slash"],
)
def test_un_defi_malforme_est_refuse(defi: str):
    with pytest.raises(AuthorizeError) as capture:
        _refuser_hors_bornes(params(code_challenge=defi))
    assert capture.value.error == "invalid_request"
    assert "code_challenge" in (capture.value.error_description or "")


# --- 3. Les budgets ---------------------------------------------------------


def test_le_state_est_borne_et_la_borne_est_un_BUDGET():
    """Et la marge est de deux ordres de grandeur sur un jeton anti-CSRF."""
    _refuser_hors_bornes(params(state="s" * config.OAUTH_STATE_MAX_LENGTH))
    with pytest.raises(AuthorizeError) as capture:
        _refuser_hors_bornes(params(state="s" * (config.OAUTH_STATE_MAX_LENGTH + 1)))
    assert capture.value.error == "invalid_request"
    assert str(config.OAUTH_STATE_MAX_LENGTH) in (capture.value.error_description or "")
    assert config.OAUTH_STATE_MAX_LENGTH >= 64 * 10


def test_un_state_absent_n_est_pas_un_state_trop_long():
    """`None` traverse : la RFC 6749 ne l'exige pas."""
    _refuser_hors_bornes(params(state=None))


def test_le_scope_borne_sort_en_invalid_scope_et_pas_en_invalid_request():
    """Le code dit QUEL champ fâche : c'est tout ce que le client peut corriger."""
    with pytest.raises(AuthorizeError) as capture:
        _refuser_hors_bornes(params(scopes=["s" * (config.OAUTH_SCOPE_MAX_LENGTH + 1)]))
    assert capture.value.error == "invalid_scope"


def test_la_resource_est_bornee_en_longueur_avant_toute_comparaison():
    with pytest.raises(AuthorizeError) as capture:
        _refuser_hors_bornes(
            params(resource="https://x.test/" + "a" * config.OAUTH_RESOURCE_MAX_LENGTH)
        )
    assert capture.value.error == "invalid_request"


def test_le_refus_passe_par_AuthorizeError_et_JAMAIS_par_autre_chose():
    """Le SDK le traduit en redirection d'erreur ; autre chose sortirait en 500."""
    with pytest.raises(AuthorizeError) as capture:
        _refuser_hors_bornes(params(code_challenge="trop court"))
    sept = {
        "invalid_request",
        "unauthorized_client",
        "access_denied",
        "unsupported_response_type",
        "invalid_scope",
        "server_error",
        "temporarily_unavailable",
    }
    assert capture.value.error in sept


# --- 4. L'audience (RFC 8707) -----------------------------------------------


def test_le_SDK_ne_compare_RIEN_et_c_est_la_raison_de_cette_garde():
    """Son gestionnaire recopie `resource` tel quel. Mesuré dans sa source."""
    import inspect

    import mcp.server.auth.handlers.authorize as handler

    source = inspect.getsource(handler)
    assert "resource=auth_request.resource" in source
    assert "invalid_target" not in source


def test_invalid_target_n_existe_PAS_dans_ce_SDK_et_c_est_pour_ca_qu_on_dit_invalid_request():
    """Le code exact de la RFC 8707 § 2.2 n'est pas servable : on le dit."""
    import typing

    import mcp.server.auth.provider as provider

    codes = set(typing.get_args(provider.AuthorizationErrorCode))
    assert "invalid_target" not in codes, (
        "le SDK sert maintenant invalid_target : utiliser le code exact"
    )


@pytest.fixture
def emetteur(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(config, "OAUTH_ISSUER_URL", "https://back.example.com")
    from app.oauth_wiring import mcp_resource_url

    attendue = mcp_resource_url()
    assert attendue is not None
    return attendue


@pytest.mark.parametrize(
    "graphie",
    [
        "https://back.example.com/mcp",
        "https://back.example.com/mcp/",
        "HTTPS://Back.Example.COM/mcp",
        "https://BACK.example.com/mcp/",
    ],
    ids=["exacte", "barre finale", "casse", "les deux"],
)
def test_les_graphies_QUI_NE_CHANGENT_PAS_l_audience_passent(
    emetteur: str, graphie: str
):
    """Moitié indispensable : un refus trop strict couperait le connecteur réel.

    Rien n'a jamais relevé la forme exacte qu'envoie claude.ai.
    """
    _refuser_audience_etrangere(params(resource=graphie))


@pytest.mark.parametrize(
    "etrangere",
    [
        "https://attaquant.test/mcp",
        "https://back.example.com.attaquant.test/mcp",
        "https://back.example.com/mcp/autre",
        "https://back.example.com",
        "http://back.example.com/mcp",
    ],
    ids=["autre hote", "suffixe trompeur", "chemin plus profond", "origine nue", "schema"],
)
def test_une_audience_ETRANGERE_est_refusee(emetteur: str, etrangere: str):
    """Un jeton d'audience étrangère est un identifiant qui n'aurait jamais dû exister."""
    with pytest.raises(AuthorizeError) as capture:
        _refuser_audience_etrangere(params(resource=etrangere))
    assert capture.value.error == "invalid_request"
    assert emetteur in (capture.value.error_description or "")


def test_sans_emetteur_configure_il_n_y_a_rien_a_comparer_et_on_ne_refuse_pas(
    monkeypatch: pytest.MonkeyPatch,
):
    """Refuser ici serait refuser pour une absence de configuration."""
    monkeypatch.setattr(config, "OAUTH_ISSUER_URL", None)
    _refuser_audience_etrangere(params(resource="https://attaquant.test/mcp"))


def test_une_resource_absente_traverse(emetteur: str):
    """RFC 8707 : l'indicateur est facultatif."""
    _refuser_audience_etrangere(params(resource=None))


def test_la_canonisation_ne_touche_JAMAIS_le_chemin():
    """Elle ne normalise que ce qui ne change pas l'audience."""
    assert _canonique("HTTPS://A.TEST/mcp/") == _canonique("https://a.test/mcp")
    assert _canonique("https://a.test/mcp") != _canonique("https://a.test/MCP")
    assert _canonique("https://a.test/mcp") != _canonique("https://a.test/mcp/autre")
    assert _canonique("pas-une-url") == "pas-une-url"


# --- 5. Les deux gardes sont bien dans le chemin ----------------------------


def test_authorize_appelle_les_DEUX_gardes_avant_de_RIEN_stocker():
    """Stocker puis refuser laisserait une ligne pour une demande refusée."""
    import ast
    import pathlib

    source = pathlib.Path("app/services/oauth_provider.py").read_text(encoding="utf-8")
    arbre = ast.parse(source)
    classe = next(
        n
        for n in arbre.body
        if isinstance(n, ast.ClassDef) and n.name == "FinTerminalOAuthProvider"
    )
    methode = next(
        m
        for m in classe.body
        if isinstance(m, ast.AsyncFunctionDef) and m.name == "authorize"
    )
    appels = [
        n.func.id
        for n in ast.walk(methode)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    ]
    assert "_refuser_hors_bornes" in appels
    assert "_refuser_audience_etrangere" in appels
    corps = [ast.dump(n) for n in methode.body]
    rang_garde = max(
        i for i, d in enumerate(corps) if "_refuser_audience_etrangere" in d
    )
    rang_stockage = next(i for i, d in enumerate(corps) if "_store_pending" in d)
    assert rang_garde < rang_stockage


def test_la_classe_porte_toujours_ses_methodes():
    """Garde de structure : une fonction au ras de la marge clôt la classe en silence.

    Rencontré en écrivant ce lot — les gardes, insérées dans le corps de la
    classe, en ont sorti les quinze méthodes suivantes **sans aucune erreur
    d'import**. Rien ne l'aurait dit.
    """
    from app.services.oauth_provider import FinTerminalOAuthProvider as P

    for nom in (
        "authorize",
        "load_authorization_code",
        "exchange_authorization_code",
        "load_access_token",
        "grant_consent",
        "exchange_refresh_token",
        "revoke_token",
    ):
        assert callable(getattr(P, nom, None)), nom


def test_aucun_fichier_de_test_OAuth_ne_passe_un_defi_que_la_garde_REFUSE():
    """Les trois fichiers d'OAuth doivent porter de VRAIS défis S256.

    Ils passaient « challenge-pkce », 14 caractères, et c'est la CI seule qui
    l'a vu : `test_oauth_consent.py` exige Postgres, donc **65 des 155 tests de
    cette famille sont ignorés sur ce poste** et la suite locale rendait 387
    passés pendant que la CI échouait. Pour cette famille, la suite locale
    n'est pas un garde-fou.

    Ce test-ci ne demande aucune base : il relit les trois fichiers et passe
    chaque `code_challenge` littéral par la garde elle-même. Un placeholder
    réintroduit dans n'importe lequel des trois tombe ici tout de suite, et pas
    un quart d'heure plus tard en CI.

    Il vaut aussi pour le TRANSPORT du refus : un défi refusé dans ces
    fichiers-là remonte à travers le gestionnaire de contexte de `TestClient`,
    où une `AuthorizeError` — dataclass GELÉE du SDK — dégénère en
    `FrozenInstanceError` (dette D279). Le symptôme ne nomme alors plus sa
    cause, et c'est ce qui rend ce garde-fou-ci utile.
    """
    import pathlib as _pathlib
    import re

    fichiers = (
        "tests/test_oauth_consent.py",
        "tests/test_oauth_provider.py",
        "tests/test_oauth_wiring.py",
    )
    vus = 0
    for nom in fichiers:
        source = _pathlib.Path(nom).read_text(encoding="utf-8")
        for defi in re.findall(r'code_challenge\s*=\s*"([^"]+)"', source):
            vus += 1
            # La garde ELLE-MÊME, jamais une copie de sa règle.
            _refuser_hors_bornes(params(code_challenge=defi))
    # Et les trois fichiers en portent bien, sinon ce test ne vérifie rien.
    assert vus >= 3, vus
