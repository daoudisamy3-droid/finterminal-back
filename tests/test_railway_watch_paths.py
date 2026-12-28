"""Les motifs de surveillance Railway sont POSITIFS, et cette liste les garde.

**LES MOTIFS SONT HONORÉS, ET CE FICHIER A AFFIRMÉ LE CONTRAIRE PENDANT SIX
SEMAINES.** Il disait « au 2026-11-15 les motifs ne sont PAS honorés par
Railway » ; mesuré le 2026-12-27 par l'API, sur les quarante derniers
déploiements de deux services de cron, **sept commits sortent en `SKIPPED`
avec `meta.skippedReason` valant mot pour mot `No changes to watched files`**,
et ce sont exactement les commits qui ne touchent que `docs/`. La liste
ci-dessous est relue par la plateforme telle qu'elle a été écrite.

Ce qui s'était passé le 15/11 n'est pas élucidé et **ne doit pas être écrit
comme acquis** : l'hypothèse la plus probable est que `serviceInstanceUpdate`
déclenche lui-même un redéploiement, et que les « onze crons redéployés à
14:07:14 puis à 14:18:05 » étaient l'effet des deux écritures de configuration
et non du commit de `docs/`. Les déploiements de novembre sont **hors de portée
de l'API** (500 déploiements ne remontent qu'au 2026-12-05), et on ne vérifiera
pas cette hypothèse en réécrivant la configuration : ce serait refaire l'essai
qui a produit le faux constat.

**D8 reste OUVERTE pour une autre raison, et elle est mesurée** : le projet
porte **19 services de cron**, pas onze, et **8 n'ont AUCUN motif** — ils
redéploient sur chaque commit, `docs/` compris. Les onze autres portent tous le
même jeu, à l'identique : celui de l'essai 2. L'essai 2 a donc fonctionné, il
n'a simplement jamais été étendu aux services créés après lui. Et le défaut de
fond subsiste de toute façon : un commit de **code** redéploie les dix-neuf.
**Les Watch Paths réduisent l'exposition, ils ne la suppriment pas.**

La leçon tient en une ligne, et c'est celle de D293 rencontrée une seconde
fois : **un constat noté sans sa mesure se périme, et il se périme en mentant.**
Mesures : `docs/phase0/d8-fusion-manque-un-cron.md`.

**Ce fichier garde cette liste pour une raison qui n'a pas changé**, et elle vaut
même maintenant qu'on sait qu'elle mord : le risque qu'elle crée est pire que le
défaut qu'elle répare, et c'est tout l'objet du test ci-dessous.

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
    "recherche": (
        "carnets marimo de l'equipe (R124), lances a la main dans un venv a "
        "part ; aucun module de app/ ni de scripts/ ne les importe "
        "(tests/test_recherche_note_livre.py le tient)"
    ),
    "requirements-research.txt": (
        "epingle de marimo pour le venv de recherche (R124) ; Nixpacks "
        "n'installe que requirements.txt, donc rien n'en entre dans l'image"
    ),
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

def test_le_document_porte_la_REFUTATION_et_pas_l_ancienne_hypothese():
    """Le constat de D8 disait « Railway ne les honore pas » : c'est faux.

    Ce test existe parce que l'affirmation fausse a vécu six semaines dans le
    docstring de CE fichier. Un document qui porte la mesure est la seule chose
    qui empêche une hypothèse de se figer en fait.
    """
    texte = (RACINE / "docs" / "phase0" / "d8-fusion-manque-un-cron.md").read_text(
        encoding="utf-8"
    )
    for attendu in (
        "No changes to watched files",  # la preuve, mot pour mot
        "19 services de cron",  # le compte réel, pas « onze »
        "8 ont `watchPatterns` vide",  # le vrai manque
        "2026-12-05",  # la borne de portée de l'API
        "22 minutes",  # le faux chiffre, nommé comme tel
    ):
        assert attendu in texte, f"{attendu!r} absent du document de mesures"

    # Et le document doit dire qu'il N'A PAS tranché C1, plutôt que de laisser
    # croire que la sonde a été recoupée.
    assert "non tranché" in texte
    assert "Un passage programmé ne crée pas de déploiement" in texte


def test_le_fichier_n_affirme_PLUS_que_les_motifs_sont_ignores():
    """La phrase fausse ne doit pas revenir par copier-coller."""
    source = Path(__file__).read_text(encoding="utf-8")
    entete = source[: source.index('"""', 3)]
    assert "ne sont PAS honorés" not in entete.replace(
        "disait « au 2026-11-15 les motifs ne sont PAS honorés par", ""
    ), "l'ancienne affirmation est de retour dans le docstring"
    assert "SKIPPED" in entete, "la mesure qui la réfute doit être dans le docstring"
