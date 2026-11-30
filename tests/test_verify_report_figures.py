"""Lot 25-1 : le vérificateur de chiffres et son tampon.

Règles : `docs/phase0/verif-chiffres.md` §6. Un rappel à moins de quatre
chiffres significatifs n'est pas une preuve (témoin faussé de ±10 % rappelé à
66 %, 46 % et 10,2 % pour 1, 2 et 3 significatifs), et un chiffre calculé doit
être nommé, sinon il est un écart.
"""

from __future__ import annotations

import json

import pytest

from scripts.verify_report_figures import main, verify

# Un dossier 24-1 réduit à ce que le vérificateur lit.
DOSSIER = {
    "dossier_id": "d-1",
    "calls": [
        {"tool": "ticker_quote", "arguments": {"symbol": "RIO"}, "unavailable_reason": None,
         "received": {"http_status": 200, "body": {"price": 61.37, "previous": 59.44, "yield": 0.0467, "shares": 2.11, "rate": 0.54}}},
        {"tool": "ticker_news", "arguments": {}, "unavailable_reason": "not_json", "received": None},
    ],
}


def _statuses(result):
    return [(f["token"], f["status"]) for f in result["figures"]]


def test_un_chiffre_a_quatre_significatifs_retrouve_est_une_preuve():
    result = verify("RIO cote 61,37 $.", DOSSIER)
    assert _statuses(result) == [("61,37 $", "rappele")]
    assert result["counts"] == {"chiffres": 1, "rappeles": 1, "sans_preuve": 0, "par_calcul": 0, "ecarts": 0}


def test_un_rappel_sous_quatre_significatifs_est_compte_a_part():
    result = verify("Rendement de 4,7 %.", DOSSIER)
    assert _statuses(result) == [("4,7 %", "sans_preuve")]
    # « dont P » : les rappels sans preuve restent dans M.
    assert result["counts"]["rappeles"] == 1 and result["counts"]["sans_preuve"] == 1


def test_un_chiffre_absent_du_dossier_est_un_ecart_avec_sa_ligne():
    result = verify("Titre\n\nRIO cote 75,02 $.", DOSSIER)
    assert result["counts"]["ecarts"] == 1
    assert result["figures"][0]["status"] == "ecart"
    assert result["figures"][0]["line"] == 3


def test_les_exclusions_sont_comptees_dans_le_tampon():
    result = verify("Au 30/11, lot 25 : rien de notable.", DOSSIER)
    assert result["counts"]["chiffres"] == 0
    assert result["excluded"] == {"date_fr": 1, "reference": 1}
    assert result["calls_without_body"] == 1


def test_un_calcul_nomme_dont_les_termes_sont_au_dossier_est_accepte():
    calc = {"nom": "hausse", "operation": "ecart", "termes": [61.37, 59.44], "resultat": 1.93}
    result = verify("RIO gagne 1,93 $ sur la veille.", DOSSIER, [calc])
    assert result["figures"][0]["status"] == "calcul"
    assert result["figures"][0]["calculation"] == "hausse"
    assert result["counts"]["ecarts"] == 0 and result["counts"]["par_calcul"] == 1
    assert result["refused_calculations"] == []


def test_un_calcul_peut_reprendre_un_calcul_precedent():
    calcs = [
        {"nom": "hausse", "operation": "ecart", "termes": [61.37, 59.44], "resultat": 1.93},
        {"nom": "hausse relative", "operation": "quotient", "termes": [{"calcul": "hausse"}, 59.44], "resultat": 0.03247},
    ]
    result = verify("Soit +3,247 %.", DOSSIER, calcs)
    assert result["figures"][0]["status"] == "calcul"
    assert result["figures"][0]["calculation"] == "hausse relative"


@pytest.mark.parametrize("calc,raison", [
    # Un terme inventé ne se blanchit pas par un calcul.
    ({"nom": "c", "operation": "somme", "termes": [61.37, 13.66], "resultat": 75.03}, "terme_hors_dossier"),
    ({"nom": "c", "operation": "ecart", "termes": [61.37, 59.44], "resultat": 2.5}, "resultat_faux"),
    ({"nom": "c", "operation": "moyenne", "termes": [61.37, 59.44], "resultat": 60.4}, "operation_inconnue"),
    ({"nom": "c", "operation": "ecart", "termes": [61.37], "resultat": 61.37}, "nombre_de_termes"),
    ({"nom": "c", "operation": "somme", "termes": [{"calcul": "absent"}, 59.44], "resultat": 1}, "calcul_reference_inconnu"),
    ({"nom": "c", "operation": "quotient", "termes": [61.37, 0], "resultat": 1}, "terme_hors_dossier"),
    ({"nom": "c", "operation": "somme", "termes": [61.37, 59.44]}, "calcul_incomplet"),
])
def test_un_calcul_refuse_est_nomme_et_ne_couvre_rien(calc, raison):
    result = verify("Total : 75,03 $.", DOSSIER, [calc])
    assert result["refused_calculations"] == [{"nom": "c", "raison": raison}]
    assert result["figures"][0]["status"] == "ecart"


def test_le_tampon_dit_les_comptes_et_liste_ecarts_et_sans_preuve():
    stamp = verify("RIO à 61,37 $, rendement 4,7 %, objectif 75,02 $.", DOSSIER)["stamp"]
    assert "3 chiffres, 2 rappelés, dont 1 sans preuve (moins de 4 chiffres significatifs), 1 écart" in stamp
    assert "ligne 1 : 75,02 $" in stamp
    assert "ligne 1 : 4,7 %" in stamp


def _files(tmp_path, report, dossier=DOSSIER):
    r = tmp_path / "rapport.md"
    r.write_text(report, encoding="utf-8")
    d = tmp_path / "dossier.json"
    d.write_text(json.dumps(dossier), encoding="utf-8")
    return str(r), str(d)


def test_codes_de_sortie_et_tampon_ecrit(tmp_path):
    report, dossier = _files(tmp_path, "RIO à 61,37 $.")
    assert main([report, "--dossier", dossier]) == 0
    written = json.loads((tmp_path / "rapport.tampon.json").read_text(encoding="utf-8"))
    assert written["dossier_id"] == "d-1" and written["counts"]["ecarts"] == 0
    assert "1 chiffre, 1 rappelé" in (tmp_path / "rapport.tampon.md").read_text(encoding="utf-8")

    report, dossier = _files(tmp_path, "RIO à 75,02 $.")
    assert main([report, "--dossier", dossier]) == 1


def test_les_calculs_se_lisent_dans_un_fichier(tmp_path):
    report, dossier = _files(tmp_path, "RIO gagne 1,93 $.")
    calcs = tmp_path / "calculs.json"
    calcs.write_text(json.dumps([{"nom": "hausse", "operation": "ecart", "termes": [61.37, 59.44], "resultat": 1.93}]), encoding="utf-8")
    assert main([report, "--dossier", dossier, "--calculs", str(calcs)]) == 0


def test_un_rapport_ou_un_dossier_illisible_sort_en_2_sans_rien_ecrire(tmp_path):
    report, dossier = _files(tmp_path, "RIO à 61,37 $.")
    assert main([str(tmp_path / "absent.md"), "--dossier", dossier]) == 2
    (tmp_path / "dossier.json").write_text("pas du json", encoding="utf-8")
    assert main([report, "--dossier", dossier]) == 2
    assert not (tmp_path / "rapport.tampon.json").exists()


def test_un_dossier_sans_aucun_corps_sort_en_3(tmp_path):
    report, dossier = _files(tmp_path, "RIO à 61,37 $.", {"dossier_id": "d", "calls": [DOSSIER["calls"][1]]})
    assert main([report, "--dossier", dossier]) == 3
    assert not (tmp_path / "rapport.tampon.json").exists()
