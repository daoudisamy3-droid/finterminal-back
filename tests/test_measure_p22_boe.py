"""R155 : la sonde du classeur de la Banque d'Angleterre lit les annees et raccorde sans lisser."""

from scripts import measure_p22_boe as m


def test_year_of_refuse_une_base_100_et_accepte_une_annee():
    assert m.year_of(1913) == 1913
    assert m.year_of("1709M01") == 1709
    assert m.year_of("1913=100") is None  # une base d'indice n'est pas une annee
    assert m.year_of(True) is None
    assert m.year_of(2500) is None


def test_blocs_empiles_un_annee_qui_recule_ouvre_un_tableau():
    rows = [("Year", "Wheat")] + [(a, 1.0) for a in range(1270, 1275)] + [(None, None)] * 4
    rows += [("Year", "Barley")] + [(a, 2.0) for a in range(1270, 1273)]
    ycol, blocs = m.find_blocks(rows)
    assert ycol == 0 and len(blocs) == 2


def test_un_trou_est_compte_pas_comble():
    rows = [("Year", "Wheat")] + [(a, 1.0) for a in (1270, 1271, 1274)]
    col = m.sheet_columns("A3. test", rows)[0]
    assert (col["premiere_annee"], col["derniere_annee"], col["annees"], col["trous"]) == (1270, 1274, 3, 2)


def test_raccord_ne_compare_que_les_annees_communes():
    boe = [[a, 10.0 + a % 3] for a in range(1980, 1995)]
    pink = {"series": {"crude_oil_brent": {"moyenne_annuelle": {str(a): 10.0 + a % 3 for a in range(1984, 1995)}}}}
    r = m.raccord(boe, pink)["crude_oil_brent"]
    assert r["annees_communes"] == 11 and r["ecart_niveau_max_pct"] == 0.0
