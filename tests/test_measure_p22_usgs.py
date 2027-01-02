"""R156 : la sonde de l'USGS ne transforme jamais une case retenue en zero et apparie production et reserves par metal."""

from scripts import measure_p22_usgs as m


def _ligne(pays, stat, detail, annee, valeur, section="World Mine Production and Reserves"):
    return {
        "Commodity": "Lithium", "Section": section, "Country": pays, "Statistics": stat,
        "Statistics_detail": detail, "Unit": "metric tons", "Year": annee, "Value": valeur,
    }


def test_une_case_retenue_n_est_jamais_zero():
    assert m.classe_case("W") == ("W", None)
    assert m.classe_case("\u2014") == ("tiret", None)
    assert m.classe_case("NA") == ("NA", None)
    assert m.classe_case("") == ("vide", None)
    assert m.classe_case("0") == ("nombre", 0.0)  # 0 est une mesure, W n'en est pas une
    assert m.classe_case("13,800") == ("nombre", 13800.0)


def test_production_et_reserves_s_apparient_par_metal_pas_par_libelle():
    rows = [_ligne(f"P{i}", "Production", "Mine production", "2024", "10") for i in range(5)]
    rows += [_ligne(f"P{i}", "Reserves", "Reserves", "2025", "100") for i in range(5)]
    rows += [_ligne("World total", "Reserves", "Reserves", "2025", "999")]  # un agregat n'est pas un pays
    r = m.mesure_metal(rows, "Lithium")
    assert (r["pays_production_max"], r["pays_reserves_max"], r["classe"]) == (5, 5, "complet")


def test_une_case_W_compte_a_part_et_pas_comme_un_pays():
    rows = [_ligne(f"P{i}", "Production", "Mine production", "2024", "10") for i in range(5)]
    rows += [_ligne("United States", "Production", "Mine production", "2024", "W")]
    r = m.mesure_metal(rows, "Lithium")
    assert r["detail"]["Mine production"]["production"]["annees"]["2024"]["W"] == 1
    assert r["pays_production_max"] == 5 and r["classe"] == "production seule"


def test_sans_jeu_telecharge_la_sonde_sort_en_3(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "META", tmp_path / "absent.json")
    assert m.main([]) == 3
