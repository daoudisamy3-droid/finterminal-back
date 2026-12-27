"""D297 : l'instruction d'installation du pilote de fusion ne doit pas dériver.

Mesuré le 2026-12-27 : D289 a livré `scripts/resoudre_etat_chantiers.py`, l'a
nommé dans `.gitattributes` **et y a écrit les deux commandes `git config` à
lancer une fois par clone**. Personne ne les a lancées, et la seule PR #1394 a
conflicté **trois fois en une journée** sur la même ligne `dettes_ouvertes`.

`.git/config` n'étant pas versionnable, **ce fichier ne vérifie pas que le pilote
est enregistré** — il le serait en local et jamais en CI. Il vérifie ce qui PEUT
l'être : que la commande écrite est celle que le résolveur accepte, et que le
fichier reste couvert.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts.installer_pilote_fusion import (
    PILOTE,
    commande_annoncee,
    fichier_couvert,
)

RACINE = Path(__file__).resolve().parent.parent


def test_l_instruction_de_gitattributes_est_celle_du_script() -> None:
    """Une instruction qui dérive est pire qu'absente : elle se recopie avec
    confiance, et le conflit revient sans que personne comprenne pourquoi.
    """
    assert commande_annoncee() == PILOTE


def test_le_fichier_de_la_file_est_TOUJOURS_couvert_par_le_pilote() -> None:
    assert fichier_couvert()


def test_la_commande_annoncee_LANCE_vraiment_le_resolveur() -> None:
    """Le point qui compte : la commande marche avec le python du PATH.

    Le dépôt impose son venv pour tout ce qui importe `app` — mais Git appelle
    le pilote de fusion avec le `python` du PATH, pas le nôtre. Le résolveur
    n'importe que `scripts.format_etat_chantiers`, donc il passe ; si un jour il
    tirait `app`, ce test tomberait avant que le pilote ne casse une fusion.
    """
    module = PILOTE.split()[2]
    assert module == "scripts.resoudre_etat_chantiers"
    r = subprocess.run(
        [sys.executable, "-m", module, "--help"],
        cwd=RACINE, capture_output=True, text=True,
    )
    assert "resoudre_etat_chantiers" in (r.stdout + r.stderr)


def test_le_resolveur_accepte_bien_TROIS_arguments() -> None:
    """`%O %A %B` : base, nous, eux. Un résolveur qui n'en prendrait que deux
    serait appelé par Git et échouerait à chaque fusion.
    """
    source = (RACINE / "scripts" / "resoudre_etat_chantiers.py").read_text(encoding="utf-8")
    assert "<base> <nous> <eux>" in source
    assert PILOTE.endswith("%O %A %B")


def test_le_script_d_installation_SAIT_dire_que_rien_n_est_enregistre() -> None:
    """`--verifier` doit rendre 2 sur un clone nu, et pas 0 par optimisme.

    **La première version de ce test cherchait `return 2` dans la source, et un
    défi l'a mis à zéro** : il y en avait deux, celui du verdict et celui de
    l'échec d'enregistrement, donc supprimer le bon passait inaperçu. Le
    verdict est désormais une fonction pure, éprouvée sans toucher à Git — on
    n'écrit pas dans la configuration de quelqu'un pour vérifier une garde.
    """
    from scripts.installer_pilote_fusion import code_de_verification

    assert code_de_verification(PILOTE) == 0
    assert code_de_verification("") == 2, "un clone nu ne rend PAS 0"
    assert code_de_verification("python autre_chose.py %A %B") == 2
    assert "--verifier" in (
        RACINE / "scripts" / "installer_pilote_fusion.py"
    ).read_text(encoding="utf-8")


def test_la_dette_porte_les_TROIS_conflits_mesures() -> None:
    """Sans le chiffre, « il faudrait installer le pilote » reste une préférence."""
    texte = (RACINE / "docs" / "chantiers.md").read_text(encoding="utf-8")
    ligne = next(l for l in texte.splitlines() if l.startswith("| D297 |"))
    assert "trois conflits" in ligne
    assert "#1394" in ligne
    assert "17→18" in ligne, "les trois corrections de compteur doivent être datées"
