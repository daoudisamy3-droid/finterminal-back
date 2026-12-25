"""D279 — le défi PKCE des tests, et pourquoi la CI seule l'a vu.

`/authorize` refuse depuis `#1347` un `code_challenge` qui n'est pas un vrai
défi S256 (43 caractères base64url, `_S256_CHALLENGE` dans
`app/services/oauth_provider.py`). Trois fichiers de test passaient encore
« challenge-pkce », 14 caractères : la CI rendait **99 échecs**.

**Et la suite locale ne pouvait pas le voir.** `tests/test_oauth_consent.py`
exige Postgres ; sur un poste sans base, **65 tests de cette famille sont
ignorés** et la suite rend « tout passe » pendant que la CI échoue. Pour cette
famille, la suite locale n'est pas un garde-fou — c'est le pendant exact de
D280, où c'est la CI qui ne voyait pas ce que le poste voit.

Ce fichier-ci ne demande **aucune base** : il relit les trois fichiers et passe
chaque défi par la garde elle-même. Mesures :
`docs/phase0/d279-defi-pkce-des-tests.md`.
"""

import hashlib
import base64
import pathlib
import re

import pytest

from app.services.oauth_provider import _S256_CHALLENGE

#: Le vérifieur et le défi de la RFC 7636 §4.2, que `#1347` a posés dans les
#: trois fichiers. On les RECALCULE plutôt que de les recopier : un défi juste
#: recopié de travers passerait la forme et serait invérifiable par `/token`.
VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"

FICHIERS = (
    "tests/test_oauth_consent.py",
    "tests/test_oauth_provider.py",
    "tests/test_oauth_wiring.py",
)

#: La SEULE occurrence littérale tolérée, avec sa raison MESURÉE.
#: `test_d247_the_hostile_resource_survives_pydantic_untouched` construit un
#: `AuthorizationParams` **directement** et ne le fait jamais traverser
#: `/authorize` : il vérifie que pydantic ne normalise pas une URL hostile, et
#: la valeur du défi n'y joue aucun rôle. L'exiger valide ici serait un faux
#: positif — exactement la faute que ce lot corrige ailleurs.
EXCEPTIONS = {
    ("tests/test_oauth_consent.py", "challenge-pkce"): (
        "construit AuthorizationParams sans passer par la garde"
    ),
}

RACINE = pathlib.Path(__file__).parent.parent


def _defi_attendu() -> str:
    brut = hashlib.sha256(VERIFIER.encode("ascii")).digest()
    return base64.urlsafe_b64encode(brut).decode("ascii").rstrip("=")


def test_le_defi_des_trois_fichiers_est_RECALCULE_depuis_son_verifieur():
    """RFC 7636 §4.2 : le défi est `BASE64URL(SHA256(verifier))`, sans remplissage.

    43 caractères, et c'est ce que la garde exige. Un défi de 42 ou 44, ou dans
    l'alphabet base64 standard, est refusé — c'est mesuré dans
    `tests/test_d245_bornes_authorize.py`.
    """
    attendu = _defi_attendu()
    assert len(attendu) == 43, len(attendu)
    assert _S256_CHALLENGE.fullmatch(attendu)

    for nom in FICHIERS:
        source = (RACINE / nom).read_text(encoding="utf-8")
        trouve = re.search(r'^CHALLENGE = "([^"]+)"', source, re.MULTILINE)
        assert trouve, f"{nom} ne définit aucun CHALLENGE"
        assert trouve.group(1) == attendu, (nom, trouve.group(1))


@pytest.mark.parametrize("nom", FICHIERS, ids=lambda n: n.rsplit("/", 1)[-1])
def test_aucun_defi_litteral_ne_contourne_la_garde(nom):
    """Un placeholder réintroduit tombe ICI, pas un quart d'heure plus tard en CI.

    La garde est appelée telle quelle, jamais une copie de sa règle : deux
    écritures de la même borne divergeraient sans qu'un test casse.
    """
    source = (RACINE / nom).read_text(encoding="utf-8")
    for defi in re.findall(r'code_challenge=\s*"([^"]+)"', source):
        if (nom, defi) in EXCEPTIONS:
            continue
        assert _S256_CHALLENGE.fullmatch(defi), (
            f"{nom} passe le défi {defi!r}, que /authorize REFUSE. "
            "Utiliser la constante CHALLENGE du fichier, ou inscrire "
            "l'occurrence dans EXCEPTIONS avec sa raison mesurée."
        )


def test_les_trois_fichiers_portent_bien_des_defis_a_verifier():
    """Sans ce contrôle, le test ci-dessus passerait sur des fichiers vides."""
    total = 0
    for nom in FICHIERS:
        source = (RACINE / nom).read_text(encoding="utf-8")
        total += len(re.findall(r"code_challenge=", source))
    assert total >= 6, total


def test_chaque_exception_nomme_sa_raison_et_existe_encore():
    """Une exception qui ne sert plus doit être RETIRÉE, pas oubliée.

    Le jour où ce test tombe, l'occurrence a été corrigée ailleurs : enlever
    l'entrée plutôt que de la laisser couvrir un cas disparu.
    """
    for (nom, defi), raison in EXCEPTIONS.items():
        assert raison.strip(), (nom, defi)
        source = (RACINE / nom).read_text(encoding="utf-8")
        assert f'code_challenge="{defi}"' in source, (
            f"{nom} ne porte plus {defi!r} : retirer l'entrée d'EXCEPTIONS."
        )
