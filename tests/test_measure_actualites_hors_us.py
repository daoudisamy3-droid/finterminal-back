"""La sonde de R46-0 : actualités hors US en repli, recherche Yahoo par nom.

Hors réseau, sans aléa : relit le gel et retrouve les nombres de
`docs/phase0/actualites-hors-us.md` §5 à l'identique.
"""

from __future__ import annotations

import json

from scripts import measure_actualites_hors_us as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_short_name_adds_the_listed_legal_forms_only():
    assert m.short_name("Novo Nordisk B A/S") == "novo nordisk b"
    assert m.short_name("ASML HOLDING") == "asml"
    assert m.short_name("KOKUSAI ELECTRIC CORPORATION") == "kokusai electric"
    # Le shortName Yahoo d'une cotation hors US est tronqué et complété :
    # la règle écrite ne le répare pas, et c'est la mesure (§5.2).
    assert m.short_name("AIXTRON SE                    N") == "aixtron se n"


def test_criterion_written_before_reading_fails_three_of_ten():
    r = _result()
    assert r["C1"] is True and r["C3"] is True and r["C4"] is True
    assert r["fed"] == ["ASML.AS", "MC.PA", "7203.T"]
    assert r["C2"] is False
    assert (r["articles"], r["linked"]) == (150, 77)


def test_per_listing_numbers_match_the_page():
    got = {s: (v["l2_news"], v["r_cote"], v["r_nom"], v["linked"]) for s, v in _result()["per_symbol"].items()}
    assert got == {
        "AIXA.DE": (0, 0, 0, 0),
        "6525.T": (6, 6, 4, 6),
        "RIO.L": (0, 0, 0, 0),
        "NOVO-B.CO": (0, 0, 0, 0),
        "ASML.AS": (49, 0, 20, 20),
        "SAP.DE": (0, 0, 0, 0),
        "MC.PA": (45, 45, 10, 45),
        "NESN.SW": (0, 0, 0, 0),
        "7203.T": (50, 0, 6, 6),
        "SHEL.L": (0, 0, 0, 0),
    }


def test_the_sheet_source_and_the_symbol_search_serve_nothing():
    r = _result()
    # yfinance `.news` lève sur les onze lectures, témoin US compris.
    assert len(r["l0_raised"]) == 11
    # La recherche par symbole hors US rend zéro article sur les dix.
    assert len(r["l1_zero"]) == 10


def test_a_listing_without_articles_has_no_rate_rather_than_zero():
    v = _result()["per_symbol"]["AIXA.DE"]
    assert v["window_days"] is None
    assert v["linked_per_30_days"] is None
    assert v["fed"] is False


def test_main_writes_the_json(tmp_path):
    out = tmp_path / "r.json"
    assert m.main(["--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["fed_count"] == 3
