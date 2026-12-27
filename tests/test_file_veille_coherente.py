"""La file ne doit pas AFFIRMER qu'un travail n'a jamais ete fait quand il est
sur le disque.

POURQUOI CE FICHIER EXISTE. Deux lots de veille ont ete ouverts sur des fiches
qui existaient deja : R93 l'a trouve sur les quatre fiches de P13, et R98 a
REPETE le defaut au lot suivant, apres l'avoir ecrit, documente et verrouille par
un test de CONTENU. La conclusion de R98 etait qu'« une lecon ecrite ne protege
de rien tant qu'elle n'est pas un controle ». Ceci est ce controle.

CE QU'IL A FALLU DEUX FORMES POUR TROUVER. La premiere version mordait sur toute
ligne PRÊT nommee par une fiche. Elle a leve SIX lignes dont QUATRE sont
honnetes : R105 declare « PRÊT apres R98 » (une dependance), R110 declare
« BLOQUÉ PAR R111 » et porte lui-meme le compte « cinq des onze candidats sont
notes ». Une ligne qui dit sa dependance ou son blocage ne ment pas -- et un
controle qui la signale apprend a l'ignorer, donc ne protege plus de rien.

LE CONTROLE NE MORD DONC QUE SUR L'AFFIRMATION FAUSSE : une ligne qui ecrit
« jamais ouvert », « jamais mesure » ou « jamais lu » alors qu'un document de
veille se reclame d'elle. C'est le cas exact de R99 (« Lot P9 du Parallele,
jamais ouvert » contre `P9-DECISION.md`, qui s'intitule « ligne R99 ») et de R103
(« cinq depots jamais lus » contre `P13-DECISION-GH6-10.md`, « Ligne R103 »).

CE QUE CE TEST NE FAIT PAS. Il ne juge pas si un travail est complet, et une
Phase 0 peut legitimement preceder le lot qui la consomme -- R106 en est
l'exemple : sa fiche FinanceDatabase est sa MESURE, pas son livrable, et sa ligne
ne pretend rien d'autre.
"""

import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
VEILLE = RACINE / "docs" / "parallele" / "veille"
FILE = RACINE / "docs" / "chantiers.md"

# « Ligne **R99** », « ligne R103 », « lot P13 (ligne R110) »…
_LIGNE_CITEE = re.compile(r"[Ll]ignes?\s+\*{0,2}(R\d+(?:-[0-9a-z]+)?)\*{0,2}")

# Les trois formes employees par la file pour dire « personne n'y a touche ».
_JAMAIS_FAIT = ("jamais ouvert", "jamais mesur", "jamais lu")


def _lignes_de_la_file() -> dict[str, str]:
    """Reference -> tout ce que la ligne dit apres son titre.

    L'etat d'une ligne de lot R est dans la TROISIEME cellule et non la
    quatrieme : ces lignes n'ont pas l'ordre des lignes de dette, et s'y tromper
    fait lire la description a la place de l'etat. On joint donc les deux plutot
    que de parier sur l'une.
    """
    etats: dict[str, str] = {}
    for brute in FILE.read_text(encoding="utf-8").splitlines():
        if not brute.startswith("|"):
            continue
        cells = [c.replace("\x00", "|").strip()
                 for c in brute.replace("\\|", "\x00").split("|")]
        if len(cells) < 4:
            continue
        ref = cells[1].replace("*", "").strip()
        if not re.fullmatch(r"R\d+(?:-[0-9a-z]+)?", ref):
            continue
        etats[ref] = " ".join(cells[2:])
    return etats


def test_la_file_porte_bien_des_lignes_R():
    """Garde-fou du garde-fou : un parseur muet rendrait le controle vert."""
    etats = _lignes_de_la_file()
    assert len(etats) >= 30, f"seulement {len(etats)} lignes R lues : parseur cassé ?"


def test_des_fiches_de_veille_citent_bien_leur_ligne():
    """Si plus aucune fiche ne nomme sa ligne, le controle ne mesure plus rien."""
    citantes = [p.name for p in sorted(VEILLE.glob("*.md"))
                if _LIGNE_CITEE.search(p.read_text(encoding="utf-8"))]
    assert len(citantes) >= 5, (
        f"seulement {len(citantes)} fiche(s) nomment leur ligne : le contrôle "
        "suivant ne protégerait presque rien"
    )


def test_la_file_emploie_bien_les_formes_que_le_controle_cherche():
    """Si la file changeait de vocabulaire, le controle deviendrait creux.

    Ce test echoue le jour ou plus AUCUNE ligne n'ecrit « jamais ouvert » et
    consorts : il faudra alors apprendre au controle la forme neuve, et non le
    laisser passer en silence.
    """
    texte = FILE.read_text(encoding="utf-8")
    assert any(m in texte for m in _JAMAIS_FAIT), (
        "aucune des formes recherchées n'est employée par la file : le contrôle "
        f"ne peut plus mordre. Formes cherchées : {_JAMAIS_FAIT}"
    )


def test_aucune_ligne_n_affirme_JAMAIS_FAIT_un_travail_deja_sur_le_disque():
    """LE CONTRÔLE."""
    etats = _lignes_de_la_file()
    fautes: list[str] = []
    for fiche in sorted(VEILLE.glob("*.md")):
        texte = fiche.read_text(encoding="utf-8")
        for ref in sorted({m.group(1) for m in _LIGNE_CITEE.finditer(texte)}):
            dit = etats.get(ref)
            if dit is None or "LIVRÉ" in dit:
                continue
            menteuses = [m for m in _JAMAIS_FAIT if m in dit]
            if menteuses:
                fautes.append(
                    f"{ref} écrit « {menteuses[0]}… » alors que {fiche.name} "
                    f"se réclame de cette ligne"
                )
    assert not fautes, (
        "la file affirme que personne n'a touché à un travail qui est sur le "
        "disque :\n  " + "\n  ".join(sorted(set(fautes)))
        + "\n\nSoit le document ne devrait pas nommer cette ligne, soit la ligne "
          "doit être refermée en le citant."
    )
