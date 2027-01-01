"""Extrait des lignes RÉELLES du fichier complet `INTL` de l'EIA pour les tests (R149-5b).

    python -m scripts.extract_eia_coal_fixture

Écrit `tests/fixtures/eia_coal/intl_extrait.txt` : les réserves de charbon de
quelques entités choisies pour ce qu'elles montrent (États-Unis : palier 2022 ;
Canada : inchangé depuis 2008 ; Arabie saoudite : 0 publié ; monde : entité non
ISO3 ; la première série à marqueur non numérique), plus deux lignes qui ne
sont pas des réserves de charbon (production de charbon, réserves d'une autre
activité) pour prouver le filtre. Aucune ligne n'est écrite à la main.
"""

from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

import httpx

RACINE = Path(__file__).resolve().parents[1]
SORTIE = RACINE / "tests" / "fixtures" / "eia_coal" / "intl_extrait.txt"
URL = "https://www.eia.gov/opendata/bulk/INTL.zip"
VOULUES = {"USA", "CAN", "SAU", "WORL"}


def main() -> int:
    try:
        r = httpx.get(URL, headers={"User-Agent": "FinTerminal/1.0"}, timeout=180.0, follow_redirects=True)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        sys.stdout.write(f"source muette : {type(exc).__name__}\n")
        return 3
    gardees: list[str] = []
    marqueur = production = False
    with zipfile.ZipFile(io.BytesIO(r.content)) as z, z.open(z.namelist()[0]) as brut:
        for ligne in io.TextIOWrapper(brut, encoding="utf-8"):
            if '"series_id":"INTL.7-' not in ligne.replace(" ", ""):
                continue
            d = json.loads(ligne)
            sid = d.get("series_id", "")
            if sid.startswith("INTL.7-6-") and sid.endswith("-MST.A"):
                entite = sid.split("-")[2]
                a_marqueur = any(not isinstance(v, (int, float)) for _, v in d.get("data") or [])
                if entite in VOULUES or (a_marqueur and not marqueur):
                    marqueur = marqueur or a_marqueur
                    gardees.append(ligne.rstrip("\n"))
            elif sid.startswith("INTL.7-1-USA-") and sid.endswith(".A") and not production:
                production = True
                gardees.append(ligne.rstrip("\n"))
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text("\n".join(gardees) + "\n", encoding="utf-8")
    sys.stdout.write(f"{len(gardees)} lignes ecrites\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
