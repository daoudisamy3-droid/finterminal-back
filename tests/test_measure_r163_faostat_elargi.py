"""R163 : la regle de resolution des sept badges, sur une archive minuscule ecrite par le test.

Le test ne telecharge rien : il verifie la regle (liste ordonnee, produit
echange avant la culture brute, aucun repli sur une culture deja servie,
classement sur la derniere annee du produit), pas les chiffres de la source.
"""

import zipfile

from scripts import measure_r163_faostat_elargi as m

ENTETE = ("Area Code,Area Code (M49),Area,Item Code,Item Code (CPC),Item,Element Code,Element,"
          "Year Code,Year,Unit,Value,Flag,Note\n")


def _ligne(code, zone, item, an, valeur, drapeau="A", element="Production", unite="t"):
    return f'{code},"{code}","{zone}",1,"1","{item}",5510,{element},{an},{an},{unite},{valeur},{drapeau},\n'


def _archive(tmp_path, lignes):
    chemin = tmp_path / "faostat.zip"
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("Production_Crops_Livestock_E_All_Data_(Normalized).csv", "\ufeff" + ENTETE + "".join(lignes))
    return chemin


def test_the_traded_product_wins_over_the_raw_crop_and_no_served_crop_is_a_fallback(tmp_path):
    lignes = [
        _ligne(100, "India", "Seed cotton, unginned", 2025, 9),
        _ligne(100, "India", "Cotton lint, ginned", 2024, 3),
        _ligne(100, "India", "Soya beans", 2025, 12),
        _ligne(100, "India", "Rape or colza seed", 2025, 7),
        _ligne(100, "India", "Barley", 2025, 5, element="Area harvested", unite="ha"),
    ]
    noms = m.resoudre(m.read(_archive(tmp_path, lignes)))
    assert noms["coton"] == "Cotton lint, ginned"
    # Pas d'huile de soja dans l'archive : absente, jamais la graine deja servie par `soja`.
    assert noms["huile_de_soja"] is None and noms["soja"] == "Soya beans"
    # L'huile de colza absente se replie sur la graine, qu'aucun badge ne sert.
    assert noms["huile_de_colza"] == "Rape or colza seed"
    # L'orge n'a qu'une surface : pas un element Production, donc absente.
    assert noms["orge"] is None


def test_the_ranking_year_is_the_product_s_not_the_file_s(tmp_path):
    lignes = [
        _ligne(100, "India", "Wheat", 2025, 1),
        _ligne(41, "China, mainland", "Soya bean oil", 2024, 18),
        _ligne(351, "China", "Soya bean oil", 2024, 19),
        _ligne(100, "India", "Soya bean oil", 2024, 2),
        _ligne(100, "India", "Soya bean oil", 2025, "", "M"),
        _ligne(5000, "World", "Soya bean oil", 2024, 60),
    ]
    lu = m.read(_archive(tmp_path, lignes))
    assert lu["annees"][-1] == 2025 and m.derniere_annee(lu, "Soya bean oil") == 2024
    rows = m.lignes_panel(lu, "huile_de_soja", "Soya bean oil")
    assert [(r.area, r.year) for r in rows] == [("China, mainland", 2024), ("India", 2024), ("World", 2024)]
    assert lu["vides"]["Soya bean oil"] == 1


def test_l_archive_absente_sort_en_3(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "ZIP", tmp_path / "absente.zip")
    assert m.measure() == 3
