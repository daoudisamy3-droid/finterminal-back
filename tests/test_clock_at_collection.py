"""Sonde structurelle : aucun test ne lit l'horloge à la COLLECTE.

Trois bombes à retardement de la même famille ont sauté dans ce dépôt, et les
trois tenaient à un seul geste : lire l'horloge au moment où pytest **collecte**,
puis juger le résultat au moment où il **exécute**. Entre les deux, la date peut
changer.

- `tests/test_macro_series_routes.py` (back #169) : deux paramètres valaient
  `date.today() + 1 jour`, et `parametrize` les évalue à la collecte. Un run qui
  enjambe minuit local rendait **200 au lieu de 422** — et laissait partir vers
  FRED et la BCE l'appel sortant que ces tests existent pour interdire. Deux
  assertions tombaient, pas une.
- `tests/test_analysts_yfinance.py` (back #168) : variante côté ROUTE, où
  l'horloge lue en ligne était jugée contre une fixture gelée. Celle-là ne
  reverdissait jamais et bloquait la CI de toute branche.
- `tests/test_estimate_revisions.py` (ce lot) : troisième exemplaire, resté
  **inerte**. Mesuré avant correction : il fallait reculer ses lignes de
  **26 jours** pour le faire rougir, parce que son panel était aux décalages 0,
  1, 2 et 40 jours quand ses bornes sont à 29 et 59 — le COMPTE ne pouvait pas
  témoigner de la borne. Un défaut qu'aucun panel ne voit n'est pas un défaut
  corrigé, c'est un défaut qui attend un panel.

**Ce que cette sonde refuse, et ce qu'elle laisse passer.** Elle refuse une
lecture d'horloge au niveau MODULE ou dans un DÉCORATEUR, parce que ces deux
emplacements sont évalués à l'import du fichier de test, c'est-à-dire à la
collecte. Elle laisse passer une lecture dans le CORPS d'un test : la fenêtre de
course y est de quelques microsecondes, et le dépôt en a un exemple assumé —
`tests/test_macro_extended.py` exerce la même garde de date future avec une
marge de `+2` jours lue dans le corps, donc sûre pour deux raisons
indépendantes.

**La règle n'est donc pas « ne lis pas l'horloge dans un test ».** C'est : ne la
lis pas à la COLLECTE pour la juger contre une horloge relue à l'EXÉCUTION. Les
deux conditions doivent être réunies pour que le défaut existe, et cette sonde
ferme la première.

Le remède, quand elle refuse : rendre l'horloge du module injectable (une
FONCTION, pas `date.today()` en ligne — cf. `analysts.now_utc`,
`macro.today_local`, `estimate_revisions.today_local`), la figer dans le test, et
épingler un jour GELÉ. Le test ne lit alors plus l'horloge du tout, ce qui est
strictement mieux que de rétrécir la fenêtre.
"""

from __future__ import annotations

import ast
import pathlib

# `today`, `now` et `utcnow` couvrent `date.today()`, `datetime.now()` et
# `datetime.utcnow()`. On ne cherche pas `time.time()` : ce dépôt ne s'en sert
# pas pour dater, et une sonde qui attrape ce qu'on n'écrit pas donne une
# fausse impression de couverture.
LECTURES_HORLOGE = {"today", "now", "utcnow"}

DOSSIER = pathlib.Path(__file__).parent


def _lectures(noeud: ast.AST) -> list[tuple[int, str]]:
    """Toute lecture d'horloge sous ce nœud, avec sa ligne et sa source."""
    out: list[tuple[int, str]] = []
    for n in ast.walk(noeud):
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr in LECTURES_HORLOGE
        ):
            out.append((n.lineno, ast.unparse(n)))
    return out


def _coupables(chemin: pathlib.Path) -> list[tuple[str, int, str]]:
    """Les lectures d'horloge évaluées à la COLLECTE de ce fichier."""
    arbre = ast.parse(chemin.read_text(encoding="utf-8"), filename=str(chemin))
    trouve: list[tuple[str, int, str]] = []
    for noeud in arbre.body:
        if isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            # Le CORPS est évalué à l'exécution — seuls les décorateurs comptent.
            for deco in noeud.decorator_list:
                for ligne, src in _lectures(deco):
                    trouve.append(("décorateur de " + noeud.name, ligne, src))
            continue
        for ligne, src in _lectures(noeud):
            trouve.append(("niveau module", ligne, src))
    return trouve


def test_no_test_file_reads_the_clock_at_COLLECTION_time():
    """Le défaut se ferme à la source : plus aucun site de collecte.

    Pas de liste d'exceptions, et c'est délibéré. Une exception se justifie par
    une marge — « il faudrait reculer de 26 jours » — et une marge n'est pas une
    garde : elle tient jusqu'au jour où quelqu'un ajoute une ligne près de la
    borne, sans que rien ne le prévienne.
    """
    fautifs: dict[str, list[tuple[str, int, str]]] = {}
    fichiers = sorted(DOSSIER.glob("test_*.py")) + sorted(DOSSIER.glob("conftest.py"))
    assert fichiers, "aucun fichier de test trouvé : la sonde ne mesure rien"

    for f in fichiers:
        trouve = _coupables(f)
        if trouve:
            fautifs[f.name] = trouve

    if fautifs:
        lignes = [
            "Une horloge est lue à la COLLECTE, donc jugée plus tard contre une",
            "horloge relue à l'EXÉCUTION. Voir le docstring de ce fichier.",
            "",
        ]
        for nom, items in sorted(fautifs.items()):
            for ou, ligne, src in items:
                lignes.append(f"  {nom}:{ligne}  ({ou})  ->  {src}")
        raise AssertionError("\n".join(lignes))


def test_the_probe_actually_sees_both_collection_sites(tmp_path):
    """La sonde est éprouvée en APPELANT `_coupables`, pas en le réécrivant.

    La première version de ce test réimplémentait le parcours au lieu d'appeler
    la fonction — et la mutation l'a montré : vider `_coupables` de sa branche
    des décorateurs laissait ce test VERT. Une garde qui réimplémente ce qu'elle
    garde ne garde rien, elle garde sa copie. C'est exactement l'erreur que
    cette sonde existe pour empêcher, commise dans la sonde.
    """
    f = tmp_path / "test_faux.py"
    f.write_text(
        "\n".join(
            [
                "from datetime import date, timedelta",
                "import pytest",
                "DEMAIN = date.today() + timedelta(days=1)",
                "@pytest.mark.parametrize('p', [date.today()])",
                "def test_x(p):",
                "    pass",
                "def test_y():",
                "    aujourdhui = date.today()",
                "    assert aujourdhui",
            ]
        ),
        encoding="utf-8",
    )

    trouve = _coupables(f)
    ou = sorted(x[0] for x in trouve)

    assert ou == ["décorateur de test_x", "niveau module"], (
        "la sonde doit voir EXACTEMENT les deux sites de collecte et laisser "
        f"passer le corps du test ; elle a vu : {trouve}"
    )


def test_the_probe_is_not_vacuously_green(tmp_path):
    """Un fichier sans aucune lecture d'horloge ne déclenche rien.

    Sans ce contre-exemple, une sonde qui refuserait TOUT passerait le test
    ci-dessus et bloquerait le dépôt au premier fichier ajouté.
    """
    f = tmp_path / "test_propre.py"
    f.write_text(
        "\n".join(
            [
                "from datetime import date",
                "JOUR = date(2026, 9, 16)",
                "def test_z():",
                "    assert JOUR.year == 2026",
            ]
        ),
        encoding="utf-8",
    )

    assert _coupables(f) == []
