"""Les motifs de surveillance Railway sont POSITIFS, et cette liste les garde.

**Attention, et c'est le plus important de ce fichier : au 2026-11-15 les motifs
ne sont PAS honorés par Railway, et la dette D8 est toujours OUVERTE.** Deux
configurations ont été posées sur les onze crons, écrites puis **relues** par
l'API, et toutes deux mesurées sans effet :

| essai | motifs | ce qu'on a mesuré |
|---|---|---|
| 1 | `["**", "!docs/**", "!**/*.md"]` | `#229`, qui ne touchait QUE `docs/`, a redéployé les onze à **14:07:14** |
| 2 | positifs seulement (la liste ci-dessous) | `#230`, qui ne touchait QUE `docs/` et `tests/`, a redéployé les onze à **14:18:05** |

L'hypothèse non vérifiée est que le champ lu par la plateforme n'est pas celui
que `serviceInstanceUpdate` écrit. Le prochain pas demande l'interface : poser
les Watch Paths à la main sur un seul service, puis relire par l'API.

**Ce fichier garde donc une liste qui ne mord pas encore**, et il la garde quand
même — parce que le jour où elle mordra, le risque qu'elle crée sera pire que le
défaut qu'elle répare, et il sera trop tard pour s'en souvenir.

**Le risque que ce choix crée, et c'est tout l'objet du test.** Une liste
positive se périme par le haut : le jour où une entrée de premier niveau
apparaît — un `Dockerfile`, un `pyproject.toml`, un `nixpacks.toml` — elle ne
sera dans aucun motif, donc un changement de code **ne sera pas déployé**. C'est
plus grave que le défaut qu'on répare : un redéploiement de trop coûte une
minute, du code non déployé fait servir l'ancien pour toujours, sans rien dire.

Ce test épingle donc l'inventaire du premier niveau SUIVI PAR GIT. Une entrée qui
apparaît fait échouer la CI, et la décision — surveillée ou pas — doit être prise
à ce moment-là, pas découverte six semaines plus tard sur un payload périmé.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

# Ce qui influe sur l'artefact déployé. À tenir en phase avec les
# `watchPatterns` des onze services cron (`docs/scheduled-refreshes.md` §9 bis).
SURVEILLE = {
    "app",  # le code servi
    "scripts",  # ce que les crons exécutent
    "Procfile",  # la commande de démarrage
    "requirements.txt",  # les épingles de prod
    "requirements-dev.txt",  # lu par le build
    ".python-version",  # lu par nixpacks pour choisir l'interpréteur
}

# Ce qui n'influe PAS, chacun avec sa raison — une liste sans raisons se
# recopierait sans être relue.
NON_SURVEILLE = {
    "docs": "documentation et mesures ; aucun code du dépôt ne LIT un fichier de docs/",
    "tests": "jamais embarqués dans l'image",
    ".github": "la CI, qui tourne chez GitHub et pas chez Railway",
    ".gitignore": "outil de dépôt",
    ".env.example": "un exemple ; les vraies variables vivent chez Railway",
    "README.md": "documentation",
    "AUDIT_DATA.md": "documentation",
    ".gitattributes": (
        "outil de depot : il ne declare qu'un pilote de fusion pour "
        "docs/etat-chantiers.json, et ce pilote n'est actif que sur un clone "
        "dont le .git/config le declare -- or .git/config n'est pas versionne. "
        "Rien de ce fichier n'entre dans l'image deployee (D289)."
    ),
}


def _premier_niveau_suivi() -> set[str]:
    sortie = subprocess.run(
        ["git", "ls-files"],
        cwd=RACINE,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {ligne.split("/", 1)[0] for ligne in sortie.splitlines() if ligne.strip()}


def test_aucune_entree_de_premier_niveau_n_est_sans_decision():
    """Une entrée neuve doit être classée surveillée ou non, ici, tout de suite."""
    reel = _premier_niveau_suivi()
    connu = SURVEILLE | set(NON_SURVEILLE)
    inconnues = reel - connu
    assert not inconnues, (
        "entrée(s) de premier niveau sans décision de surveillance Railway : "
        f"{sorted(inconnues)}. Si elles influent sur l'artefact déployé, les "
        "ajouter à SURVEILLE **et** aux `watchPatterns` des onze crons ; sinon "
        "les ranger dans NON_SURVEILLE avec leur raison."
    )


def test_la_liste_ne_decrit_pas_des_chemins_disparus():
    """Un motif qui ne matche plus rien est un motif qu'on croit protecteur."""
    reel = _premier_niveau_suivi()
    disparues = (SURVEILLE | set(NON_SURVEILLE)) - reel
    assert not disparues, f"chemin(s) décrits mais absents du dépôt : {sorted(disparues)}"


def test_les_deux_ensembles_sont_disjoints():
    assert not (SURVEILLE & set(NON_SURVEILLE))


def test_chaque_chemin_non_surveille_porte_une_raison():
    for chemin, raison in NON_SURVEILLE.items():
        assert raison.strip(), f"{chemin} n'a pas de raison écrite"


def test_docs_n_est_PAS_surveille_et_c_est_le_coeur_de_D8():
    """La dette D8 se résume à cette ligne : aucun cron ne dépend de `docs/`."""
    assert "docs" in NON_SURVEILLE
    assert "docs" not in SURVEILLE
