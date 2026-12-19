"""Les compteurs de feuilles dérivent de `docs/feuilles.json` et de la file.

Mesuré le 2026-12-19 (D222) : la barre disait 172 sur 176 depuis le 2026-12-11.
Damodaran avait été livrée entre-temps (`#1196`), GDELT et Global Factor Data
écartées : le compte était 173 sur 174, et rien ne le disait.
"""

from __future__ import annotations

import json
import re

import pytest

from scripts import format_etat_chantiers as f

COPIE = f.ROOT / "docs" / "arborescence-sources.md"


def _data():
    return json.loads(f.ETAT.read_text(encoding="utf-8"))


def _registre():
    return json.loads(f.FEUILLES.read_text(encoding="utf-8"))


def _section(titre: str) -> str:
    """Le corps d'un titre `### …` de la copie, jusqu'au titre suivant."""
    texte = COPIE.read_text(encoding="utf-8")
    return re.split(r"^#{2,3} ", texte.split(f"### {titre}\n", 1)[1], maxsplit=1, flags=re.M)[0]


def _lignes_de_tableau(titre: str) -> list[str]:
    lignes = [l for l in _section(titre).splitlines() if l.startswith("| ")]
    return [l.split("|")[1].strip() for l in lignes[1:]]


def _puces(titre: str) -> list[str]:
    return re.findall(r"^- \*\*(.+?)\*\* \(", _section(titre), flags=re.M)


def test_the_register_carries_every_leaf_of_the_committed_tree():
    """Une feuille oubliée ici fausserait le compte sans bruit, comme D221."""
    registre = _registre()
    assert registre["livrees_dans_la_copie"] == len(_lignes_de_tableau("Livrés"))
    attendues = _puces("Livrés en partie") + _puces("Tranché : refusé")
    for n in (1, 2, 3):
        attendues += _lignes_de_tableau(f"Priorité {n}")
    titres = [x["titre"] for x in registre["feuilles"]]
    assert len(attendues) == 63
    assert [t for t in attendues if t not in titres] == []
    assert len(titres) == len(set(titres)) == 63 + 7  # les sept de `#981`


def test_every_leaf_points_to_lines_the_queue_knows():
    connues = {r["ref"] for r in _data()["chantiers"]}
    for feuille in _registre()["feuilles"]:
        assert set(feuille["refs"]) <= connues, feuille["titre"]
        assert feuille["refs"] or feuille["livree"] or feuille["ecartee"], feuille["titre"]


@pytest.mark.parametrize(
    ("feuille", "etat"),
    [
        ({"refs": ["A", "B"], "livree": None, "ecartee": None}, "ouverte"),
        ({"refs": ["A"], "livree": None, "ecartee": None}, "livree"),
        ({"refs": [], "livree": "#1", "ecartee": None}, "livree"),
        ({"refs": ["B"], "livree": None, "ecartee": "mesure"}, "ecartee"),
        # Une feuille écartée que la file finit par livrer rentre dans le compte.
        ({"refs": ["A"], "livree": None, "ecartee": "mesure"}, "livree"),
        ({"refs": [], "livree": None, "ecartee": "mesure"}, "ecartee"),
    ],
)
def test_the_state_of_a_leaf(feuille, etat):
    assert f.leaf_state(feuille, {"A": "LIVRÉ", "B": "BLOQUÉ"}) == etat


def test_delivering_a_line_moves_the_bar():
    """Le point de D222 : la barre bouge avec la file, sans que personne n'y pense."""
    data = _data()
    avant = f.derive(data)
    ligne = next(r for r in data["chantiers"] if r["ref"] == "R87")
    assert ligne["etat"] == "LIVRÉ"
    ligne["etat"] = "PRÊT"
    apres = f.derive(data)
    assert apres["feuilles_livrees"] == avant["feuilles_livrees"] - 1
    assert apres["feuilles_total"] == avant["feuilles_total"]


def test_a_stale_leaf_counter_fails_the_check(tmp_path, monkeypatch, capsys):
    data = _data()
    next(b for b in data["barre"] if b["cle"] == "feuilles_total")["valeur"] += 2
    faux = tmp_path / "etat.json"
    faux.write_text(f.render(data), encoding="utf-8")
    monkeypatch.setattr(f, "ETAT", faux)
    assert f.main(["--check"]) == 1
    assert "feuilles_total" in capsys.readouterr().err


def test_the_hand_typed_counter_carries_its_date(tmp_path, monkeypatch, capsys):
    """`pr_ouvertes` décrit GitHub : indérivable d'ici, donc daté là où il se lit."""
    data = _data()
    ligne = next(b for b in data["barre"] if b["cle"] == "pr_ouvertes")
    assert f.DATED_LABEL.search(ligne["libelle"])
    ligne["libelle"] = "PR ouvertes"
    faux = tmp_path / "etat.json"
    faux.write_text(f.render(data), encoding="utf-8")
    monkeypatch.setattr(f, "ETAT", faux)
    assert f.main(["--check"]) == 1
    assert "pr_ouvertes" in capsys.readouterr().err

    assert f.main(["--pr-ouvertes", "3"]) == 0
    ecrit = json.loads(faux.read_text(encoding="utf-8"))
    ligne = next(b for b in ecrit["barre"] if b["cle"] == "pr_ouvertes")
    assert ligne["valeur"] == 3
    assert f.DATED_LABEL.search(ligne["libelle"])
