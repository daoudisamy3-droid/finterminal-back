"""R158 : la table matière → industrie du screener, relue contre ses sources figées."""

import json
from pathlib import Path

from app.services.fama_french import FF48_INDUSTRIES
from app.services.matieres_industries import (
    CORRESPONDANCES,
    SANS_CORRESPONDANCE,
    correspondances,
)
from scripts.measure_r158_matieres_industries import (
    BADGES,
    GEL_FD,
    GEL_GICS,
    GEL_MCP,
    GEL_SIC,
    RESULTATS,
    gardee,
    lignes_siccodes48,
    mesurer,
)


def _json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def test_chaque_badge_a_une_table_ou_une_raison_jamais_les_deux():
    assert set(CORRESPONDANCES) | set(SANS_CORRESPONDANCE) == set(BADGES)
    assert not set(CORRESPONDANCES) & set(SANS_CORRESPONDANCE)
    assert len(BADGES) == 33
    assert all(CORRESPONDANCES[b] for b in CORRESPONDANCES)
    assert correspondances("nickel") is None


def test_la_table_livree_est_exactement_les_lignes_gardees_de_la_mesure():
    gel = _json(RESULTATS)
    for badge in BADGES:
        attendu = [
            (x["type"], x.get("sic_min"), x.get("sic_max"), x.get("industrie"),
             x["role"], x["precision"], x["citation"])
            for x in gel["badges"][badge]["lignes"] if gardee(x)
        ]
        servi = [
            ("sic" if c["filtre"] == "sic" else "gics", c.get("sic_min"), c.get("sic_max"),
             c.get("industry"), c["role"], c["precision"], c["citation"])
            for c in CORRESPONDANCES.get(badge, ())
        ]
        assert servi == attendu, badge


def test_une_citation_sic_est_le_libelle_publie_de_sa_plage():
    plages = {(a, b): (libelle, code) for a, b, libelle, code in lignes_siccodes48(_json(GEL_SIC))}
    codes_ff48 = {code for _n, code, _l in FF48_INDUSTRIES}
    for badge, lignes in CORRESPONDANCES.items():
        for c in lignes:
            if c["filtre"] != "sic":
                continue
            libelle, code = plages[(c["sic_min"], c["sic_max"])]
            assert c["citation"] == libelle, (badge, c)
            assert c["ff48"] == code and code in codes_ff48, (badge, c)


def test_une_industrie_est_un_libelle_servi_ET_publie_par_financedatabase():
    servis = set(_json(GEL_MCP)["options"]["industry"])
    publies = set(_json(GEL_FD)["industries"])
    definitions = {d["code"]: d for d in _json(GEL_GICS)["sous_industries"]}
    for badge, lignes in CORRESPONDANCES.items():
        for c in lignes:
            if c["filtre"] != "industry":
                continue
            assert c["industry"] in servis and c["industry"] in publies, (badge, c)
            d = definitions[c["gics_sous_industrie"]]
            assert c["citation"] in d["definition"], (badge, c)
            assert d["industrie"] == c["industry"], (badge, c)
            assert c["portee"] == "industrie_entiere"


def test_les_libelles_gics_orphelins_ne_sont_jamais_un_filtre():
    # La mesure : 49 et 22 lignes dans le monde, contre 8 451 et 3 117 pour
    # les jumeaux FinanceDatabase. Les remettre rendrait un panel arbitraire.
    orphelins = {"Metals & Mining", "Oil, Gas & Consumable Fuels", "Textiles, Apparel & Luxury Goods"}
    assert not orphelins & set(_json(GEL_FD)["industries"])
    for lignes in CORRESPONDANCES.values():
        assert not {c.get("industry") for c in lignes} & orphelins


def test_chaque_ligne_rend_au_moins_une_societe_au_jour_du_gel():
    mcp = _json(GEL_MCP)
    sic = {int(k): v for k, v in mcp["sic_counts"].items()}
    for badge, lignes in CORRESPONDANCES.items():
        for c in lignes:
            if c["filtre"] == "sic":
                n = sum(v for k, v in sic.items() if c["sic_min"] <= k <= c["sic_max"])
            else:
                n = mcp["gics_totaux"][c["industry"]]
            assert n > 0, (badge, c)


def test_la_mesure_rejouee_rend_le_gel():
    r = mesurer(_json(GEL_SIC), _json(GEL_GICS), _json(GEL_MCP), _json(GEL_FD))
    assert r == _json(RESULTATS)
    assert r["resume"]["servis"] == 25
    assert r["resume"]["cases_neuves"] == 23
    assert r["resume"]["servis_r157_perdus"] == ["minerai_de_fer"]
