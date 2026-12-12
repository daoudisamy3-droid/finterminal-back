"""Écrit `docs/inventaire.md` : ce que l'application contient, lu dans le code.

    python -m scripts.inventory            # écrit le fichier
    python -m scripts.inventory --check    # échoue si le fichier est périmé

Lot R67. Un compteur d'outils écrit à la main s'est périmé cinq fois dans ce
dépôt (39, 43, 46 puis 57 annoncés quand le code en portait 42, 46, 52 et 73) :
rien ici n'est saisi, et `tests/test_inventory.py` compare le fichier commité à
ce que ce script rend.

Deux choses sont laissées dehors parce qu'elles rendraient la sortie dépendante
de la machine ou de l'heure : `next_run_at` (servi par `/api/v1/health`, il
change à chaque passage) et les routes qui ne sont montées que si leurs
variables d'environnement existent (OAuth) — seules les `APIRoute` sont listées.

Aucune E/S réseau, aucune base.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from fastapi.routing import APIRoute

from app.db.models import Base
from app.main import app
from app.mcp_server import build_server
from app.services.scheduled_refresh import JOBS, NOT_SCHEDULED, WATCHDOG, WITNESS

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "docs" / "inventaire.md"


def _table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    out = [
        "| " + " | ".join(headers) + " |",
        "|" + "---|" * len(headers),
    ]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return out


def _code(value: str) -> str:
    return f"`{value}`"


def _routes() -> list[tuple[str, str, str]]:
    return sorted(
        (
            _code(route.path),
            ", ".join(sorted(route.methods)),
            _code(route.endpoint.__module__),
        )
        for route in app.routes
        if isinstance(route, APIRoute)
    )


def _tools() -> list[tuple[str, str]]:
    server = build_server()
    return sorted(
        (
            _code(tool.name),
            _code(server._tool_manager.get_tool(tool.name).fn.__module__),
        )
        for tool in asyncio.run(server.list_tools())
    )


def _services() -> list[tuple[str]]:
    folder = ROOT / "app" / "services"
    return [
        (_code(f"app.services.{path.stem}"),)
        for path in sorted(folder.glob("*.py"), key=lambda p: p.stem)
        if path.stem != "__init__"
    ]


def _jobs() -> list[tuple[str, str, str, str]]:
    return [
        (
            _code(job.name),
            _code(job.dataset),
            _code(job.cron) if job.cron else "—",
            job.where,
        )
        for job in (*JOBS.values(), WATCHDOG, WITNESS)
    ]


def _db_tables() -> list[tuple[str, str]]:
    return sorted(
        (_code(mapper.local_table.name), _code(mapper.class_.__name__))
        for mapper in Base.registry.mappers
    )


def render() -> str:
    """Le fichier entier. Même code, mêmes octets."""
    sections = [
        ("Routes HTTP", ("Chemin", "Méthode", "Module"), _routes()),
        ("Outils MCP (`list_tools()`)", ("Outil", "Module"), _tools()),
        ("Modules de `app/services/`", ("Module",), _services()),
        (
            "Travaux planifiés (`app/services/scheduled_refresh.py`)",
            ("Travail", "Jeu", "Cron (UTC)", "Où"),
            _jobs(),
        ),
        ("Tables (`app/db/models.py`)", ("Table", "Classe"), _db_tables()),
    ]
    out = [
        "# Inventaire de l'existant",
        "",
        "Fichier GÉNÉRÉ par `python -m scripts.inventory` — ne pas l'éditer.",
        "La prochaine exécution d'un travail se lit sur `/api/v1/health`.",
        "",
        *_table(
            ("Famille", "Nombre"),
            [(title, str(len(rows))) for title, _, rows in sections],
        ),
    ]
    for title, headers, rows in sections:
        out += ["", f"## {title}", "", *_table(headers, rows)]
    out += ["", "## Écritures laissées hors de la planification", ""]
    out += [f"- `{name}` — {why}" for name, why in sorted(NOT_SCHEDULED.items())]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    text = render()
    if args.check:
        current = PATH.read_text(encoding="utf-8") if PATH.exists() else ""
        if current != text:
            sys.stderr.write("docs/inventaire.md est perime : python -m scripts.inventory\n")
            return 1
        return 0
    PATH.write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write("docs/inventaire.md ecrit\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
