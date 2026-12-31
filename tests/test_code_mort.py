"""R140 : le rangement des détections de code mort, sans lancer vulture ni deptry.

Les défauts attrapés ici sont ceux que la première passe a rendus sans lever
d'erreur, sur le dépôt réel : trois surcharges de `HTMLParser` (appelées par la
bibliothèque standard) et une affectation dans un module d'edgartools rangées
« vraies » ; et une variable du CORPS d'une fonction rangée « cadre » parce
qu'elle portait le nom d'un paramètre.
"""

import textwrap

from scripts.measure_code_mort import _Contexte, _str_exacte, classes_cadre, ranger_deptry, ranger_vulture


def _ctx(tmp_path, source):
    p = tmp_path / "m.py"
    p.write_text(textwrap.dedent(source), encoding="utf-8")
    return _Contexte(p)


def _det(nom, typ, ligne):
    return {"nom": nom, "type": typ, "ligne": ligne, "fichier": "app/m.py"}


def test_une_chaine_ne_designe_un_nom_que_si_elle_n_est_que_lui():
    assert _str_exacte("get_index_snapshot") == "get_index_snapshot"
    assert _str_exacte("app.services.x:run") == "run"
    assert _str_exacte("une phrase qui cite run") is None


def test_une_route_et_un_outil_mcp_sont_appeles_par_le_cadre(tmp_path):
    ctx = _ctx(tmp_path, """
        @router.get("/x")
        def lire():
            pass

        @server.tool()
        def outil():
            pass
    """)
    assert ranger_vulture(_det("lire", "function", 3), ctx, {}, set()) == ("fausse", "route")
    assert ranger_vulture(_det("outil", "function", 7), ctx, {}, set()) == ("fausse", "outil MCP")


def test_une_surcharge_de_la_bibliotheque_standard_n_est_pas_morte(tmp_path):
    ctx = _ctx(tmp_path, """
        from html.parser import HTMLParser

        class Lecteur(HTMLParser):
            def handle_starttag(self, tag, attrs):
                pass

            def jamais_appelee(self):
                pass
    """)
    assert ranger_vulture(_det("handle_starttag", "method", 5), ctx, {}, set()) == ("fausse", "cadre")
    assert ranger_vulture(_det("jamais_appelee", "method", 8), ctx, {}, set()) == ("vraie", "nulle part ailleurs")


def test_un_parametre_est_impose_mais_pas_une_variable_du_corps_de_meme_nom(tmp_path):
    ctx = _ctx(tmp_path, """
        def rappel(client_info):
            pass

        def calcul(x):
            x = 2
    """)
    assert ranger_vulture(_det("client_info", "variable", 2), ctx, {}, set()) == ("fausse", "cadre")
    assert ranger_vulture(_det("x", "variable", 6), ctx, {}, set()) == ("vraie", "nulle part ailleurs")


def test_un_champ_de_modele_est_lu_par_le_cadre(tmp_path):
    ctx = _ctx(tmp_path, """
        class Reponse(Base):
            symbole = 1

        class Detail(Reponse):
            prix = 2

        class Libre:
            seul = 3
    """)
    cadre = classes_cadre([tmp_path / "m.py"])
    assert ranger_vulture(_det("symbole", "variable", 3), ctx, {}, cadre) == ("fausse", "cadre")
    assert ranger_vulture(_det("prix", "variable", 6), ctx, {}, cadre) == ("fausse", "cadre")
    assert ranger_vulture(_det("seul", "variable", 9), ctx, {}, cadre) == ("vraie", "nulle part ailleurs")


def test_test_seul_puis_reflexion_puis_meme_nom(tmp_path):
    ctx = _ctx(tmp_path, "def f():\n    pass\n")
    det = _det("f", "function", 1)
    soi = ("app/m.py", 1, "nom")
    assert ranger_vulture(det, ctx, {"f": [soi]}, set()) == ("vraie", "nulle part ailleurs")
    assert ranger_vulture(det, ctx, {"f": [soi, ("tests/test_m.py", 3, "nom")]}, set()) == ("fausse", "test")
    assert ranger_vulture(det, ctx, {"f": [soi, ("app/n.py", 9, "chaine")]}, set()) == ("fausse", "réflexion")
    assert ranger_vulture(det, ctx, {"f": [soi, ("app/n.py", 9, "nom")]}, set()) == ("non tranchée", "même nom ailleurs")


def test_deptry_un_paquet_tire_par_un_autre_n_est_pas_mort():
    det = {"code": "DEP002", "paquet": "toolz", "fichier": "requirements.txt"}
    case, raison = ranger_deptry(det, {"toolz": {"exchange-calendars"}}, "")
    assert case == "fausse" and "exchange-calendars" in raison
    assert ranger_deptry({**det, "paquet": "inconnu"}, {}, "") == ("vraie", "déclarée, jamais chargée")


def test_deptry_un_import_de_script_de_mesure_est_hors_image():
    det = {"code": "DEP001", "paquet": "bt", "fichier": "scripts/measure_backtest.py"}
    assert ranger_deptry(det, {}, "")[0] == "hors image"
    assert ranger_deptry({**det, "code": "DEP003", "fichier": "app/x.py"}, {}, "")[0] == "à déclarer"
