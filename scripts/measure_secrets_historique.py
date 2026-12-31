"""R138 (P2-0) : chercher des secrets dans TOUT l'historique git, back et front.

Rejouable :
    .venv/Scripts/python -m scripts.measure_secrets_historique \
        --paquet mesures/detect_secrets_pkg --depot back=. --depot front=../depot-front

L'outil est `detect-secrets` (Yelp, Apache-2.0), installe HORS du `.venv` par
`pip install --target mesures/detect_secrets_pkg detect-secrets` : le back ne le
porte pas. Il ne lit que des lignes ; l'historique est donc lu par
`git log --all -p -U0` et chaque ligne AJOUTEE passe par `scan_line`.

**Aucune valeur n'est jamais ecrite** : ni sur la sortie, ni dans le rapport.
On garde le depot, le fichier, le commit court, le type de detecteur et, quand
la ligne en porte un, le NOM de variable (majuscules et soulignes). Un
detecteur qui touche une ligne sans nom de variable sort `nom: —`.

Sortie 3 quand un depot ne se lit pas (rien n'est ecrit), 0 sinon : trouver des
candidats n'est pas un echec du script, c'est son resultat.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable, Iterator

SORTIE_ILLISIBLE = 3

# Un nom de variable d'environnement : MAJUSCULES, chiffres, soulignes, 4+ signes.
NOM_VARIABLE = re.compile(r"\b([A-Z][A-Z0-9_]{3,})\b\s*[:=]")

# Fichiers dont les « secrets » sont des empreintes, pas des cles : un verrou
# de dependances porte des centaines de hachages `sha512-…` / `sha256:…`.
FICHIERS_EMPREINTES = (
    "package-lock.json",
    "yarn.lock",
    "poetry.lock",
    "Pipfile.lock",
)

# Un detecteur qui ne cherche pas une cle : l'entropie seule ramasse des
# identifiants, des hachages et des URL de CDN. On les compte a part.
DETECTEURS_BRUITS = ("Base64 High Entropy String", "Hex High Entropy String")


def lignes_ajoutees(flux: Iterable[bytes]) -> Iterator[tuple[str, str, str]]:
    """Rend (commit, fichier, ligne) pour chaque ligne ajoutee de `git log -p`.

    Format attendu : `git log --all -p -U0 --no-color --format=@@COMMIT %H`.
    Les lignes `+++`/`---` (en-tetes de fichier) ne sont pas du contenu.
    """
    commit = ""
    fichier = ""
    for brut in flux:
        ligne = brut.decode("utf-8", errors="replace").rstrip("\r\n")
        if ligne.startswith("@@COMMIT "):
            commit = ligne.split(" ", 1)[1]
        elif ligne.startswith("+++ "):
            chemin = ligne[4:]
            fichier = chemin[2:] if chemin.startswith("b/") else chemin
        elif ligne.startswith("+") and not ligne.startswith("+++"):
            yield commit, fichier, ligne[1:]


def nom_de_variable(ligne: str) -> str | None:
    """Le NOM porte par la ligne, jamais sa valeur."""
    m = NOM_VARIABLE.search(ligne)
    return m.group(1) if m else None


NOM_SENSIBLE = re.compile(r"key|token|secret|passw|credential|auth", re.IGNORECASE)


def classer(fichier: str, detecteur: str, ligne: str = "") -> str:
    """`candidat` (a regarder), ou `bruit` (empreinte, entropie seule).

    Une cle FRED ou Finnhub est un hexadecimal ou un base64 : le detecteur
    d'entropie est le SEUL qui la voit. L'entropie reste donc candidate quand
    la ligne porte un nom de cle, de jeton ou de secret (hors verrous de
    dependances, qui ne portent que des empreintes).
    """
    if Path(fichier).name in FICHIERS_EMPREINTES:
        return "bruit"
    if detecteur in DETECTEURS_BRUITS:
        return "candidat" if NOM_SENSIBLE.search(ligne) else "bruit"
    return "candidat"


def lire_historique(depot: Path) -> subprocess.Popen:
    return subprocess.Popen(
        ["git", "-C", str(depot), "log", "--all", "-p", "-U0", "--no-color",
         "--format=@@COMMIT %H"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )


def scanner(depot: Path, paquet: Path) -> dict:
    sys.path.insert(0, str(paquet.resolve()))
    from detect_secrets.core.scan import scan_line  # noqa: PLC0415
    from detect_secrets.settings import default_settings  # noqa: PLC0415

    trouvailles: list[dict] = []
    lignes = 0
    proc = lire_historique(depot)
    assert proc.stdout is not None
    deja_vues: set[tuple[str, str]] = set()
    with default_settings():
        for commit, fichier, ligne in lignes_ajoutees(proc.stdout):
            lignes += 1
            if len(ligne) > 2000:  # une ligne minifiee n'est pas une cle
                continue
            # Une ligne identique dans le meme fichier a deja ete jugee a son
            # premier commit (le plus recent, `git log` va du dernier au
            # premier) : sans cela, une file reecrite des milliers de fois
            # repasse des millions de fois dans le detecteur.
            cle = (fichier, ligne)
            if cle in deja_vues:
                continue
            deja_vues.add(cle)
            vus = set()
            for secret in scan_line(ligne):
                if secret.type in vus:
                    continue
                vus.add(secret.type)
                classe = classer(fichier, secret.type, ligne)
                valeur = secret.secret_value
                # Le verdict se prend ICI, sur la valeur de CETTE ligne : le
                # relire par `git show` du commit entier, comme la premiere
                # version, rejugeait toutes les lignes du fichier (3,1 millions
                # de « a verifier » pour 14 981 candidats, mesure du 2026-12-31).
                trouvailles.append({
                    "commit": commit[:10],
                    "fichier": fichier,
                    "detecteur": secret.type,
                    "nom": nom_de_variable(ligne),
                    "classe": classe,
                    "verdict": verdict(classe, valeur),
                    "longueur": None if valeur is None else len(valeur),
                })
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"git log a echoue ({proc.returncode})")
    return {"lignes_ajoutees": lignes, "trouvailles": trouvailles}


def resumer(nom: str, resultat: dict, nb_commits: int) -> dict:
    t = resultat["trouvailles"]
    candidats = [x for x in t if x["classe"] == "candidat"]
    par_detecteur = Counter(x["detecteur"] for x in candidats)
    groupes: dict[tuple, set] = defaultdict(set)
    for x in candidats:
        groupes[(x["fichier"], x["detecteur"], x["nom"])].add(x["commit"])
    # Les candidats a verifier, regroupes : jamais une ligne par detection.
    a_verifier: dict[tuple, dict] = {}
    for x in candidats:
        if x.get("verdict") != "a_verifier":
            continue
        g = a_verifier.setdefault(
            (x["fichier"], x["detecteur"], x["nom"]),
            {"fichier": x["fichier"], "detecteur": x["detecteur"],
             "nom": x["nom"], "detections": 0, "commits": set(),
             "longueurs": set()})
        g["detections"] += 1
        g["commits"].add(x["commit"])
        if x.get("longueur") is not None:
            g["longueurs"].add(x["longueur"])
    return {
        "verdicts": dict(Counter(x.get("verdict") for x in candidats)),
        "a_verifier": [
            {**g, "commits": sorted(g["commits"])[:5],
             "nb_commits": len(g["commits"]),
             "longueurs": sorted(g["longueurs"])[:5]}
            for g in sorted(a_verifier.values(),
                            key=lambda g: (-g["detections"], g["fichier"]))
        ],
        "depot": nom,
        "commits": nb_commits,
        "lignes_ajoutees": resultat["lignes_ajoutees"],
        "detections": len(t),
        "bruit": len(t) - len(candidats),
        "candidats": len(candidats),
        "par_detecteur": dict(sorted(par_detecteur.items())),
        "a_regarder": [
            {"fichier": f, "detecteur": d, "nom": n, "commits": sorted(c)}
            for (f, d, n), c in sorted(groupes.items(), key=lambda kv: str(kv[0]))
        ],
    }


MOTS_FACTICES = (
    "test", "fake", "dummy", "example", "changeme", "placeholder", "mock",
    "secret", "password", "passwd", "pass", "user", "localhost", "127.0.0.1",
    "xxx", "abc", "exemple", "cle", "clé", "faux", "replay", "public", "s3cr3t",
    "mauvais", "bon", "123", "token", "your", "sample", "demo", "foo", "bar",
)


def est_factice(valeur: str) -> bool:
    """Une valeur qui porte un mot de bouchon, ou un seul signe repete.

    Sert a TRIER les candidats ; une valeur non factice n'est pas pour autant
    une cle (c'est `a_verifier`), et on n'ecrit jamais la valeur elle-meme.
    """
    v = valeur.lower()
    return len(set(v)) <= 2 or any(m in v for m in MOTS_FACTICES)


# Les cles des services du depot font 20 (Finnhub) a 32 signes (FRED, FMP,
# TwelveData) : une « valeur » de 3 a 15 signes releve par l'entropie est un
# mot entre guillemets, pas une cle. Mesure du 2026-12-31 : sur 7 074 « a
# verifier » du back, les longueurs relevees sont 3, 4, 5, 6, 7...
LONGUEUR_MIN_CLE = 16


def verdict(classe: str, valeur: str | None) -> str | None:
    """`factice`, `court` (< 16 signes), `a_verifier`, ou None pour le bruit."""
    if classe == "bruit" or valeur is None:
        return None
    if est_factice(valeur):
        return "factice"
    return "court" if len(valeur) < LONGUEUR_MIN_CLE else "a_verifier"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--paquet", required=True, help="dossier de `pip install --target`")
    p.add_argument("--depot", action="append", required=True, metavar="NOM=CHEMIN")
    p.add_argument("--sortie", default=None, help="fichier JSON (sans aucune valeur)")
    args = p.parse_args(argv)

    resumes = []
    for spec in args.depot:
        nom, _, chemin = spec.partition("=")
        depot = Path(chemin)
        try:
            n = subprocess.run(
                ["git", "-C", str(depot), "rev-list", "--count", "--all"],
                capture_output=True, text=True, check=True,
            ).stdout.strip()
            resultat = scanner(depot, Path(args.paquet))
        except (subprocess.CalledProcessError, RuntimeError, OSError) as e:
            sys.stderr.write(f"{nom}: illisible ({type(e).__name__})\n")
            return SORTIE_ILLISIBLE
        r = resumer(nom, resultat, int(n))
        resumes.append(r)

    for r in resumes:
        sys.stdout.write(
            f"{r['depot']}: {r['commits']} commits, {r['lignes_ajoutees']} lignes ajoutees, "
            f"{r['detections']} detections dont {r['bruit']} de bruit, "
            f"{r['candidats']} candidats\n"
        )
        sys.stdout.write(f"  verdicts : {r['verdicts']}\n")
        for g in r["a_verifier"][:40]:
            sys.stdout.write(
                f"  A VERIFIER {g['fichier']} | {g['detecteur']} | "
                f"nom: {g['nom'] or '-'} | {g['detections']} detections, "
                f"{g['nb_commits']} commits dont {g['commits'][0]} | "
                f"longueurs {g['longueurs']}\n"
            )
    if args.sortie:
        Path(args.sortie).write_text(
            json.dumps({"depots": resumes}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
