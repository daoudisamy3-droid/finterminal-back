"""D297 — enregistre le pilote de fusion de D289 dans CE clone, et le vérifie.

    python -m scripts.installer_pilote_fusion            # enregistre puis vérifie
    python -m scripts.installer_pilote_fusion --verifier  # vérifie seulement

**Pourquoi un script et pas une ligne de documentation.** D289 a livré le
résolveur, l'a nommé dans `.gitattributes` **et y a écrit les deux commandes à
lancer** — en notant correctement que `.git/config` n'est pas versionné. Ce qui a
manqué, c'est de les lancer : mesuré le 2026-12-27, la seule PR #1394 a conflicté
**trois fois en une journée**, toujours sur la même ligne `dettes_ouvertes`, et
chaque conflit a été réparé à la main pendant qu'un outil juste attendait d'être
branché. Une instruction qu'on ne peut pas exécuter d'un seul geste finit par ne
pas être exécutée.

Codes : 0 enregistré et vérifié, 1 instruction absente ou divergente, 2 pilote
non enregistré (avec `--verifier`).
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

RACINE = pathlib.Path(__file__).resolve().parents[1]
ATTRIBUTS = RACINE / ".gitattributes"
CLE_NOM = "merge.etat-chantiers.name"
CLE_PILOTE = "merge.etat-chantiers.driver"
#: La commande EXACTE, et un test vérifie qu'elle est celle que
#: `.gitattributes` annonce. Une instruction qui dérive est pire qu'absente :
#: elle se recopie avec confiance.
PILOTE = "python -m scripts.resoudre_etat_chantiers %O %A %B"
NOM = "resout les compteurs derives (D289)"


def _git(*args: str) -> tuple[int, str]:
    r = subprocess.run(["git", *args], cwd=RACINE, capture_output=True, text=True)
    return r.returncode, (r.stdout or "").strip()


def commande_annoncee() -> str | None:
    """La ligne `git config …driver` écrite dans `.gitattributes`, telle quelle."""
    for ligne in ATTRIBUTS.read_text(encoding="utf-8").splitlines():
        nu = ligne.lstrip("# ").strip()
        if nu.startswith(f"git config {CLE_PILOTE}"):
            return nu.split(" ", 3)[3].strip('"')
    return None


def fichier_couvert() -> bool:
    return any(
        l.strip().startswith("docs/etat-chantiers.json") and "merge=etat-chantiers" in l
        for l in ATTRIBUTS.read_text(encoding="utf-8").splitlines()
    )


def code_de_verification(pose: str) -> int:
    """Le verdict de `--verifier`, isolé pour être éprouvé SANS toucher à Git.

    Écrit comme fonction pure parce qu'un défi a montré le contraire : le test
    cherchait `return 2` dans la source, et il y en avait DEUX — celui-ci et
    celui de l'échec d'enregistrement. Supprimer ce verdict-ci passait donc
    inaperçu, et `--verifier` aurait rendu 0 sur un clone où rien n'est posé :
    exactement le faux vert que ce dépôt proscrit, sur la garde censée
    l'empêcher.
    """
    return 0 if pose == PILOTE else 2


def main() -> int:
    annoncee = commande_annoncee()
    if annoncee is None or not fichier_couvert():
        print("`.gitattributes` n'annonce plus le pilote : rien n'est enregistré.")
        return 1
    if annoncee != PILOTE:
        print(f"L'instruction a DÉRIVÉ :\n  .gitattributes : {annoncee}\n  ce script     : {PILOTE}")
        return 1

    verifier_seulement = "--verifier" in sys.argv
    _, pose = _git("config", "--get", CLE_PILOTE)
    if pose != PILOTE:
        if verifier_seulement:
            print("pilote NON enregistré dans ce clone" if not pose
                  else f"pilote enregistré mais différent : {pose!r}")
            return code_de_verification(pose)
        _git("config", CLE_NOM, NOM)
        _git("config", CLE_PILOTE, PILOTE)
        _, pose = _git("config", "--get", CLE_PILOTE)
        if pose != PILOTE:
            print("l'enregistrement a échoué")
            return 2
        print(f"pilote enregistré : {pose}")
    else:
        print(f"pilote déjà enregistré : {pose}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
