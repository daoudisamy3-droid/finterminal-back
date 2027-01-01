"""Écrit `docs/architecture-schemas.md` : trois schémas Mermaid lus dans le code.

    python -m scripts.architecture_schemas            # écrit le fichier
    python -m scripts.architecture_schemas --check    # échoue si le fichier est périmé

Lot R148 (P17-4). Un schéma dessiné à la main se périme au premier service
ajouté ; celui-ci est rendu par le code, comme `docs/inventaire.md`, et
`tests/test_architecture_schemas.py` compare le fichier commité à ce que ce
script produit. Trois niveaux :

1. le contexte : qui parle au terminal, et ce qu'il lit dehors ;
2. les conteneurs : le service web, un service cron par travail planifié
   (`app/services/scheduled_refresh.py`), Postgres, Redis ;
3. les composants : les modules de routes (avec leur nombre de routes), les
   modules d'outils MCP (avec leur nombre d'outils) et les tables.

Critère fixé d'avance : chaque travail planifié et chaque table y figurent, et
le test échoue s'il en manque un. Les hôtes externes sont ceux que les modules
de `app/services/` citent en `https://…` : une citation n'est pas une preuve
qu'ils répondent, et la liste ne dit rien de l'état d'une source (voir `/health`).

Aucune E/S réseau, aucune base.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from collections import Counter
from pathlib import Path

from fastapi.routing import APIRoute

from app.db.models import Base
from app.main import app
from app.mcp_server import build_server
from app.services.scheduled_refresh import JOBS, WATCHDOG, WITNESS

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "docs" / "architecture-schemas.md"

_HOTE = re.compile(r"https?://([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")


def _id(prefix: str, name: str) -> str:
    """Un identifiant Mermaid : lettres, chiffres et soulignés, rien d'autre."""
    return prefix + re.sub(r"\W", "_", name)


def hotes() -> list[str]:
    """Les hôtes `https://…` cités par `app/services/`, sans doublon, triés."""
    vus: set[str] = set()
    for path in sorted((ROOT / "app" / "services").glob("*.py")):
        vus.update(h.lower() for h in _HOTE.findall(path.read_text(encoding="utf-8")))
    # Un hôte d'exemple ou de documentation n'est pas une source.
    return sorted(h for h in vus if h not in {"example.com", "www.example.com"})


def routes_par_module() -> Counter:
    return Counter(
        route.endpoint.__module__
        for route in app.routes
        if isinstance(route, APIRoute)
    )


def outils_par_module() -> Counter:
    server = build_server()
    return Counter(
        server._tool_manager.get_tool(tool.name).fn.__module__
        for tool in asyncio.run(server.list_tools())
    )


def travaux() -> list:
    return [*JOBS.values(), WATCHDOG, WITNESS]


def tables() -> list[str]:
    return sorted(mapper.local_table.name for mapper in Base.registry.mappers)


def services() -> int:
    folder = ROOT / "app" / "services"
    return sum(1 for p in folder.glob("*.py") if p.stem != "__init__")


def contexte() -> str:
    return "\n".join([
        "flowchart LR",
        '    navigateur["Navigateur<br/>(dépôt front, SPA)"]',
        '    client_mcp["claude.ai ou CLI<br/>(outils MCP)"]',
        f'    terminal["FinTerminal back<br/>{sum(routes_par_module().values())} routes, '
        f'{sum(outils_par_module().values())} outils MCP"]',
        f'    sources["Sources tierces<br/>{len(hotes())} hôtes cités dans le code"]',
        '    base[("Postgres")]',
        '    cache[("Redis")]',
        "    navigateur -->|HTTP + clé partagée| terminal",
        "    client_mcp -->|/mcp| terminal",
        "    terminal -->|lit à la requête| sources",
        "    terminal --> base",
        "    terminal --> cache",
    ])


def conteneurs() -> str:
    lignes = [
        "flowchart LR",
        '    web["Service web<br/>uvicorn : routes + MCP"]',
        '    base[("Postgres")]',
        '    cache[("Redis")]',
        "    web --> base",
        "    web --> cache",
        '    subgraph cron["Travaux planifiés (où = railway : un service cron ; sinon lancé à la main sur le poste)"]',
    ]
    for job in travaux():
        cadence = job.cron or "à la main"
        lignes.append(
            f'        {_id("j_", job.name)}["{job.name}<br/>{job.dataset}<br/>{cadence} · {job.where}"]'
        )
    lignes.append("    end")
    for job in travaux():
        lignes.append(f'    {_id("j_", job.name)} --> base')
    lignes += [
        f'    {_id("j_", WATCHDOG.name)} -.->|lit /health| web',
        f'    {_id("j_", WITNESS.name)} -.->|lit /health| web',
    ]
    return "\n".join(lignes)


def composants() -> str:
    lignes = [
        "flowchart TB",
        f'    services["app/services/<br/>{services()} modules : calcul pur et un client par source"]',
        '    subgraph routes["app/routes/ : routes par module"]',
    ]
    for module, n in sorted(routes_par_module().items()):
        lignes.append(f'        {_id("r_", module)}["{module}<br/>{n} routes"]')
    lignes += ["    end", '    subgraph mcp["Outils MCP : outils par module"]']
    for module, n in sorted(outils_par_module().items()):
        lignes.append(f'        {_id("m_", module)}["{module}<br/>{n} outils"]')
    lignes += ["    end", '    subgraph db["Postgres : tables"]']
    for table in tables():
        lignes.append(f'        {_id("t_", table)}["{table}"]')
    lignes += [
        "    end",
        "    routes --> services",
        "    mcp -->|rappel ASGI vers les routes| routes",
        "    services --> db",
    ]
    return "\n".join(lignes)


def render() -> str:
    """Le fichier entier. Même code, mêmes octets."""
    out = [
        "# Schémas d'architecture — trois niveaux",
        "",
        "Fichier GÉNÉRÉ par `python -m scripts.architecture_schemas` — ne pas l'éditer.",
        "Les nombres viennent du code et se relisent dans `docs/inventaire.md`. Ce",
        "n'est pas un schéma de déploiement vérifié : que le service d'un travail",
        "existe sur Railway se lit sur `/api/v1/health`, jamais ici.",
        "",
        "## 1. Contexte",
        "",
        "```mermaid",
        contexte(),
        "```",
        "",
        "## 2. Conteneurs",
        "",
        "```mermaid",
        conteneurs(),
        "```",
        "",
        "## 3. Composants",
        "",
        "```mermaid",
        composants(),
        "```",
        "",
        "## Hôtes externes cités par `app/services/`",
        "",
        "Une citation dans le code, pas une source servie : certains sont des",
        "documents ou des pages de méthodologie.",
        "",
        *[f"- `{h}`" for h in hotes()],
    ]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    text = render()
    if args.check:
        current = PATH.read_text(encoding="utf-8") if PATH.exists() else ""
        if current != text:
            sys.stderr.write(
                "docs/architecture-schemas.md est perime : python -m scripts.architecture_schemas\n"
            )
            return 1
        return 0
    PATH.write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write("docs/architecture-schemas.md ecrit\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
