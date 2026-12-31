"""R142 (P3-2) — les branches mortes du back et du front, chacune rangée.

Rejouable :

    .venv/Scripts/python -m scripts.measure_branches_mortes \\
        --sortie docs/phase0/branches-mortes.json

Lecture seule : rien n'est supprimé, rien n'est écrit hors de `--sortie`. Le
back se lit par le clone local (`git fetch` des branches, ancêtres de `main`,
commits hors `main`) ; le front, par l'API seule (aucun `git fetch` dans
`../depot-front`). Les critères, écrits avant la première mesure, sont dans
`docs/phase0/branches-mortes.md` (commit `b606a57a`). Le rangement est fait par
`ranger()`, jamais à la main : une branche sans case est un défaut du script.

Sortie 3 quand la somme des cases et des exclues n'est pas le nombre de
branches lues par l'API (rien n'est écrit : une mesure fausse ne se garde pas).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DEPOTS = {
    "back": "daoudisamy3-droid/finterminal-back",
    "front": "daoudisamy3-droid/finterminal-front",
}
EXCLUES_PAR_NOM = ("main", "verrou-agent", "journal-agent")
SEUIL_RECENT = timedelta(minutes=90)  # le seuil du verrou

CASES = (
    "fusionnee_rien_en_plus",
    "fusionnee_puis_prolongee",
    "pr_fermee_sans_fusion",
    "sans_pr",
)
EXCLUES = ("nom_protege", "pr_ouverte", "recente_sans_pr")


def ranger(branche: dict, prs: list[dict], maintenant: datetime) -> str:
    """Une seule case par branche, dans l'ordre des critères.

    `branche` : nom, sha, date (ISO), ancetre_de_main (bool).
    `prs` : les PR (numero, sha, etat, fusionnee) qui portent ce nom en tête.
    """
    if branche["nom"] in EXCLUES_PAR_NOM:
        return "nom_protege"
    if any(p["etat"] == "open" for p in prs):
        return "pr_ouverte"
    fusionnees = [p for p in prs if p["fusionnee"]]
    if fusionnees:
        if branche["ancetre_de_main"] or any(p["sha"] == branche["sha"] for p in fusionnees):
            return "fusionnee_rien_en_plus"
        return "fusionnee_puis_prolongee"
    if prs:
        return "pr_fermee_sans_fusion"
    date = datetime.fromisoformat(branche["date"])
    if maintenant - date < SEUIL_RECENT:
        return "recente_sans_pr"
    return "sans_pr"


def gh(*args: str) -> str:
    return subprocess.run(
        ["gh", "api", *args], capture_output=True, text=True, check=True, encoding="utf-8"
    ).stdout


def lignes_json(texte: str) -> list[dict]:
    return [json.loads(l) for l in texte.splitlines() if l.strip()]


def lire_branches(depot: str) -> list[dict]:
    return lignes_json(
        gh("--paginate", f"repos/{depot}/branches?per_page=100",
           "--jq", '.[] | {nom: .name, sha: .commit.sha}')
    )


def lire_prs(depot: str) -> dict[str, list[dict]]:
    """Les PR de la tête `nom`, toutes pages, ouvertes comme fermées."""
    brut = lignes_json(
        gh("--paginate", f"repos/{depot}/pulls?state=all&per_page=100",
           "--jq", '.[] | {numero: .number, nom: .head.ref, sha: .head.sha, etat: .state, '
                   'fusionnee: (.merged_at != null), depot_tete: .head.repo.full_name}')
    )
    par_nom: dict[str, list[dict]] = {}
    for p in brut:
        if p["depot_tete"] != depot:  # une PR venue d'un fork ne porte pas une branche d'ici
            continue
        par_nom.setdefault(p["nom"], []).append(p)
    return par_nom


def git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(RACINE), *args], capture_output=True, text=True, check=True,
        encoding="utf-8",
    ).stdout


def infos_back(branches: list[dict]) -> dict[str, dict]:
    """Date, ancêtre de main et commits hors main, par le clone local."""
    git("fetch", "-q", "origin")
    connues = {}
    for ligne in git("for-each-ref", "--format=%(refname:short)\t%(objectname)\t%(committerdate:iso-strict)",
                     "refs/remotes/origin").splitlines():
        ref, sha, date = ligne.split("\t")
        connues[ref.removeprefix("origin/")] = (sha, date)
    sortie = {}
    for b in branches:
        sha_local, date = connues[b["nom"]]
        if sha_local != b["sha"]:
            raise SystemExit(f"{b['nom']} : le clone lit {sha_local[:8]}, l'API {b['sha'][:8]}")
        hors = int(git("rev-list", "--count", f"origin/main..{b['sha']}").strip())
        sortie[b["nom"]] = {"date": date, "hors_main": hors, "ancetre_de_main": hors == 0}
    return sortie


def infos_front(depot: str, branches: list[dict]) -> dict[str, dict]:
    """Date et commits hors main, par l'API (le clone du front reste intact)."""
    sortie = {}
    for b in branches:
        date = gh(f"repos/{depot}/commits/{b['sha']}", "--jq", ".commit.committer.date").strip()
        hors = int(gh(f"repos/{depot}/compare/main...{b['sha']}", "--jq", ".ahead_by").strip())
        sortie[b["nom"]] = {"date": date, "hors_main": hors, "ancetre_de_main": hors == 0}
    return sortie


def mesurer(cle: str, maintenant: datetime) -> dict:
    depot = DEPOTS[cle]
    branches = lire_branches(depot)
    prs = lire_prs(depot)
    infos = infos_back(branches) if cle == "back" else infos_front(depot, branches)
    lignes = []
    for b in branches:
        i = infos[b["nom"]]
        entree = {**b, **i}
        case = ranger(entree, prs.get(b["nom"], []), maintenant)
        lignes.append({
            "nom": b["nom"], "sha": b["sha"], "date": i["date"], "case": case,
            "prs": sorted(p["numero"] for p in prs.get(b["nom"], [])),
            "hors_main": i["hors_main"],
        })
    comptes = Counter(l["case"] for l in lignes)
    return {"depot": depot, "branches_lues": len(branches), "comptes": dict(comptes), "lignes": lignes}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sortie", required=True)
    args = ap.parse_args()
    maintenant = datetime.now(timezone.utc)
    resultat = {"mesure_le": maintenant.isoformat(timespec="seconds")}
    for cle in DEPOTS:
        r = mesurer(cle, maintenant)
        if sum(r["comptes"].values()) != r["branches_lues"] or any(
            c not in CASES + EXCLUES for c in r["comptes"]
        ):
            sys.stdout.write(f"{cle} : la somme des cases n'est pas le nombre de branches\n")
            return 3
        resultat[cle] = r
        sys.stdout.write(f"{cle} : {r['branches_lues']} branches {r['comptes']}\n")
    Path(args.sortie).write_text(
        json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
