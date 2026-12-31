"""R145 (P2-2) — le rangement des détections de Trivy contre R141.

Hors réseau : les règles de `scripts/measure_trivy.py` et le gel `docs/phase0/trivy.json`.
"""

import json
from pathlib import Path

from scripts import measure_trivy as m

GEL = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "trivy.json"
R141 = {("starlette", "GHSA-86qp-5c8j-p5mr"): {"case": "dans l'image, atteignable", "raison": "garde Host"}}


def _v(nom, ver, cve, ghsa=None, chemin="x.dist-info/METADATA"):
    return {"PkgName": nom, "InstalledVersion": ver, "VulnerabilityID": cve,
            "VendorIDs": [ghsa] if ghsa else None, "PkgPath": chemin}


def _gel() -> dict:
    return json.loads(GEL.read_text(encoding="utf-8"))


def test_un_avis_de_r141_se_reconnait_par_son_ghsa_sous_un_cve():
    prov, case, _ = m.ranger(_v("Starlette", "0.46.2", "CVE-2026-48710", "GHSA-86qp-5c8j-p5mr"),
                             {"starlette": "0.46.2"}, {}, R141)
    assert (prov, case) == (m.DEJA_VUE, "dans l'image, atteignable")


def test_un_avis_neuf_d_un_paquet_du_back_reste_sans_case():
    """Jamais rangé par défaut : la sortie 1 force sa relecture."""
    assert m.ranger(_v("starlette", "0.46.2", "CVE-neuf"), {"starlette": "0.46.2"}, {}, R141) == (m.NEUVE, "", "")


def test_la_copie_interne_de_pip_ne_se_confond_pas_avec_le_paquet_du_back():
    """Mesuré : Trivy lit `pip/_vendor/vendor.txt` (certifi 2026.6.17) alors que le
    back a certifi 2026.10.23. Sans chemin de métadonnées et à la version de pip : copie de pip."""
    v = _v("certifi", "2026.6.17", "CVE-x", "GHSA-y", chemin=None)
    prov, case, _ = m.ranger(v, {"certifi": "2026.10.23"}, {"certifi": "2026.6.17"}, R141)
    assert (prov, case) == (m.NEUVE, m.NON_ATTEINTE)
    # même paquet, version du back : ce n'est plus la copie de pip
    assert m.ranger(_v("certifi", "2026.10.23", "CVE-x", chemin=None),
                    {"certifi": "2026.10.23"}, {"certifi": "2026.6.17"}, R141)[1] == ""


def test_une_version_absente_du_fichier_lu_est_fausse():
    assert m.ranger(_v("mcp", "9.9", "CVE-z"), {"mcp": "1.12.4"}, {}, R141)[0] == m.FAUSSE


def test_lire_epingles_tolere_extras_indentation_et_commentaires():
    t = "uvicorn[standard]==0.32.0\n    certifi==2026.6.17  # vendored\n# x==1\nhttpx>=0.28\n"
    assert m.lire_epingles(t) == {"uvicorn": "0.32.0", "certifi": "2026.6.17"}


def test_le_gel_n_a_aucune_detection_sans_case_ni_neuve_atteignable():
    g = _gel()
    assert g["sans_case"] == 0
    assert g["neuves_atteignables"] == []


def test_trivy_voit_tous_les_avis_de_r141():
    assert _gel()["r141_non_vus_par_trivy"] == {}


def test_la_seule_critique_de_l_image_est_orjson_non_atteinte():
    assert _gel()["critiques_image"] == [{"paquet": "orjson", "version": "3.13.0", "avis": "GHSA-x24x-6cph-g679",
                                          "corrige": None, "case": "dans l'image, non atteinte"}]


def test_une_construction_neuve_n_a_plus_la_faille_pypdf():
    """La résolution Linux du 2026-12-31 tire pypdf 7.4.2 : GHSA-vxwm (ticket #1551)
    n'est que sur le poste, qui a 7.1.0."""
    g = _gel()
    assert ["pypdf", "GHSA-vxwm-8m4v-3m2w"] in g["seulement_venv"]
    assert g["ecarts_de_version"]["pypdf"] == {"image": "7.4.2", "venv": "7.1.0"}
