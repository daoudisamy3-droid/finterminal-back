"""Lot 25-0 — la porte C1 : l'extracteur lit le format français, et rien d'autre.

`docs/phase0/verif-chiffres.md` §4 : sans cette table, aucune mesure n'est lue.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from scripts.measure_verif_chiffres import extract_numbers, flatten, main, perturbed, recall, Source

VECTEURS = [
    # (texte, [(valeur, décimales, unité)])
    ("4,7 %", [("4.7", 1, "%")]),
    ("1 234,56 €", [("1234.56", 2, "€")]),
    ("1 234 567", [("1234567", 0, "")]),
    ("12 345 titres", [("12345", 0, "")]),
    ("−3,2 %", [("-3.2", 1, "%")]),
    ("-0,5 pb", [("-0.5", 1, "pb")]),
    ("+12 pts", [("12", 0, "pts")]),
    ("4,7 Md€", [("4.7", 1, "Md€")]),
    ("2,5x", [("2.5", 1, "x")]),
    ("150pb", [("150", 0, "pb")]),
    ("3,1 milliards", [("3.1", 1, "milliards")]),
    ("0.85", [("0.85", 2, "")]),
    ("PER de 18,4 et marge de 31 %", [("18.4", 1, ""), ("31", 0, "%")]),
    # 25-1 : une fourchette n'est pas une référence. « 3,75-4 % » ne rendait que
    # « 3 » (un chiffre tronqué), et « 55-60 $ » rien du tout.
    ("3,75-4 %", [("3.75", 2, ""), ("4", 0, "%")]),
    ("12,5-13,5 %", [("12.5", 1, ""), ("13.5", 1, "%")]),
    ("55-60 $", [("55", 0, ""), ("60", 0, "$")]),
]

EXCLUS = [
    ("le 2026-11-30T23:14:28Z", "date_iso"),
    ("le 30/11/2026", "date_fr"),
    ("au 13/11, un État", "date_fr"),
    ("à 23:14", "heure"),
    ("le 1er décembre 2026", "jour_mois"),
    ("PR #760", "reference"),
    ("front#192", "reference"),
    ("le lot 25", "reference"),
    ("R18-0", "reference"),
    ("24-1b", "reference"),
    ("le 3e trimestre", "ordinal"),
    ("en 2025", "annee"),
]


@pytest.mark.parametrize("texte,attendus", VECTEURS)
def test_le_format_francais_est_lu(texte, attendus):
    numbers, excluded = extract_numbers(texte)
    assert not excluded
    assert [(n["value"], n["decimals"], n["unit"]) for n in numbers] == [
        (Decimal(v), d, u) for v, d, u in attendus
    ]


@pytest.mark.parametrize("texte,categorie", EXCLUS)
def test_les_exclusions_sont_comptees_pas_lues(texte, categorie):
    numbers, excluded = extract_numbers(texte)
    assert numbers == []
    assert excluded[categorie] >= 1


def test_un_nombre_colle_a_un_mot_n_est_pas_un_chiffre():
    numbers, _ = extract_numbers("en 3D, la v2 et sha256")
    assert numbers == []


def test_le_point_decimal_est_compte_a_part():
    (n,), _ = extract_numbers("0.85")
    assert n["decimal_point"] is True
    (n,), _ = extract_numbers("0,85")
    assert n["decimal_point"] is False


def test_flatten_ignore_les_booleens_et_separe_les_chaines():
    nums, strings = flatten({"a": 1, "b": True, "c": [2.5, None, "3.25", "AAPL"], "d": {"e": -4}})
    assert sorted(nums) == [-4.0, 1.0, 2.5]
    assert strings == [3.25]


def _frozen(body):
    s = Source()
    s.add(body)
    return s.freeze()


def test_rapprochement_a_une_demi_unite_de_la_derniere_decimale():
    frozen = _frozen({"pe": 18.44})
    (n,), _ = extract_numbers("18,4")
    assert recall(n, frozen) == "brut"
    (n,), _ = extract_numbers("18,5")
    assert recall(n, frozen) is None


def test_un_pourcentage_se_rapproche_d_un_ratio():
    (n,), _ = extract_numbers("4,7 %")
    assert recall(n, _frozen({"margin": 0.0467})) == "pourcent"


def test_les_multiplicateurs():
    (n,), _ = extract_numbers("4,7 Md€")
    assert recall(n, _frozen({"cap": 4_712_000_000})) == "brut"
    (n,), _ = extract_numbers("4,7 Md€")
    assert recall(n, _frozen({"cap": 4_812_000_000})) is None


def test_le_signe_perdu_est_une_variante_nommee():
    (n,), _ = extract_numbers("une baisse de 3,2 %")
    assert recall(n, _frozen({"change_pct": -3.2})) == "signe"


def test_le_temoin_fausse_et_reconnait_l_inapplicable():
    (n,), _ = extract_numbers("18,4")
    assert perturbed(n, "1.1") == Decimal("20.2")
    (n,), _ = extract_numbers("1")
    assert perturbed(n, "1.1") is None


def _session(tmp_path, texts):
    d = tmp_path / "C--Users-daoud-dev-finterminal-pilote-depot"
    d.mkdir()
    lines = [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "t1", "name": "mcp__claude_ai_FinTerminal__ticker_quote", "input": {}}]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1",
             "content": [{"type": "text", "text": json.dumps({"http_status": 200, "body": {"price": 61.37}})}]}]}},
    ] + [{"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}} for t in texts]
    (d / "s.jsonl").write_text("\n".join(json.dumps(x) for x in lines), encoding="utf-8")


def test_bout_en_bout_et_codes_de_sortie(tmp_path, monkeypatch):
    import scripts.measure_verif_chiffres as m
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    monkeypatch.setattr(m, "DETAIL", tmp_path / "detail.json")
    assert main(["--base", str(tmp_path)]) == 3
    _session(tmp_path, ["Rapport\nExemple : RIO cote 61,4 $ le 30/11."])
    assert main(["--base", str(tmp_path)]) == 0
    out = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    a = out["strata"]["A_exemple"]
    assert a["numbers"] == 1 and a["recalled"] == 1 and a["excluded"] == {"date_fr": 1}
    assert out["A_tokens"][0]["token"] == "61,4 $"
    assert "Exemple" not in json.dumps(out)
