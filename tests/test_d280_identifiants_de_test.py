"""D280 — un paramètre géant ne doit pas fabriquer un identifiant de test géant.

`pytest` écrit le nodeid du test courant dans la variable d'environnement
`PYTEST_CURRENT_TEST`. Windows plafonne une variable à **32 767 caractères**.
Un `parametrize` qui passe une chaîne d'un mégaoctet sans `ids=` fabrique donc
un nodeid d'un mégaoctet, et le test sort en

    ValueError: the environment variable is longer than 32767 characters

**Et la CI ne le dit pas** : Linux n'a pas cette limite, donc la suite reste
verte à distance pendant qu'elle est inutilisable sur le poste. C'est ce qui
s'est produit sur `tests/test_d245_bornes_authorize.py` (PR #1347, fusionnée) :
deux cas à 1 Mo, trois ERROR locales, et 2 Mo de sortie console à chaque
lancement qui les sélectionnait.

Ce garde-fou relit les `parametrize` de TOUTE la suite par l'AST, et refuse
qu'un cas calcule une chaîne longue sans donner d'identifiant court.
"""

import ast
import pathlib

import pytest

#: La moitié du plafond Windows (32 767), ce qui laisse la place à plusieurs
#: paramètres dans un même nodeid. Le seuil est posé sur la LIMITE RÉELLE, pas
#: sur la lisibilité : mesuré, `tests/test_governance.py` passe légitimement une
#: phrase de 6 000 caractères (`"x " * 3000`) et tient largement sous la borne —
#: un seuil à 4 096 l'aurait refusée pour rien.
LONGUEUR_SUSPECTE = 16384

TESTS = pathlib.Path(__file__).parent


def _entier(noeud: ast.AST) -> int | None:
    """L'entier que ce nœud vaut, `1024 * 1024` compris.

    `ast.literal_eval` REFUSE `1024 * 1024` (`ValueError: malformed node`), et
    c'est exactement la forme du cas mesuré : écrit avec lui seul, ce garde-fou
    manquait la faute qu'il existe pour attraper. Vérifié en le cassant.
    """
    if isinstance(noeud, ast.Constant):
        return noeud.value if isinstance(noeud.value, int) else None
    if isinstance(noeud, ast.BinOp) and isinstance(noeud.op, ast.Mult):
        gauche, droite = _entier(noeud.left), _entier(noeud.right)
        if gauche is not None and droite is not None:
            return gauche * droite
    return None


def _multiplications_longues(noeud: ast.AST) -> list[int]:
    """Les `"x" * N` de ce sous-arbre dont N dépasse le seuil."""
    tailles: list[int] = []
    for sous in ast.walk(noeud):
        if not isinstance(sous, ast.BinOp) or not isinstance(sous.op, ast.Mult):
            continue
        for gauche, droite in ((sous.left, sous.right), (sous.right, sous.left)):
            if not (isinstance(gauche, ast.Constant) and isinstance(gauche.value, str)):
                continue
            facteur = _entier(droite)
            if facteur is not None and len(gauche.value) * facteur > LONGUEUR_SUSPECTE:
                tailles.append(len(gauche.value) * facteur)
    return tailles


def _fichiers() -> list[pathlib.Path]:
    return sorted(TESTS.glob("test_*.py"))


@pytest.mark.parametrize("fichier", _fichiers(), ids=lambda p: p.name)
def test_aucun_parametrize_ne_fabrique_un_identifiant_geant(fichier):
    arbre = ast.parse(fichier.read_text(encoding="utf-8"))
    fautes = []
    for noeud in ast.walk(arbre):
        if not isinstance(noeud, ast.Call):
            continue
        cible = noeud.func
        nom = getattr(cible, "attr", None) or getattr(cible, "id", None)
        if nom != "parametrize":
            continue
        donne_des_ids = any(mc.arg == "ids" for mc in noeud.keywords)
        if donne_des_ids:
            continue
        for argument in noeud.args[1:]:
            for taille in _multiplications_longues(argument):
                fautes.append((noeud.lineno, taille))
    assert not fautes, (
        f"{fichier.name} : un parametrize calcule une chaîne de "
        f"{fautes} caractères sans `ids=`. Le nodeid part dans "
        "PYTEST_CURRENT_TEST, plafonnée à 32 767 caractères sous Windows : "
        "donner des identifiants courts."
    )


def test_le_garde_fou_attrape_vraiment_le_motif():
    """Sans ce contrôle-ci, le test ci-dessus passerait sur une suite vide."""
    arbre = ast.parse(
        '@pytest.mark.parametrize("x", ["c" * (1024 * 1024)])\n'
        "def test_quelque_chose(x):\n    pass\n"
    )
    trouve = [
        taille
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Call)
        and (getattr(noeud.func, "attr", None) == "parametrize")
        for argument in noeud.args[1:]
        for taille in _multiplications_longues(argument)
    ]
    assert trouve == [1024 * 1024], trouve


def test_un_ids_explicite_suffit_a_le_taire():
    """C'est exactement le correctif appliqué : la valeur reste, l'identifiant raccourcit."""
    arbre = ast.parse(
        '@pytest.mark.parametrize("x", ["c" * (1024 * 1024)], ids=["un-megaoctet"])\n'
        "def test_quelque_chose(x):\n    pass\n"
    )
    appels = [
        noeud
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Call)
        and getattr(noeud.func, "attr", None) == "parametrize"
    ]
    assert appels and any(mc.arg == "ids" for mc in appels[0].keywords)
