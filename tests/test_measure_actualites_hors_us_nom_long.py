"""La sonde de R46-0b : la même mesure que R46-0, le nom envoyé est `longName`.

Hors réseau, sans aléa : relit le gel de R46-0b et retrouve les nombres de
`docs/phase0/actualites-hors-us-nom-long.md` §5 à l'identique.
"""

from __future__ import annotations

import json

from scripts import measure_actualites_hors_us as m


def _frozen():
    return json.loads(m.FROZEN_LONG.read_text(encoding="utf-8"))


def _result():
    return m.measure(_frozen())


def test_the_frozen_read_is_the_long_name_one():
    f = _frozen()
    assert f["name_field"] == "longName"
    # Aucune cotation n'a manqué de `longName` : le repli n'a pas servi.
    assert {r["name_source"] for r in f["reads"].values()} == {"longName"}


def test_pick_name_keeps_the_protocol_field_and_names_the_fallback():
    assert m.pick_name({"shortName": "A", "longName": "B"}, "longName") == ("B", "longName")
    assert m.pick_name({"shortName": "A"}, "longName") == ("A", "shortName")
    assert m.pick_name({"shortName": "A", "longName": "B"}, "shortName") == ("A", "shortName")
    assert m.pick_name({}, "longName") == (None, "shortName")


def test_criterion_written_before_reading_passes_seven_of_ten():
    r = _result()
    assert r["C1"] is True and r["C3"] is True and r["C4"] is True
    assert r["fed"] == ["AIXA.DE", "RIO.L", "NOVO-B.CO", "ASML.AS", "SAP.DE", "NESN.SW", "SHEL.L"]
    assert r["C2"] is True
    assert (r["articles"], r["linked"]) == (321, 180)


def test_per_listing_numbers_match_the_page():
    got = {s: (v["name"], v["l2_news"], v["r_cote"], v["r_nom"], v["linked"]) for s, v in _result()["per_symbol"].items()}
    assert got == {
        "AIXA.DE": ("aixtron", 20, 20, 7, 20),
        "6525.T": ("kokusai electric", 6, 6, 4, 6),
        "RIO.L": ("rio tinto", 49, 0, 25, 25),
        "NOVO-B.CO": ("novo nordisk", 50, 0, 17, 17),
        "ASML.AS": ("asml", 49, 0, 20, 20),
        "SAP.DE": ("sap", 50, 0, 27, 27),
        "MC.PA": ("lvmh moët hennessy - louis vuitton, société européenne", 0, 0, 0, 0),
        "NESN.SW": ("nestlé", 47, 47, 19, 47),
        "7203.T": ("toyota motor", 0, 0, 0, 0),
        "SHEL.L": ("shell", 50, 0, 18, 18),
    }


def test_the_name_rule_alone_still_feeds_six_and_drops_the_portfolio_listing():
    """§5.2 : sur R_nom seul, AIXA.DE tombe (ses étiquettes sont des revues de marché)."""
    per = _result()["per_symbol"]
    by_name = [s for s in m.PANEL if per[s]["window_days"] and per[s]["r_nom"] * 30 / per[s]["window_days"] >= m.FED_PER_30_DAYS]
    assert round(per["AIXA.DE"]["r_nom"] * 30 / per["AIXA.DE"]["window_days"], 1) == 3.3
    assert by_name == ["RIO.L", "NOVO-B.CO", "ASML.AS", "SAP.DE", "NESN.SW", "SHEL.L"]


def test_the_first_freeze_is_untouched():
    """Le gel de R46-0 garde son verdict : les deux mesures vivent côte à côte."""
    r = m.measure(json.loads(m.FROZEN.read_text(encoding="utf-8")))
    assert r["fed_count"] == 3


def test_main_long_name_writes_its_own_json(tmp_path):
    out = tmp_path / "r.json"
    assert m.main(["--name-field", "longName", "--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["fed_count"] == 7
