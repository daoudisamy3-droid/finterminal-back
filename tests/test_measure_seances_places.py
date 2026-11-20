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
        "Asie-Pacifique": ["XTKS", "XHKG", "XASX"],
    }


def test_hong_kong_tient_sur_la_page_hkex_et_la_regle_501():
    # F11-0b-3 : 26 fermetures publiées par HKEX (2026-01-01 → 2027-10-08), 26
    # au calendrier ; quatre demi-journées à 12:00 ; pause 12:00–13:00.
    p = m.mesurer(_temoins())["places"]["XHKG"]
    assert p["C1"] is True and p["C2"] is True and p["C3"] is True and p["sert"] is True
    assert p["C1_detail"]["fermes_operateur"] == p["C1_detail"]["fermes_calendrier"] == 26
    assert p["C2_detail"]["speciales_operateur"] == 4
    assert p["C3_detail"]["calendrier"]["break"] == ["12:00", "13:00"]


def test_lue_a_la_lettre_la_seance_extended_morning_ferait_tomber_c3():
    # La page des horaires porte une « Extended Morning Session » 12:00–13:00 ;
    # sans la règle 501A (quelques titres seulement), on y lirait « pas de pause ».
    t = copy.deepcopy(_temoins()["places"]["XHKG"])
    t["hours"]["break"] = None
    assert m.comparer("XHKG", t)["C3"] is False


def test_seoul_tombe_sur_un_jour_ferme_par_krx():
    # F11-0b-3 : KRX publie 17 jours fermés en 2026 ; exchange_calendars 4.13.2
    # ouvrait le 3 juin (élections locales) et le 17 juillet. F11-0b-5 : la 4.13.3
    # ferme le 3 juin, il reste le 17 juillet (ticket amont #611).
    p = m.mesurer(_temoins())["places"]["XKRX"]
    assert p["C4"] is True and p["C1"] is False and p["sert"] is False
    assert p["C1_detail"]["fermes_seulement_operateur"] == ["2026-07-17"]
    assert p["C1_detail"]["fermes_seulement_calendrier"] == []


def test_sydney_tient_par_la_fin_de_la_fenetre_tiree_au_sort():
    # F11-0b-2, règle R1 (§7, poussée avant la relecture) : l'ASX passe en
    # séance continue entre 09:59:45 et 10:00:00 ; l'instant servi est la fin de
    # la fenêtre, 10:00, l'heure du calendrier.
    p = m.mesurer(_temoins())["places"]["XASX"]
    assert p["C1"] is True and p["C2"] is True and p["C3"] is True and p["sert"] is True
    assert p["C3_detail"]["ouverture_jugee"] == "10:00"
    assert p["C3_detail"]["calendrier"]["open"] == "10:00"


def test_sans_fenetre_l_ouverture_publiee_se_juge_a_la_lettre():
    # Avant F11-0b-2, « 09:59:45 » contre 10:00 faisait tomber C3.
    t = copy.deepcopy(_temoins()["places"]["XASX"])
    del t["hours"]["open_window"]
    assert m.comparer("XASX", t)["C3"] is False


def test_la_tolerance_ne_depasse_pas_la_fenetre_publiee():
    # R2 : une fenêtre qui finirait à 10:00:15 ne couvre pas un calendrier à 10:00.
    t = copy.deepcopy(_temoins()["places"]["XASX"])
    t["hours"]["open_window"]["end"] = "10:00:15"
    assert m.comparer("XASX", t)["C3"] is False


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
    # Paris : dates d'accord, heures non publiées sur la page.
    assert p["XPAR"]["C1"] is True and p["XPAR"]["C2"] is None and p["XPAR"]["C3"] is None
    # Séoul : liste lisible depuis F11-0b-3, et fausse au calendrier sur deux jours.
    assert p["XKRX"]["C1"] is False and p["XKRX"]["sert"] is False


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
