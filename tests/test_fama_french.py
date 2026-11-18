"""R62-1 — la table FF48 est celle du gel, et un code non rangé rend `null`.

La table de `app/services/fama_french.py` est générée depuis le gel de la
Phase 0 (`docs/phase0/sic-fama-french-gel.json`) par le parseur de la sonde.
Ces tests la recomparent au gel : une plage retouchée à la main, ou un fichier
relu qui change, casse ici et pas en silence dans le screener.
"""

import json
from pathlib import Path

from app.services import fama_french as ff
from scripts.measure_sic_fama_french import parser

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "sic-fama-french-gel.json"


def _parsed() -> dict:
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    return parser(gel["fichiers"]["ff48"]["lignes"])


def test_the_industries_are_the_frozen_ones_in_the_source_order():
    parsed = _parsed()
    assert parsed["ignorees"] == []
    assert ff.FF48_INDUSTRIES == tuple(
        (i["numero"], i["code"], i["libelle"]) for i in parsed["industries"]
    )
    assert len(ff.FF48_INDUSTRIES) == 48


def test_the_ranges_are_the_frozen_ones_none_lost_none_added():
    parsed = _parsed()
    expected = tuple(
        (p["debut"], p["fin"], i["numero"])
        for i in parsed["industries"]
        for p in i["plages"]
    )
    assert ff.FF48_RANGES == expected
    assert len(ff.FF48_RANGES) == 598


def test_no_range_overlaps_another_so_the_first_match_is_the_only_match():
    ordered = sorted(ff.FF48_RANGES)
    for (low_a, high_a, _a), (low_b, _high_b, _b) in zip(ordered, ordered[1:]):
        assert high_a < low_b, (low_a, high_a, low_b)


def test_a_known_code_lands_in_its_industry():
    assert ff.ff48_industry(2834) == (13, "Drugs")
    assert ff.ff48_industry("3674") == (36, "Chips")
    assert ff.ff48_industry(" 6022 ") == (44, "Banks")
    # 2048 (aliments pour animaux) est rangé dans Agric par la source, alors que
    # la division SIC le met dans le manufacturier : la table l'emporte.
    assert ff.ff48_industry(2048) == (1, "Agric")


def test_the_measured_uncovered_codes_return_null_never_the_neighbour():
    # Phase 0 §5 : SIC 900 (1 ligne) et 3990 (10 lignes) ne sont dans aucune plage.
    assert ff.ff48_industry(900) == (None, None)
    assert ff.ff48_industry(3990) == (None, None)
    assert ff.ff48_industry(None) == (None, None)
    assert ff.ff48_industry("pas un code") == (None, None)


def test_the_declared_catchall_is_never_served_as_an_industry():
    # 4950-4959 « Sanitary services » est dans l'industrie 48 « Almost Nothing ».
    assert ff.ff48_industry(4955) == (None, None)
    assert ff.ff48_ranges("Other") is None
    assert ff.ff48_ranges("other") is None


def test_ranges_are_read_case_insensitively_and_unknown_is_none():
    assert ff.ff48_ranges("drugs") == ff.ff48_ranges("Drugs")
    assert ff.ff48_ranges("Drugs") == (
        (2830, 2830), (2831, 2831), (2833, 2833), (2834, 2834), (2835, 2835), (2836, 2836),
    )
    # Le pire cas de la Phase 0 (C5) : Whlsl, 41 plages.
    assert len(ff.ff48_ranges("Whlsl")) == 41
    assert ff.ff48_ranges("Nope") is None
    assert ff.ff48_ranges(None) is None


def test_facets_list_only_populated_industries_in_source_order():
    facets = ff.ff48_facets({2834: 700, 2836: 36, 3674: 192, 900: 1, 4955: 17, 100: 3})
    assert facets == [
        {"number": 1, "code": "Agric", "label": "Agriculture", "count": 3},
        {"number": 13, "code": "Drugs", "label": "Pharmaceutical Products", "count": 736},
        {"number": 36, "code": "Chips", "label": "Electronic Equipment", "count": 192},
    ]
    assert ff.ff48_facets({}) == []


def test_the_full_facet_list_stays_under_the_phase0_budget():
    # C7 : ≤ 4 Ko pour la liste ; mesuré 2 488 o en Phase 0 sur les 48.
    every = {low: 1 for low, _high, _n in ff.FF48_RANGES}
    facets = ff.ff48_facets(every)
    assert len(facets) == 47
    size = len(json.dumps(facets, ensure_ascii=False, separators=(",", ":")).encode())
    assert size <= 4096, size


def test_the_source_and_copyright_travel_with_the_table():
    assert ff.FF48_SOURCE["url"].endswith("/Siccodes48.zip")
    assert "Fama" in ff.FF48_SOURCE["copyright"]
    assert "French" in ff.FF48_SOURCE["copyright"]
