"""R153 : la regle du panel FAOSTAT, sur une archive minuscule ecrite par le test.

Le test ne telecharge rien : il verifie la regle (composite ecarte, agregats
ecartes, valeur vide ignoree, drapeau garde), pas les chiffres de la source.
"""

import zipfile

from scripts import measure_p22_faostat as m

ENTETE = ("Area Code,Area Code (M49),Area,Item Code,Item Code (CPC),Item,Element Code,Element,"
          "Year Code,Year,Unit,Value,Flag,Note\n")


def _ligne(code, zone, item, an, valeur, drapeau="A", element="Production", unite="t"):
    return f'{code},"{code}","{zone}",1,"1",{item},5510,{element},{an},{an},{unite},{valeur},{drapeau},\n'


def _archive(tmp_path, lignes):
    chemin = tmp_path / "faostat.zip"
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("Production_Crops_Livestock_E_All_Data_(Normalized).csv", "\ufeff" + ENTETE + "".join(lignes))
    return chemin


def test_le_composite_chine_et_les_agregats_sont_ecartes(tmp_path):
    lignes = [
        _ligne(41, "China, mainland", "Wheat", 2024, 140_000_000),
        _ligne(96, "China, Hong Kong SAR", "Wheat", 2024, 0),
        _ligne(351, "China", "Wheat", 2024, 140_000_000),
        _ligne(100, "India", "Wheat", 2024, 110_000_000),
        _ligne(5000, "World", "Wheat", 2024, 800_000_000),
        _ligne(5100, "Africa", "Wheat", 2024, 30_000_000, "I"),
        _ligne(5000, "World", "Wheat", 2023, 790_000_000, "E"),
    ]
    lu = m.read(_archive(tmp_path, lignes))
    assert lu["lignes"] == 7
    zones = m.panel(lu)["ble"]["zones"]
    assert list(zones) == ["China, mainland", "India", "China, Hong Kong SAR", "World"]
    assert "China" not in zones and "Africa" not in zones
    assert zones["World"] == [[2023, 790_000_000.0, "E"], [2024, 800_000_000.0, "A"]]


def test_une_valeur_vide_est_comptee_et_jamais_servie(tmp_path):
    lignes = [
        _ligne(100, "India", "Wheat", 2024, 110_000_000),
        _ligne(100, "India", "Wheat", 2023, "", "M"),
    ]
    lu = m.read(_archive(tmp_path, lignes))
    assert lu["vides"] == 1
    assert m.panel(lu)["ble"]["zones"]["India"] == [[2024, 110_000_000.0, "A"]]


def test_les_autres_elements_et_les_autres_cultures_ne_sont_pas_lus_dans_le_panel(tmp_path):
    lignes = [
        _ligne(100, "India", "Wheat", 2024, 5, element="Area harvested", unite="ha"),
        _ligne(100, "India", "Bananas", 2024, 7),
    ]
    lu = m.read(_archive(tmp_path, lignes))
    assert lu["gardees"] == {}


def test_l_archive_absente_sort_en_3(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(m, "ZIP", tmp_path / "absente.zip")
    assert m.measure() == 3
