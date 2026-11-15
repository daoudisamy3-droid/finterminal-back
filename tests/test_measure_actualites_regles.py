"""La sonde du lot 12-0 : ce que le fil d'actualités sert, et à qui il parle.

Hors réseau, hors base, sans aléa : relit le fil figé et retrouve les nombres
de `docs/phase0/actualites-regles.md` §5 à l'identique.
"""

from __future__ import annotations

import json

from scripts import measure_actualites_regles as m


def _result():
    return m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))


def test_short_names_follow_the_closed_suffix_list():
    assert m.short_name("TransMedics Group, Inc.") == "transmedics"
    assert m.short_name("ServiceTitan Inc. Class A Common Stock") == "servicetitan"
    assert m.short_name("Reliance Steel & Aluminum Co.") == "reliance steel & aluminum"
    assert m.short_name("EOG Resources, Inc.") == "eog resources"
    assert m.short_name("Rio Tinto") == "rio tinto"
    # Un nom d'un seul mot ne se vide jamais, même s'il est dans la liste.
    assert m.short_name("Group") == "group"


def test_name_rule_is_whole_word_and_symbol_rule_needs_parentheses_or_a_place():
    assert m.matches_name("Where Is Rio Tinto’s (RIO) Copper Growth Coming From?", "rio tinto")
    assert not m.matches_name("Rio Tintoxyz rallies", "rio tinto")
    assert m.matches_symbol("Kirby (NYSE:KEX) delivers impressive Q3 2026", "KEX")
    assert m.matches_symbol("36 ETFs Add to Monolithic Power (MPWR) on Monday", "MPWR")
    # Un symbole nu dans le titre ne suffit pas : « RS » est aussi un mot.
    assert not m.matches_symbol("RS Q3 results", "RS")
    assert m.matches_symbol("Aixtron (AIXA) up", "AIXA.DE")


def test_panel_numbers_match_the_page():
    r = _result()
    t = r["panel_totals"]
    assert (t["articles"], t["attached"]) == (216, 115)
    assert t["symbols_without_articles"] == ["AIXA", "AIXA.DE", "6525.T"]
    got = {s: (v["articles"], v["attached"], v["r_nom"], v["r_symbole"]) for s, v in r["per_symbol"].items()}
    assert got == {
        "RIO": (30, 12, 12, 2),
        "AIXA": (0, 0, 0, 0),
        "AIXA.DE": (0, 0, 0, 0),
        "EOG": (30, 11, 11, 3),
        "TMDX": (30, 26, 26, 10),
        "TTAN": (11, 4, 4, 1),
        "6525.T": (0, 0, 0, 0),
        "RS": (30, 2, 0, 2),
        "MPWR": (30, 12, 7, 7),
        "KEX": (30, 24, 24, 10),
        "ARDX": (25, 24, 24, 9),
    }


def test_the_criterion_written_before_reading_is_met_by_eight_symbols():
    c = _result()["criterion"]
    assert c["fed_symbols"] == ["RIO", "EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX"]
    assert c["continue_on_news_feed"] is True
    # TTAN tient le seuil tout juste : 4 rattachés sur 30 jours non tronqués.
    assert _result()["per_symbol"]["TTAN"]["attached_per_30_days"] == 4.0


def test_a_symbol_without_articles_has_no_rate_rather_than_zero():
    v = _result()["per_symbol"]["AIXA"]
    assert v["attached_per_30_days"] is None
    assert v["attached_share"] is None
    assert v["fed"] is False


def test_main_writes_the_json(tmp_path):
    out = tmp_path / "r.json"
    assert m.main(["--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["criterion"]["fed_count"] == 8
