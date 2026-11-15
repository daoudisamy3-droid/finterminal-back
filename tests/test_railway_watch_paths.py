"""Les motifs de surveillance Railway sont POSITIFS, et cette liste les garde.

**Pourquoi ce fichier existe.** La dette D8 — une fusion peut faire manquer un
passage de cron, parce que chaque commit sur `main` redéploie les onze services
cron — a d'abord été « corrigée » le 2026-11-15 avec
`watchPatterns: ["**", "!docs/**", "!**/*.md"]`. **Mesuré : ça ne marche pas.**
Un commit ne touchant QUE `docs/` a redéployé les onze crons à 14:07:14, exactement
comme avant. La négation n'a pas vétoé le `**`.

La forme qui tient est donc **positive seulement** : on énumère ce qui influe sur
l'artefact déployé, et rien d'autre ne déclenche.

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
