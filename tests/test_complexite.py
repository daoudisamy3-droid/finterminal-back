"""R143 : le rangement de la complexité et des doublons, sans lancer radon ni jscpd.

Les défauts attrapés ici sont ceux que la première passe a rendus sans lever
d'erreur, sur le dépôt réel : chaque méthode comptée deux fois (`cc_visit` la
rend déjà à plat, et `Class.methods` la rendait encore) ; un doublon de jscpd
dont un côté finit avant de commencer ; et la ligne du `def`, exécutée à
l'import, qui aurait fait passer pour « atteinte » une fonction jamais appelée.
"""

import json
import textwrap
from types import SimpleNamespace

from scripts.measure_complexite import (
    Couverture, _aplatir, case_du_chemin, case_du_doublon, lignes_de_corps, lire_jscpd,
)


def _f(nom, classname=None, closures=()):
    return SimpleNamespace(name=nom, is_method=classname is not None, classname=classname,
                           closures=list(closures))


def test_la_case_se_lit_au_chemin():
    assert case_du_chemin("app/services/x.py") == "code produit"
    assert case_du_chemin("src/pages/Fonds.jsx") == "code produit"
    assert case_du_chemin("tests/test_x.py") == "test"
    assert case_du_chemin("scripts/check-fees.mjs") == "cadre"
    assert case_du_chemin("scripts/fixtures/gen_fund.py") == "fixture"
    assert case_du_chemin("tests/__snapshots__/a.snap") == "fixture"
    assert case_du_chemin("recherche/x.py") is None
    assert case_du_doublon("tests/a.py", "app/b.py") == "entre code produit et test"
    assert case_du_doublon("app/a.py", "app/b.py") == "code produit"


def test_une_methode_ne_se_compte_qu_une_fois_et_une_fonction_imbriquee_se_compte():
    methode = _f("lire", classname="Service")
    classe = SimpleNamespace(name="Service", methods=[methode], inner_classes=[])
    imbriquee = _f("trier")
    externe = _f("calculer", closures=[imbriquee])
    # Ce que rend cc_visit : les fonctions, la classe, ET ses méthodes à plat.
    noms = [n for n, _ in _aplatir([externe, classe, methode])]
    assert noms == ["calculer", "calculer.trier", "Service.lire"]


def test_la_ligne_du_def_et_la_docstring_ne_sont_pas_le_corps():
    src = textwrap.dedent('''\
        @decorateur
        def f(x):
            """Doc."""
            return x
    ''')
    assert lignes_de_corps(src) == [(2, 4, 4)]


def test_une_fonction_seulement_importee_n_est_pas_atteinte(tmp_path, monkeypatch):
    import scripts.measure_complexite as m

    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "m.py").write_text("def f(x):\n    return x\n", encoding="utf-8")
    monkeypatch.setattr(m, "RACINE", tmp_path)
    cov_json = tmp_path / "cov.json"
    cov_json.write_text(json.dumps({"files": {"app/m.py": {"executed_lines": [1], "missing_lines": [2]}}}),
                        encoding="utf-8")
    r = Couverture(cov_json).atteinte("app/m.py", 1, 2)
    assert r["atteinte"] is False and r["lignes_executables"] == 1


def test_un_doublon_qui_finit_avant_de_commencer_n_est_pas_classe(tmp_path):
    for nom in ("a.py", "b.py"):
        (tmp_path / "tests").mkdir(exist_ok=True)
        (tmp_path / "tests" / nom).write_text("x = 1\n", encoding="utf-8")
    rapport = tmp_path / "r.json"
    rapport.write_text(json.dumps({
        "statistics": {"formats": {"python": {"sources": {}}}},
        "duplicates": [{"lines": 62, "tokens": 459,
                        "firstFile": {"name": str(tmp_path / "tests" / "a.py"), "start": 537, "end": 598},
                        "secondFile": {"name": str(tmp_path / "tests" / "b.py"), "start": 517, "end": 341}}],
    }), encoding="utf-8")
    r = lire_jscpd(rapport, tmp_path, {"tests/a.py", "tests/b.py"}, "back")
    assert r["doublons"][0]["localisation_valide"] is False
