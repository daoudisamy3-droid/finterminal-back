"""F11-0 : la Phase 0 des séances des places se rejoue sur la transcription gelée."""

from __future__ import annotations

import copy
import json

from scripts import measure_seances_places as m


def _temoins() -> dict:
    return json.loads(m.TEMOINS.read_text(encoding="utf-8"))


def test_rejoue_la_decision_et_les_places_servies():
    res = m.mesurer(_temoins())
    assert res["decision"] == "F11-1_route_a_la_requete"
    assert res["servies_par_region"] == {
        "Amériques": ["XNYS", "XNAS", "XTSE"],
        "Europe": ["XLON", "XETR"],
        "Asie-Pacifique": ["XTKS"],
    }


def test_francfort_tient_depuis_l_annonce_du_30_decembre():
    # F11-0b-1 : l'annonce « Final trading session 2026 » fixe l'appel de
    # clôture à 14:00 CET, l'heure du calendrier ; avant elle, C2 tombait.
    p = m.mesurer(_temoins())["places"]["XETR"]
    assert p["C1"] is True and p["C2"] is True and p["C3"] is True and p["sert"] is True
    assert p["C2_detail"]["calendrier"] == {"2026-12-30": {"kind": "early_close", "time": "14:00"}}
    t = copy.deepcopy(_temoins()["places"]["XETR"])
    t["special"] = []
    assert m.comparer("XETR", t)["C2"] is False


def test_les_ecarts_mesures_restent_nommes():
    p = m.mesurer(_temoins())["places"]
    # Sydney : ouverture « 09:59:45 randomised » contre 10:00.
    assert p["XASX"]["C3"] is False
    # Paris : dates d'accord, heures non publiées sur la page.
    assert p["XPAR"]["C1"] is True and p["XPAR"]["C2"] is None and p["XPAR"]["C3"] is None
    # Hong Kong et Séoul : aucune liste lisible, ni servies ni dites fausses.
    for mic in ("XHKG", "XKRX"):
        assert p[mic]["C4"] is False and p[mic]["C1"] is None and p[mic]["sert"] is False


def test_un_ferie_oublie_par_le_temoin_fait_tomber_c1():
    t = copy.deepcopy(_temoins()["places"]["XNYS"])
    t["closed"].remove("2026-07-03")
    out = m.comparer("XNYS", t)
    assert out["C1"] is False
    assert out["C1_detail"]["fermes_seulement_calendrier"] == ["2026-07-03"]
    assert out["sert"] is False


def test_une_heure_de_cloture_anticipee_differente_fait_tomber_c2():
    t = copy.deepcopy(_temoins()["places"]["XNYS"])
    t["special"][0]["time"] = "12:00"
    out = m.comparer("XNYS", t)
    assert out["C2"] is False
