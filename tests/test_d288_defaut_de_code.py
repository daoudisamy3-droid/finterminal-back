"""D288 — un défaut de code ne doit plus sortir comme une panne de fournisseur.

Critères poussés avant toute lecture (`docs/phase0/d288-defaut-de-code-en-panne.md`,
commit `3e5e4be4`). Mesuré le 2026-12-26 en injectant chaque famille d'exception
dans le `client.get` de chacun des cinq clients qui « ne lèvent jamais » :

| client | erreur de CODE, AVANT | erreur de RÉSEAU |
|---|---|---|
| FRED | avalée → `WARNING … unexpected` | `WARNING … failed` |
| Finnhub | avalée → `WARNING … unexpected error` | `WARNING … failed` |
| TwelveData | avalée → `WARNING … unexpected error` | `WARNING … failed` |
| **BCE** | **PROPAGE** | `WARNING` |
| **CFTC** | **PROPAGE** | `WARNING` |

**Le constat de la file visait cinq clients ; la mesure n'en retient que trois.**
BCE et CFTC réduisent leur garde large au seul `resp.json()` et laissent remonter
tout le reste : elles sortent par la clause de réfutation du critère C1, et
**rien n'a été changé chez elles**. C'est le troisième lot de suite où la file
annonce un périmètre que la mesure corrige — D290 disait douze pour treize,
D254 annonçait un cache portant qui ne l'était pas.
"""

from __future__ import annotations

import ast
import asyncio
import json
import logging
import pathlib

import httpx
import pytest

from app.services.defauts import (
    FAMILLE_DEFAUT_DE_CODE,
    est_defaut_de_code,
    journaliser_exception,
)

# Les trois clients que la mesure retient, et la méthode qui porte leur garde.
CORRIGES = ("fred.py", "finnhub.py", "twelvedata.py")

# Les deux que la mesure DISCULPE. Un test vérifie qu'on ne les a pas touchés.
DISCULPES = ("ecb.py", "cftc.py")


def _journal() -> tuple[logging.Logger, list[logging.LogRecord]]:
    recu: list[logging.LogRecord] = []

    class _H(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            recu.append(record)

    j = logging.getLogger("test.d288")
    j.handlers = [_H()]
    j.setLevel(logging.DEBUG)
    j.propagate = False
    return j, recu


# ---------------------------------------------------------------------------
# La classification : par TYPE, et étroite à dessein
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("exc", [
    NameError("name 'MACHIN' is not defined"),
    AttributeError("'NoneType' object has no attribute 'x'"),
    TypeError("unsupported operand type(s)"),
    ZeroDivisionError("division by zero"),
    UnboundLocalError("local variable referenced before assignment"),
])
def test_une_exception_qui_ne_peut_venir_que_du_CODE_est_reconnue(exc: BaseException) -> None:
    """Aucune de ces cinq n'a de cause réseau possible."""
    assert est_defaut_de_code(exc)


@pytest.mark.parametrize("exc", [
    httpx.ConnectError("connexion refusée"),
    httpx.ReadTimeout("délai dépassé"),
    asyncio.TimeoutError(),
    json.JSONDecodeError("pas du json", "", 0),
    KeyError("champ_absent"),
    ValueError("valeur illisible"),
    IndexError("liste vide"),
    RuntimeError("FRED muet"),
])
def test_ce_qu_un_FOURNISSEUR_peut_provoquer_n_est_PAS_un_defaut_de_code(exc: BaseException) -> None:
    """La famille est étroite à dessein, et les quatre dernières le prouvent.

    `KeyError`, `ValueError`, `IndexError` et `RuntimeError` naissent souvent
    d'un bug — mais un payload mal formé produit exactement ces quatre-là. Les
    ranger parmi les défauts de code ferait accuser notre code pour une réponse
    biscornue d'un tiers. `RuntimeError("FRED muet")` n'est pas un exemple
    théorique : c'est la ligne 671 de `tests/test_source_resilience.py`, qui
    simule un fournisseur muet et qui a raison de le faire.

    Mieux vaut manquer un bug que désigner un coupable au hasard.
    """
    assert not est_defaut_de_code(exc)


def test_on_classe_par_TYPE_et_jamais_par_le_MESSAGE() -> None:
    """Un message est de la donnée du fournisseur, pas un contrat.

    Il change sans préavis et il est parfois traduit. Deux exceptions de même
    type doivent être classées pareil quel que soit leur texte, et une
    `RuntimeError` dont le message contient « NameError » reste une
    `RuntimeError`.
    """
    assert est_defaut_de_code(NameError(""))
    assert est_defaut_de_code(NameError("un message qui parle de réseau et de timeout"))
    assert not est_defaut_de_code(RuntimeError("NameError: name 'x' is not defined"))

    source = pathlib.Path("app/services/defauts.py").read_text(encoding="utf-8")
    corps = source.split('"""')[-1]
    for interdit in ("str(exc)", "repr(exc)", ".args[0]", "in str(", "lower()"):
        assert interdit not in corps, f"la classification lit le message ({interdit})"


# ---------------------------------------------------------------------------
# Le journal : le niveau change, et il change DANS LES DEUX SENS
# ---------------------------------------------------------------------------


def test_un_defaut_de_code_sort_en_ERROR_avec_sa_pile() -> None:
    j, recu = _journal()
    journaliser_exception(j, NameError("name 'MACHIN' is not defined"), "fred observations %s", "DGS10")
    assert len(recu) == 1
    assert recu[0].levelname == "ERROR"
    assert "DÉFAUT DE CODE" in recu[0].getMessage()
    assert "NameError" in recu[0].getMessage(), "le TYPE doit être nommé"
    assert "DGS10" in recu[0].getMessage(), "le contexte de l'appelant est conservé"
    assert recu[0].exc_info is not None, "sans la pile, l'ERROR ne dit pas OÙ"


def test_une_panne_de_fournisseur_RESTE_en_WARNING() -> None:
    """Promouvoir les pannes en ERROR noierait les vrais défauts.

    C'est la moitié du lot qu'on oublie : une distinction ne vaut que si les
    DEUX côtés restent distincts. Tout passer en ERROR serait aussi illisible
    que tout laisser en WARNING.
    """
    j, recu = _journal()
    journaliser_exception(j, httpx.ReadTimeout("délai"), "fred observations %s", "DGS10")
    assert recu[0].levelname == "WARNING"
    assert "DÉFAUT DE CODE" not in recu[0].getMessage()
    assert "ReadTimeout" in recu[0].getMessage()


def test_les_deux_niveaux_sont_REELLEMENT_differents() -> None:
    """Le test qui attrape une aide devenue inerte dans un sens comme dans l'autre."""
    j, recu = _journal()
    journaliser_exception(j, NameError("x"), "client %s", "a")
    journaliser_exception(j, httpx.ConnectError("x"), "client %s", "b")
    assert [r.levelname for r in recu] == ["ERROR", "WARNING"]


# ---------------------------------------------------------------------------
# Le câblage : les trois clients corrigés, les deux disculpés intacts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fichier", CORRIGES)
def test_chaque_client_corrige_emploie_l_aide_et_pas_un_warning_a_la_main(fichier: str) -> None:
    """Une garde qui journalise elle-même reproduit le défaut sans le dire.

    On lit par AST les gardes larges et on vérifie que chacune appelle l'aide :
    un `logger.warning` laissé dans l'une d'elles serait exactement le défaut
    que ce lot ferme, sur un chemin de moins.
    """
    source = pathlib.Path("app/services") / fichier
    texte = source.read_text(encoding="utf-8")
    arbre = ast.parse(texte)
    fautives: list[str] = []
    for n in ast.walk(arbre):
        if not isinstance(n, ast.ExceptHandler):
            continue
        t = n.type
        if not (t is None or getattr(t, "id", "") in ("Exception", "BaseException")):
            continue
        if n.name is None:
            # garde sans variable : elle ne journalise pas l'exception, elle relève
            continue
        bloc = ast.get_source_segment(texte, n) or ""
        if "journaliser_exception" not in bloc and "logger.warning" in bloc:
            fautives.append(f"{fichier}:{n.lineno}")
    assert not fautives, f"gardes qui journalisent à la main : {fautives}"


@pytest.mark.parametrize("fichier", DISCULPES)
def test_les_clients_DISCULPES_par_la_mesure_n_ont_PAS_ete_touches(fichier: str) -> None:
    """La mesure les a sortis du lot ; les « corriger » serait un geste non mesuré.

    Leur garde large n'entoure que `resp.json()` : elles laissent remonter un
    NameError, mesuré. Y câbler l'aide donnerait l'apparence d'un lot complet
    pour un changement que rien ne justifie — et le prochain lecteur croirait
    que les cinq clients avaient le même défaut.
    """
    texte = (pathlib.Path("app/services") / fichier).read_text(encoding="utf-8")
    assert "journaliser_exception" not in texte, (
        f"{fichier} a été modifié alors que la mesure l'a disculpé"
    )


def test_la_mesure_qui_DISCULPE_est_ECRITE_et_pas_seulement_appliquee() -> None:
    """Sans la trace, le prochain lecteur recâblera BCE et CFTC « par cohérence ».

    C'est le même piège que la gate de couverture US : hériter d'un traitement
    par analogie, sans mesure, est ce que le dépôt proscrit.
    """
    # La vérification porte sur le PARAGRAPHE qui disculpe, pas sur la présence
    # des mots n'importe où : « BCE », « CFTC » et « PROPAGE » vivent aussi dans
    # le tableau des durées, donc retirer la phrase qui explique POURQUOI ne
    # cassait rien. Même défaut que le test de document de D290, revu pareil.
    doc = pathlib.Path("docs/phase0/d288-defaut-de-code-en-panne.md").read_text(encoding="utf-8")
    paragraphes = [bloc for bloc in doc.split("\n\n")
                   if "BCE" in bloc and "CFTC" in bloc and "resp.json()" in bloc]
    assert paragraphes, (
        "aucun paragraphe ne dit À LA FOIS que BCE et CFTC sortent du lot ET par "
        "quel mécanisme (leur garde réduite à `resp.json()`) — sans le mécanisme, "
        "le prochain lecteur les recâblera par analogie"
    )
    assert "rien n'a été changé" in doc, "le document doit dire qu'elles n'ont pas été touchées"
    module = pathlib.Path("app/services/defauts.py").read_text(encoding="utf-8")
    assert "BCE" in module and "CFTC" in module, (
        "l'aide elle-même doit porter la raison pour laquelle deux clients n'y passent pas"
    )


# ---------------------------------------------------------------------------
# L'invariant de dégradation gracieuse : rien de ce qui est SERVI ne change
# ---------------------------------------------------------------------------


def test_l_aide_ne_LEVE_jamais_quoi_qu_on_lui_donne() -> None:
    """La doctrine de dégradation gracieuse n'est pas négociée par ce lot.

    Le critère C3 disait : un seul statut différent et le correctif est faux.
    L'aide est le seul endroit où une exception pourrait repartir ; elle ne le
    fait pas, pas même sur une exception dont le `str()` explose.
    """

    class _Explosive(Exception):
        def __str__(self) -> str:
            raise RuntimeError("même mon message est cassé")

    j, recu = _journal()
    journaliser_exception(j, _Explosive(), "client %s", "x")  # ne doit rien lever
    assert len(recu) == 1


def test_l_aide_ne_renvoie_RIEN_et_ne_decide_de_rien() -> None:
    """Elle journalise ; c'est la garde appelante qui décide de rendre `None`.

    Si elle renvoyait une valeur, un appelant finirait par la servir, et le
    journal deviendrait une source de données.
    """
    j, _ = _journal()
    assert journaliser_exception(j, NameError("x"), "c") is None


def test_la_famille_est_un_TUPLE_de_types_et_pas_une_liste_de_noms() -> None:
    """Un nom de type en chaîne se compare par égalité et rate les sous-classes.

    La première version citait `UnboundLocalError` — mais il est dans la famille
    EN TOUTES LETTRES, donc son nom y figure aussi : le défi « remplacer
    `isinstance` par une comparaison de noms » ne faisait tomber aucun test. Il
    faut une sous-classe qui n'y soit PAS écrite.

    `ModuleNotFoundError` est une sous-classe d'`ImportError` que la famille ne
    nomme pas : un import manquant est un défaut de code dans toutes ses formes,
    et `isinstance` le couvre sans qu'on ait eu à y penser.
    """
    assert isinstance(FAMILLE_DEFAUT_DE_CODE, tuple)
    assert all(isinstance(t, type) for t in FAMILLE_DEFAUT_DE_CODE)
    noms = {t.__name__ for t in FAMILLE_DEFAUT_DE_CODE}
    assert "ModuleNotFoundError" not in noms, "le test a perdu son objet : choisir une AUTRE sous-classe"
    assert issubclass(ModuleNotFoundError, ImportError)
    assert est_defaut_de_code(ModuleNotFoundError("app.machin introuvable")), (
        "une comparaison de NOMS manquerait cette sous-classe"
    )
    assert est_defaut_de_code(UnboundLocalError("x"))
