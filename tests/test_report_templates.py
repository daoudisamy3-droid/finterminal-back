"""Lot 24-2 — les gabarits des rapports matin, semaine, mois (`docs/rapports/`).

Ce que ces tests gardent, et pourquoi :

- les vetos sont recopiés **tels quels** (texte de Daoudi, ticket `#761`) : le
  bloc de `docs/sources/daoudi-vetos-2026-12-01.md` doit se retrouver à
  l'identique dans chaque gabarit, sinon un gabarit « adoucit un veto » sans
  bruit ;
- la mise en garde qui l'accompagne : le lot 15 n'est pas fait, aucun code
  n'applique ces vetos, le gabarit ne doit pas laisser croire le contraire ;
- la notice Apache-2.0 (§4 : licence jointe, fichier dit modifié) ;
- les passages retirés de `morning-note` ne reviennent pas (avis, idées
  long/short, objectif de cours) ;
- chaque outil cité existe : un gabarit qui demande un outil disparu ferait
  écrire « — » partout sans que personne ne sache pourquoi.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from app.mcp_server import build_server

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ("matin", "hebdo", "mensuel")
VETOS_SOURCE = ROOT / "docs" / "sources" / "daoudi-vetos-2026-12-01.md"
LICENSE = ROOT / "docs" / "sources" / "anthropics-fs-LICENSE.txt"
DISCLAIMER = (
    "Ces règles sont recopiées pour mémoire. Aucun code ne les applique encore "
    "(lot 15 non fait) : ce rapport ne dit pas qu'elles ont été vérifiées."
)
# Retirés de la procédure d'origine (docs/phase0/dossier-rapports.md §1).
FORBIDDEN = (
    "opinionated",
    "Trade Idea",
    "Long/Short",
    "Our Take",
    "Upgrade",
    "Downgrade",
    "Top Call",
    "price target",
)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _vetos() -> str:
    """Le bloc entre les deux lignes `---` de la source."""
    parts = _text(VETOS_SOURCE).split("\n---\n")
    assert len(parts) == 3, "la source doit porter exactement un bloc entre deux lignes ---"
    return parts[1].strip("\n")


@pytest.fixture(scope="module")
def mcp_tools() -> set[str]:
    return {t.name for t in asyncio.run(build_server().list_tools())}


def test_vetos_source_is_daoudis_text():
    vetos = _vetos()
    assert vetos.startswith("Qui peut bloquer quoi\n- Conformité : veto définitif.")
    assert vetos.count("\n- ") == 6  # six rôles : conformité, risque, trader, contrôleur, data officer, gérant
    assert "adoucir un veto" in vetos


@pytest.mark.parametrize("name", TEMPLATES)
def test_vetos_copied_verbatim(name):
    text = _text(ROOT / "docs" / "rapports" / f"{name}.md")
    vetos = _vetos()
    assert vetos in text
    # La mise en garde suit le bloc, pas ailleurs : c'est elle qui empêche de
    # lire les vetos comme appliqués.
    assert text.index(DISCLAIMER) > text.index(vetos)


@pytest.mark.parametrize("name", TEMPLATES)
def test_apache_notice(name):
    head = _text(ROOT / "docs" / "rapports" / f"{name}.md").split("-->", 1)[0]
    assert "anthropics/financial-services" in head
    assert "18162e3" in head
    assert "MODIFIÉ" in head
    assert "docs/sources/anthropics-fs-LICENSE.txt" in head
    assert LICENSE.is_file()


@pytest.mark.parametrize("name", TEMPLATES)
def test_unverified_and_nothing_notable(name):
    text = _text(ROOT / "docs" / "rapports" / f"{name}.md")
    assert "Statut : non vérifié" in text
    assert "Rien de notable" in text


@pytest.mark.parametrize("name", TEMPLATES)
def test_removed_passages_stay_out(name):
    text = _text(ROOT / "docs" / "rapports" / f"{name}.md").lower()
    for phrase in FORBIDDEN:
        assert phrase.lower() not in text, phrase


@pytest.mark.parametrize("name", TEMPLATES)
def test_every_tool_named_exists(name, mcp_tools):
    text = _text(ROOT / "docs" / "rapports" / f"{name}.md")
    section = text.split("## Les outils à appeler", 1)[1].split("\n## ", 1)[0]
    named = {n for n in re.findall(r"`([a-z_]+)`", section) if n != "days"}
    assert len(named) >= 8
    assert named <= mcp_tools, sorted(named - mcp_tools)
