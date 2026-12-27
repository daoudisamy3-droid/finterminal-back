"""Le resolveur de rebase du contournement D298 : ce qu'il PROMET de ne pas faire.

Ces tests ne lancent aucun rebase -- ils liraient un depot dans un etat qu'on ne
controle pas. Ils verrouillent les trois promesses de la docstring, parce que ce
sont elles qui rendent le script sur : ne pas toucher au code, ne pas pousser, ne
pas pretendre recalculer la barre.
"""

import ast
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SCRIPT = RACINE / "scripts" / "rebase_lot.py"


def _src() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_le_script_ne_touche_QUE_les_deux_fichiers_de_la_file():
    """Un conflit sur du code demande une lecture, pas une regle."""
    src = _src()
    assert 'FILES = ("docs/chantiers.md", "docs/etat-chantiers.json")' in src
    assert "conflit hors fichiers de file" in src, (
        "le script doit REFUSER un conflit qui sort des deux fichiers de file"
    )


def test_le_script_ne_POUSSE_jamais():
    """Le --force-with-lease reste une decision, pas un effet de bord."""
    arbre = ast.parse(_src())
    appels = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str):
            if noeud.value in ("push", "--force", "--force-with-lease"):
                appels.append(noeud.value)
    assert not appels, f"le script contient {appels} : il ne doit rien pousser"


def test_le_script_ne_PRETEND_PAS_recalculer_la_barre():
    """C'est la barre qui fait tomber la CI, et elle se recalcule a part.

    Un script qui la recalculerait au passage donnerait l'illusion que le rebase
    suffit -- or c'est l'oubli du recalcul qui a fait rougir quatre CI le 27/12.
    """
    src = _src()
    assert "format_etat_chantiers" in src, (
        "la docstring doit NOMMER la commande de recalcul, pour qu'on la lance"
    )
    arbre = ast.parse(src)
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Constant) and noeud.value == "format_etat_chantiers":
            raise AssertionError(
                "format_etat_chantiers apparaît comme VALEUR exécutable : le script "
                "doit la citer en documentation, jamais la lancer"
            )


def test_le_script_NOMME_la_dette_qu_il_contourne():
    """Un contournement sans sa dette se lit comme une solution."""
    src = _src()
    assert "D298" in src and "#1408" in src
    assert "IL N'EST PAS\nCORRIGE" in src or "N'EST PAS CORRIGE" in src.replace("\n", " "), (
        "le script doit dire que le défaut n'est PAS corrigé"
    )


def test_le_script_REFUSE_une_reference_ambigue():
    """Il recopie une ligne : deux lignes portant la meme reference l'arreteraient."""
    src = _src()
    assert 'assert len(out) == 1' in src, "une référence en double doit lever"
    assert "lignes de main" in src or "dans la version de main" in src, (
        "la vérification côté main doit exister : le script écrase ce que main écrit"
    )
