"""R136 — la matrice des routes : servie par le MCP, appelée par le front, ou orpheline.

Trois temps, rejouables. Le premier et le troisième tournent dans le back,
le deuxième dans le front (lecture seule : rien n'y est modifié).

    # 1. geler les routes de l'application
    .venv/Scripts/python -m scripts.measure_matrice_routes --gel

    # 2. dans ../depot-front : couverture exacte par le front (F0), sur CE gel
    node scripts/measure-route-coverage.mjs \\
        --routes <back>/docs/phase0/matrice-routes-back.json \\
        --out    <back>/docs/phase0/matrice-routes-front.json

    #    et les décisions écrites du front (routes volontairement sans écran)
    node --input-type=module -e "import {EXCLUDED_ROUTES, PENDING_ROUTES} from \
        'file:///<front>/src/navigation/manifest.js'; console.log(JSON.stringify( \
        {source: 'src/navigation/manifest.js', front_commit: '<sha>', \
        excluded: EXCLUDED_ROUTES, pending: PENDING_ROUTES}, null, 2))" \
        > docs/phase0/matrice-routes-decisions-front.json

    # 3. croiser les deux avec les outils MCP et rendre la matrice
    .venv/Scripts/python -m scripts.measure_matrice_routes --matrice

Ce qui est lu, et où :

* routes : `app.main.app.routes` (les `APIRoute`), pas `docs/inventaire.md`, qui
  n'est qu'une copie ;
* outils MCP : l'arbre syntaxique de `app/mcp_*.py`. Chaque outil passe par
  `relay_get("/api/v1/...")` (le chemin est un littéral ou une f-chaîne) ; une
  f-chaîne rend ses `{…}` en `{}` et s'apparie segment par segment, comme le
  fait le front. Les noms d'outils viennent de `list_tools()`, jamais d'un grep ;
* front : le fichier que la mesure F0 du front écrit (`status`, pages, sites
  d'appel). Ce script n'en recalcule rien.

Critère fixé d'avance : **chaque route a un consommateur (un outil MCP ou une
page du front), ou une décision écrite (`EXCLUDED_ROUTES` du front), ou est
listée comme à trancher** ; aucune ne se supprime dans ce
lot, une suppression est une décision de Daoudi. Le script sort en 1 quand un
chemin d'outil n'apparie aucune route, quand un outil du MCP n'a trouvé aucun
chemin, ou quand le gel du front ne porte pas les mêmes routes que le gel du
back (la matrice serait fausse) ; en 0 sinon, orphelines comprises.

Aucune E/S réseau, aucune base.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASE0 = ROOT / "docs" / "phase0"
GEL_BACK = PHASE0 / "matrice-routes-back.json"
GEL_FRONT = PHASE0 / "matrice-routes-front.json"
DECISIONS_FRONT = PHASE0 / "matrice-routes-decisions-front.json"
SORTIE_JSON = PHASE0 / "matrice-routes.json"
SORTIE_MD = PHASE0 / "matrice-routes.md"
MODULES_MCP = ("mcp_server", "mcp_tools_batch", "mcp_tools_data", "mcp_tools_ticker")


def _git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True, cwd=cwd
    ).stdout.strip()


def _norm(path: str) -> str:
    """`/a/{x}/b` et `/a/{}/b` donnent le même gabarit."""
    return re.sub(r"\{[^}]*\}", "{}", path)


def _segments_apparient(chemin: str, route: str) -> bool:
    """Segment par segment ; un `{}` n'apparie qu'un segment, jamais un littéral absent."""
    a, b = _norm(chemin).strip("/").split("/"), _norm(route).strip("/").split("/")
    if len(a) != len(b):
        return False
    return all(x == y or "{}" in (x, y) for x, y in zip(a, b))


def gel() -> int:
    from fastapi.routing import APIRoute

    from app.main import app
    from app.mcp_server import build_server

    routes, autres = [], []
    for r in app.routes:
        if isinstance(r, APIRoute):
            for method in sorted(r.methods):
                routes.append({
                    "method": method,
                    "path": r.path,
                    "name": r.name,
                    "module": r.endpoint.__module__,
                    "include_in_schema": r.include_in_schema,
                })
        else:
            autres.append({"type": type(r).__name__, "path": getattr(r, "path", None)})
    routes.sort(key=lambda x: (x["path"], x["method"]))
    outils = asyncio.run(build_server().list_tools())
    payload = {
        "_provenance": {
            "generator": "scripts/measure_matrice_routes.py --gel",
            "back_commit": _git("rev-parse", "HEAD"),
            "back_commit_date": _git("show", "-s", "--format=%cI", "HEAD"),
            "read_from": "app.main.app.routes (APIRoute), sans variables d'environnement",
        },
        "api_route_count": len({(x["path"], x["method"]) for x in routes}),
        "api_path_count": len({x["path"] for x in routes}),
        "mcp_tool_count": len(outils),
        "routes": routes,
        "other_routes": autres,
    }
    GEL_BACK.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(
        "routes %d (chemins %d), outils MCP %d\n"
        % (payload["api_route_count"], payload["api_path_count"], len(outils))
    )
    return 0


def _texte(noeud: ast.AST) -> str | None:
    """Le texte d'un littéral ou d'une f-chaîne ; `{…}` devient `{}`."""
    if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str):
        return noeud.value
    if isinstance(noeud, ast.JoinedStr):
        return "".join(
            v.value if isinstance(v, ast.Constant) else "{}" for v in noeud.values
        )
    return None


def chemins_par_outil() -> dict[str, set[str]]:
    """{nom de fonction: chemins `/api/v1/...` cités dans son corps}."""
    out: dict[str, set[str]] = {}
    for module in MODULES_MCP:
        arbre = ast.parse((ROOT / "app" / f"{module}.py").read_text(encoding="utf-8"))
        for fonction in ast.walk(arbre):
            if not isinstance(fonction, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            # Les morceaux constants d'une f-chaîne ne sont pas des chemins : on
            # les écarte, sinon `/macro/us/series/{x}` rend aussi `/macro/us/series/`.
            fragments = {
                id(v) for n in ast.walk(fonction) if isinstance(n, ast.JoinedStr) for v in n.values
            }
            for n in ast.walk(fonction):
                if id(n) in fragments:
                    continue
                t = _texte(n)
                if t and t.startswith("/api/v1"):
                    # Les paramètres d'URL collés (`?a=b`) ne font pas partie du chemin.
                    chemin = t.split("?")[0]
                    # `…/implied-volatility{query}` : un `{}` collé à un littéral
                    # est une chaîne de requête, pas un segment.
                    chemin = re.sub(r"(?<=[^/{}])\{\}$", "", chemin)
                    out.setdefault(fonction.name, set()).add(chemin)
    return out


def matrice() -> int:
    from app.mcp_server import build_server

    if not (GEL_BACK.exists() and GEL_FRONT.exists() and DECISIONS_FRONT.exists()):
        sys.stderr.write("gel absent : lancer d'abord --gel puis la mesure du front\n")
        return 3
    back = json.loads(GEL_BACK.read_text(encoding="utf-8"))
    front = json.loads(GEL_FRONT.read_text(encoding="utf-8"))
    decisions = {
        **json.loads(DECISIONS_FRONT.read_text(encoding="utf-8"))["excluded"],
        **json.loads(DECISIONS_FRONT.read_text(encoding="utf-8"))["pending"],
    }
    noms_outils = sorted(t.name for t in asyncio.run(build_server().list_tools()))
    par_fonction = chemins_par_outil()

    echecs: list[str] = []

    # Outil -> chemins. Un outil sans chemin propre peut n'en citer aucun parce
    # qu'il en appelle un autre : on le nomme, on ne le devine pas.
    outils_sans_chemin = [n for n in noms_outils if not par_fonction.get(n)]
    # Un gabarit de l'outil peut apparier plusieurs routes (`{}` contre un
    # littéral) : on garde alors toutes les routes appariées.
    routes_api = [r for r in back["routes"] if r["path"].startswith("/api/v1")]
    chemins_sans_route: list[tuple[str, str]] = []
    par_route_outils: dict[tuple[str, str], set[str]] = {}
    for nom in noms_outils:
        for chemin in sorted(par_fonction.get(nom, ())):
            trouves = [r for r in routes_api if r["method"] == "GET" and _segments_apparient(chemin, r["path"])]
            if not trouves:
                chemins_sans_route.append((nom, chemin))
                continue
            # Le littéral gagne sur le paramètre : `/x/search` n'est pas `/x/{key}`.
            exacts = [r for r in trouves if _norm(r["path"]) == _norm(chemin)]
            for r in exacts or trouves:
                par_route_outils.setdefault((r["method"], r["path"]), set()).add(nom)

    front_routes = {(r["method"], r["path"]): r for r in front["routes"]}
    absentes_du_front = {(r["method"], r["path"]) for r in routes_api} - set(front_routes)
    en_trop_dans_front = set(front_routes) - {(r["method"], r["path"]) for r in routes_api}
    if absentes_du_front or en_trop_dans_front:
        echecs.append(
            "le gel du front ne porte pas les routes du gel du back "
            f"({len(absentes_du_front)} absentes, {len(en_trop_dans_front)} en trop) : "
            "relancer la mesure du front sur matrice-routes-back.json"
        )
    if chemins_sans_route:
        echecs.append(f"{len(chemins_sans_route)} chemin(s) d'outil sans route : {chemins_sans_route[:5]}")

    lignes = []
    for r in sorted(routes_api, key=lambda x: (x["path"], x["method"])):
        cle = (r["method"], r["path"])
        f = front_routes.get(cle, {})
        outils = sorted(par_route_outils.get(cle, ()))
        pages = f.get("pages", [])
        status_front = f.get("status", "inconnu")
        appelee = status_front in ("reached_by_page", "called_not_reached")
        if outils and appelee:
            classe = "mcp_et_front"
        elif outils:
            classe = "mcp_seul"
        elif appelee:
            classe = "front_seul"
        else:
            classe = "orpheline"
        lignes.append({
            "method": r["method"],
            "path": r["path"],
            "module": r["module"],
            "classe": classe,
            "outils_mcp": outils,
            "front_status": status_front,
            "front_pages": pages,
            "front_api_functions": f.get("api_functions", []),
            "decision_ecrite_front": decisions.get(f"{r['method']} {r['path']}"),
        })

    comptes: dict[str, int] = {}
    for ligne in lignes:
        comptes[ligne["classe"]] = comptes.get(ligne["classe"], 0) + 1
    # « À trancher » : aucun écran du front ET aucune décision écrite. Une route
    # servie par un outil MCP mais sans écran y figure : le MCP est un
    # consommateur, la décision de l'afficher ou non reste à écrire.
    sans_ecran = [x for x in lignes if x["front_status"] == "absent"]
    orphelines = [x for x in sans_ecran if x["classe"] == "orpheline"]
    a_trancher = [x for x in sans_ecran if not x["decision_ecrite_front"]]
    outils_servant_une_route = {o for x in lignes for o in x["outils_mcp"]}
    outils_orphelins = [n for n in noms_outils if n not in outils_servant_une_route]

    resultat = {
        "_provenance": {
            "script": "scripts/measure_matrice_routes.py --matrice",
            "back_commit": back["_provenance"]["back_commit"],
            "front_gel": front.get("_provenance", {}),
        },
        "comptes": {
            "routes_api": len(lignes),
            "outils_mcp": len(noms_outils),
            **dict(sorted(comptes.items())),
            "sans_ecran": len(sans_ecran),
            "sans_ecran_avec_decision_ecrite": len(sans_ecran) - len(a_trancher),
            "sans_ecran_a_trancher": len(a_trancher),
            "outils_sans_chemin_propre": outils_sans_chemin,
            "outils_sans_route_servie": outils_orphelins,
        },
        "echecs": echecs,
        "routes": lignes,
    }
    SORTIE_JSON.write_text(json.dumps(resultat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    SORTIE_MD.write_text(_markdown(resultat, lignes), encoding="utf-8")

    sys.stdout.write(
        "routes %d | outils MCP %d | %s | outils sans chemin %d\n"
        % (
            len(lignes),
            len(noms_outils),
            " ; ".join(f"{k} {v}" for k, v in sorted(comptes.items())),
            len(outils_sans_chemin),
        )
    )
    for e in echecs:
        sys.stderr.write(f"ECHEC : {e}\n")
    return 1 if echecs else 0


def _pages(pages: list[str]) -> str:
    """Quatre pages au plus ; au-delà, le compte (la coquille est montée partout)."""
    if len(pages) > 4:
        return f"{len(pages)} pages (la coquille, montée sur chaque adresse)"
    return ", ".join(f"`{p}`" for p in pages)


def _markdown(res: dict, lignes: list[dict]) -> str:
    c = res["comptes"]
    cadre = res["_provenance"]
    haut = [
        "# La matrice des routes (R136)",
        "",
        f"Lue sur le dépôt au commit `{cadre['back_commit'][:8]}` ; rejouable par "
        "`scripts/measure_matrice_routes.py` (gel, mesure du front, matrice). "
        "Une route est **servie** quand un outil MCP la relaie, **affichée** "
        "quand une page du front la peut atteindre (mesure exacte F0 du front), "
        "**orpheline** quand ni l'un ni l'autre.",
        "",
        "| classe | routes |",
        "|---|---|",
    ]
    for k in ("mcp_et_front", "mcp_seul", "front_seul", "orpheline"):
        haut.append(f"| `{k}` | {c.get(k, 0)} |")
    haut += [
        f"| **total** | **{c['routes_api']}** |",
        "",
        f"Outils MCP lus par `list_tools()` : {c['outils_mcp']}. "
        f"Sans chemin propre dans leur corps : {len(c['outils_sans_chemin_propre'])}"
        + (" (" + ", ".join(f"`{n}`" for n in c["outils_sans_chemin_propre"]) + ")." if c["outils_sans_chemin_propre"] else "."),
        "",
        "## Les routes sans écran",
        "",
        f"{c['sans_ecran']} routes n'ont aucun écran du front ; "
        f"{c['sans_ecran_avec_decision_ecrite']} ont une décision écrite "
        "(`EXCLUDED_ROUTES`, `navigation/manifest.js` du front), "
        f"**{c['sans_ecran_a_trancher']} n'en ont pas**. "
        "Aucune ne se supprime dans ce lot : une suppression ou un nouvel écran "
        "est une décision de Daoudi.",
        "",
        "| méthode | chemin | outil MCP | décision écrite du front |",
        "|---|---|---|---|",
    ]
    for x in lignes:
        if x["front_status"] != "absent":
            continue
        outils = ", ".join(f"`{o}`" for o in x["outils_mcp"]) or "aucun (orpheline)"
        decision = x["decision_ecrite_front"] or "**à trancher**"
        haut.append(f"| {x['method']} | `{x['path']}` | {outils} | {decision} |")
    seules = [x for x in lignes if x["classe"] == "front_seul"]
    haut += [
        "",
        "## Les routes que le front lit et que le MCP ne relaie pas",
        "",
        f"{len(seules)} routes, dont les écritures (jamais d'outil MCP d'écriture, "
        "règle 6 de la doctrine). Une lecture ici est un choix à documenter, pas une erreur.",
        "",
        "| méthode | chemin | pages |",
        "|---|---|---|",
    ]
    haut += [
        f"| {x['method']} | `{x['path']}` | {_pages(x['front_pages'])} |"
        for x in seules
    ]
    return "\n".join(haut) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--gel", action="store_true")
    g.add_argument("--matrice", action="store_true")
    a = p.parse_args()
    return gel() if a.gel else matrice()


if __name__ == "__main__":
    sys.exit(main())
