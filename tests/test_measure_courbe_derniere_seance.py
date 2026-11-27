"""D54-0 : la sonde ne fige jamais une panne du poste en « séance absente »."""
from scripts import measure_courbe_derniere_seance as sonde


def test_aucune_lecture_sort_en_3_sans_rien_ecrire(tmp_path, monkeypatch):
    def panne(symbole):
        raise OSError("getaddrinfo failed")

    monkeypatch.setattr(sonde, "lire", panne)
    sortie = tmp_path / "s.jsonl"
    code = sonde.main(["--fin", "00:00", "--sortie", str(sortie)])
    assert code == 3
    assert not sortie.exists()


def test_une_lecture_ecrit_une_ligne_par_symbole_et_garde_le_nan(tmp_path, monkeypatch):
    monkeypatch.setattr(
        sonde, "lire", lambda s: [["2026-11-26", None], ["2026-11-27", 26.89]]
    )
    sortie = tmp_path / "s.jsonl"
    assert sonde.main(["--fin", "00:00", "--sortie", str(sortie)]) == 0
    lignes = sortie.read_text(encoding="utf-8").splitlines()
    assert len(lignes) == len(sonde.SYMBOLES)
    assert '["2026-11-26", null]' in lignes[0]
