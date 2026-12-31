"""R145 (P2-2) — Trivy sur ce que le back installe, chaque détection rangée contre R141.

Rejouable (Trivy et uv s'installent HORS du `.venv`, sous `mesures/`) :

    python mesures/r145_telecharge.py      # trivy 0.77.0 Windows, empreinte vérifiée
    .venv/Scripts/python -m pip install --target mesures/r145_uv uv
    python mesures/r145_resout.py          # uv pip compile, x86_64-manylinux_2_28, CPython 3.13
    #   -> copié dans docs/phase0/trivy-resolution-linux.txt (gel : la résolution bouge chaque jour)
    python mesures/r145_lance.py fs --scanners vuln --format json -o mesures/r145_A.json <dossier du gel>
    python mesures/r145_lance.py rootfs --scanners vuln --format json -o mesures/r145_B.json .venv/Lib/site-packages
    python mesures/r145_lance.py config --format json --skip-dirs mesures --skip-dirs .venv -o mesures/r145_C.json .
    .venv/Scripts/python -m scripts.measure_trivy --brut mesures --sortie docs/phase0/trivy.json

Lecture seule. Critères écrits avant la première détection : `docs/phase0/trivy.md`
(commit `ea6d24fe`). Le rangement est fait ICI : une détection sans case est un
défaut du script (sortie 1).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
R141 = RACINE / "docs" / "phase0" / "analyse-statique.json"
GEL_A = RACINE / "docs" / "phase0" / "trivy-resolution-linux.txt"

DEJA_VUE, NEUVE, FAUSSE = "déjà vue", "neuve", "fausse"
NON_ATTEINTE = "dans l'image, non atteinte"

# Mesuré le 2026-12-31 : les quatre paquets « neufs » de B (certifi, msgpack,
# setuptools, urllib3) n'ont pas de METADATA, Trivy les lit dans
# `pip/_vendor/vendor.txt` — la copie interne de pip 26.2.1, pas les paquets du
# back (le `.venv` a certifi 2026.10.23 et urllib3 2.8.0). `app/` n'importe
# jamais `pip._vendor`, et pip ne tourne pas dans le processus servi.
COPIE_DE_PIP = (NON_ATTEINTE, "copie interne de pip (pip/_vendor/vendor.txt), jamais importée par app/ "
                "ni chargée par le serveur ; les paquets du back ont leur propre version, plus récente")


def norme(nom: str) -> str:
    return re.sub(r"[-_.]+", "-", nom).lower()


def lire_epingles(texte: str) -> dict[str, str]:
    """`nom==version` (un par ligne, indentation et commentaires tolérés) -> {nom normé: version}."""
    out = {}
    for ligne in texte.splitlines():
        ligne = ligne.split("#", 1)[0].strip()
        m = re.match(r"([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?==([^\s;]+)", ligne)
        if m:
            out[norme(m.group(1))] = m.group(2)
    return out


def avis_r141(gel: dict) -> dict[tuple[str, str], dict]:
    """(paquet normé, GHSA) -> détection de R141."""
    return {(norme(d["paquet"]), d["avis"]): d for d in gel["back"]["detections"]}


def identifiants(v: dict) -> set[str]:
    return {v["VulnerabilityID"], *(v.get("VendorIDs") or [])}


def ranger(v: dict, lus: dict[str, str], vendor: dict[str, str], r141: dict) -> tuple[str, str, str]:
    """(provenance, case, raison) d'une détection Trivy.

    `lus` : les versions du fichier lu (gel A, ou métadonnées du `.venv` pour B) ;
    `vendor` : les épingles de `pip/_vendor/vendor.txt` (vide pour A)."""
    nom, ver = norme(v["PkgName"]), v["InstalledVersion"]
    for i in identifiants(v):
        if (nom, i) in r141:
            d = r141[(nom, i)]
            return DEJA_VUE, d["case"], f"R141 {i} : {d['raison']}"
    if not v.get("PkgPath") and vendor.get(nom) == ver:
        return (NEUVE, *COPIE_DE_PIP)
    if lus.get(nom) != ver:
        return FAUSSE, "", f"{nom} {ver} absent du fichier lu ({lus.get(nom)})"
    return NEUVE, "", ""


def versions_venv() -> dict[str, str]:
    from importlib import metadata  # noqa: PLC0415

    return {norme(d.metadata["Name"] or ""): d.version for d in metadata.distributions()}


def detections(rapport: dict) -> list[dict]:
    return [v for r in rapport.get("Results") or [] for v in r.get("Vulnerabilities") or []]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--brut", type=Path, required=True)
    ap.add_argument("--sortie", type=Path, required=True)
    ap.add_argument("--site-packages", type=Path, default=RACINE / ".venv" / "Lib" / "site-packages")
    a = ap.parse_args(argv)
    lire = lambda n: json.loads((a.brut / n).read_text(encoding="utf-8"))  # noqa: E731

    r141 = avis_r141(json.loads(R141.read_text(encoding="utf-8")))
    image = lire_epingles(GEL_A.read_text(encoding="utf-8"))
    venv = versions_venv()
    vendor_txt = a.site_packages / "pip" / "_vendor" / "vendor.txt"
    vendor = lire_epingles(vendor_txt.read_text(encoding="utf-8")) if vendor_txt.exists() else {}

    sorties: dict[str, list[dict]] = {}
    for cle, fichier, lus, vend in (("A", "r145_A.json", image, {}), ("B", "r145_B.json", venv, vendor)):
        lignes = []
        for v in detections(lire(fichier)):
            prov, case, raison = ranger(v, lus, vend, r141)
            lignes.append({"paquet": norme(v["PkgName"]), "version": v["InstalledVersion"],
                           "id": v["VulnerabilityID"], "ghsa": (v.get("VendorIDs") or [None])[0],
                           "severite": (v.get("Severity") or "").lower(), "corrige": v.get("FixedVersion") or None,
                           "provenance": prov, "case": case, "raison": raison})
        sorties[cle] = lignes

    def cles(lignes):
        return {(x["paquet"], x["ghsa"] or x["id"]) for x in lignes}

    vus_b = cles(sorties["B"])
    r141_manquees = Counter(p for (p, g) in r141 if (p, g) not in vus_b)
    seulement_b = sorted(cles(sorties["B"]) - cles(sorties["A"]))
    seulement_a = sorted(cles(sorties["A"]) - cles(sorties["B"]))
    ecarts = {n: {"image": image[n], "venv": venv.get(n)} for n in sorted(image) if venv.get(n) != image[n]}
    config = sum(len(r.get("Misconfigurations") or []) for r in lire("r145_C.json").get("Results") or [])

    toutes = sorties["A"] + sorties["B"]
    sans_case = [x for x in toutes if not x["case"] and x["provenance"] != FAUSSE]
    critiques_a = [{"paquet": x["paquet"], "version": x["version"], "avis": x["ghsa"] or x["id"],
                    "corrige": x["corrige"], "case": x["case"]} for x in sorties["A"] if x["severite"] == "critical"]

    def resume(lignes):
        return {"total": len(lignes), "par_provenance": dict(Counter(x["provenance"] for x in lignes).most_common()),
                "par_case": dict(Counter(x["case"] for x in lignes).most_common()),
                "par_severite": dict(Counter(x["severite"] for x in lignes).most_common()),
                "par_paquet": dict(Counter(x["paquet"] for x in lignes).most_common())}

    resultat = {
        "outils": {"trivy": "0.77.0", "uv": "pip compile, x86_64-manylinux_2_28, CPython 3.13"},
        "A_resolution_linux": {**resume(sorties["A"]), "paquets_lus": len(image), "detections": sorties["A"]},
        "B_venv": {**resume(sorties["B"]), "detections": sorties["B"]},
        "C_config": {"detections": config},
        "r141_non_vus_par_trivy": dict(r141_manquees.most_common()),
        "seulement_venv": [list(t) for t in seulement_b],
        "seulement_image": [list(t) for t in seulement_a],
        "ecarts_de_version": ecarts,
        "critiques_image": critiques_a,
        "neuves_atteignables": [x for x in toutes if x["provenance"] == NEUVE and "atteignable" in x["case"]
                                and "non atteinte" not in x["case"]],
        "sans_case": len(sans_case),
    }
    a.sortie.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"A {len(sorties['A'])}, B {len(sorties['B'])}, config {config}, "
                     f"critiques A {len(critiques_a)}, sans case {len(sans_case)}\n")
    return 1 if sans_case else 0


if __name__ == "__main__":
    raise SystemExit(main())
