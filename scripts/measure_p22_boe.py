"""R155 (P22-5) : la Banque d'Angleterre, « A millennium of macroeconomic data » : Phase 0.

    python -m scripts.measure_p22_boe --fetch     # decouvre le lien sur la page, telecharge (une fois)
    python -m scripts.measure_p22_boe             # mesure le classeur, sans reseau
    python -m scripts.measure_p22_boe --freeze    # ecrit docs/phase0/p22-boe.json (resultats)

Phase 0 seulement : rien dans `app/`. Le classeur est FIGE (version 3.1, mise a
jour jusqu'en 2016 d'apres la page) : pas de job, pas de surveillant, un fichier
versionne avec sa date de telechargement, son empreinte SHA-256 et la phrase de
licence, comme R149-5d.

CRITERES (fixes AVANT d'ouvrir le classeur, jamais ajustes apres) :

- C1 licence : on part de la PAGE de la Banque (`PAGE`), jamais d'une adresse
  memorisee, et on releve (a) le lien du classeur, (b) la phrase de licence de la
  page `/legal` qui couvre ce classeur, (c) la date que le classeur se donne
  LUI-MEME (feuille de titre). « licence claire » = la licence ouverte du
  gouvernement britannique (OGL) est nommee pour CE classeur, par la page ou par
  le classeur ; « usage interne » = seul l'usage personnel ou interne non
  commercial est decrit ; sinon « sans licence claire ».
- C2 feuilles utiles : une feuille SERT un badge de Matieres premieres si son nom
  ou l'un de ses en-tetes (les quinze premieres lignes) contient un mot de la
  liste `BADGES` (anglais, liste fixee ici), ET si au moins une de ses colonnes
  porte 50 annees numeriques ou plus. Pour chaque feuille : premiere et derniere
  annee reelles de chaque colonne utile (pas celle du titre), annees manquantes a
  l'interieur de l'etendue (trous), et l'unite relevee dans les en-tetes.
- C3 taille : les seules feuilles de C2, au format SERVI (JSON compact,
  `separators=(",", ":")`, `[annee, valeur]`), tiennent chacune sous le plafond MCP
  de 200 Ko, et toutes ensemble sous 200 Ko (sinon : une feuille par appel).
- C4 raccord : pour chaque colonne de C2 dont l'etendue recouvre au moins dix ans
  avec un gel de la Banque mondiale (`commodities_pink_sheet_series`, fige dans
  `docs/phase0/p22-boe-pinksheet.json`, lu par le MCP), on mesure sur les annees
  communes l'ecart de variation annuelle en points et la correlation. Les NIVEAUX
  ne se comparent que si l'unite est la meme (livres sterling contre dollars : non
  comparables, dit tel quel). Rien n'est lisse, rien n'est raccorde par nous.

VERDICTS (un seul, pour le classeur) :

- « sans licence claire » : C1 ne nomme pas l'OGL pour ce classeur. Il ne peut
  alors etre servi qu'a Daoudi, jamais republie ;
- « trop lourd » : une feuille de C2 depasse 200 Ko compact ;
- « servable en fichier fige » : C1 claire ou « usage interne » pour un outil
  personnel, ET chaque feuille de C2 <= 200 Ko.

Jamais de prix reel calcule par nous sans dire avec quel indice de prix.
Sortie 0 si la mesure va au bout, 3 si le classeur est absent.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://www.bankofengland.co.uk"
PAGE = BASE + "/statistics/research-datasets"
LEGAL = BASE + "/legal"
LIEN_RE = re.compile(r'href="([^"]*a-millennium-of-macroeconomic-data[^"]*\.xlsx)"', re.I)
XLSX = ROOT / "mesures" / "boe" / "a-millennium-of-macroeconomic-data-for-the-uk.xlsx"
FREEZE = ROOT / "docs" / "phase0" / "p22-boe.json"
PLAFOND_MCP = 200 * 1024
ENTETES = 15  # lignes d'en-tete lues par feuille
ANNEES_MIN = 50  # une colonne utile porte au moins 50 annees numeriques
UA = {"User-Agent": "Mozilla/5.0"}

# Mots des badges de S20 (anglais, tels qu'ils paraissent dans un classeur britannique).
BADGES = {
    "petrole": ("oil", "petroleum", "crude"),
    "gaz": ("natural gas",),
    "charbon": ("coal",),
    "or": ("gold",),
    "argent": ("silver",),
    "platine": ("platinum",),
    "cuivre": ("copper",),
    "aluminium": ("aluminium", "aluminum"),
    "nickel": ("nickel",),
    "zinc": ("zinc",),
    "fer": ("iron ore", "pig iron", "iron"),
    "etain": ("tin",),
    "ble": ("wheat",),
    "mais": ("maize", "corn"),
    "riz": ("rice",),
    "soja": ("soya", "soy"),
    "orge": ("barley",),
    "cafe": ("coffee",),
    "cacao": ("cocoa",),
    "sucre": ("sugar",),
    "coton": ("cotton",),
    "laine": ("wool",),
    "palme": ("palm",),
    "colza": ("rapeseed",),
    "boeuf": ("beef",),
    "porc": ("pork",),
    "volaille": ("poultry",),
}


def _http(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()


def fetch() -> int:
    """Releve le lien du classeur SUR la page, puis le telecharge avec son empreinte."""
    html = _http(PAGE).decode("utf-8", "replace")
    liens = sorted(set(LIEN_RE.findall(html)))
    if len(liens) != 1:
        sys.stdout.write(f"liens du classeur sur la page : {liens} (un seul attendu)\n")
        return 3
    url = BASE + liens[0] if liens[0].startswith("/") else liens[0]
    XLSX.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r, XLSX.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
            h.update(chunk)
    sys.stdout.write(f"{url}\n{XLSX.stat().st_size} octets, sha256 {h.hexdigest()}, le {date.today()}\n")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    args = ap.parse_args()
    if args.fetch:
        return fetch()
    if not XLSX.exists():
        sys.stdout.write("classeur absent : lancer --fetch\n")
        return 3
    sys.stdout.write("mesure : pas encore ecrite\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
