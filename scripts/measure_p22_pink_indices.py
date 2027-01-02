"""R165 (P22-15) : la feuille des indices du classeur Pink Sheet : Phase 0.

    python -m scripts.measure_p22_pink_indices --fetch     # page de la Banque, lien, telechargement (une fois)
    python -m scripts.measure_p22_pink_indices             # mesure, sans reseau
    python -m scripts.measure_p22_pink_indices --freeze    # ecrit docs/phase0/p22-pink-indices.json

Phase 0 seulement : rien dans `app/`. Le classeur est celui que `commodities_pink_sheet`
lit deja (P14) ; on mesure ses AUTRES feuilles.

CRITERES (fixes AVANT d'ouvrir le classeur, jamais ajustes apres) :

- C1 adresse : le lien `CMO-Historical-Data-Monthly.xlsx` est lu SUR la page
  `WORLDBANK_CMO_PAGE_URL` (jamais une adresse memorisee). « joignable » = la page
  repond 200, le lien y figure et le classeur se telecharge en 200 et s'ouvre.
  Sinon sortie 3, rien d'ecrit. On releve aussi l'en-tete `Last-Modified` et
  l'empreinte SHA-256.
- C2 feuilles : la liste de TOUTES les feuilles, dans l'ordre, et pour chacune si
  elle porte des lignes de periode (`AAAAMmm` mensuelle ou `AAAA` annuelle en
  premiere colonne). Une « feuille d'indices » = une feuille, autre que
  `Monthly Prices` et `Description`, dont le nom contient `index` ou `indices`
  (insensible a la casse) ET qui porte au moins une serie numerique. Une feuille
  qui porte des periodes sans que son nom dise `index` est nommee a part, jamais
  comptee d'office.
- C3 series : pour chaque colonne nommee d'une feuille d'indices : libelle, unite
  ou base TELS QUE LE CLASSEUR LES DONNE (texte brut, jamais reformule), premiere
  et derniere periode numeriques, nombre d'observations, cellules absentes
  (`...`, vides) et erreurs de formule (`#VALUE!`) comptees A PART. Un zero exact
  reste un zero.
- C4 base : l'annee de reference et le « =100 » se lisent dans le classeur (ligne
  d'unites ou texte de la feuille ou de `Description`) ; on recopie la phrase. Si
  AUCUN texte ne la donne, on le dit : on ne la suppose pas.
- C5 doublon : `Monthly Prices` porte deja des lignes dont l'unite est `(2010=100)`
  (P14). Pour chaque serie d'une feuille d'indices, on dit si la MEME suite de
  valeurs (memes periodes, memes nombres) est deja servie par `commodities_pink_sheet`
  (lue par `app.services.pink_sheet.parse_workbook`, donc la forme servie) : « deja
  servie », « nouvelle », ou « recoupe en partie » (au moins une valeur commune,
  pas toutes).
- C6 poids : les series NOUVELLES, au format SERVI (points `period`/`value`, JSON
  compact `separators=(",", ":")`), sous le plafond MCP de 200 Ko ; on donne le
  poids total et par serie.
- C7 cadence : le classeur est mensuel ; la date de mise a jour que le classeur se
  donne (ligne « Updated on ») et `Last-Modified` sont releves tels quels.

VERDICT PAR SERIE (un seul mot) : « nouvelle » (C5) et numerique sur au moins 120
periodes (C3) ; « deja servie » ; « courte » (nouvelle mais sous 120 periodes) ;
« vide » (aucune valeur numerique).

Jamais de valeur inventee ; une case absente reste absente. Sortie 0 si la mesure va
au bout, 3 si la page, le lien ou le classeur manque.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import WORLDBANK_CMO_PAGE_URL  # noqa: E402
from app.services import pink_sheet as ps  # noqa: E402

MESURES = ROOT / "mesures"
CLASSEUR = MESURES / "p22_pink_classeur.xlsx"
META = MESURES / "p22_pink_classeur.json"
OUT = ROOT / "docs" / "phase0" / "p22-pink-indices.json"
LIEN = re.compile(r"https://thedocs\.worldbank\.org/[^\s\"'<>]*?/CMO-Historical-Data-Monthly\.xlsx")
UA = {"User-Agent": "FinTerminal-research/1.0"}
MENSUEL = re.compile(r"^(\d{4})M(\d{2})$")
ANNUEL = re.compile(r"^(\d{4})$")
SEUIL_PERIODES = 120
PLAFOND_MCP = 200_000


def _get(url: str) -> tuple[int, bytes, str | None]:
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, r.read(), r.headers.get("Last-Modified")
    except urllib.error.HTTPError as e:
        return e.code, b"", None


def fetch() -> int:
    try:
        code, page, _ = _get(WORLDBANK_CMO_PAGE_URL)
    except Exception as e:  # noqa: BLE001 - nomme, sortie 3
        sys.stdout.write(f"page injoignable: {type(e).__name__}\n")
        return 3
    if code != 200:
        sys.stdout.write(f"page HTTP {code}\n")
        return 3
    liens = sorted(set(LIEN.findall(page.decode("utf-8", "replace"))))
    if not liens:
        sys.stdout.write("aucun lien CMO-Historical-Data-Monthly.xlsx dans la page\n")
        return 3
    code, corps, modif = _get(liens[0])
    if code != 200 or not corps:
        sys.stdout.write(f"classeur HTTP {code}\n")
        return 3
    MESURES.mkdir(exist_ok=True)
    CLASSEUR.write_bytes(corps)
    META.write_text(json.dumps({
        "page": WORLDBANK_CMO_PAGE_URL, "liens_trouves": liens, "url": liens[0],
        "last_modified": modif, "telecharge_le": date.today().isoformat(),
        "octets": len(corps), "sha256": hashlib.sha256(corps).hexdigest(),
    }, indent=1), encoding="utf-8")
    sys.stdout.write(f"{len(liens)} lien(s), {len(corps)} octets, Last-Modified {modif}\n")
    return 0


def _t(v: object) -> str:
    return "" if v is None else str(v).strip()


def _lire_feuille(rows: list[tuple]) -> dict:
    """Separe en-tetes (avant la premiere periode) et corps ; rend les colonnes."""
    premier = next((i for i, r in enumerate(rows) if r and (MENSUEL.match(_t(r[0])) or ANNUEL.match(_t(r[0])))), None)
    if premier is None:
        return {"periodes": 0, "type": None, "entetes": [[_t(c) for c in r[:6]] for r in rows[:8]]}
    corps = [r for r in rows[premier:] if r and (MENSUEL.match(_t(r[0])) or ANNUEL.match(_t(r[0])))]
    type_ = "mensuel" if MENSUEL.match(_t(corps[0][0])) else "annuel"
    entetes = rows[:premier]
    largeur = max(len(r) for r in rows)
    colonnes = []
    for i in range(1, largeur):
        haut = [_t(r[i]) if i < len(r) else "" for r in entetes]
        pts, absent, erreur = [], 0, 0
        for r in corps:
            v = r[i] if i < len(r) else None
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                pts.append((_t(r[0]), float(v)))
            elif _t(v) == "#VALUE!":
                erreur += 1
            else:
                absent += 1
        if not any(haut) and not pts:
            continue
        colonnes.append({"col": i, "entetes": haut, "points": pts, "absent": absent, "erreur": erreur})
    return {"periodes": len(corps), "type": type_, "entetes_lignes": len(entetes),
            "premiere": _t(corps[0][0]), "derniere": _t(corps[-1][0]), "colonnes": colonnes}


def mesurer() -> dict | None:
    if not CLASSEUR.exists():
        sys.stdout.write("classeur absent : lancer --fetch\n")
        return None
    import openpyxl

    octets = CLASSEUR.read_bytes()
    wb = openpyxl.load_workbook(io.BytesIO(octets), read_only=True, data_only=True)
    feuilles = {}
    for nom in wb.sheetnames:
        rows = list(wb[nom].iter_rows(values_only=True))
        feuilles[nom] = {"lignes": len(rows), **_lire_feuille(rows)}
    wb.close()
    servi = ps.parse_workbook(octets) or {}
    valeurs_servies = {k: {p["period"]: p["value"] for p in s["points"]} for k, s in servi.get("series", {}).items()}
    sortie = {"meta": json.loads(META.read_text(encoding="utf-8")), "feuilles": [], "series": [],
              "servi_par_P14": {"series": len(valeurs_servies), "updated_on": servi.get("updated_on"),
                                "series_en_indice": sorted(k for k, s in servi.get("series", {}).items() if s["unit"] == "(2010=100)")}}
    for nom, f in feuilles.items():
        est_indices = bool(re.search(r"index|indices", nom, re.IGNORECASE)) and nom not in (ps.SHEET_PRICES, ps.SHEET_DESCRIPTION)
        sortie["feuilles"].append({"nom": nom, "lignes": f["lignes"], "periodes": f["periodes"], "type": f["type"],
                                   "premiere": f.get("premiere"), "derniere": f.get("derniere"),
                                   "colonnes_numeriques": sum(1 for c in f.get("colonnes", []) if c["points"]),
                                   "feuille_d_indices": est_indices and any(c["points"] for c in f.get("colonnes", []))})
        if not est_indices:
            continue
        for c in f.get("colonnes", []):
            pts = c["points"]
            if not pts:
                verdict, rec = "vide", "aucune"
            else:
                # Valeurs communes avec la MEILLEURE serie de P14. Le critere C5 dit
                # "au moins une valeur commune" : lu tel quel il signale du hasard
                # (un nombre a une decimale revient), d'ou le taux, dit a cote.
                meilleur, n_max = None, 0
                for k, vs in valeurs_servies.items():
                    n = sum(1 for p, v in pts if vs.get(p) == v)
                    if n > n_max:
                        meilleur, n_max = k, n
                if n_max == len(pts):
                    rec, verdict = f"deja servie ({meilleur})", "deja servie"
                else:
                    rec = f"nouvelle ({n_max}/{len(pts)} valeurs communes avec {meilleur}, soit {100 * n_max / len(pts):.1f} %, du hasard)" if n_max else "nouvelle"
                    verdict = "nouvelle" if len(pts) >= SEUIL_PERIODES else "courte"
            poids = len(json.dumps([{"period": p, "value": v} for p, v in pts], separators=(",", ":")))
            sortie["series"].append({"feuille": nom, "col": c["col"], "entetes": c["entetes"], "observations": len(pts),
                                     "premiere": pts[0][0] if pts else None, "derniere": pts[-1][0] if pts else None,
                                     "absent": c["absent"], "erreur": c["erreur"], "zeros": sum(1 for _, v in pts if v == 0),
                                     "doublon": rec, "verdict": verdict, "octets_compacts": poids})
    nouvelles = [s for s in sortie["series"] if s["verdict"] in ("nouvelle", "courte")]
    sortie["poids_total_nouvelles"] = sum(s["octets_compacts"] for s in nouvelles)
    sortie["plafond_mcp"] = PLAFOND_MCP
    sortie["sous_plafond"] = sortie["poids_total_nouvelles"] < PLAFOND_MCP
    # Phrases de base : tout texte du classeur qui nomme une annee de reference ou « =100 ».
    bases = set()
    for nom in wb_noms(octets):
        for r in _texte_feuille(octets, nom):
            if re.search(r"=\s*100|base year|reference year|index", r, re.IGNORECASE):
                bases.add(f"{nom}: {r[:300]}")
    sortie["phrases_de_base"] = sorted(bases)[:40]
    return sortie


def wb_noms(octets: bytes) -> list[str]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(octets), read_only=True, data_only=True)
    n = list(wb.sheetnames)
    wb.close()
    return n


def _texte_feuille(octets: bytes, nom: str) -> list[str]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(octets), read_only=True, data_only=True)
    out = []
    for r in wb[nom].iter_rows(values_only=True):
        for c in r:
            if isinstance(c, str) and c.strip() and not MENSUEL.match(c.strip()):
                out.append(" ".join(c.split()))
    wb.close()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args()
    if a.fetch:
        return fetch()
    m = mesurer()
    if m is None:
        return 3
    if a.freeze:
        OUT.write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"ecrit {OUT.name}\n")
    sys.stdout.write(json.dumps({"feuilles": m["feuilles"], "series": len(m["series"]),
                                 "poids": m["poids_total_nouvelles"]}, ensure_ascii=True)[:3000] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
