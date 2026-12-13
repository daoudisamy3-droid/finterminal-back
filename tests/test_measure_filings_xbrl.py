"""R80 : les critères rejoués sur le gel, et la sortie 3 quand la source se tait."""
import json

from scripts import measure_filings_xbrl as m


def test_le_gel_rend_le_jugement_qu_il_porte():
    gel = json.loads(m.GEL.read_text(encoding="utf-8"))
    assert m.juger(gel) == gel["jugement"]
    # L'Allemagne n'est collectée sur aucun exercice : c'est ce qui sort AIXA.
    assert all("DE" not in a.get("par_pays", {}) for a in gel["index"].values())


def test_une_source_muette_sort_en_3_sans_rien_ecrire(monkeypatch, tmp_path):
    def muette(url):
        raise m.SourceMuette(url)

    monkeypatch.setattr(m, "lire", muette)
    monkeypatch.setattr(m, "GEL", tmp_path / "gel.json")
    assert m.main(["--fetch"]) == 3
    assert not (tmp_path / "gel.json").exists()


def test_les_faits_ventiles_par_axe_ne_comptent_pas():
    def fait(**axes):
        return {"dimensions": {"concept": "ifrs-full:Assets", "entity": "e", "period": "p", **axes}}

    document = {"facts": {"total": fait(), "segment": fait(**{"ifrs-full:SegmentsAxis": "x"})}}
    assert m.faits_presents(document)["actif"] == 1
