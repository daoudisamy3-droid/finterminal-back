"""R147 — l'inventaire des secrets suit le code.

Une variable d'environnement de plus dans `app/` ou `scripts/`, et ce test
sort rouge tant que `scripts/measure_inventaire_secrets.py` n'a pas une ligne de
catalogue pour elle et que `docs/phase0/inventaire-secrets.*` n'est pas
régénéré (`python -m scripts.measure_inventaire_secrets`).
"""

from __future__ import annotations

from pathlib import Path

from scripts import measure_inventaire_secrets as inv


def test_chaque_variable_lue_a_sa_ligne_et_chaque_ligne_son_lecteur():
    mesure = inv.construire()
    assert mesure["non_catalogues"] == [], "variable lue sans ligne au catalogue"
    assert mesure["sans_lecteur"] == [], "ligne du catalogue sans lecteur dans le code"


def test_les_fichiers_commites_sont_ceux_que_le_code_donne():
    mesure = inv.construire()
    assert inv.SORTIE_JSON.read_text(encoding="utf-8") == inv.rendre_json(mesure)
    assert inv.SORTIE_MD.read_text(encoding="utf-8") == inv.rendre_md(mesure)


def test_aucune_valeur_dans_les_sorties():
    """Les sorties ne portent que des noms : pas de `=` suivi d'une valeur."""
    texte = inv.SORTIE_MD.read_text(encoding="utf-8") + inv.SORTIE_JSON.read_text(
        encoding="utf-8"
    )
    for nom in inv.CATALOGUE:
        assert f"{nom}=" not in texte


def test_une_lecture_a_nom_variable_est_rangee_et_non_ignoree(tmp_path: Path):
    (tmp_path / "app").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "app" / "a.py").write_text(
        "import os\nX = os.getenv('UNE_CLE')\nY = os.environ['UNE_AUTRE']\n"
        "def f(k):\n    return os.environ.get(k)\n",
        encoding="utf-8",
    )
    code = inv.lire_code(tmp_path)
    assert set(code["sites"]) == {"UNE_CLE", "UNE_AUTRE"}
    assert code["anonymes"] == ["app/a.py"]


def test_une_pose_n_est_pas_une_lecture(tmp_path: Path):
    (tmp_path / "app").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "s.py").write_text(
        "import os\nos.environ['DOSSIER'] = '/tmp/x'\n", encoding="utf-8"
    )
    code = inv.lire_code(tmp_path)
    assert code["sites"]["DOSSIER"]["lit"] == set()
    assert code["sites"]["DOSSIER"]["pose"] == {"scripts/s.py"}


def test_noms_env_example_ne_rend_que_des_noms(tmp_path: Path):
    fichier = tmp_path / "modele"
    fichier.write_text("# commentaire\nUNE_CLE=valeur-secrete\nexport AUTRE = x\n\n", encoding="utf-8")
    assert inv.noms_env_example(fichier) == {"UNE_CLE", "AUTRE"}
