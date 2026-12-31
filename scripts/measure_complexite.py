"""R143 (P3-3) — la complexité (`radon`) et les doublons (`jscpd`), chaque résultat rangé.

Rejouable :

    .venv/Scripts/python -m pip install --target mesures/complexite_pkg radon coverage
    npx --yes jscpd@4 --min-lines 50 --min-tokens 100 --max-lines 1000000 \\
        --max-size 50mb --format python --reporters json \\
        --output mesures/jscpd_back --gitignore --silent app scripts tests
    npx --yes jscpd@4 --min-lines 50 --min-tokens 100 --max-lines 1000000 \\
        --max-size 50mb --format "javascript,jsx,python" --reporters json \\
        --output mesures/jscpd_front --gitignore --silent \\
        <front>/src <front>/scripts <front>/tests
    .venv/Scripts/python mesures/r143_couverture.py     # coverage de la suite
    .venv/Scripts/python -m scripts.measure_complexite --paquet mesures/complexite_pkg \\
        --front ../depot-front --jscpd-back mesures/jscpd_back/jscpd-report.json \\
        --jscpd-front mesures/jscpd_front/jscpd-report.json \\
        --couverture mesures/r143_couverture.json --sortie docs/phase0/complexite-doublons.json

`jscpd` plafonne par défaut à 1 000 lignes et 100 Ko par fichier, et saute EN
SILENCE les fichiers plus gros : mesuré le 2026-12-31, 1 355 fichiers lus au
lieu de 1 408, et un doublon manqué. D'où `--max-lines` et `--max-size`.

Lecture seule : rien n'est modifié, rien n'est écrit hors de `--sortie`.
Les critères, écrits avant la première mesure, sont dans
`docs/phase0/complexite-doublons.md` (commit `af0ae12e`). Le rangement est
fait ICI, par règle : un résultat sans case est un défaut du script.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BACK_DOSSIERS = ("app", "scripts", "tests")
FRONT_DOSSIERS = ("src", "scripts", "tests")
RANG_A_RELIRE = 11  # rang C de radon
TOP = 10


def case_du_chemin(chemin: str) -> str:
    """La case d'un fichier, par son chemin relatif à la racine de son dépôt."""
    parties = chemin.replace("\\", "/").split("/")
    if "fixtures" in parties[:-1] or "__snapshots__" in parties[:-1]:
        return "fixture"
    tete = parties[0]
    if tete == "tests":
        return "test"
    if tete == "scripts":
        return "cadre"
    if tete in ("app", "src"):
        return "code produit"
    return None  # hors périmètre : un défaut s'il arrive ici


def case_du_doublon(a: str, b: str) -> str:
    ca, cb = case_du_chemin(a), case_du_chemin(b)
    if ca is None or cb is None:
        return None
    return ca if ca == cb else f"entre {min(ca, cb)} et {max(ca, cb)}"


def suivis(depot: Path, dossiers: tuple[str, ...], motif: str) -> list[str]:
    r = subprocess.run(["git", "-C", str(depot), "ls-files", *dossiers],
                       capture_output=True, text=True, check=True, encoding="utf-8")
    return [f for f in r.stdout.splitlines() if re.search(motif, f)]


# --------------------------------------------------------------------------
# Lignes du corps des fonctions : seules elles disent qu'un test a « atteint »
# --------------------------------------------------------------------------

def lignes_de_corps(source: str) -> list[tuple[int, int, int]]:
    """(ligne du def, première ligne du corps, dernière ligne) pour chaque
    fonction. La ligne du `def`, ses décorateurs et sa docstring tournent à
    l'import du module : un test qui n'importe que le module ne l'atteint pas."""
    try:
        arbre = ast.parse(source)
    except SyntaxError:
        return []
    out = []
    for n in ast.walk(arbre):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            corps = n.body
            if (corps and isinstance(corps[0], ast.Expr) and isinstance(corps[0].value, ast.Constant)
                    and isinstance(corps[0].value.value, str) and len(corps) > 1):
                corps = corps[1:]
            out.append((n.lineno, corps[0].lineno, n.end_lineno or corps[-1].lineno))
    return out


class Couverture:
    def __init__(self, chemin: Path | None):
        self.fichiers: dict[str, dict] = {}
        if chemin and chemin.exists():
            brut = json.loads(chemin.read_text(encoding="utf-8"))
            for f, v in brut["files"].items():
                self.fichiers[f.replace("\\", "/")] = v
        self._corps: dict[str, list[tuple[int, int, int]]] = {}

    def mesuree(self) -> bool:
        return bool(self.fichiers)

    def _dans_un_corps(self, fichier: str) -> set[int]:
        if fichier not in self._corps:
            src = (RACINE / fichier).read_text(encoding="utf-8", errors="replace")
            self._corps[fichier] = lignes_de_corps(src)
        lignes: set[int] = set()
        for _, debut, fin in self._corps[fichier]:
            lignes.update(range(debut, fin + 1))
        return lignes

    def atteinte(self, fichier: str, debut: int, fin: int) -> dict:
        """Part des lignes exécutables de corps de fonction, dans [debut, fin],
        qu'un test a exécutées."""
        if not self.mesuree():
            return {"atteinte": None, "raison": "couverture non mesurée"}
        v = self.fichiers.get(fichier)
        if v is None:
            return {"atteinte": False, "lignes_executees": 0, "lignes_executables": None,
                    "raison": "fichier jamais importé par la suite"}
        corps = self._dans_un_corps(fichier)
        plage = set(range(debut, fin + 1)) & corps
        faites = plage & set(v["executed_lines"])
        manquees = plage & set(v["missing_lines"])
        total = len(faites) + len(manquees)
        return {"atteinte": bool(faites), "lignes_executees": len(faites),
                "lignes_executables": total,
                "part": round(len(faites) / total, 3) if total else None}


# --------------------------------------------------------------------------
# radon
# --------------------------------------------------------------------------

def _fonction(b, parent: str) -> list:
    nom = f"{parent}{b.classname}.{b.name}" if b.is_method and b.classname else f"{parent}{b.name}"
    out = [(nom, b)]
    # radon ne compte PAS la complexité d'une fonction imbriquée dans celle qui
    # la contient (rubik/radon#68) et ne la rend pas : elle se compte à part.
    for c in b.closures:
        out.extend(_fonction(c, nom + "."))
    return out


def _aplatir(blocs, parent: str = "") -> list:
    """`cc_visit` rend déjà à plat les fonctions, les classes ET leurs
    méthodes (mesuré : les prendre aussi par `Class.methods` les comptait deux
    fois). Restent à ajouter les fonctions imbriquées et les classes internes."""
    out = []
    for b in blocs:
        if hasattr(b, "methods"):  # une classe : ses méthodes sont déjà dans `blocs`
            for interne in getattr(b, "inner_classes", []):
                out.extend(_aplatir(list(interne.methods) + list(getattr(interne, "inner_classes", [])),
                                    f"{parent}{b.name}."))
        else:
            out.extend(_fonction(b, parent))
    return out


def lancer_radon(paquet: Path, fichiers: list[str]) -> list[dict]:
    sys.path.insert(0, str(paquet))
    from radon.complexity import cc_rank, cc_visit  # noqa: PLC0415 — installé hors du .venv

    out = []
    for f in fichiers:
        src = (RACINE / f).read_text(encoding="utf-8", errors="replace")
        try:
            blocs = cc_visit(src)
        except SyntaxError:
            out.append({"fichier": f, "erreur": "syntaxe illisible par radon"})
            continue
        for nom, b in _aplatir(blocs):
            out.append({"fichier": f, "ligne": b.lineno, "fin": b.endline, "nom": nom,
                        "complexite": b.complexity, "rang": cc_rank(b.complexity),
                        "case": case_du_chemin(f)})
    return out


# --------------------------------------------------------------------------
# jscpd
# --------------------------------------------------------------------------

def _relatif(nom: str, depot: Path) -> str | None:
    p = Path(nom)
    p = (RACINE / p).resolve() if not p.is_absolute() else p.resolve()
    try:
        return p.relative_to(depot.resolve()).as_posix()
    except ValueError:
        return None


def lire_jscpd(rapport: Path, depot: Path, suivis_: set[str], nom_depot: str) -> dict:
    brut = json.loads(rapport.read_text(encoding="utf-8"))
    lus = set()
    for fmt in brut["statistics"]["formats"].values():
        for s in fmt["sources"]:
            r = _relatif(s, depot)
            if r:
                lus.add(r)
    doublons, hors_depot = [], 0
    for d in brut["duplicates"]:
        a = _relatif(d["firstFile"]["name"], depot)
        b = _relatif(d["secondFile"]["name"], depot)
        if a not in suivis_ or b not in suivis_:
            hors_depot += 1
            continue
        cote_a = {"fichier": a, "debut": d["firstFile"]["start"], "fin": d["firstFile"]["end"]}
        cote_b = {"fichier": b, "debut": d["secondFile"]["start"], "fin": d["secondFile"]["end"]}
        doublons.append({
            "depot": nom_depot, "lignes": d["lines"], "jetons": d["tokens"],
            "a": cote_a, "b": cote_b, "case": case_du_doublon(a, b),
            # Mesuré le 2026-12-31 : jscpd 4.3.1 rend un côté qui finit AVANT de
            # commencer (`test_portfolio_history.py` 517 → 341). Gardé, compté à
            # part, jamais classé : sa taille n'est pas lisible.
            "localisation_valide": all(c["fin"] >= c["debut"] for c in (cote_a, cote_b)),
        })
    non_lus = sorted(suivis_ - lus)
    # Un fichier non lu de moins de 50 lignes ne peut porter aucun doublon au
    # seuil : seuls les autres seraient un trou de la mesure.
    longs = [f for f in non_lus
             if len((depot / f).read_text(encoding="utf-8", errors="replace").splitlines()) >= 50]
    return {
        "fichiers_suivis": len(suivis_),
        "fichiers_lus_suivis": len(lus & suivis_),
        "suivis_non_lus": non_lus,
        "suivis_non_lus_50_lignes_ou_plus": longs,
        "lus_non_suivis": len(lus - suivis_),
        "doublons_hors_depot": hors_depot,
        "doublons": doublons,
    }


# --------------------------------------------------------------------------
# Front : un test importe-t-il directement le fichier ?
# --------------------------------------------------------------------------

IMPORT_JS = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)['"](\.{1,2}/[^'"]+)['"]""")


def importes_par_les_tests(front: Path, fichiers_js: list[str]) -> dict[str, list[str]]:
    """fichier du front -> tests ou contrôles `check-*` qui l'importent directement."""
    connus = set(fichiers_js)
    lecteurs = [f for f in fichiers_js
                if f.startswith("tests/") or re.match(r"scripts/check-[^/]+$", f)]
    out: dict[str, list[str]] = {}
    for t in lecteurs:
        src = (front / t).read_text(encoding="utf-8", errors="replace")
        for m in IMPORT_JS.finditer(src):
            cible = (Path(t).parent / m.group(1)).as_posix()
            cible = re.sub(r"(^|/)\./", r"\1", cible)
            while "/../" in "/" + cible:
                avant = cible
                cible = re.sub(r"[^/]+/\.\./", "", cible, count=1)
                if cible == avant:
                    break
            for essai in (cible, *(cible + e for e in (".js", ".jsx", ".mjs", "/index.js", "/index.jsx"))):
                if essai in connus:
                    out.setdefault(essai, []).append(t)
                    break
    return out


# --------------------------------------------------------------------------

def _comptes(lignes: list[dict], cle: str = "case") -> dict:
    return dict(Counter(x[cle] for x in lignes).most_common())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--paquet", type=Path, required=True)
    ap.add_argument("--front", type=Path, required=True)
    ap.add_argument("--jscpd-back", type=Path, required=True)
    ap.add_argument("--jscpd-front", type=Path, required=True)
    ap.add_argument("--couverture", type=Path)
    ap.add_argument("--sortie", type=Path, required=True)
    a = ap.parse_args(argv)
    front = a.front.resolve()

    py_back = suivis(RACINE, BACK_DOSSIERS, r"\.py$")
    fonctions = lancer_radon(a.paquet.resolve(), py_back)
    erreurs = [f for f in fonctions if "erreur" in f]
    fonctions = [f for f in fonctions if "erreur" not in f]
    a_relire = [f for f in fonctions if f["complexite"] >= RANG_A_RELIRE]

    cov = Couverture(a.couverture)
    produit = sorted((f for f in fonctions if f["case"] == "code produit"),
                     key=lambda f: (-f["complexite"], f["fichier"], f["ligne"]))
    top_fonctions = []
    for f in produit[:TOP]:
        top_fonctions.append({**f, "test": cov.atteinte(f["fichier"], f["ligne"], f["fin"])})
    produit_a_relire = [{**f, "test": cov.atteinte(f["fichier"], f["ligne"], f["fin"])}
                        for f in produit if f["complexite"] >= RANG_A_RELIRE]
    non_atteintes = [f for f in produit_a_relire if f["test"]["atteinte"] is False]

    fichiers_front = suivis(front, FRONT_DOSSIERS, r"\.(m?jsx?|py)$")
    back = lire_jscpd(a.jscpd_back, RACINE, set(py_back), "back")
    fr = lire_jscpd(a.jscpd_front, front, set(fichiers_front), "front")
    tous = back["doublons"] + fr["doublons"]
    invalides = [d for d in tous if not d["localisation_valide"]]
    importes = importes_par_les_tests(front, [f for f in fichiers_front if not f.endswith(".py")])

    def test_cote(depot: str, cote: dict) -> dict:
        if depot == "back":
            return cov.atteinte(cote["fichier"], cote["debut"], cote["fin"])
        lecteurs = importes.get(cote["fichier"], [])
        return {"atteinte": bool(lecteurs), "regle": "import direct (statique)",
                "importe_par": sorted(lecteurs)[:5], "nombre": len(lecteurs)}

    avec_produit = sorted((d for d in tous if "code produit" in d["case"] and d["localisation_valide"]),
                          key=lambda d: (-d["lignes"], d["a"]["fichier"]))
    top_doublons = [{**d, "test_a": test_cote(d["depot"], d["a"]), "test_b": test_cote(d["depot"], d["b"])}
                    for d in avec_produit[:TOP]]

    sans_case = [x for x in fonctions + tous if not x.get("case")]
    hors_fixture = [d for d in tous if d["case"] != "fixture"]
    resultat = {
        "outils": {"radon": "6.0.1", "jscpd": "4.3.1 (npx jscpd@4)", "coverage": "7.18.1"},
        "radon": {
            "fichiers": len(py_back), "illisibles": erreurs, "fonctions": len(fonctions),
            "par_case": _comptes(fonctions),
            "a_relire": len(a_relire),
            "a_relire_par_case": _comptes(a_relire),
            "a_relire_par_case_et_rang": dict(Counter(f'{f["case"]} : {f["rang"]}' for f in a_relire).most_common()),
            "top_code_produit": top_fonctions,
            "code_produit_a_relire_non_atteintes": len(non_atteintes),
            # Le détail ne porte que le code produit : tests et outillage se
            # comptent (ci-dessus), ils ne se relisent pas en priorité.
            "code_produit_a_relire": produit_a_relire,
        },
        "jscpd": {
            "seuils": {"lignes": 50, "jetons": 100},
            "back": {k: v for k, v in back.items() if k != "doublons"},
            "front": {k: v for k, v in fr.items() if k != "doublons"},
            "doublons": len(tous), "par_case": _comptes(tous),
            "localisation_invalide": len(invalides),
            "hors_fixture": len(hors_fixture),
            "avec_code_produit": len(avec_produit),
            "top_avec_code_produit": top_doublons,
            "detail": sorted(tous, key=lambda d: (-d["lignes"], d["depot"], d["a"]["fichier"])),
        },
        "couverture_mesuree": cov.mesuree(),
        "sans_case": len(sans_case),
    }
    a.sortie.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"radon {len(fonctions)} fonctions, {len(a_relire)} a relire ; "
                     f"jscpd {len(tous)} doublons ({len(avec_produit)} avec code produit) ; "
                     f"couverture {'oui' if cov.mesuree() else 'non'} ; sans case {len(sans_case)}\n")
    return 1 if sans_case else 0


if __name__ == "__main__":
    raise SystemExit(main())
