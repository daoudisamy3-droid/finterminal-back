import copy
import json

from scripts import measure_rapports_20f_devise as m


def _raw():
    return json.loads(m.RAW.read_text(encoding="utf-8"))


def test_gel_passe_les_quatre_criteres():
    out = m.analyse(_raw())
    assert out["verdict"] == "deja_livre_clore_sans_code"


def test_un_formulaire_etranger_fait_tomber_c1():
    raw = copy.deepcopy(_raw())
    raw["RIO"]["forms"]["6-K"] = 3
    assert m.analyse(raw)["issuers"]["RIO"]["C1_forms_20f_only"] is False


def test_taux_absent_fait_tomber_c2():
    raw = copy.deepcopy(_raw())
    raw["NVO"]["eur_equivalent"]["rate"] = None
    assert m.analyse(raw)["verdict"] == "ecart_a_traiter"
