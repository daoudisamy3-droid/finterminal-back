"""R172 : la Phase 0 des societes par metal se rejoue depuis ses gels, sans reseau."""

import json

from scripts import measure_p22_societes_metaux as m


def _gels():
    return (m._charger(m.GEL_MCP), m._charger(m.GEL_SEG), m._charger(m.GEL_WD), m._charger(m.GEL_USGS))


def test_nom_court_retire_les_suffixes_juridiques():
    assert m.nom_court("Freeport-McMoRan, Inc.") == "freeport-mcmoran"
    assert m.nom_court("Reliance Steel & Aluminum Co.") == "reliance steel & aluminum"
    assert m.nom_court("ATI Inc.") == "ati"


def test_un_libelle_nomme_le_metal_ou_rien():
    assert m._nomme("Copper") == ["cuivre"]
    assert m._nomme("Aluminum Operations") == ["aluminium"]
    # « iron and steel industry » ne nomme pas le minerai de fer (MOTS : « iron ore »)
    assert m._nomme("iron and steel industry") == []
    assert m._nomme(None) == []


def test_le_nom_usgs_se_cherche_en_mot_entier():
    """Premier passage : « ati » trouve dans « estimated » rangeait ATI sous les huit metaux."""
    mcp, seg, wd, usgs = _gels()
    r = m.mesurer(mcp, seg, wd, usgs)
    ati = next(x for x in r["societes"] if x["symbol"] == "ATI")
    assert ati["usgs"]["metaux"] == []


def test_le_resultat_commite_se_rejoue():
    mcp, seg, wd, usgs = _gels()
    r = m.mesurer(mcp, seg, wd, usgs)
    fige = json.loads(m.RESULTATS.read_text(encoding="utf-8"))
    assert r["resume"] == fige["resume"]
    assert r["resume"]["C3"]["segments_xbrl"] == {"rangees_sur_10": 5, "verdict": "utilisable"}
    assert r["resume"]["C3"]["wikidata"]["verdict"] == "ecartee"
    assert r["resume"]["C3"]["usgs"]["verdict"] == "ecartee"
