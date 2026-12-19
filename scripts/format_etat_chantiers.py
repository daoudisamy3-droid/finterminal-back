"""Remet `docs/etat-chantiers.json` dans sa forme, et DÉRIVE ses compteurs.

    python -m scripts.format_etat_chantiers            # écrit le fichier
    python -m scripts.format_etat_chantiers --check     # échoue si ce n'est pas la forme
    python -m scripts.format_etat_chantiers --pr-ouvertes 2   # relevé sur GitHub, daté

Deux pièges se sont produits plusieurs fois le 2026-11-09, et ce script existe
pour les fermer tous les deux.

**1. Les compteurs écrits à la main.** `lots_total` a été écrit 24 puis 26 puis
27 pour un contenu qui disait autre chose, `dettes_ouvertes` 7 pour 6, et une
expression régulière a un jour mangé une ligne du tableau en laissant le fichier
valide. Les compteurs de la barre se DÉDUISENT : un chiffre écrit à la main est
un chiffre qui se périme. Seul `pr_ouvertes` reste une saisie — il décrit GitHub,
pas ce fichier — et son libellé porte donc l'heure du relevé.

**2. Le reformatage involontaire.** Un `json.dumps(indent=2)` nu éclate chaque
entrée sur sept lignes : le diff passe de trois lignes à cinq cents, et le
fichier cesse d'être greppable par `"ref": "8c"`. La forme du dépôt est **une
ligne par entrée** pour les tableaux, et les champs dépliés pour `routine`, dont
les valeurs sont longues.

Le script ne décide d'aucun état : il ne touche ni `etat`, ni `note`, ni l'ordre
des lignes.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ETAT = ROOT / "docs" / "etat-chantiers.json"
FILE = ROOT / "docs" / "chantiers.md"
FEUILLES = ROOT / "docs" / "feuilles.json"

LIVRE = "LIVRÉ"
# `pr_ouvertes` décrit l'état de GitHub, pas celui de ce fichier : il n'est pas
# dérivable d'ici, donc il est laissé tel quel, et DATÉ dans son libellé.
DERIVED = (
    "feuilles_livrees", "feuilles_total", "lots_livres", "lots_total", "dettes_ouvertes"
)
DATED_LABEL = re.compile(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2} UTC")

# **3. La ligne rangée dans le mauvais tableau.** Trouvé le 2026-11-09 : la
# dette D7 avait été insérée dans `journal` au lieu de `chantiers`. Le fichier
# restait un JSON valide, la page restait affichable, et la dette
# **n'apparaissait dans aucun compteur** — elle n'était ni ouverte ni livrée,
# elle n'existait pas. Chaque tableau a donc sa forme, et une ligne qui n'a pas
# les clés de son tableau fait échouer la vérification.
SHAPES = {
    "chantiers": {"ref", "type", "titre", "etat", "pr", "note"},
    "journal": {"date", "etape", "resultat", "suite"},
    "barre": {"cle", "libelle", "valeur"},
}


def misplaced(data: dict[str, Any]) -> list[str]:
    """Les lignes qui n'ont pas les clés de leur tableau."""
    out = []
    for key, keys in SHAPES.items():
        for i, entry in enumerate(data.get(key, [])):
            if set(entry) != keys:
                extra = sorted(set(entry) - keys)
                missing = sorted(keys - set(entry))
                out.append(
                    f"{key}[{i}] : clés en trop {extra or '—'}, "
                    f"manquantes {missing or '—'}"
                )
    return out
# **4. La ligne qui n'arrive JAMAIS dans la vue.** Trouvé le 2026-12-19 : la file
# portait 587 lots quand la vue n'en comptait que 562, et les **25 lignes
# manquantes étaient les lots PRÊTS du Parallèle** — le travail classé
# prioritaire, invisible sur le téléphone. Trois références périmées traînaient
# en sens inverse. Les compteurs de la barre étaient JUSTES : ils dérivent du
# tableau, et c'est le tableau qui avait un trou. Une dérivation ne vaut que ce
# que vaut ce dont elle dérive, donc la vue est désormais confrontée à la file.
_A_UN_CHIFFRE = re.compile(r"\d")


def queue_refs() -> list[str]:
    """Les références de `docs/chantiers.md`, dans l'ordre du document.

    Le découpage des cellules doit rendre son `|` à un `\\|` échappé, sinon une
    note qui en porte un décale toute la ligne.
    """
    out: list[str] = []
    for line in FILE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.replace("\x00", "|").strip() for c in line.replace("\\|", "\x00").split("|")]
        if any(c.replace("*", "").strip().lower() == "état" for c in cells):
            continue
        ref = cells[1].replace("*", "").strip() if len(cells) > 1 else ""
        if ref and _A_UN_CHIFFRE.search(ref) and not set(ref) <= set("-: "):
            out.append(ref)
    return out


def ref_drift(data: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Ce que la file porte et que la vue ignore, et l'inverse."""
    if not FILE.exists():
        return [], []
    queue = queue_refs()
    seen = [entry["ref"] for entry in data.get("chantiers", [])]
    return ([r for r in queue if r not in set(seen)],
            [r for r in seen if r not in set(queue)])


# **5. Les feuilles comptées à la main.** Mesuré le 2026-12-19 (D222) : la barre
# disait 172 sur 176 depuis le 2026-12-11, alors qu'une feuille avait été livrée
# et deux écartées. `docs/feuilles.json` relie chaque feuille à ses lignes de la
# file ; seule l'ENTRÉE d'une feuille neuve dans l'arbre reste une saisie.
def leaf_state(leaf: dict[str, Any], states: dict[str, str]) -> str:
    """`livree`, `ecartee` (hors du total) ou `ouverte`.

    Une feuille écartée dont toutes les lignes finissent livrées est livrée :
    c'est ainsi que Fama-French rentrera dans le compte si sa mesure passe.
    """
    refs = leaf["refs"]
    if leaf["livree"] or (refs and all(states.get(r) == LIVRE for r in refs)):
        return "livree"
    return "ecartee" if leaf["ecartee"] else "ouverte"


def derive_leaves(data: dict[str, Any]) -> dict[str, int]:
    register = json.loads(FEUILLES.read_text(encoding="utf-8"))
    states = {r["ref"]: r["etat"] for r in data["chantiers"]}
    found = [leaf_state(leaf, states) for leaf in register["feuilles"]]
    delivered = register["livrees_dans_la_copie"] + found.count("livree")
    return {
        "feuilles_livrees": delivered,
        "feuilles_total": delivered + found.count("ouverte"),
    }


def derive(data: dict[str, Any]) -> dict[str, int]:
    """Les compteurs que le tableau et le registre des feuilles portent déjà."""
    rows = data["chantiers"]
    return {
        **derive_leaves(data),
        "lots_livres": sum(
            1 for r in rows if r["type"] == "lot" and r["etat"] == LIVRE
        ),
        "lots_total": sum(1 for r in rows if r["type"] == "lot"),
        "dettes_ouvertes": sum(
            1 for r in rows if r["type"] == "dette" and r["etat"] != LIVRE
        ),
    }


def _one_line(entry: dict[str, Any]) -> str:
    inner = ", ".join(
        f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}"
        for k, v in entry.items()
    )
    return "{ " + inner + " }"


def render(data: dict[str, Any]) -> str:
    """La forme du dépôt, reproduite à l'octet près."""
    out = io.StringIO()
    out.write("{\n")
    keys = list(data.keys())
    for n, key in enumerate(keys):
        out.write(f'  {json.dumps(key, ensure_ascii=False)}: [\n')
        rows = data[key]
        for i, entry in enumerate(rows):
            comma = "," if i < len(rows) - 1 else ""
            if key == "routine":
                # Champs dépliés : les valeurs de `routine` sont des phrases.
                out.write("    {\n")
                fields = list(entry.items())
                for j, (k, v) in enumerate(fields):
                    tail = "," if j < len(fields) - 1 else ""
                    out.write(
                        f"      {json.dumps(k, ensure_ascii=False)}: "
                        f"{json.dumps(v, ensure_ascii=False)}{tail}\n"
                    )
                out.write(f"    }}{comma}\n")
            else:
                out.write(f"    {_one_line(entry)}{comma}\n")
        out.write("  ]" + ("," if n < len(keys) - 1 else "") + "\n")
    out.write("}\n")
    return out.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--pr-ouvertes", type=int, metavar="N")
    args = parser.parse_args(argv)

    data = json.loads(ETAT.read_text(encoding="utf-8"))
    wrong = misplaced(data)
    if wrong:
        for line in wrong:
            # Sortie en ASCII pur : c'est le chemin d'ERREUR, donc le pire
            # endroit pour lever un `UnicodeEncodeError` de console cp1252.
            sys.stderr.write(f"ligne dans le mauvais tableau - {line}\n")
        # On ne reformate pas un fichier dont une ligne est égarée : le
        # reformatage la rendrait plus difficile à retrouver, pas moins.
        return 1
    wanted = derive(data)
    absents, perimes = ref_drift(data)
    if absents or perimes:
        for ref in absents:
            sys.stderr.write(f"la file porte {ref}, la vue ne le connait pas\n")
        for ref in perimes:
            sys.stderr.write(f"la vue porte {ref}, la file ne le connait plus\n")
        # Les compteurs dériveraient juste d'un tableau incomplet : on refuse
        # de rendre un chiffre exact sur une matière qui ne l'est pas.
        return 1
    pulls = next(b for b in data["barre"] if b["cle"] == "pr_ouvertes")
    if args.pr_ouvertes is not None:
        now = dt.datetime.now(dt.timezone.utc)
        pulls["valeur"] = args.pr_ouvertes
        pulls["libelle"] = f"PR ouvertes au {now:%d/%m/%Y %H:%M} UTC"
    elif not DATED_LABEL.search(pulls["libelle"]):
        sys.stderr.write("pr_ouvertes sans date : relancer avec --pr-ouvertes N\n")
        return 1
    drift = []
    for bar in data["barre"]:
        if bar["cle"] in DERIVED and bar["valeur"] != wanted[bar["cle"]]:
            drift.append((bar["cle"], bar["valeur"], wanted[bar["cle"]]))
            bar["valeur"] = wanted[bar["cle"]]

    text = render(data)
    # La sortie doit rester le même document.
    assert json.loads(text) == data, "le rendu a changé le contenu"

    if args.check:
        current = ETAT.read_text(encoding="utf-8")
        if drift:
            for cle, was, now in drift:
                sys.stderr.write(f"compteur {cle} : {was} ecrit, {now} dans le tableau\n")
            return 1
        if current.replace("\r\n", "\n") != text:
            sys.stderr.write("docs/etat-chantiers.json n'est pas dans sa forme\n")
            return 1
        sys.stdout.write("forme et compteurs d'accord avec le tableau\n")
        return 0

    io.open(ETAT, "w", encoding="utf-8", newline="").write(text)
    for cle, was, now in drift:
        # Pas de flèche ni d'accent dans ce qui part sur la sortie standard : la
        # console Windows du poste est en cp1252 et lève `UnicodeEncodeError`
        # sur « → », APRÈS avoir écrit le fichier — donc un succès qui se lit
        # comme un échec. Mesuré sur ce script même, le 2026-11-09.
        sys.stdout.write(f"compteur {cle} corrige : {was} -> {now}\n")
    sys.stdout.write(
        "feuilles %d/%d, lots %d/%d, dettes ouvertes %d\n" % tuple(wanted[c] for c in DERIVED)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
