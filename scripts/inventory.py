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
import re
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


# Elles nomment des modules par dizaines sans rien décider d'eux.
TRANSVERSES = frozenset({
    "arborescence-sources.md", "architecture.md", "architecture-schemas.md", "backlog.md", "chantiers.md", "doctrine-agent.md",
    "inventaire.md", "journal-agent.md", "lots-14-29.md", "reveil-agent.md",
    "vue-chantiers.md",
})


# `services/x.py`, `app.services.x`, ou `x.py` nu (alors sans dossier devant).
_CITATION = re.compile(
    r"(?<![\w/])(?:(?:[\w-]+/)*?([\w-]+)/)?(\w+)\.py\b|app\.(routes|services)\.(\w+)"
)


def _sans_fiche() -> list[tuple[str, str]]:
    """R68. Les services et les routes qu'aucune fiche `docs/*.md` ne couvre.

    Couvrir se prouve : la fiche cite le fichier, ou le module cite la fiche.
    Jamais le nom — `docs/comite-notation.md` ne dit rien tout seul de
    `committee_scoring`. Un nom de fichier porté par un service ET une route ne
    compte qu'avec son dossier. `docs/phase0/` mesure, il ne décide pas : ses
    relevés sont rendus à part.
    """
    def lire(dossier: str) -> dict[str, set[tuple[str, str]]]:
        # Une passe par document : (dossier ou "", module) pour chaque citation.
        # Une regex par module et par fiche prenait plus de deux minutes.
        return {
            f"{dossier}/{p.name}": {
                (a or c, b or d)
                for a, b, c, d in _CITATION.findall(p.read_text(encoding="utf-8"))
            }
            for p in sorted((ROOT / dossier).glob("*.md"))
        }

    fiches = {k: v for k, v in lire("docs").items() if k[5:] not in TRANSVERSES}
    releves = lire("docs/phase0")
    modules = [
        p for folder in ("routes", "services")
        for p in sorted((ROOT / "app" / folder).glob("*.py"), key=lambda p: p.stem)
        if p.stem != "__init__"
    ]
    noms = [p.name for p in modules]
    rows = []
    for path in modules:
        folder = path.parent.name
        formes = {(folder, path.stem)}
        if noms.count(path.name) == 1:
            formes.add(("", path.stem))
        cites = set(
            re.findall(r"docs/(?:phase0/)?[\w.-]+?\.md", path.read_text(encoding="utf-8"))
        )
        lies = lambda docs: sorted(
            name for name, vus in docs.items() if name in cites or formes & vus
        )
        if not lies(fiches):
            rows.append((
                _code(f"app.{folder}.{path.stem}"),
                ", ".join(map(_code, lies(releves))) or "—",
            ))
    return rows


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
        (
            "Modules sans fiche de décision (`docs/*.md`)",
            ("Module", "Mesures écrites (`docs/phase0/`)"),
            _sans_fiche(),
        ),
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
