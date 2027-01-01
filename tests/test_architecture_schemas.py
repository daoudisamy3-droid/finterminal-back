"""R148 — les schémas commités sont ceux que le script produit, et rien n'y manque."""

from __future__ import annotations

from scripts import architecture_schemas as schemas


def test_le_fichier_commite_est_celui_que_le_script_produit():
    assert schemas.PATH.read_text(encoding="utf-8") == schemas.render(), (
        "docs/architecture-schemas.md est périmé : python -m scripts.architecture_schemas"
    )


def test_chaque_travail_planifie_et_chaque_table_figurent_dans_un_schema():
    texte = schemas.render()
    for job in schemas.travaux():
        assert f'{schemas._id("j_", job.name)}["{job.name}<br/>' in texte
    for table in schemas.tables():
        assert f'{schemas._id("t_", table)}["{table}"]' in texte
    assert "transactions" in texte


def test_chaque_module_de_routes_et_d_outils_figure_avec_son_compte():
    texte = schemas.render()
    for module, n in schemas.routes_par_module().items():
        assert f"{module}<br/>{n} routes" in texte
    for module, n in schemas.outils_par_module().items():
        assert f"{module}<br/>{n} outils" in texte


def test_les_identifiants_mermaid_ne_se_melangent_pas():
    """Deux noms qui se réduisent au même identifiant fusionneraient deux nœuds."""
    for prefix, noms in (
        ("j_", [j.name for j in schemas.travaux()]),
        ("t_", schemas.tables()),
        ("r_", list(schemas.routes_par_module())),
        ("m_", list(schemas.outils_par_module())),
    ):
        ids = [schemas._id(prefix, n) for n in noms]
        assert len(ids) == len(set(ids)), prefix


def test_check_sort_en_1_quand_le_fichier_est_perime(tmp_path, monkeypatch):
    perime = tmp_path / "schemas.md"
    perime.write_text("vieux\n", encoding="utf-8")
    monkeypatch.setattr(schemas, "PATH", perime)
    assert schemas.main(["--check"]) == 1
    assert perime.read_text(encoding="utf-8") == "vieux\n"
    assert schemas.main([]) == 0
    assert schemas.main(["--check"]) == 0
