# -*- coding: utf-8 -*-
"""Rebase une branche de lot sur origin/main en reportant SA ligne de file.

    python -m scripts.rebase_lot lot/r97-matrice-poste-outil R97

LE DEFAUT QUE CE SCRIPT CONTOURNE EST INSCRIT EN D298 (`#1408`), ET IL N'EST PAS
CORRIGE. `docs/chantiers.md` et `docs/etat-chantiers.json` sont touches par CHAQUE
lot : des que le moteur fusionne une autre branche, toute branche ouverte entre en
conflit sur ces deux fichiers. Mesure du 2026-12-27 : quatre branches touchees en
une soiree, et aucune n'etait fausse.

La resolution est TOUJOURS LA MEME -- prendre la version de `main` et y reposer la
ligne du lot -- donc elle s'automatise au lieu de se refaire a la main. Ce qui ne
s'automatise pas, et que ce script ne fait pas :

- **il ne recalcule PAS la barre**. Lancer `python -m scripts.format_etat_chantiers`
  (sans `--check`, puis avec) apres chaque passage, et commiter le resultat. La
  barre est le compteur que la CI compare au tableau FUSIONNE, et c'est elle qui
  fait tomber le test.
- **il refuse tout conflit hors des deux fichiers de file**. Un conflit sur du code
  demande une lecture, pas une regle.
- **il ne pousse rien**. Le `--force-with-lease` reste une decision.

Et la limite de methode : ce script RECOPIE la ligne telle que la branche l'ecrit.
Si `main` a referme la meme ligne entre-temps, il ecrase ce que main en disait --
c'est pourquoi il assert qu'il n'y a QU'UNE ligne portant la reference, des deux
cotes, et s'arrete sinon.
"""

import json, pathlib, subprocess, sys

FILES = ("docs/chantiers.md", "docs/etat-chantiers.json")

def git(*a, check=True, texte=False):
    r = subprocess.run(["git", *a], capture_output=True)
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(a)} : {r.stderr.decode('utf-8', 'replace')[:300]}")
    return r.stdout.decode("utf-8", "replace") if texte else r.stdout

def lignes_md(contenu, ref):
    out = [l for l in contenu.splitlines(keepends=True) if l.startswith(f"| {ref} |")]
    assert len(out) == 1, f"{len(out)} lignes pour {ref}"
    return out[0]

branche, ref = sys.argv[1], sys.argv[2]
git("checkout", "-q", branche)
# Ce que la branche dit de SA ligne, avant tout rebase.
ligne = lignes_md(git("show", f"{branche}:docs/chantiers.md", texte=True), ref)
entree = next(c for c in json.loads(git("show", f"{branche}:docs/etat-chantiers.json", texte=True))["chantiers"]
              if c.get("ref") == ref)

r = subprocess.run(["git", "-c", "core.safecrlf=false", "rebase", "origin/main"],
                   capture_output=True)
tours = 0
while r.returncode != 0 and tours < 12:
    tours += 1
    conflits = [l[3:].strip() for l in git("status", "--porcelain", texte=True).splitlines()
                if l[:2] in ("UU", "AA")]
    inconnus = [c for c in conflits if c not in FILES]
    if inconnus:
        raise SystemExit(f"conflit hors fichiers de file : {inconnus}")
    if not conflits:   # commit devenu vide
        r = subprocess.run(["git", "-c", "core.safecrlf=false", "rebase", "--skip"],
                           capture_output=True)
        continue
    git("checkout", "-q", "--ours", *conflits)
    p = pathlib.Path("docs/chantiers.md")
    ls = p.read_bytes().decode("utf-8").splitlines(keepends=True)
    n = 0
    for i, l in enumerate(ls):
        if l.startswith(f"| {ref} |"):
            ls[i] = ligne; n += 1
    assert n == 1, f"{n} lignes {ref} dans la version de main"
    p.write_bytes("".join(ls).encode("utf-8"))
    q = pathlib.Path("docs/etat-chantiers.json")
    d = json.loads(q.read_bytes().decode("utf-8"))
    m = 0
    for i, c in enumerate(d["chantiers"]):
        if c.get("ref") == ref:
            d["chantiers"][i] = entree; m += 1
    assert m == 1, f"{m} entrees {ref}"
    q.write_bytes((json.dumps(d, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    git("add", *conflits)
    r = subprocess.run(["git", "-c", "core.safecrlf=false", "rebase", "--continue"],
                       capture_output=True, env={**__import__("os").environ,
                                                 "GIT_EDITOR": "true"})
if r.returncode != 0:
    raise SystemExit("rebase non termine : " + r.stderr.decode("utf-8", "replace")[:300])
print(f"{branche} : rebase OK en {tours} resolution(s)")
