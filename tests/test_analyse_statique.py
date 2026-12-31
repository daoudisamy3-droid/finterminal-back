"""R141 (P2-1) — le rangement des failles, et ce que la vérification a trouvé.

Hors réseau : les règles de `scripts/measure_analyse_statique.py` et le gel
`docs/phase0/analyse-statique.json`.
"""

import json
from pathlib import Path

from scripts import measure_analyse_statique as m

GEL = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "analyse-statique.json"


def _gel() -> dict:
    return json.loads(GEL.read_text(encoding="utf-8"))


def test_un_paquet_hors_de_l_image_ne_se_juge_pas():
    assert m.ranger_back("un-outil-de-dev", "GHSA-x", {"fastapi"})[0] == m.HORS_IMAGE


def test_un_avis_inconnu_dans_l_image_reste_sans_case():
    """Un avis neuf n'est jamais rangé par défaut : la sortie 1 force sa relecture."""
    assert m.ranger_back("starlette", "GHSA-neuf-0000-0000", {"starlette"}) == ("", "")


def test_vite_sert_la_production_quand_npm_start_lance_preview():
    """Trouvé en vérifiant : le critère rangeait Vite en « outil de construction »,
    mais `npm start` lance `vite preview`, qui sert le front en ligne."""
    start = "vite preview --host 0.0.0.0 --port $PORT"
    assert m.role_front("vite", set(), start) == m.SERVEUR
    assert m.role_front("vite", set(), "node server.js") == m.CONSTRUCTION
    assert m.role_front("axios", {"axios"}, start) == m.LIVRE


def test_un_avis_vite_qui_vise_preview_doit_etre_relu():
    avis = {"summary": "x", "description": "The `vite preview` server serves files outside root"}
    assert m.ranger_front("vite", m.SERVEUR, avis) == ("", "")
    assert m.ranger_front("vite", m.SERVEUR, {"description": "dev server only"})[0] == m.NON_ATTEINTE


def test_le_gel_n_a_aucune_detection_sans_case():
    assert _gel()["sans_case"] == 0


def test_pypi_et_osv_rendent_les_memes_avis():
    g = _gel()
    assert g["back"]["bases_en_desaccord"] == []
    assert g["front"]["osv_sans_npm"] == [] and g["front"]["npm_sans_osv"] == []


def test_les_critiques_servies_sont_nommees_et_non_atteintes():
    crit = {(c["paquet"], c["avis"]): c["case"] for c in _gel()["critiques_servies"]}
    assert crit == {
        ("orjson", "GHSA-x24x-6cph-g679"): m.NON_ATTEINTE,
        ("vite", "GHSA-p4f5-76q4-ffq7"): m.NON_ATTEINTE,
    }


def test_les_trois_atteignables_du_back():
    atteignables = {d["avis"] for d in _gel()["back"]["detections"] if d["case"] == m.ATTEIGNABLE}
    assert atteignables == {"GHSA-86qp-5c8j-p5mr", "GHSA-2c2j-9gv5-cj73", "GHSA-vxwm-8m4v-3m2w"}


def test_les_raisons_citent_du_code_qui_existe_encore():
    """Une décision « non atteinte » s'appuie sur une ligne du dépôt : si elle
    disparaît, la décision doit être relue."""
    racine = GEL.parent.parent.parent
    mcp = (racine / "app" / "mcp_server.py").read_text(encoding="utf-8")
    assert "stateless_http=True" in mcp
    assert "enable_dns_rebinding_protection=True" in mcp
    mw = (racine / "app" / "middleware.py").read_text(encoding="utf-8")
    assert "OAUTH_BODY_MAX_BYTES = 16 * 1024" in mw
