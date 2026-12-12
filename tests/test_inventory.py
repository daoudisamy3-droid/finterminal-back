"""R67 — l'inventaire commité est celui que le script produit, ou la suite est rouge."""

from __future__ import annotations

import asyncio

from fastapi.routing import APIRoute

from app.main import app
from app.mcp_server import build_server
from app.services.scheduled_refresh import JOBS, WATCHDOG, WITNESS
from scripts import inventory


def test_le_fichier_commite_est_celui_que_le_script_produit():
    commite = inventory.PATH.read_text(encoding="utf-8")
    assert commite == inventory.render(), (
        "docs/inventaire.md est périmé : python -m scripts.inventory"
    )


def test_chaque_route_outil_table_et_tache_y_est():
    texte = inventory.render()
    for route in app.routes:
        if isinstance(route, APIRoute):
            assert f"`{route.path}`" in texte
    for tool in asyncio.run(build_server().list_tools()):
        assert f"`{tool.name}`" in texte
    for job in (*JOBS.values(), WATCHDOG, WITNESS):
        assert f"`{job.name}`" in texte
    assert "`transactions`" in texte


def test_aucune_heure_courante_dans_le_fichier():
    """`next_run_at` dépend de l'horloge : commité, il se périmerait seul."""
    assert inventory.render() == inventory.render()
    assert "next_run_at |" not in inventory.render()


def test_check_sort_en_1_quand_le_fichier_est_perime(tmp_path, monkeypatch):
    perime = tmp_path / "inventaire.md"
    perime.write_text("vieux\n", encoding="utf-8")
    monkeypatch.setattr(inventory, "PATH", perime)
    assert inventory.main(["--check"]) == 1
    assert perime.read_text(encoding="utf-8") == "vieux\n"
    assert inventory.main([]) == 0
    assert inventory.main(["--check"]) == 0
