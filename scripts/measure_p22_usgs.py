"""R156 (P22-6) : l'USGS, production et reserves des metaux : Phase 0 de la source.

    python -m scripts.measure_p22_usgs --fetch     # decouvre le jeu sur ScienceBase, telecharge (une fois)
    python -m scripts.measure_p22_usgs             # mesure, sans reseau
    python -m scripts.measure_p22_usgs --freeze    # ecrit docs/phase0/p22-usgs.json (resultats)

Phase 0 seulement : rien dans `app/`. Le jeu est FIGE par l'USGS (une edition par
an, les « Mineral Commodity Summaries ») : pas de job, un fichier versionne avec sa
date de telechargement et son empreinte SHA-256, comme R155.

CRITERES (fixes AVANT d'ouvrir le moindre fichier du jeu, jamais ajustes apres) :

- C1 adresse : on part de la recherche ScienceBase (`CATALOGUE`, terme
  « Mineral Commodity Summaries data release »), jamais d'une adresse memorisee.
  « joignable » = l'hote repond 200 depuis le pilote ET le jeu porte au moins un
  fichier CSV telechargeable. Sinon « injoignable », avec le code reçu (R108 a lu
  403 sur les donnees historiques : on ne suppose pas que c'est encore vrai).
  Aucun contournement d'un refus.
- C2 licence et date : la phrase de licence ou de droit d'usage portee PAR la
  fiche du jeu (champ `rights` / `disclaimer` / `purpose`), recopiee telle
  quelle ; la date de publication que la fiche se donne elle-meme (pas celle du
  fichier) ; le DOI. « domaine public » = la fiche le dit en toutes lettres ou
  nomme « public domain » / « CC0 » ; sinon « licence non etablie ».
- C3 couverture : pour chacun des metaux de `METAUX` (liste fixee ici, ceux des
  badges de S20), on releve dans le CSV des chiffres MONDIAUX PAR PAYS : le
  nombre de pays avec une PRODUCTION numerique, le nombre avec des RESERVES
  numeriques, les annees que le fichier porte, et le nombre de cases `W`
  (retenu par l'USGS), `NA`, `--` ou vides. Une case `W` ne vaut JAMAIS 0 : elle
  se sert `null` avec sa raison. Un metal « complet » = production ET reserves
  numeriques pour au moins cinq pays ; « production seule » = production sans
  reserves ; « absent » sinon.
- C4 profondeur : une edition du jeu = une ou deux annees de production et UNE
  annee de reserves. On releve les annees que le fichier porte reellement, pas
  celles du titre, et on dit si une SERIE (dix annees ou plus) existe : sinon
  l'USGS ne sert qu'un instantane, et le dire tel quel.
- C5 taille : les lignes des metaux de C3, au format SERVI (JSON compact,
  `separators=(",", ":")`), tiennent sous le plafond MCP de 200 Ko.
- C6 cadence : une edition par an, publiee en janvier ; on releve la date de
  publication de l'edition lue et on dit qu'un `HEAD` par semaine suffit a voir
  une edition neuve.

VERDICT PAR METAL (un seul mot) :

- « servable » : complet (C3) ET fiche de domaine public (C2) ET hote joignable (C1) ;
- « servable, production seule » : idem sans reserves ;
- « ecarte » : C1 injoignable, ou metal absent.

Jamais de valeur inventee pour une case retenue. Les reserves d'or des banques
centrales sont DEJA servies (R149-2, FMI) : non refaites ici.
Sortie 0 si la mesure va au bout, 3 si l'hote ou le fichier est absent.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = "https://www.sciencebase.gov/catalog/items"
ITEM = "https://www.sciencebase.gov/catalog/item/"
FICHIER = "MCS{annee}_Commodities_Data.csv"
DOSSIER = ROOT / "mesures" / "usgs"
META = DOSSIER / "meta.json"
FREEZE = ROOT / "docs" / "phase0" / "p22-usgs.json"
PLAFOND_MCP = 200 * 1024
UA = {"User-Agent": "FinTerminal-research/1.0"}
DELAI = 170  # l'hote met 38 s a repondre au catalogue (mesure du 2027-01-02)
METAUX = {
    "cuivre": "Copper",
    "aluminium": "Aluminum",
    "nickel": "Nickel",
    "zinc": "Zinc",
    "minerai de fer": "Iron Ore",
    "lithium": "Lithium",
    "or": "Gold",
    "argent": "Silver",
}
AGREGATS = re.compile(r"^(world total|other countries|rest of world)", re.I)
MIN_PAYS = 5


def _http(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=DELAI) as r:
        return r.read()


def fetch() -> int:
    """Releve l'edition la plus recente SUR le catalogue, puis telecharge son CSV avec son empreinte."""
    q = urllib.parse.urlencode({"q": "Mineral Commodity Summaries data release", "format": "json", "max": 100, "fields": "title,id"})
    items = json.loads(_http(CATALOGUE + "?" + q)).get("items", [])
    editions = {}
    for it in items:
        m = re.fullmatch(r"Mineral Commodity Summaries (\d{4}) Data Release", it["title"])
        if m:
            editions[int(m.group(1))] = it["id"]
    if not editions:
        sys.stdout.write("aucune edition « Mineral Commodity Summaries AAAA Data Release » dans le catalogue\n")
        return 3
    annee = max(editions)
    fiche = json.loads(_http(ITEM + editions[annee] + "?format=json"))
    fic = [f for f in fiche.get("files", []) if f["name"] == FICHIER.format(annee=annee)]
    if len(fic) != 1:
        sys.stdout.write(f"fichier {FICHIER.format(annee=annee)} : {len(fic)} trouve(s) sur la fiche\n")
        return 3
    DOSSIER.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    cible = DOSSIER / fic[0]["name"]
    with urllib.request.urlopen(urllib.request.Request(fic[0]["url"], headers=UA), timeout=DELAI) as r, cible.open("wb") as o:
        while chunk := r.read(1 << 20):
            o.write(chunk)
            h.update(chunk)
    dates = {d["type"]: d["dateString"] for d in fiche.get("dates", [])}
    doi = next((i["key"] for i in fiche.get("identifiers", []) if i.get("type") == "DOI"), None)
    META.write_text(
        json.dumps(
            {
                "edition": annee,
                "item_id": editions[annee],
                "titre": fiche.get("title"),
                "doi": doi,
                "publication": dates.get("Publication"),
                "periode_couverte": [dates.get("Start"), dates.get("End")],
                "droits": (fiche.get("rights") or "").strip(),
                "fichier": fic[0]["name"],
                "octets": cible.stat().st_size,
                "sha256": h.hexdigest(),
                "telecharge_le": str(date.today()),
                "editions_au_catalogue": sorted(editions),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    sys.stdout.write(f"{fic[0]['name']} {cible.stat().st_size} octets sha256 {h.hexdigest()} le {date.today()}\n")
    return 0


def classe_case(v: str) -> tuple[str, float | None]:
    """Une case de valeur : ('nombre', x), ou la RAISON de son absence. `W` n'est jamais 0."""
    t = (v or "").strip()
    if t == "":
        return "vide", None
    if t.upper() == "W":
        return "W", None
    if t in ("\u2014", "\u2013", "--", "-"):
        return "tiret", None
    if t.upper() in ("NA", "N/A"):
        return "NA", None
    try:
        return "nombre", float(t.replace(",", ""))
    except ValueError:
        return "texte", None


def lire(chemin: Path) -> list[dict]:
    with chemin.open(encoding="cp1252", newline="") as f:
        return list(csv.DictReader(f))


def mesure_metal(rows: list[dict], produit: str) -> dict:
    mondial = [r for r in rows if r["Commodity"] == produit and r["Section"].startswith("World")]
    salient = [r for r in rows if r["Commodity"] == produit and r["Section"].startswith("Salient")]
    groupes: dict[tuple[str, str], dict] = {}
    for r in mondial:
        stat = r["Statistics"]
        if stat not in ("Production", "Reserves"):
            continue
        g = groupes.setdefault(
            (r["Statistics_detail"], stat),
            {"unite": r["Unit"], "annees": defaultdict(lambda: {"pays": 0, "W": 0, "tiret": 0, "NA": 0, "vide": 0, "texte": 0})},
        )
        if AGREGATS.match(r["Country"]):
            continue
        cl, _ = classe_case(r["Value"])
        cible = g["annees"][r["Year"]]
        cible["pays" if cl == "nombre" else cl] += 1
    details = {}
    for (detail, stat), g in sorted(groupes.items()):
        d = details.setdefault(detail, {})
        d[stat.lower()] = {"unite": g["unite"], "annees": {a: dict(c) for a, c in sorted(g["annees"].items())}}
    for d in details.values():
        prod, rese = d.get("production"), d.get("reserves")
        pmax = max((c["pays"] for c in prod["annees"].values()), default=0) if prod else 0
        rmax = max((c["pays"] for c in rese["annees"].values()), default=0) if rese else 0
        d["pays_production_max"], d["pays_reserves_max"] = pmax, rmax
    prix = defaultdict(dict)
    for r in salient:
        if r["Statistics"] == "Price":
            cl, x = classe_case(r["Value"])
            prix[r["Statistics_detail"]][r["Year"]] = x if cl == "nombre" else cl
    annees_prix = sorted({a for s in prix.values() for a in s})
    compact = json.dumps(
        [[r["Country"], r["Statistics"], r["Statistics_detail"], r["Year"], r["Value"]] for r in mondial if r["Statistics"] in ("Production", "Reserves")],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    # Le critere C3 parle du METAL : la production et les reserves portent des libelles de detail
    # differents (« Mine production » / « Reserves »), on ne les apparie donc pas par libelle.
    pmax = max((d["pays_production_max"] for d in details.values()), default=0)
    rmax = max((d["pays_reserves_max"] for d in details.values()), default=0)
    return {
        "produit_usgs": produit,
        "lignes_mondiales": len(mondial),
        "detail": details,
        "prix_us_annuels": {k: v for k, v in sorted(prix.items())},
        "annees_prix": [annees_prix[0], annees_prix[-1]] if annees_prix else None,
        "octets_compacts": len(compact.encode("utf-8")),
        "pays_production_max": pmax,
        "pays_reserves_max": rmax,
        "classe": "complet" if pmax >= MIN_PAYS and rmax >= MIN_PAYS else "production seule" if pmax >= MIN_PAYS else "absent",
    }


def verdict(m: dict, droits: str, joignable: bool) -> str:
    if not joignable or m["classe"] == "absent":
        return "ecarte"
    domaine_public = bool(re.search(r"public domain|CC0", droits, re.I))
    if not domaine_public:
        return "licence non etablie"
    return "servable" if m["classe"] == "complet" else "servable, production seule"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args(argv)
    if a.fetch:
        return fetch()
    if not META.exists():
        sys.stdout.write("jeu absent : lancer --fetch d'abord\n")
        return 3
    meta = json.loads(META.read_text(encoding="utf-8"))
    chemin = DOSSIER / meta["fichier"]
    if not chemin.exists():
        sys.stdout.write("CSV absent : lancer --fetch d'abord\n")
        return 3
    rows = lire(chemin)
    res = {nom: mesure_metal(rows, produit) for nom, produit in METAUX.items()}
    for nom, m in res.items():
        m["verdict"] = verdict(m, meta["droits"], True)
    total = json.dumps(
        [[r["Commodity"], r["Country"], r["Statistics"], r["Year"], r["Value"]] for r in rows if r["Commodity"] in METAUX.values() and r["Section"].startswith("World")],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    sortie = {
        "meta": meta,
        "lignes_du_fichier": len(rows),
        "metaux": res,
        "octets_compacts_huit_metaux": len(total.encode("utf-8")),
        "plafond_mcp": PLAFOND_MCP,
    }
    for nom, m in res.items():
        sys.stdout.write(f"{nom}: {m['verdict']} ({m['classe']}), {m['octets_compacts']} octets, prix {m['annees_prix']}\n")
    sys.stdout.write(f"huit metaux ensemble: {sortie['octets_compacts_huit_metaux']} octets sur {PLAFOND_MCP}\n")
    if a.freeze:
        FREEZE.write_text(json.dumps(sortie, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"ecrit {FREEZE.name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
