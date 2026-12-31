"""R140 (P3-1) — le code mort du back et du front, chaque détection rangée.

Rejouable :

    .venv/Scripts/python -m scripts.measure_code_mort \\
        --paquet mesures/code_mort_pkg --front ../depot-front \\
        --knip mesures/knip_brut.json --sortie docs/phase0/code-mort.json

`vulture` et `deptry` s'installent HORS du `.venv`
(`pip install --target mesures/code_mort_pkg vulture deptry`). `knip` se lance
par `npx` (il ne s'installe pas dans le front, lu sans y écrire) et son JSON
est passé ici :

    npx --yes knip@5 --directory <front, chemin absolu> --reporter json \\
        --no-progress --no-exit-code > mesures/knip_brut.json

Lecture seule : rien n'est supprimé, rien n'est écrit hors de `--sortie`.
Les critères, écrits avant la première détection, sont dans
`docs/phase0/code-mort.md` (commit `c852e5d6`). Le rangement est fait ICI, par
règle, jamais à la main : une détection sans case est un défaut du script.
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import re
import subprocess
import sys
import tempfile
import tokenize
from collections import Counter, defaultdict
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BACK_CODE = ("app", "scripts")
BACK_TESTS = "tests"

# Classes dont les attributs sont lus par le cadre (Pydantic, SQLAlchemy,
# énumérations, dictionnaires typés), et toute classe qui en hérite.
BASES_CADRE = {
    "BaseModel", "Base", "DeclarativeBase", "TypedDict", "NamedTuple",
    "Enum", "IntEnum", "StrEnum", "BaseSettings", "Protocol",
}
ROUTE = re.compile(r"^(router|app|\w+_router)\.(get|post|put|patch|delete|api_route|websocket)\b")
OUTIL_MCP = re.compile(r"\.(tool|resource|prompt)\(|^(server|mcp)\.")
CADRE_DECO = re.compile(
    r"(validator|serializer|computed_field|listens_for|^app\.|^property$|setter$|"
    r"cached_property|^staticmethod$|^classmethod$|contextmanager)"
)

# deptry, DEP002 « déclaré mais jamais importé » : ce qui le charge sans import.
LANCEURS = ("Procfile", "railway.json", "railway.toml", "nixpacks.toml", "Dockerfile")
# Paquet chargé par un autre paquet déclaré, à l'appel d'une fonction du dépôt :
# FastAPI ne lit un formulaire ou un fichier envoyé que si python-multipart est là.
CHARGE_PAR_UN_APPEL = {"python-multipart": re.compile(r"\b(UploadFile|Form|File)\(")}


# --------------------------------------------------------------------------
# Index des noms du back
# --------------------------------------------------------------------------

def _fichiers_py(dossiers: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    for d in dossiers:
        out.extend(sorted((RACINE / d).rglob("*.py")))
    return [p for p in out if "__pycache__" not in p.parts]


def _str_exacte(texte: str) -> str | None:
    """Le nom que désigne une chaîne, si elle n'est QUE ce nom (ou `mod.nom`, `mod:nom`)."""
    m = re.fullmatch(r"[\w.:]*?([A-Za-z_]\w*)", texte)
    return m.group(1) if m else None


def indexer(fichiers: list[Path]) -> dict[str, list[tuple[str, int, str]]]:
    """nom -> [(fichier relatif, ligne, 'nom' | 'chaine')]. Les commentaires et la
    prose des chaînes ne comptent pas : seuls un identifiant, ou une chaîne qui
    n'est que ce nom, désignent quelque chose."""
    index: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
    for p in fichiers:
        rel = p.relative_to(RACINE).as_posix()
        src = p.read_text(encoding="utf-8", errors="replace")
        try:
            jetons = list(tokenize.generate_tokens(io.StringIO(src).readline))
        except (tokenize.TokenError, IndentationError, SyntaxError):
            continue
        for t in jetons:
            if t.type == tokenize.NAME:
                index[t.string].append((rel, t.start[0], "nom"))
            elif t.type == tokenize.STRING:
                corps = re.sub(r"^[rbuRBUfF]*('''|\"\"\"|'|\")", "", t.string)
                corps = re.sub(r"('''|\"\"\"|'|\")$", "", corps)
                nom = _str_exacte(corps)
                if nom:
                    index[nom].append((rel, t.start[0], "chaine"))
    return index


# --------------------------------------------------------------------------
# Contexte syntaxique d'une détection (décorateurs, classe englobante)
# --------------------------------------------------------------------------

def _attribut_externe(base: str, imports: dict[str, str], nom: str) -> bool:
    """`base` (texte d'une classe de base) désigne-t-elle une classe HORS du dépôt
    qui porte l'attribut `nom` ? Le code du dépôt n'est jamais importé ici."""
    import importlib  # noqa: PLC0415

    tete, _, reste = base.partition(".")
    chemin = imports.get(tete)
    if chemin is None:
        return False
    complet = f"{chemin}.{reste}" if reste else chemin
    if complet.split(".")[0] in BACK_CODE + (BACK_TESTS,):
        return False
    parties = complet.split(".")
    for i in range(len(parties), 0, -1):
        try:
            objet = importlib.import_module(".".join(parties[:i]))
        except Exception:  # noqa: BLE001 — un module introuvable = pas de preuve
            continue
        try:
            for p in parties[i:]:
                objet = getattr(objet, p)
        except AttributeError:
            return False
        return hasattr(objet, nom)
    return False


class _Contexte:
    def __init__(self, chemin: Path):
        self.defs: dict[int, ast.AST] = {}
        self.classes: list[ast.ClassDef] = []
        self.params: dict[int, set[str]] = defaultdict(set)
        self.imports: dict[str, str] = {}
        texte = chemin.read_text(encoding="utf-8", errors="replace")
        self.lignes = texte.splitlines()
        try:
            arbre = ast.parse(texte)
        except SyntaxError:
            return
        for n in ast.walk(arbre):
            if isinstance(n, ast.ImportFrom) and n.module and not n.level:
                for al in n.names:
                    self.imports[al.asname or al.name] = f"{n.module}.{al.name}"
            elif isinstance(n, ast.Import):
                for al in n.names:
                    if al.asname:
                        self.imports[al.asname] = al.name
                    else:
                        self.imports[al.name.split(".")[0]] = al.name.split(".")[0]
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.defs[n.lineno] = n
                for d in n.decorator_list:
                    self.defs.setdefault(d.lineno, n)
            if isinstance(n, ast.ClassDef):
                self.classes.append(n)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                a = n.args
                noms = {x.arg for x in a.posonlyargs + a.args + a.kwonlyargs}
                noms |= {x.arg for x in (a.vararg, a.kwarg) if x}
                # La SIGNATURE seule : un paramètre est imposé par l'appelant,
                # une variable du corps qui porte le même nom ne l'est pas.
                debut = n.lineno
                corps = n.body if isinstance(n.body, list) else [n.body]
                fin = max(debut, corps[0].lineno - 1) if corps else debut
                for ligne in range(debut, fin + 1):
                    self.params[ligne] |= noms

    def decorateurs(self, ligne: int) -> list[str]:
        n = self.defs.get(ligne)
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return []
        return [ast.unparse(d.func if isinstance(d, ast.Call) else d) + ("(" if isinstance(d, ast.Call) else "")
                for d in n.decorator_list]

    def surcharge_externe(self, ligne: int, nom: str) -> bool:
        """La méthode de cette ligne surcharge-t-elle une méthode d'une classe de
        base venue d'un paquet (bibliothèque standard ou dépendance) ? Le paquet
        l'appelle alors lui-même (`HTMLParser.handle_starttag`, un crochet pytest)."""
        for c in self.classes:
            if not any(isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)) and s.lineno == ligne
                       for s in c.body):
                continue
            for b in c.bases:
                if _attribut_externe(ast.unparse(b), self.imports, nom):
                    return True
        return False

    def classe(self, ligne: int) -> ast.ClassDef | None:
        """La classe la plus intérieure dont le CORPS DIRECT porte la ligne."""
        meilleure = None
        for c in self.classes:
            if c.lineno <= ligne <= (c.end_lineno or c.lineno):
                directe = any(
                    s.lineno <= ligne <= (s.end_lineno or s.lineno)
                    and not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                    for s in c.body
                )
                if directe and (meilleure is None or c.lineno > meilleure.lineno):
                    meilleure = c
        return meilleure


def classes_cadre(fichiers: list[Path]) -> set[str]:
    """Les noms de classes du dépôt qui héritent, même de loin, d'une base de cadre,
    ou qui sont des dataclasses."""
    bases: dict[str, set[str]] = {}
    cadre: set[str] = set(BASES_CADRE)
    for p in fichiers:
        try:
            arbre = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for n in ast.walk(arbre):
            if isinstance(n, ast.ClassDef):
                noms = set()
                for b in n.bases:
                    noms.add(b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", ""))
                bases.setdefault(n.name, set()).update(noms)
                for d in n.decorator_list:
                    texte = ast.unparse(d)
                    if "dataclass" in texte:
                        cadre.add(n.name)
    change = True
    while change:
        change = False
        for nom, bs in bases.items():
            if nom not in cadre and bs & cadre:
                cadre.add(nom)
                change = True
    return cadre


# --------------------------------------------------------------------------
# Rangement
# --------------------------------------------------------------------------

def ranger_vulture(det: dict, ctx: _Contexte, index: dict, cadre: set[str]) -> tuple[str, str]:
    """(case, raison) pour une détection vulture. Ordre des règles = ordre du critère."""
    nom, typ, ligne, fichier = det["nom"], det["type"], det["ligne"], det["fichier"]
    if nom.startswith("__") and nom.endswith("__"):
        return "fausse", "cadre"
    for d in ctx.decorateurs(ligne):
        if ROUTE.search(d):
            return "fausse", "route"
        if OUTIL_MCP.search(d):
            return "fausse", "outil MCP"
        if CADRE_DECO.search(d):
            return "fausse", "cadre"
    if typ == "method" and ctx.surcharge_externe(ligne, nom):
        return "fausse", "cadre"
    if typ == "attribute":
        # `module.nom = …` sur un paquet importé : c'est le paquet qui le lit.
        texte = ctx.lignes[ligne - 1] if 0 < ligne <= len(ctx.lignes) else ""
        m = re.search(rf"([\w.]+)\.{re.escape(nom)}\s*=", texte)
        if m and _attribut_externe(m.group(1), ctx.imports, nom):
            return "fausse", "cadre"
    if typ in ("variable", "attribute", "property"):
        c = ctx.classe(ligne)
        if c is not None and (c.name in cadre or c.name == "Config"):
            return "fausse", "cadre"
        if nom in ctx.params.get(ligne, set()):
            return "fausse", "cadre"
    autres = [o for o in index.get(nom, []) if not (o[0] == fichier and o[1] == ligne)]
    code = [o for o in autres if not o[0].startswith(BACK_TESTS + "/")]
    if any(o[2] == "chaine" for o in code):
        return "fausse", "réflexion"
    if any(o[0].startswith(BACK_TESTS + "/") for o in autres):
        return "fausse", "test"
    if code:
        return "non tranchée", "même nom ailleurs"
    return "vraie", "nulle part ailleurs"


def lancer_vulture(paquet: Path) -> list[dict]:
    sys.path.insert(0, str(paquet))
    from vulture import Vulture  # noqa: PLC0415 — installé hors du .venv

    v = Vulture(verbose=False)
    v.scavenge([str(RACINE / d) for d in BACK_CODE])
    out = []
    for it in v.get_unused_code():
        out.append({
            "fichier": Path(it.filename).resolve().relative_to(RACINE).as_posix(),
            "ligne": it.first_lineno,
            "type": it.typ,
            "nom": it.name,
            "confiance": it.confidence,
        })
    return out


def lancer_deptry(paquet: Path) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        sortie = Path(tmp) / "deptry.json"
        lanceur = (
            "import sys; sys.path.insert(0, sys.argv.pop(1)); "
            "from deptry.cli import deptry; deptry()"
        )
        subprocess.run(
            [sys.executable, "-c", lanceur, str(paquet), ".",
             "--requirements-files", "requirements.txt",
             "--requirements-files-dev", "requirements-dev.txt",
             "--known-first-party", "app,scripts",
             "--exclude", r"tests|mesures|recherche|\.venv|docs|node_modules",
             "--json-output", str(sortie)],
            cwd=RACINE, capture_output=True, text=True, check=False,
        )
        brut = json.loads(sortie.read_text(encoding="utf-8"))
    return [{
        "code": e["error"]["code"],
        "paquet": e["module"],
        "fichier": (e["location"]["file"] or "").replace("\\", "/"),
        "ligne": e["location"]["line"],
    } for e in brut]


def _dependants(requis: set[str]) -> dict[str, set[str]]:
    """paquet -> paquets déclarés qui le tirent (dépendances dures, transitivement),
    lu dans les métadonnées du .venv."""
    from importlib import metadata  # noqa: PLC0415

    def norme(n: str) -> str:
        return re.sub(r"[-_.]+", "-", n).lower()

    graphe: dict[str, set[str]] = {}
    for dist in metadata.distributions():
        nom = norme(dist.metadata["Name"] or "")
        deps = set()
        for r in dist.requires or []:
            if "extra ==" in r:
                continue
            deps.add(norme(re.split(r"[ ;<>=!~\[(]", r, maxsplit=1)[0]))
        graphe[nom] = deps
    tires: dict[str, set[str]] = defaultdict(set)
    for racine in requis:
        vus, pile = set(), [norme(racine)]
        while pile:
            n = pile.pop()
            for d in graphe.get(n, ()):
                if d not in vus:
                    vus.add(d)
                    tires[d].add(norme(racine))
                    pile.append(d)
    return tires


def _requis(fichier: Path) -> set[str]:
    out = set()
    for ligne in fichier.read_text(encoding="utf-8").splitlines():
        ligne = ligne.split("#", 1)[0].strip()
        if ligne:
            out.add(re.split(r"[ ;<>=!~\[]", ligne, maxsplit=1)[0])
    return out


def ranger_deptry(det: dict, tires: dict[str, set[str]], code_app: str) -> tuple[str, str]:
    code, paquet, fichier = det["code"], det["paquet"], det["fichier"]
    norme = re.sub(r"[-_.]+", "-", paquet).lower()
    if code == "DEP002":
        for lanceur in LANCEURS:
            p = RACINE / lanceur
            if p.exists() and re.search(rf"^\s*\w+:\s*{re.escape(paquet)}\b", p.read_text(encoding="utf-8"), re.M):
                return "fausse", "dépendance lancée en ligne de commande"
        motif = CHARGE_PAR_UN_APPEL.get(paquet)
        if motif and motif.search(code_app):
            return "fausse", "dépendance chargée par un autre paquet à l'appel"
        autres = tires.get(norme, set()) - {norme}
        if autres:
            return "fausse", "dépendance épinglée, tirée par " + ", ".join(sorted(autres))
        return "vraie", "déclarée, jamais chargée"
    # DEP001 / DEP003 / DEP004 : une déclaration qui manque, pas du code mort.
    if fichier.startswith("scripts/measure_"):
        return "hors image", "script de mesure, paquet installé à part"
    return "à déclarer", {"DEP001": "importé, jamais déclaré",
                          "DEP003": "importé, n'arrive que par un autre paquet",
                          "DEP004": "importé par du code servi, déclaré en développement"}[code]


def _suivis(front: Path) -> set[str]:
    r = subprocess.run(["git", "-C", str(front), "ls-files"], capture_output=True, text=True, check=True)
    return set(r.stdout.splitlines())


def ranger_knip(knip: dict, front: Path) -> list[dict]:
    suivis = _suivis(front)
    sources = {f: (front / f).read_text(encoding="utf-8", errors="replace")
               for f in suivis if re.search(r"\.(m?jsx?|tsx?)$", f) and (front / f).exists()}
    out = []
    for f in knip.get("files", []):
        if f not in suivis:
            out.append({"type": "fichier", "fichier": f, "nom": None,
                        "case": "hors dépôt", "raison": "fichier non suivi par git"})
            continue
        base = Path(f).stem
        ailleurs = [g for g, s in sources.items() if g != f and re.search(rf"\b{re.escape(base)}\b", s)]
        if ailleurs:
            case, raison = "non tranchée", "nom du fichier cité ailleurs"
        else:
            case, raison = "vraie", "nulle part ailleurs"
        out.append({"type": "fichier", "fichier": f, "nom": None, "case": case, "raison": raison})
    for issue in knip.get("issues", []):
        f = issue["file"]
        for e in issue.get("exports", []) + issue.get("types", []):
            nom = e["name"]
            mot = re.compile(rf"(?<![\w$]){re.escape(nom)}(?![\w$])")
            propre = sources.get(f, "")
            usages_propres = len(mot.findall(propre)) - 1
            tests = [g for g, s in sources.items() if g != f and g.startswith(("tests/", "scripts/")) and mot.search(s)]
            src = [g for g, s in sources.items() if g != f and not g.startswith(("tests/", "scripts/")) and mot.search(s)]
            if usages_propres > 0:
                case, raison = "fausse", "appelée dans son propre fichier (seul l'export est en trop)"
            elif tests:
                case, raison = "fausse", "test"
            elif src:
                case, raison = "non tranchée", "même nom ailleurs"
            else:
                case, raison = "vraie", "nulle part ailleurs"
            out.append({"type": "export", "fichier": f, "ligne": e.get("line"), "nom": nom,
                        "case": case, "raison": raison})
    return out


def _comptes(lignes: list[dict]) -> dict:
    return {
        "total": len(lignes),
        "par_case": dict(Counter(x["case"] for x in lignes).most_common()),
        "par_raison": dict(Counter(f'{x["case"]} : {x["raison"]}' for x in lignes).most_common()),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--paquet", type=Path, required=True)
    ap.add_argument("--front", type=Path)
    ap.add_argument("--knip", type=Path)
    ap.add_argument("--sortie", type=Path, required=True)
    a = ap.parse_args(argv)

    fichiers_code = _fichiers_py(BACK_CODE)
    fichiers_tous = fichiers_code + _fichiers_py((BACK_TESTS,))
    index = indexer(fichiers_tous)
    cadre = classes_cadre(fichiers_code)

    contextes: dict[str, _Contexte] = {}
    vulture = lancer_vulture(a.paquet.resolve())
    for d in vulture:
        ctx = contextes.setdefault(d["fichier"], _Contexte(RACINE / d["fichier"]))
        d["case"], d["raison"] = ranger_vulture(d, ctx, index, cadre)

    code_app = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in _fichiers_py(("app",)))
    tires = _dependants(_requis(RACINE / "requirements.txt"))
    deptry = lancer_deptry(a.paquet.resolve())
    for d in deptry:
        d["case"], d["raison"] = ranger_deptry(d, tires, code_app)

    knip = None
    if a.knip and a.front:
        knip = ranger_knip(json.loads(a.knip.read_text(encoding="utf-8")), a.front.resolve())

    sans_case = [x for x in vulture + deptry + (knip or []) if not x.get("case")]
    resultat = {
        "outils": {"vulture": "2.17", "deptry": "0.25.1", "knip": "5.88.1 (npx knip@5)"},
        "vulture": {"comptes": _comptes(vulture),
                    "affirmees_100": [d for d in vulture if d["confiance"] == 100],
                    "detections": vulture},
        "deptry": {"comptes": _comptes(deptry), "detections": deptry},
        "knip": ({"comptes": _comptes(knip), "detections": knip} if knip is not None
                 else {"non_mesure": "--knip et --front absents"}),
        "sans_case": len(sans_case),
    }
    a.sortie.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"vulture {len(vulture)}, deptry {len(deptry)}, "
                     f"knip {len(knip) if knip is not None else 'non mesure'}, sans case {len(sans_case)}\n")
    return 1 if sans_case else 0


if __name__ == "__main__":
    raise SystemExit(main())
