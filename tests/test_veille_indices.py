"""D145 : la sonde juge la veille d'un indice contre ses lignes quotidiennes."""

from scripts.measure_veille_indices import analyse, judge

# Relevé au MCP le 2026-12-08 à 18:52 UTC.
ASX = {
    "symbol": "^AXJO", "read_at": "2026-12-08T18:52:00Z",
    "exchangeTimezoneName": "Australia/Sydney",
    "regularMarketPrice": 9135.8, "regularMarketTime": 1796710065,
    "regularMarketChangePercent": -0.0689, "previousClose": 9161.9,
    "rows": [["2026-12-04", 9161.9], ["2026-12-07", 9142.1], ["2026-12-08", 9135.8]],
}


def test_la_cloture_d_avant_hier_est_decrochee():
    j = judge(ASX)
    assert j["day"] == "2026-12-08"
    assert (j["stale"], j["prev_is_row2"], j["published_is_row1"]) == (True, True, True)


def test_la_bonne_veille_ne_l_est_pas():
    j = judge({**ASX, "previousClose": 9142.1})
    assert (j["stale"], j["published_is_row1"]) == (False, True)


def test_une_veille_confondue_sort_des_criteres():
    r = analyse([{**ASX, "previousClose": 9135.8}])
    assert r["merged"] == 1
    assert r["c2"] == [0, 0, False]


def test_un_seul_soir_ne_suffit_pas():
    assert analyse([ASX])["c5"] == [["2026-12-08"], False]


def test_une_lecture_incomplete_est_nommee():
    r = analyse([{**ASX, "regularMarketChangePercent": None}, {"symbol": "^HSI", "error": "X"}])
    assert (r["unjudged"], r["errors"]) == (["^AXJO"], 1)
