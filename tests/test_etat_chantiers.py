"""`docs/etat-chantiers.json` est la vue que Daoudi ouvre : la CI la garde honnête.

Trois défauts se sont produits le 2026-11-09, chacun **sans casser le fichier** :
un compteur écrit à la main et faux, un reformatage qui a fait passer un diff de
trois lignes à cinq cents, et **une dette rangée dans le tableau `journal`** —
elle n'apparaissait alors dans aucun compteur, ni ouverte ni livrée.

Ce fichier de test est ce qui empêche les trois de revenir en silence.
"""

from __future__ import annotations

import json

from scripts import format_etat_chantiers as f


def _data() -> dict[str, object]:
    return json.loads(f.ETAT.read_text(encoding="utf-8"))


def test_no_row_sits_in_the_wrong_table():
    """Une ligne qui n'a pas les clés de son tableau est invisible, pas fausse."""
    assert f.misplaced(_data()) == []


def test_the_counters_are_the_ones_the_table_carries():
    data = _data()
    wanted = f.derive(data)
    served = {b["cle"]: b["valeur"] for b in data["barre"]}
    for cle, valeur in wanted.items():
        assert served[cle] == valeur, (
            f"{cle} : {served[cle]} écrit dans la barre, {valeur} dans le tableau"
        )


def test_the_file_is_in_its_form():
    """Le rendu du script est le fichier, à l'octet près (hors fins de ligne)."""
    current = f.ETAT.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert f.render(_data()) == current


def test_rendering_never_changes_the_content():
    data = _data()
    assert json.loads(f.render(data)) == data


def test_every_state_is_one_of_the_known_words():
    """Un état mal accentué s'affiche comme non livré : la page filtre sur `LIVRÉ`."""
    known = {"LIVRÉ", "PRÊT", "EN COURS", "OUVERTE", "BLOQUÉ", "À LIRE"}
    for row in _data()["chantiers"]:
        assert row["etat"] in known, f"{row['ref']} porte l'état {row['etat']!r}"
