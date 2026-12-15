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


def test_r2_garde_veille_et_publiee_quand_la_ligne_de_la_veille_manque():
    # Sydney à 23:21 UTC le 08/12 : cours du 09/12, ligne du 08/12 disparue.
    ouverture = {
        **ASX, "read_at": "2026-12-09T14:10:00Z", "regularMarketPrice": 9100.3,
        "regularMarketTime": 1796772000, "regularMarketChangePercent": -0.388,
        "previousClose": 9135.8,
        "rows": [["2026-12-04", 9161.9], ["2026-12-07", 9142.1], ["2026-12-09", 9100.3]],
    }
    r = analyse([ASX, ouverture])
    assert r["r2"]["apres"]["juste"] == 1
    assert r["r2"]["apres"]["ligne_manquante"] == ["^AXJO"]


def test_r2_rend_null_quand_les_trois_se_contredisent():
    r = analyse([{**ASX, "read_at": "2026-12-09T14:10:00Z", "previousClose": 9200.0,
                  "regularMarketChangePercent": -1.0}])
    assert r["r2"]["apres"]["null"] == 1


def test_r2_ne_juge_pas_les_lectures_d_avant_la_regle():
    r = analyse([ASX])
    assert r["r2"]["avant"]["juste"] == 1
    assert r["r2"]["apres"] == {"juste": 0, "null": 0, "faux": [], "ligne_manquante": []}


def test_la_reference_cours_prend_le_dernier_cours_lu_du_jour_d_avant():
    # Tokyo, nuit du 10 au 11/12 : la ligne du 10/12 n'est jamais servie ; la
    # veille (59 814,04) est le dernier cours lu le 10/12, pas la ligne du 09/12.
    veille = {
        **ASX, "symbol": "^N225", "exchangeTimezoneName": "Asia/Tokyo",
        "read_at": "2026-12-10T23:05:12Z", "regularMarketPrice": 59814.04,
        "regularMarketTime": 1796889600, "regularMarketChangePercent": 0.773,
        "previousClose": 59354.99, "session_start": 1796947200,
        "rows": [["2026-12-08", 60012.33], ["2026-12-09", 59354.99]],
    }
    ouverture = {
        **veille, "read_at": "2026-12-11T00:25:09Z", "regularMarketPrice": 57863.67,
        "regularMarketTime": 1796951100, "regularMarketChangePercent": -3.26,
        "previousClose": 59814.04,
        "rows": [["2026-12-08", 60012.33], ["2026-12-09", 59354.99], ["2026-12-11", 57863.67]],
    }
    r = analyse([veille, ouverture])
    assert r["r2"]["apres"]["faux"] == ["^N225 2026-12-11T00:25:09Z"]
    assert r["r2_cours"]["apres"]["faux"] == []
    assert r["r2_cours"]["apres"]["juste"] == 2
    assert r["r2_cours"]["apres"]["ligne_manquante"] == ["^N225"]


def test_un_cours_lu_en_seance_n_est_pas_une_cloture():
    # Sydney : 9 100,30 lu en séance le 09/12 à 23:21 UTC le 08/12 ; la ligne du
    # 09/12 vue le 10/12 au soir (9 084,40) est la clôture.
    en_seance = {**ASX, "read_at": "2026-12-08T23:21:04Z", "regularMarketPrice": 9100.3,
                 "regularMarketTime": 1796772000, "session_start": 1796770800,
                 "rows": [["2026-12-07", 9142.1], ["2026-12-09", 9100.3]]}
    soir = {**ASX, "read_at": "2026-12-10T23:05:12Z", "regularMarketPrice": 9096.5,
            "regularMarketTime": 1796875200, "session_start": 1796943600,
            "previousClose": 9135.8, "regularMarketChangePercent": 0.133,
            "rows": [["2026-12-08", 9135.8], ["2026-12-09", 9084.4]]}
    r = analyse([en_seance, soir])
    assert r["r2_cours"]["apres"]["faux"] == []
    assert r["lignes_reecrites"] == {}


def test_sans_cloture_vue_la_veille_la_lecture_n_est_pas_jugee():
    # Wellington le 11/12 : la clôture du 10/12 n'a jamais été vue.
    r = analyse([{**ASX, "symbol": "^NZ50", "read_at": "2026-12-10T23:05:13Z",
                  "regularMarketTime": 1796936400, "previousClose": 14120.57,
                  "regularMarketPrice": 14022.86, "regularMarketChangePercent": -0.692,
                  "rows": [["2026-12-08", 14091.78], ["2026-12-09", 14184.17]]}])
    assert r["r2_cours"]["apres"]["sans_reference"] == ["^NZ50 2026-12-10T23:05:13Z"]
    assert r["r2_cours"]["apres"]["faux"] == []


def test_une_ligne_reecrite_apres_sa_seance_est_comptee():
    # Wellington : la ligne du 08/12 vaut 14 045,18 le 08/12 au soir, séance
    # close, et 14 091,78 le 10/12.
    avant = {**ASX, "symbol": "^NZ50", "rows": [["2026-12-07", 13991.82], ["2026-12-08", 14045.18]],
             "regularMarketTime": 1796710065, "session_start": 1796763600}
    apres = {**avant, "read_at": "2026-12-10T23:05:13Z", "regularMarketTime": 1796936400,
             "session_start": None, "rows": [["2026-12-07", 13991.82], ["2026-12-08", 14091.78]]}
    assert analyse([avant, apres])["lignes_reecrites"] == {"^NZ50": ["2026-12-08"]}


def test_l_effet_compte_les_corrections_face_a_la_veille_annoncee():
    veille = {**ASX, "read_at": "2026-12-15T07:00:00Z", "regularMarketTime": 1796623200,
              "regularMarketPrice": 9142.1, "previousClose": 9161.9,
              "regularMarketChangePercent": -0.216, "session_start": 1796684400,
              "rows": [["2026-12-04", 9161.9], ["2026-12-07", 9142.1]]}
    soir = {**ASX, "read_at": "2026-12-15T07:10:00Z"}
    r = analyse([veille, soir])["effet"]
    assert (r["corrigees"], r["degradees"], r["indices_corriges"]) == (1, 0, ["^AXJO"])
    assert (r["e1"], r["e2"], r["e3"]) == (True, False, True)


def test_l_effet_ignore_les_lectures_d_avant_ses_criteres():
    assert analyse([ASX])["effet"]["jugees"] == 0
    assert analyse([ASX])["effet"]["e1"] is False


def test_une_lecture_incomplete_est_nommee():
    r = analyse([{**ASX, "regularMarketChangePercent": None}, {"symbol": "^HSI", "error": "X"}])
    assert (r["unjudged"], r["errors"]) == (["^AXJO"], 1)
