"""D290 — rendre la connexion Postgres avant l'appel réseau.

Critères poussés avant toute lecture (`docs/phase0/d290-connexions-tenues.md`,
commit `448fd190`). Mesuré **en production** le 2026-12-26, par la durée de
bout en bout de chaque route : la connexion étant tenue jusqu'à la réponse,
cette durée EST la tenue.

| route | froid | chaud | libérable à la route ? |
|---|---:|---:|---|
| `watchlist_metrics` | **18,03 s** | 0,08 s | oui |
| `get_risk` | **10,52 s** | 0,10 s | oui |
| `macro_context` | **24 s, 502** | 0,06 s | oui |
| `list_watchlist` | 2,24 s | 0,10 s | oui |
| `watchlist_chart` | 0,81 s | 0,11 s | oui |
| `watchlist_filings` | 0,34 s | 0,09 s | oui |
| `get_capital_gains` | — | 0,08 s | oui |
| `get_dividends_by_country` | — | 0,09 s | oui |
| **`get_relative_valuation`** | **39,17 s** | 1,78 s | **NON** |
| **`get_benchmark`** | **20,27 s** | 0,15 s | **NON** |
| `sector_fundamentals` | 6,46 s | 3,85 s | **NON** |
| `get_performance` | 0,16 s | 0,15 s | **NON** |
| `get_sizing` | 0,08 s | 0,07 s | **NON** |

**Les deux pires tenues sont dans la colonne « NON »**, et c'est le résultat
que la file n'annonçait pas : ces cinq routes passent leur session **dans** la
fonction qui fait le réseau, ou lisent la base en dernier. Les libérer demande
de restructurer la pile, pas d'ajouter une ligne — inscrit en D291.
"""

from __future__ import annotations

import ast
import asyncio
import re
import pathlib

import pytest

from app.db.database import release_session

# Les HUIT routes qui emploient l'aide, et le fichier où chacune vit.
LIBEREES = {
    "get_risk": "portfolio.py",
    "macro_context": "portfolio.py",
    "get_capital_gains": "portfolio.py",
    "get_dividends_by_country": "portfolio.py",
    "list_watchlist": "watchlist.py",
    "watchlist_metrics": "watchlist.py",
    "watchlist_chart": "watchlist.py",
    "watchlist_filings": "watchlist.py",
}

# **La NEUVIÈME garde sa fermeture en ligne, et c'est CE LOT qui a cédé.**
# `/dca/projection` est la route où D252 a écrit la fermeture la première
# fois, et D252 l'a verrouillée PAR TEXTE :
# `test_la_fermeture_tolere_une_session_ABSENTE` exige `if db is not None:`,
# `test_la_projection_REND_sa_connexion_avant_le_reseau_et_le_calcul` cherche
# `await db.close()` avant `compute_eur_series`. Les deux sont tombés sur la
# première version de ce lot, EN CI et non sur le poste — mon périmètre local
# filtrait sur `d290` et pas sur `d252`.
#
# Le critère C4, posé AVANT la mesure, disait : « si un seul test doit être
# réécrit pour accommoder le correctif, c'est le correctif qu'on revoit ».
# Deux devaient l'être. Le comportement est identique dans les deux formes
# — `release_session(None)` est un no-op — donc rien ne justifiait de toucher
# aux tests pour gagner une ligne.
EN_LIGNE = {"get_dca_projection": "portfolio.py"}

# Les cinq nommées plutôt que forcées, et la RAISON de chacune.
NOMMEES = {
    "get_benchmark": "la session part dans `get_portfolio_benchmark`, qui lit ET appelle",
    "get_performance": "la session part dans `get_portfolio_performance`, trois lectures mêlées",
    "get_relative_valuation": "la session part dans `relative_value`, qui la lit en DERNIER",
    "sector_fundamentals": "la session part dans `_sector_distributions`, SEC et base mêlées",
    "get_sizing": "sa lecture de base vient APRÈS son appel réseau, l'ordre est contraint",
}


def _corps(nom: str, fichier: str) -> str:
    source = pathlib.Path("app/routes") / fichier
    arbre = ast.parse(source.read_text(encoding="utf-8"))
    for n in ast.walk(arbre):
        if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)) and n.name == nom:
            return ast.get_source_segment(source.read_text(encoding="utf-8"), n) or ""
    raise AssertionError(f"{nom} introuvable dans {fichier}")


# ---------------------------------------------------------------------------
# L'aide : une seule, et tolérante
# ---------------------------------------------------------------------------


def test_une_SEULE_aide_et_pas_neuf_copies() -> None:
    """Huit routes ferment leur session ; une seule ligne décide comment.

    La garde a dû changer deux fois (session absente, puis doublure sans
    `close`) : à huit copies, c'étaient seize corrections et une chance sur
    huit d'en oublier une.

    La neuvième, `/dca/projection`, garde sa fermeture en ligne — voir
    `EN_LIGNE` et sa raison. C'est précisément pour cela qu'un test vérifie
    qu'elle rend bien sa connexion, par l'autre forme.
    """
    for nom, fichier in LIBEREES.items():
        corps = _corps(nom, fichier)
        assert "await release_session(db)" in corps, f"{nom} ne rend pas sa connexion"
        assert "await db.close()" not in corps, f"{nom} referme à la main au lieu d'employer l'aide"


def test_la_route_RESTEE_EN_LIGNE_rend_quand_meme_sa_connexion() -> None:
    """Céder sur la forme ne doit pas céder sur le fond.

    `/dca/projection` n'emploie pas l'aide, mais elle doit fermer, et fermer
    AVANT le travail. Sans ce test, « le correctif cède au test » deviendrait
    un prétexte à ne rien corriger du tout sur cette route.
    """
    for nom, fichier in EN_LIGNE.items():
        corps = _corps(nom, fichier)
        assert "if db is not None:" in corps
        assert "await db.close()" in corps
        assert corps.index("await db.close()") < corps.index("compute_eur_series")
        # On interdit l'APPEL, pas la mention : le commentaire de la route
        # nomme `release_session` précisément pour dire pourquoi elle ne
        # l'emploie pas. Un test qui refuse le mot refuserait l'explication.
        assert "await release_session(db)" not in corps, (
            "cette route garde sa forme en ligne : voir EN_LIGNE et D252"
        )


def test_l_aide_tolere_une_session_ABSENTE() -> None:
    """`dependency_overrides` substitue `lambda: None` sur plusieurs de ces routes."""
    asyncio.run(release_session(None))  # ne doit rien lever


def test_l_aide_tolere_une_doublure_SANS_close() -> None:
    """Le critère C4, posé d'avance, a été appliqué CONTRE le correctif.

    Huit tests de `macro-context` substituent un objet qui n'expose que
    `execute`. Leur doublure dit exactement ce que la route utilise, et c'est
    une BONNE doublure. Le critère disait : si un seul test doit être réécrit
    pour accommoder le correctif, c'est le correctif qu'on revoit. Il l'a été —
    zéro test réécrit.
    """

    class _DoublureMinimale:
        async def execute(self, _requete: object) -> None:
            return None

    asyncio.run(release_session(_DoublureMinimale()))


def test_l_aide_ferme_VRAIMENT_une_session_qui_le_peut() -> None:
    """Les deux tolérances ci-dessus ne doivent pas rendre l'aide inerte.

    C'est la leçon de D251 : une garde qui avale tout ne se distingue pas
    d'une fonction qui ne fait rien, et aucun test d'absence ne le verrait.
    """
    appels: list[str] = []

    class _Session:
        async def close(self) -> None:
            appels.append("close")

    asyncio.run(release_session(_Session()))
    assert appels == ["close"], "l'aide n'a pas fermé une session qui expose `close`"


def test_l_aide_ne_COMMITE_rien() -> None:
    """Elle ne sert que des chemins de LECTURE, et son code doit le montrer.

    Un `commit` glissé ici validerait en silence tout ce qu'une route aurait
    écrit avant — sur les routes d'écriture, qui ne l'appellent pas, mais rien
    n'empêcherait quelqu'un de l'y mettre.
    """
    import inspect

    src = inspect.getsource(release_session)
    for interdit in ("commit", "flush", "add(", "delete("):
        assert interdit not in src.split('"""')[-1], f"l'aide fait {interdit}"
    assert "LECTURE" in (release_session.__doc__ or "")


# ---------------------------------------------------------------------------
# L'ordre : rendre AVANT le réseau, sinon le correctif ne sert à rien
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("nom,fichier", sorted(LIBEREES.items()))
def test_la_connexion_est_rendue_AVANT_le_dernier_await(nom: str, fichier: str) -> None:
    """Une fermeture placée après le réseau coûte une ligne et ne rend rien.

    C'est l'erreur la plus facile à commettre ici, et la seule qui laisserait
    tous les tests verts : la route marcherait, la connexion resterait prise.
    """
    lignes = _corps(nom, fichier).splitlines()
    i_rendu = next(i for i, l in enumerate(lignes) if "await release_session(db)" in l)
    awaits_apres = [
        l.strip() for l in lignes[i_rendu + 1:]
        if "await " in l and "release_session" not in l
    ]
    assert awaits_apres, (
        f"{nom} ne fait AUCUN appel après avoir rendu sa connexion : "
        "la fermeture est inutile, ou elle est mal placée"
    )


@pytest.mark.parametrize("nom,fichier", sorted(LIBEREES.items()))
def test_chaque_route_liberee_GARDE_sa_dependance(nom: str, fichier: str) -> None:
    """`Depends(get_db)` est la couture par laquelle les tests substituent.

    Mesuré au prix de trois tests tombés sur `/dca/projection` (D252) : le
    retirer retire le point de substitution.
    """
    corps = _corps(nom, fichier)
    entete = corps.split(") ->")[0]
    assert "Depends(get_db)" in entete, f"{nom} a perdu sa dépendance"


@pytest.mark.parametrize("nom,fichier", sorted(LIBEREES.items()))
def test_chaque_fermeture_porte_SA_mesure(nom: str, fichier: str) -> None:
    """Un commentaire générique ne dirait pas pourquoi CETTE route en avait besoin.

    Et il ne dirait pas non plus que deux d'entre elles n'ont été mesurées
    QU'À CHAUD, ce qui est une limite de la mesure, pas un acquis.
    """
    # On lit les LIGNES qui précèdent, pas les octets : la première version
    # faisait `corps[:i].splitlines()[-1]` et récupérait la seule INDENTATION
    # de la ligne d'appel, donc une chaîne de quatre espaces. Elle a échoué sur
    # les neuf routes d'un coup, ce qui est la bonne façon d'échouer.
    lignes = _corps(nom, fichier).splitlines()
    i = next(k for k, l in enumerate(lignes) if "await release_session(db)" in l)
    # On remonte le BLOC de commentaire entier, pas un nombre de lignes arbitraire :
    # une fenêtre de quatorze lignes n'atteignait pas le commentaire de
    # `/dca/projection`, dont le bloc en fait dix-huit. Un test qui dépend d'une
    # longueur de commentaire casse au premier paragraphe ajouté.
    debut = i
    while debut > 0 and lignes[debut - 1].strip().startswith("#"):
        debut -= 1
    contexte = "\n".join(lignes[debut:i])
    assert contexte.strip(), f"{nom} : aucun commentaire ne précède la fermeture"
    assert "D290" in contexte or "D252" in contexte, f"{nom} : la fermeture n'est pas datée"
    assert re.search(r"\d+,\d+ s|502", contexte), (
        f"{nom} : la fermeture ne porte aucune mesure — un commentaire générique "
        "ne dirait pas pourquoi CETTE route en avait besoin"
    )


# ---------------------------------------------------------------------------
# Les cinq nommées, et pourquoi on ne les a PAS forcées
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("nom", sorted(NOMMEES))
def test_les_routes_NON_liberables_ne_le_sont_pas_en_SILENCE(nom: str) -> None:
    """Le critère C2 disait : celle qui ne rentre pas sort du lot et est NOMMÉE.

    Les deux pires tenues mesurées — 39,17 s sur `/relative-valuation`, 20,27 s
    sur `/benchmark` — sont dans ce groupe. Les taire laisserait croire que
    D290 a fermé le sujet.
    """
    # La vérification porte sur LA SECTION, pas sur le document entier : la
    # première version cherchait le nom n'importe où, et il vit aussi dans le
    # tableau des durées de C1 — retirer sa ligne du tableau des raisons ne
    # cassait donc rien. Même défaut que D283 entre producteur et consommateur,
    # transposé à un document.
    texte = pathlib.Path("docs/phase0/d290-connexions-tenues.md").read_text(encoding="utf-8")
    marque = "**Cinq ne le sont pas**"
    assert marque in texte, "la section qui nomme les cinq routes a disparu"
    section = texte.split(marque)[1].split("### ")[0]
    assert nom in section, (
        f"{nom} n'est pas nommée parmi les cinq : la taire laisserait croire que "
        "D290 a fermé le sujet, alors que les deux pires tenues sont là"
    )
    # Et la RAISON doit y être, pas seulement le nom : un tableau de cinq noms
    # sans leurs raisons ne dirait pas pourquoi on ne les a pas forcées.
    indice = NOMMEES[nom].split()[4] if len(NOMMEES[nom].split()) > 4 else NOMMEES[nom]
    assert indice.strip("`,") in section, f"{nom} est nommée sans sa raison"
    assert "D291" in section, "le reste doit être inscrit DANS cette section, pas abandonné"


def test_aucune_route_d_ECRITURE_ne_rend_sa_connexion_tot() -> None:
    """Rendre la connexion avant un `commit` perdrait l'écriture.

    L'aide ne commite rien ; une route qui écrit doit garder sa session jusqu'au
    bout. Le test parcourt TOUTES les routes, pas une liste — une route
    d'écriture ajoutée demain est couverte sans qu'on y pense.
    """
    ecritures = {"add", "add_all", "delete", "merge", "commit", "flush"}
    fautives: list[str] = []
    for fichier in sorted(pathlib.Path("app/routes").glob("*.py")):
        source = fichier.read_text(encoding="utf-8")
        arbre = ast.parse(source)
        for n in ast.walk(arbre):
            if not isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)):
                continue
            segment = ast.get_source_segment(source, n) or ""
            if "await release_session(" not in segment:
                continue
            for x in ast.walk(n):
                if isinstance(x, ast.Attribute) and x.attr in ecritures and \
                        getattr(x.value, "id", "") in ("db", "session"):
                    fautives.append(f"{fichier.name}:{n.name} fait {x.attr}")
    assert not fautives, f"une route qui ÉCRIT rend sa connexion trop tôt : {fautives}"
