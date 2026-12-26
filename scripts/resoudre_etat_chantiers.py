"""Résout un conflit de `docs/etat-chantiers.json` — et SEULEMENT s'il est dérivé.

D289. Le constat de la file disait : « le pilote écrase-fusionne, donc une pile
de branches ment en vert ». **La mesure du 2026-12-26 corrige les deux moitiés
de cette phrase** (`docs/phase0/d289-pile-de-branches.md`) :

1. **Les branches n'étaient PAS empilées.** Les trois PR ouvertes ce jour-là
   partaient toutes de `origin/main`, vérifié par `git merge-base
   --is-ancestor`. La prescription « ne plus jamais empiler » ne corrige donc
   rien : la règle d'hygiène était déjà tenue, et le conflit est arrivé quand
   même.
2. **Le vrai facteur est un FICHIER PARTAGÉ**, pas une topologie. Tout lot doit
   éditer `docs/chantiers.md` et `docs/etat-chantiers.json` pour se clore :
   avec N PR ouvertes, N−1 demandent une reprise après chaque fusion, **par
   construction**. Mesuré : 51 fusions sur `main` le 2026-12-25.

Et le conflit mesuré est plus petit qu'annoncé. En simulant un squash en objets
Git (`commit-tree` sur l'arbre de `merge-tree`, un seul parent, donc les commits
de la branche ne sont pas ancêtres — exactement un squash), puis en rejouant
la fusion :

- **`docs/chantiers.md` fusionne tout seul** — 386 lignes de dette, zéro
  doublon, les deux lots marqués `LIVRÉ`. Les lots éditent des lignes
  différentes du tableau, donc les hunks ne se recouvrent pas.
- **`docs/etat-chantiers.json` conflicte sur UNE ligne**, et c'est un compteur
  **dérivé** : `dettes_ouvertes` à 22 d'un côté, 20 de l'autre. Deux valeurs
  justes, chacune depuis sa propre base — exactement le défaut des compteurs
  d'outils MCP que `CLAUDE.md` documente, transposé à la file.

D'où cet outil, et d'où sa borne : **il ne résout que ce qu'il peut PROUVER
dérivé**, et refuse tout le reste. Un résolveur qui tranche un conflit de
contenu « au mieux » est un faux vert avec un script autour.

Usage, en pilote de fusion Git (contrat `%O %A %B`) ou à la main :

    python -m scripts.resoudre_etat_chantiers <base> <nous> <eux>
    python -m scripts.resoudre_etat_chantiers          # le fichier en conflit

`.git/config` n'étant pas versionné, l'enregistrement du pilote est à refaire
par clone — `.gitattributes` le déclare, la commande est dans le document de
mesure, et **sans enregistrement l'outil reste utilisable à la main** : c'est
pour cela qu'il marche aussi sans argument.
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ETAT = ROOT / "docs" / "etat-chantiers.json"

# Les compteurs que `format_etat_chantiers` recalcule depuis le tableau. On les
# relit dans ce module plutôt que de les recopier : une clé ajoutée là-bas doit
# devenir résoluble ici sans que personne y pense.
sys.path.insert(0, str(ROOT))
from scripts.format_etat_chantiers import DERIVED  # noqa: E402

_DEBUT = re.compile(r"^<{7}")
_MILIEU = re.compile(r"^={7}$")
_FIN = re.compile(r"^>{7}")


def _ligne_est_un_compteur_derive(ligne: str) -> bool:
    """Vrai si la ligne est une entrée `barre` dont la clé est dérivée.

    On PARSE la ligne, on ne cherche pas le nom de la clé en sous-chaîne : le
    libellé d'une entrée peut contenir le mot d'une autre (`« Dettes ouvertes »`
    vit à côté de `« PR ouvertes »`), et c'est exactement le faux positif qui a
    coûté deux tests à D254.
    """
    corps = ligne.strip().rstrip(",")
    try:
        entree = json.loads(corps)
    except (json.JSONDecodeError, ValueError):
        return False
    return isinstance(entree, dict) and entree.get("cle") in DERIVED


def resoudre_texte(texte: str) -> tuple[str, list[str], list[str]]:
    """Rend (texte, clés résolues, blocs refusés).

    Un bloc n'est résolu que si **toutes** les lignes de ses deux côtés sont des
    compteurs dérivés. Un seul doute et le bloc est laissé tel quel, marqueurs
    compris, pour que l'humain le voie.
    """
    sortie: list[str] = []
    resolus: list[str] = []
    refuses: list[str] = []
    lignes = texte.splitlines(keepends=True)
    i = 0
    while i < len(lignes):
        if not _DEBUT.match(lignes[i]):
            sortie.append(lignes[i])
            i += 1
            continue
        debut = i
        nous: list[str] = []
        eux: list[str] = []
        i += 1
        while i < len(lignes) and not _MILIEU.match(lignes[i].rstrip("\r\n")):
            nous.append(lignes[i])
            i += 1
        i += 1  # le =======
        while i < len(lignes) and not _FIN.match(lignes[i]):
            eux.append(lignes[i])
            i += 1
        if i >= len(lignes):
            # bloc tronqué : on ne devine pas
            refuses.append("bloc de conflit incomplet")
            sortie.extend(lignes[debut:])
            break
        i += 1  # le >>>>>>>
        cotes = nous + eux
        if cotes and all(_ligne_est_un_compteur_derive(l) for l in cotes):
            # Les deux valeurs sont justes depuis leur propre base, et le
            # formateur va de toute façon les recalculer : on garde un côté.
            sortie.extend(nous)
            for l in nous:
                resolus.append(json.loads(l.strip().rstrip(","))["cle"])
        else:
            apercu = (cotes[0].strip()[:72] if cotes else "(vide)")
            refuses.append(apercu)
            sortie.extend(lignes[debut:i])
    return "".join(sortie), resolus, refuses


def fusionner(base: pathlib.Path, nous: pathlib.Path, eux: pathlib.Path) -> str:
    """Fusion à trois branches par `git merge-file`, sans toucher au dépôt."""
    with tempfile.TemporaryDirectory() as d:
        cible = pathlib.Path(d) / "fusion"
        cible.write_bytes(nous.read_bytes())
        subprocess.run(
            ["git", "merge-file", str(cible), str(base), str(eux)],
            capture_output=True,
            check=False,
        )
        return cible.read_text(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 3:
        base, nous, eux = (pathlib.Path(a) for a in args)
        texte = fusionner(base, nous, eux)
        cible = nous
    elif not args:
        cible = ETAT
        texte = cible.read_text(encoding="utf-8")
    else:
        sys.stderr.write("usage : resoudre_etat_chantiers [<base> <nous> <eux>]\n")
        return 2

    fusionne, resolus, refuses = resoudre_texte(texte)
    if refuses:
        for apercu in refuses:
            sys.stderr.write(f"conflit NON derive, laisse tel quel - {apercu}\n")
        # On ecrit quand meme ce qu'on a pu fusionner, marqueurs compris :
        # effacer le travail de merge-file obligerait a tout refaire a la main.
        cible.write_bytes(fusionne.encode("utf-8"))
        return 1
    if "<" * 7 in fusionne:
        sys.stderr.write("des marqueurs subsistent apres resolution\n")
        return 1

    cible.write_bytes(fusionne.encode("utf-8"))
    for cle in resolus:
        print(f"compteur derive resolu : {cle} (il sera recalcule)")
    if cible == ETAT:
        # Le recalcul n'a de sens que sur le vrai fichier : en pilote de fusion,
        # Git nous donne un temporaire et le tableau n'est pas encore en place.
        rc = subprocess.run(
            [sys.executable, "-m", "scripts.format_etat_chantiers"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        sys.stdout.write(rc.stdout or "")
        sys.stderr.write(rc.stderr or "")
        return rc.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
