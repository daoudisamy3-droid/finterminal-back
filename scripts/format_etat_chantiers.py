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


# **6. Les deux copies d'une MÊME ligne qui se contredisent** (D303). Mesuré le
# 2026-12-28 : en résolvant un conflit vers `feat/r89-1c-detail-indice`, la
# ligne R89-1c du JSON a pris le côté `main` (`PRÊT`, PR vide) pendant que la
# file de la même branche disait « **LIVRÉ** (#1424) ». La branche effaçait la
# livraison qu'elle apportait, et `--check` comme les tests disaient oui : ils
# comparaient les RÉFÉRENCES, jamais leur état. **La file fait foi** — c'est là
# que la mesure s'écrit ; le JSON est la copie servie au téléphone, c'est donc
# lui qu'on corrige.
#
# Le mot d'état se lit au DÉBUT de la cellule, comme le pilote le lit
# (`LIVRÉE` est `LIVRÉ`, « **PRÊT après R89-2** » est `PRÊT`). Les PR se
# comparent par NUMÉRO, sans préfixe `front` : la file écrit « `front#330`,
# `#331` » pour six PR du front. Et seulement dans un sens : quand la cellule
# d'état cite des PR, le JSON doit en citer au moins une. Mesuré le 2026-12-29
# sur 1 081 lignes : 16 PR du JSON n'ont pas leur numéro dans la file (lignes
# écrites « dans cette PR » avant qu'il existe) — une précision qui manque,
# pas une contradiction — et 3 lignes à plusieurs PR (`13-1`, `F4`, `F171`)
# gardent la dernière seule dans le JSON, ce qui est juste.
ETATS = ("LIVRÉ", "PRÊT", "EN COURS", "OUVERTE", "BLOQUÉ", "À LIRE")
_NUMERO_DE_PR = re.compile(r"#(\d+)")


def queue_states() -> dict[str, tuple[int, str]]:
    """La cellule d'état de chaque ligne de la file, avec son numéro de ligne.

    Le rang de la colonne se lit dans l'en-tête de chaque tableau : `État` est
    3ᵉ chez les lots, 4ᵉ chez les dettes.
    """
    out: dict[str, tuple[int, str]] = {}
    rang = None
    for numero, line in enumerate(FILE.read_text(encoding="utf-8").splitlines(), 1):
        if not line.startswith("|"):
            continue
        cells = [c.replace("\x00", "|").strip() for c in line.replace("\\|", "\x00").split("|")]
        noms = [c.replace("*", "").strip().lower() for c in cells]
        if "état" in noms:
            rang = noms.index("état")
            continue
        ref = cells[1].replace("*", "").strip() if len(cells) > 1 else ""
        if rang is None or rang >= len(cells) or not _A_UN_CHIFFRE.search(ref):
            continue
        if set(ref) <= set("-: "):
            continue
        out[ref] = (numero, cells[rang])
    return out


_TETE = re.compile(r"^\s*\*\*[^*]+\*\*\s*\(?\s*`?(?:front)?#\d+")
_FIN_DE_TETE = re.compile(r" — |\. ")


def _pr_de_tete(cellule: str) -> str:
    """Les PR qui SUIVENT le mot d'état, jusqu'à la première coupure de phrase.

    « **LIVRÉ** (#1424) » ou « **LIVRÉ** `#252` (sonde) + `#478` (lecture) » :
    ce sont les PR de la ligne. Une PR citée plus loin est un contexte —
    « **BLOQUÉ** — **D37-0 rendue** `#588` » ne dit pas que D37 est `#588`,
    ni « **LIVRÉ** dans cette PR … `#126` » que D237 l'est.
    """
    if not _TETE.match(cellule):
        return ""
    corps = cellule.split("**", 2)[2]
    return _FIN_DE_TETE.split(corps, maxsplit=1)[0]


def _mot_d_etat(cellule: str) -> str | None:
    tete = cellule.replace("*", "").strip().upper()
    return next((e for e in ETATS if tete.startswith(e)), None)


def row_disagreements(data: dict[str, Any]) -> list[str]:
    """Les lignes dont l'état ou la PR diffère entre la file et la vue."""
    if not FILE.exists():
        return []
    file = queue_states()
    out = []
    for row in data.get("chantiers", []):
        if row["ref"] not in file:
            continue  # absente de la file : `ref_drift` le dit déjà
        numero, cellule = file[row["ref"]]
        mot = _mot_d_etat(cellule)
        if mot != row["etat"]:
            out.append(
                f"{row['ref']} : la file (ligne {numero}) dit {mot or cellule[:40]!r}, "
                f"la vue dit {row['etat']!r}"
            )
        cites = set(_NUMERO_DE_PR.findall(_pr_de_tete(cellule)))
        servis = set(_NUMERO_DE_PR.findall(row.get("pr") or ""))
        if cites and not cites & servis:
            out.append(
                f"{row['ref']} : la file (ligne {numero}) cite "
                f"{', '.join('#' + n for n in sorted(cites, key=int))}, "
                f"la vue porte pr={row.get('pr')!r}"
            )
    return out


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
    return {**derive_leaves(data), **derive_rows(data)}


def derive_rows(data: dict[str, Any]) -> dict[str, int]:
    """Les compteurs que le tableau du JSON porte SEUL, sans autre fichier.

    Séparés de `derive_leaves` pour le pilote de fusion (D306) : pendant une
    fusion, il ne voit que le JSON fusionné, et `docs/feuilles.json` dans
    NOTRE version seulement.
    """
    rows = data["chantiers"]
    return {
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
    contradictions = row_disagreements(data)
    if contradictions:
        enc = sys.stderr.encoding or "utf-8"
        for line in contradictions:
            # La cellule citée peut porter une flèche : sur la console cp1252
            # du poste, elle lèverait sur le chemin d'erreur même.
            line = line.encode(enc, "replace").decode(enc)
            sys.stderr.write(f"ligne en desaccord - {line}\n")
        # Même refus que plus haut : un compteur dérivé d'une ligne fausse
        # serait faux, et c'est la file qui fait foi, pas ce script.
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
