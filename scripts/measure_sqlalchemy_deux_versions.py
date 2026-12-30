"""D294 : la suite de tests sous deux versions de SQLAlchemy, rejouable.

Mesure : `requirements.txt` demande `sqlalchemy[asyncio]>=2.0` sans borne haute,
donc la production prend la dernière version publiée. La suite passe-t-elle sous
la plus haute 2.1 (celle de la CI) ET sous la plus haute 2.0 (le plancher que la
borne annonce) ? Le résultat est écrit dans `docs/phase0/sqlalchemy-deux-versions.md`.

Chaque version est installée par `pip --target` dans `mesures/` (gitignoré) : le
`.venv` n'est jamais touché. xdist l'est aussi (`mesures/xdist`), pour tenir la
suite entière en une vingtaine de minutes avec `-n 4`.

    .venv/Scripts/python -m pip install --target mesures/sa21 "sqlalchemy==2.1.10"
    .venv/Scripts/python -m pip install --target mesures/sa20 "sqlalchemy==2.0.59" greenlet
    .venv/Scripts/python -m pip install --target mesures/xdist pytest-xdist
    .venv/Scripts/python -m scripts.measure_sqlalchemy_deux_versions

Sortie : `mesures/d294_sa21.txt` et `mesures/d294_sa20.txt` (code de sortie, durée,
fin du rapport pytest). Code de sortie : 0 si les deux versions passent, 1 sinon,
2 si un dossier d'installation manque (rien n'est lancé, rien n'est conclu).
"""
import os
import subprocess
import sys
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MESURES = os.path.join(RACINE, "mesures")
VERSIONS = ("sa21", "sa20")

# Affiche la version réellement chargée (preuve que le dossier --target gagne sur
# le .venv), puis lance la suite complète hors réseau.
PROGRAMME = (
    "import sqlalchemy, sys, pytest;"
    "print('SQLALCHEMY', sqlalchemy.__version__);"
    "sys.exit(pytest.main(['tests', '-m', 'not network', '-n', '4', '-q',"
    " '-p', 'no:cacheprovider']))"
)


def main() -> int:
    manquants = [
        n for n in (*VERSIONS, "xdist") if not os.path.isdir(os.path.join(MESURES, n))
    ]
    if manquants:
        sys.stdout.write("dossiers absents dans mesures/ : " + ", ".join(manquants) + "\n")
        return 2
    pire = 0
    for nom in VERSIONS:
        env = dict(os.environ)
        env.pop("FINTERMINAL_API_KEY", None)  # sinon chaque appel de test sort en 401
        env["PYTHONPATH"] = os.pathsep.join(
            [os.path.join(MESURES, nom), os.path.join(MESURES, "xdist")]
        )
        env["PYTHONIOENCODING"] = "utf-8"
        debut = time.time()
        p = subprocess.run(
            [sys.executable, "-c", PROGRAMME],
            env=env, capture_output=True, text=True, encoding="utf-8",
            errors="replace", cwd=RACINE,
        )
        duree = time.time() - debut
        chemin = os.path.join(MESURES, f"d294_{nom}.txt")
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(f"exit: {p.returncode}\nduree_s: {duree:.1f}\n\n")
            f.write(p.stdout[:200] + "\n[...]\n" + p.stdout[-6000:])
        sys.stdout.write(f"{nom} exit {p.returncode} {duree:.0f} s\n")
        pire = max(pire, 1 if p.returncode else 0)
    return pire


if __name__ == "__main__":
    sys.exit(main())
