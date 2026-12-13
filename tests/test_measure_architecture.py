"""R73. La sonde d'architecture, et les trois frontières que `docs/architecture.md`
déclare gardées : elles se perdent par un seul import, sans qu'aucun autre test
rougisse."""

from __future__ import annotations

import ast

import pytest

from scripts import measure_architecture as arch


@pytest.fixture(scope="module")
def releve():
    return arch.measure()


def test_aucun_service_n_importe_une_route(releve):
    montants = [r for r in releve["liens_montants"] if r[0].startswith("app.services.")]
    assert montants == []


def test_aucun_service_n_importe_fastapi(releve):
    assert releve["services_qui_importent_fastapi"] == []


def test_aucun_cycle_au_chargement(releve):
    assert releve["cycles_au_chargement"] == []


def test_aucune_entree_de_routage_sans_lecteur(releve):
    """R76 : sept entrées décrivaient une chaîne que personne ne parcourait ;
    changer leur ordre ne changeait rien, sans qu'un test rougisse."""
    assert releve["familles_de_routage_sans_lecteur"] == {
        "ROUTING_POLICY": [],
        "_US_ROUTING / _INTL_ROUTING": [],
    }


def test_un_cycle_est_vu_et_une_chaine_n_en_est_pas_un():
    assert arch.cycles({"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}}) == [["a", "b", "c"]]
    assert arch.cycles({"a": {"b"}, "b": {"c"}, "c": set()}) == []


def test_un_import_dans_une_fonction_est_differe():
    tree = ast.parse(
        "from app.x import f\n"
        "async def g():\n"
        "    from app.services import y\n"
    )
    assert arch.imports_of(tree, {"app.x", "app.services.y", "app.services"}) == [
        ("app.services.y", False),
        ("app.x", True),
    ]


def test_une_famille_de_routage_se_lit_par_litteral_par_constante_et_par_import():
    trees = {
        "app.config_routing": ast.parse(
            'ROUTING_POLICY: dict = {"quote": [], "news": [], "revisions": [], "morte": []}'
        ),
        "app.routing": ast.parse(
            '_US_ROUTING: dict = {"ratios": [], "filings": [], "muette": []}\n'
            '_INTL_ROUTING: dict = {"ratios": []}\n'
        ),
        "app.services.s": ast.parse('FAMILY = "revisions"\nNEWS = "news"'),
        "app.routes.r": ast.parse(
            "from app.services.s import FAMILY\n"
            'ROUTING_POLICY["quote"]\n'
            "ROUTING_POLICY[FAMILY]\n"
            "ROUTING_POLICY[s.NEWS]\n"
            '_route(symbol, "ratios", x)\n'
            'get_data_sources(symbol).get("filings", [])\n'
        ),
    }
    lus = arch.routing_readers(trees)
    assert [f for f, r in lus["ROUTING_POLICY"].items() if not r] == ["morte"]
    assert [f for f, r in lus["_US_ROUTING / _INTL_ROUTING"].items() if not r] == ["muette"]
