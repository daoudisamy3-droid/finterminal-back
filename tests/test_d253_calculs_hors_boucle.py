"""D253, lot 2 — les calculs lourds quittent la boucle d'événements.

Ce fichier ne mesure pas le temps : il vérifie, par l'ARBRE SYNTAXIQUE, qu'un
appel à une fonction pure coûteuse passe par `asyncio.to_thread`. Un test qui
chronomètre deviendrait rouge le jour où la machine d'intégration est chargée ;
celui-ci reste vrai quelle que soit la machine, et il mord exactement le jour où
quelqu'un réécrit l'appel en direct.

Le coût, lui, est mesuré ailleurs et rejouable :
`scripts/measure_d253_calculs_sans_plafond.py`, chiffres dans
`docs/phase0/d253-calculs-sans-plafond.md`.
"""

from __future__ import annotations

import ast
import pathlib

RACINE = pathlib.Path(__file__).resolve().parent.parent

# Les fonctions PURES et coûteuses dont tout appel du module doit passer par un
# thread. Chaque entrée porte la raison mesurée de son inscription.
HORS_BOUCLE = {
    "app/services/portfolio_service.py": {
        # F47 : 400 passes de bissection sur tous les flux, 1,68 s à 15 000 flux.
        "build_xirr_payload",
        # F34, F138 : coût borné par la profondeur de la série, que rien ne
        # plafonne à la saisie (bornes de date : 1970 → demain).
        "build_history",
        # Simule la ligne de l'indice séance par séance et calcule deux XIRR.
        "compare_to_benchmark",
        # Déjà en thread avant D253 — inscrites pour qu'un retour en arrière morde.
        "build_bridge",
        "build_active_contribution",
    },
}


def _module(chemin: str) -> ast.Module:
    return ast.parse((RACINE / chemin).read_bytes().decode("utf-8"))


def _appels_hors_thread(arbre: ast.Module, noms: set[str]) -> list[tuple[str, int]]:
    """Les appels de `noms` qui ne sont PAS le premier argument d'un to_thread."""
    # Un `asyncio.to_thread(fn, ...)` passe `fn` en RÉFÉRENCE, jamais appelée :
    # il ne produit donc aucun `ast.Call` sur `fn`. Chercher les `ast.Call` du
    # nom suffit, et c'est précisément ce qui distingue les deux écritures.
    fautifs: list[tuple[str, int]] = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Name):
            if noeud.func.id in noms:
                fautifs.append((noeud.func.id, noeud.lineno))
    return fautifs


def test_chaque_calcul_lourd_passe_par_un_thread():
    for chemin, noms in HORS_BOUCLE.items():
        arbre = _module(chemin)
        fautifs = _appels_hors_thread(arbre, noms)
        # `build_performance([], [], …)` sur le chemin dégradé est VOLONTAIREMENT
        # appelé en direct : il ne parcourt rien. Il n'est donc pas inscrit.
        assert fautifs == [], (
            f"{chemin} : ces fonctions pures coûteuses sont appelées directement "
            f"sur la boucle d'événements au lieu de passer par "
            f"`asyncio.to_thread` — {fautifs}"
        )


def test_chaque_nom_inscrit_est_bien_utilise_dans_le_module():
    """Un nom inscrit mais absent ne protège rien, et le taire est pire.

    Sans ce contrôle, un renommage viderait la liste de sa substance sans qu'un
    seul test ne rougisse : c'est le défaut des compteurs d'outils MCP, vu sur
    une autre liste.
    """
    for chemin, noms in HORS_BOUCLE.items():
        source = (RACINE / chemin).read_bytes().decode("utf-8")
        absents = sorted(n for n in noms if n not in source)
        assert absents == [], f"{chemin} : noms inscrits et introuvables — {absents}"


def test_le_risque_calculait_DEJA_en_thread_et_ca_se_verifie():
    """F51 n'avait pas besoin d'être sorti de la boucle : il en était déjà sorti.

    `RiskService.compute` délègue tout `_assemble` — dont
    `pairwise_session_counts` — à `asyncio.to_thread` depuis avant D253. Le dire
    vaut mieux que de « corriger » ce qui l'était : l'audit nomme F51 comme un
    calcul sur la boucle, et c'est le seul de ses neuf constats dont cette
    moitié-là était déjà traitée.
    """
    source = (RACINE / "app/services/risk.py").read_bytes().decode("utf-8")
    assert "await asyncio.to_thread(" in source
    assert "self._assemble" in source
    arbre = _module("app/services/risk.py")
    # `_assemble` n'est jamais appelé en direct depuis une coroutine.
    appels_directs = [
        n.lineno
        for n in ast.walk(arbre)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "_assemble"
    ]
    assert appels_directs == [], f"_assemble appelé en direct : {appels_directs}"
