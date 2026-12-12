"""R73 — ce que l'arbre du code dit de l'architecture, sans l'exécuter.

    python -m scripts.measure_architecture            # les relevés, en texte
    python -m scripts.measure_architecture --json     # les mêmes, en JSON

Lecture par `ast` seulement : aucun import de l'application, aucune E/S réseau,
aucune base. La revue qui lit ces nombres est `docs/architecture.md` ; ce que
l'application CONTIENT (routes, outils, travaux, tables) vit dans
`docs/inventaire.md` et n'est pas recompté ici.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _name(path: Path) -> str:
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _layer(module: str) -> str:
    """`app.services.x` -> `services` ; `app.routing` -> `socle`."""
    parts = module.split(".")
    if parts[0] != "app":
        return parts[0]
    if len(parts) > 2:
        return parts[1]
    return "mcp" if parts[-1].startswith("mcp_") else "main" if parts[-1] == "main" else "socle"


def read_modules(root: Path = ROOT) -> dict[str, ast.Module]:
    files = [p for folder in ("app", "scripts") for p in sorted((root / folder).rglob("*.py"))]
    return {_name(p): ast.parse(p.read_text(encoding="utf-8")) for p in files}


def imports_of(tree: ast.Module, known: set[str]) -> list[tuple[str, bool]]:
    """(module importé, importé au chargement ?). Un import dans une fonction est différé."""
    deferred = {
        id(node)
        for fn in ast.walk(tree)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        for node in ast.walk(fn)
        if node is not fn
    }
    found: list[tuple[str, bool]] = []
    for node in ast.walk(tree):
        top = id(node) not in deferred
        if isinstance(node, ast.Import):
            found += [(a.name, top) for a in node.names if a.name in known]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                if full in known:
                    found.append((full, top))
                elif node.module in known:
                    found.append((node.module, top))
    return sorted(set(found))


def cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Composantes fortement connexes de plus d'un module (Tarjan)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    out: list[list[str]] = []

    def visit(node: str) -> None:
        index[node] = low[node] = len(index)
        stack.append(node)
        for nxt in sorted(graph.get(node, ())):
            if nxt not in index:
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            group = []
            while True:
                group.append(stack.pop())
                if group[-1] == node:
                    break
            if len(group) > 1:
                out.append(sorted(group))

    for node in sorted(graph):
        if node not in index:
            visit(node)
    return sorted(out)


def _constants(trees: dict[str, ast.Module]) -> dict[str, dict[str, str]]:
    """module -> {CONSTANTE: "valeur"}, importées comprises (`ROUTING_POLICY[FAMILY]`)."""
    own = {
        module: {
            target.id: node.value.value
            for node in tree.body
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
            for target in node.targets
            if isinstance(target, ast.Name)
        }
        for module, tree in trees.items()
    }
    return {
        module: own[module] | {
            alias.asname or alias.name: own[node.module][alias.name]
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.module in own
            for alias in node.names
            if alias.name in own[node.module]
        }
        for module, tree in trees.items()
    }


def _families(tree: ast.Module, name: str) -> list[str]:
    table = next(
        node.value
        for node in tree.body
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == name
    )
    return [key.value for key in table.keys]


# Les portes par lesquelles une famille de `app/routing.py` est parcourue, et le
# rang de l'argument qui la nomme.
_ROUTERS = {"_route": 1, "try_sources": 1, "sec_cik_plan": 0}


def routing_readers(trees: dict[str, ast.Module]) -> dict[str, dict[str, list[str]]]:
    """Par table de routage : famille -> modules qui la lisent.

    Une famille sans lecteur est une politique que personne ne parcourt. Les
    familles passées par une variable qu'aucune constante ne résout ne sont pas
    vues : une liste vide se vérifie à la main avant d'être écrite.
    """
    constants = _constants(trees)

    def text(module: str, node: ast.expr) -> str | None:
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, str) else None
        if isinstance(node, ast.Name):
            return constants[module].get(node.id)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            return constants.get(f"app.services.{node.value.id}", {}).get(node.attr)
        return None

    policy = {f: set() for f in _families(trees["app.config_routing"], "ROUTING_POLICY")}
    plans = {
        f: set()
        for table in ("_US_ROUTING", "_INTL_ROUTING")
        for f in _families(trees["app.routing"], table)
    }
    for module, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript) and ast.unparse(node.value) == "ROUTING_POLICY":
                policy.get(text(module, node.slice), set()).add(module)
            if not isinstance(node, ast.Call):
                continue
            func = ast.unparse(node.func)
            rank = 0 if func.startswith("get_data_sources(") and func.endswith(".get") else _ROUTERS.get(func)
            if rank is not None and len(node.args) > rank:
                plans.get(text(module, node.args[rank]), set()).add(module)
    return {
        "ROUTING_POLICY": {k: sorted(v) for k, v in policy.items()},
        "_US_ROUTING / _INTL_ROUTING": {k: sorted(v) for k, v in plans.items()},
    }


def measure(root: Path = ROOT) -> dict:
    trees = read_modules(root)
    known = set(trees)
    lines = {
        m: len((root / Path(*m.split("."))).with_suffix(".py").read_text(encoding="utf-8").splitlines())
        for m in known
        if (root / Path(*m.split("."))).with_suffix(".py").exists()
    }
    edges = {m: imports_of(t, known) for m, t in trees.items()}
    app = {m for m in known if m.split(".")[0] == "app"}

    between: dict[str, int] = defaultdict(int)
    upward = []
    importers: dict[str, set[str]] = defaultdict(set)
    for module, targets in edges.items():
        for target, top in targets:
            importers[target].add(module)
            if module not in app or target not in app:
                continue
            src, dst = _layer(module), _layer(target)
            if src != dst:
                between[f"{src} -> {dst}"] += 1
            if src == "services" and dst == "routes" or src == "socle" and dst in ("services", "routes"):
                upward.append([module, target, "chargement" if top else "differe"])

    leaves = [m for m in app if _layer(m) in ("services", "routes") and m.count(".") == 2]
    only_scripts = sorted(
        m for m in leaves
        if importers[m] and not any(i.startswith("app.") for i in importers[m])
    )
    volume: dict[str, int] = defaultdict(int)
    for module, count in lines.items():
        volume[_layer(module)] += count

    return {
        "lignes_par_couche": dict(sorted(volume.items())),
        "plus_gros_modules": sorted(((m, n) for m, n in lines.items() if m in app), key=lambda r: -r[1])[:15],
        "liens_entre_couches": dict(sorted(between.items())),
        "liens_montants": sorted(upward),
        "cycles_au_chargement": cycles({m: {t for t, top in edges[m] if top} for m in app}),
        "cycles_avec_imports_differes": cycles({m: {t for t, _ in edges[m]} for m in app}),
        "modules_les_plus_importes": sorted(
            ((m, sum(i in app for i in importers[m])) for m in leaves), key=lambda r: (-r[1], r[0])
        )[:12],
        "sans_importeur": sorted(m for m in leaves if not importers[m]),
        "importes_par_scripts_seuls": only_scripts,
        "familles_de_routage_sans_lecteur": {
            table: [f for f, readers in rows.items() if not readers]
            for table, rows in routing_readers(trees).items()
        },
        "services_qui_importent_fastapi": sorted(
            m for m in app
            if _layer(m) == "services"
            and any(
                (isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] == "fastapi")
                or (isinstance(n, ast.Import) and any(a.name.split(".")[0] == "fastapi" for a in n.names))
                for n in ast.walk(trees[m])
            )
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = measure()
    if args.json:
        sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=1) + "\n")
        return 0
    for title, value in result.items():
        sys.stdout.write(f"\n== {title}\n")
        rows = value.items() if isinstance(value, dict) else value
        for row in rows:
            sys.stdout.write(f"  {row if isinstance(row, str) else ' | '.join(map(str, row))}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
