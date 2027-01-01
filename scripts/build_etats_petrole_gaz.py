"""R149-5d / P25-5d — fige la photo de 2021 des réserves de pétrole et de gaz des États.

    python -m scripts.build_etats_petrole_gaz

Le Factbook de la CIA est fermé depuis février 2026 (R149-5c,
`docs/phase0/etats-petrole-gaz.md`) : ce jeu ne se rafraîchit plus jamais, donc
il n'a NI job, NI service Railway, NI entrée dans `/health`. Ce script est
l'unique écriture de `app/data/etats_petrole_gaz.json` : il relit les 40 fiches
du panel de R149 dans la copie JSON `factbook/factbook.json`, **à un commit
épinglé** (pas à `master`), écrit l'empreinte SHA-256 des octets de chaque fiche
et applique la règle de lecture de la mesure (`lire_texte`, recopiée sans
changement). Aucune valeur n'est complétée : un champ absent de la fiche reste
`null` avec sa raison.

Codes de sortie : 0 écrit ; 3 la source n'a pas répondu ou une fiche a changé de
valeur par rapport au gel de la Phase 0, rien n'est écrit.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import httpx

from scripts.measure_r149_5c_petrole_gaz import API, CHAMPS, RACINE, lire_texte

GEL = RACINE / "docs" / "phase0" / "etats-petrole-gaz.json"
SORTIE = RACINE / "app" / "data" / "etats_petrole_gaz.json"
AGENT = "FinTerminal/1.0 (static freeze)"
RAW = "https://raw.githubusercontent.com/factbook/factbook.json/"
ABSENT = "non publié dans la fiche"


def _champ(brut: dict[str, Any]) -> dict[str, Any]:
    """Une famille (pétrole ou gaz) telle que la mesure l'a lue, valeur `null` si absente."""
    if brut["etat"] in {"valeur", "zero"}:
        return {"value": round(brut["valeur"]), "year": brut.get("annee"), "text": brut["texte"], "absent_reason": None}
    return {"value": None, "year": None, "text": brut.get("texte"), "absent_reason": ABSENT}


def main() -> int:
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    try:
        with httpx.Client(headers={"User-Agent": AGENT}, timeout=60.0, follow_redirects=True) as c:
            tete = c.get(f"{API}/commits/master")
            if tete.status_code != 200:
                sys.stdout.write(f"commit illisible : HTTP {tete.status_code}\n")
                return 3
            commit = tete.json()["sha"]
            date_commit = tete.json()["commit"]["committer"]["date"]
            pays: dict[str, Any] = {}
            for iso3, ligne in gel["panel"].items():
                r = c.get(f"{RAW}{commit}/{ligne['fiche']}")
                if r.status_code != 200:
                    sys.stdout.write(f"{ligne['fiche']} : HTTP {r.status_code}\n")
                    return 3
                energie = r.json().get("Energy") or {}
                entree: dict[str, Any] = {
                    "iso3": iso3,
                    "name": ligne["nom_fiche"],
                    "fiche": ligne["fiche"],
                    "sha256": hashlib.sha256(r.content).hexdigest(),
                }
                for famille, (groupe, champ, unites) in CHAMPS.items():
                    brut = ((energie.get(groupe) or {}).get(champ) or {}).get("text")
                    lu = lire_texte(brut, unites)
                    # La copie est gelée : la lecture d'aujourd'hui doit redire celle de la Phase 0.
                    if lu != ligne[famille]:
                        sys.stdout.write(f"{iso3} {famille} : la fiche a change depuis la Phase 0\n")
                        return 3
                    entree["oil" if famille == "petrole" else "gas"] = _champ(lu)
                pays[iso3] = entree
    except httpx.HTTPError as exc:
        sys.stdout.write(f"source muette : {type(exc).__name__}\n")
        return 3

    lecture = gel["requetes"]
    jeu = {
        "source": {
            "name": "CIA World Factbook, copie JSON factbook/factbook.json",
            "repo": "https://github.com/factbook/factbook.json",
            "commit": commit,
            "last_data_commit": lecture["dernier_commit"],
            "commit_date": date_commit,
            "read_on": gel["lu_le"][:10],
            "licence": {
                "phrase": lecture["readme"]["phrases"][0],
                "url": lecture["licence"]["url"],
                "text": "CC0 1.0 (domaine public)",
            },
            "closed": lecture["readme"]["fermeture"][0],
            "closed_since": "2026-02",
        },
        "units": {"oil": "barrels", "gas": "cubic_meters"},
        "as_of": 2021,
        "countries": pays,
    }
    SORTIE.write_text(json.dumps(jeu, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"{len(pays)} pays ecrits, commit {commit[:10]}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
