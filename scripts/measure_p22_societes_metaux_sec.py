"""R173 (P22-19b) : la regle des segments declares, sur TOUS les deposants SEC de l'industrie : Phase 0.

    python -m scripts.measure_p22_societes_metaux_sec --univers <pages MCP...>  # fige l'univers
    python -m scripts.measure_p22_societes_metaux_sec --fetch     # lit la SEC (pilote), reprend un cache
    python -m scripts.measure_p22_societes_metaux_sec             # mesure, sans reseau
    python -m scripts.measure_p22_societes_metaux_sec --freeze    # ecrit docs/phase0/p22-societes-metaux-sec.json

Phase 0 seulement : rien dans `app/`. Suite de R172
(`docs/phase0/p22-societes-metaux.md`), qui n'a juge la regle C3 que sur dix
titres, dont cinq non-mineurs, et n'a compte les deposants SEC que par un
plancher (156 lignes portant un ratio SEC).

Entrees figees :
(1) `docs/phase0/p22-societes-metaux-sec-univers.json` : les lignes de
    `screener(industry="Mining & Metals", country="all", mic=<place>)` pour les
    quatre places americaines que le screener porte dans cette industrie
    (XNYS, XNAS, XASE, OTCM ; BATS y rend 0), lues par pages au MCP
    FinTerminal et recopiees champ par champ ;
(2) `docs/phase0/p22-societes-metaux-sec-segments.json` : pour chaque ligne,
    ce que la SEC rend par le code du job `revenue_segments` (`sec_read` +
    `assemble`), sans ecriture en base.

CRITERES (fixes AVANT toute lecture SEC, jamais ajustes apres) :

- C1 univers : toutes les lignes que le screener sert pour l'industrie sur une
  place americaine. Une ligne cotee ailleurs (Toronto, Sydney, Londres...) n'a
  pas de symbole que la SEC reconnaisse : comptee, nommee « hors places
  americaines », jamais lue. Le total monde (8 451 au 2027-01-02) est relu.
- C2 deposant SEC : une ligne est un deposant si `_annual_filings(symbol)`
  (la regle du job) rend un dernier depot annuel 10-K, 20-F ou 40-F, sans
  amendement. `NotAnSecFiler` = « pas deposant ». Une autre erreur est relue
  deux fois, a 20 s d'ecart ; toujours en erreur = « illisible », nommee avec
  sa cause, jamais comptee « pas deposant ». Deux lignes de meme CIK = UNE
  societe (comptee une fois, ses symboles listes).
- C3 rangement (la regle C3 de R172, inchangee) : une societe est RANGEE sous
  un metal M si le `member_label` d'un membre d'un axe classe `segment` ou
  `produit` par `AXIS_CLASS`, sur le dernier exercice du depot, contient (casse
  ignoree) un mot de `MOTS[M]` (les mots de R172, importes). Plusieurs metaux :
  tous listes, aucun metal principal, ni somme ni part.
- C4 nature, par libelle rangeant (mots fixes ici, casse ignoree, tous ceux
  trouves sont listes) :
    * « redevance » : `royalt`, `stream` ;
    * « sous_produit » : `by-product`, `byproduct`, `by product` ;
    * « production » : `mine`, `mining`, `production`, `concentrate`,
      `smelt`, `refin`, `cathode` ;
    * aucun : « non dit ».
  Un metal dont TOUS les libellés rangeants sont « redevance » est compte a part.
- C5 duree : secondes de lecture par titre (mesurees), total, et plus lent.
- C6 decision pour R174, fixee avant : le graphique « entreprises » d'un badge
  metal se code si AU MOINS 5 societes distinctes (CIK) y sont rangees par un
  libelle qui n'est pas seulement « redevance » ; sinon le badge garde le
  graphique grise avec le compte mesure.
- C7 rien d'invente : aucune societe rangee par son nom, sa description, son
  code SIC ou son industrie. Une societe sans libelle rangeant reste « non
  rangee ».

Sortie 0 si la mesure va au bout, 2 sans `EDGAR_IDENTITY` ni
`SEC_EDGAR_USER_AGENT` (pour `--fetch`), 3 si un gel manque (rien n'est ecrit).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from scripts.measure_p22_societes_metaux import METAUX, _nomme

RACINE = Path(__file__).resolve().parents[1]
GEL_UNIVERS = RACINE / "docs/phase0/p22-societes-metaux-sec-univers.json"
GEL_SEG = RACINE / "docs/phase0/p22-societes-metaux-sec-segments.json"
RESULTATS = RACINE / "docs/phase0/p22-societes-metaux-sec.json"
CACHE = RACINE / "mesures/r173/cache.json"

PLACES = ["XNYS", "XNAS", "XASE", "OTCM"]
CHAMPS = ["symbol", "name", "country", "exchange", "mic", "sic", "ff48", "metrics_source"]

# C4
NATURE: dict[str, list[str]] = {
    "redevance": ["royalt", "stream"],
    "sous_produit": ["by-product", "byproduct", "by product"],
    "production": ["mine", "mining", "production", "concentrate", "smelt", "refin", "cathode"],
}
SEUIL_R174 = 5  # C6
REPRISES = 2  # C2
PAUSE_S = 20


def nature(libelle: str) -> list[str]:
    c = libelle.lower()
    n = [k for k, mots in NATURE.items() if any(w in c for w in mots)]
    return n or ["non_dit"]


def _charger(p: Path) -> dict | None:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _ecrire(p: Path, obj: dict, compact: bool = False) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) if compact else \
        json.dumps(obj, ensure_ascii=False, indent=1)
    p.write_text(txt + "\n", encoding="utf-8")


def _maintenant() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


# --- --univers : les pages du screener, telles que le MCP les a rendues ----------


def figer_univers(pages: list[Path], total_monde: int) -> dict:
    lignes: dict[str, dict] = {}
    totaux: dict[str, int] = {}
    for p in pages:
        corps = json.loads(p.read_text(encoding="utf-8"))["body"]
        for it in corps["items"]:
            totaux.setdefault(it["mic"], 0)
            lignes[it["symbol"]] = {k: it.get(k) for k in CHAMPS}
        # le total servi par place : relu sur la page, pour verifier la completude
        if corps["items"]:
            totaux[f"servi_{corps['items'][0]['mic']}"] = corps["total"]
    par_place = {m: sum(1 for v in lignes.values() if v["mic"] == m) for m in PLACES}
    complet = {m: par_place[m] == totaux.get(f"servi_{m}") for m in PLACES}
    return {
        "lu_le": _maintenant(),
        "origine": "MCP FinTerminal, screener(industry=\"Mining & Metals\", country=\"all\", mic=<place>), par pages",
        "total_monde": total_monde,
        "par_place": par_place,
        "total_servi_par_place": {m: totaux.get(f"servi_{m}") for m in PLACES},
        "complet": complet,
        "BATS": 0,
        "lignes": sorted(lignes.values(), key=lambda v: v["symbol"]),
    }


# --- --fetch : la SEC, par le code du job ----------------------------------------


def lire_un(symbol: str) -> dict:
    from edgar import Company

    from app.services.revenue_segments import assemble
    from scripts.refresh_presented_statements import NotAnSecFiler, _annual_filings
    from scripts.refresh_revenue_segments import sec_read

    derniere_erreur = None
    for essai in range(REPRISES + 1):
        t0 = time.perf_counter()
        try:
            _annual_filings(symbol)
        except NotAnSecFiler:
            return {"deposant": False, "secondes": round(time.perf_counter() - t0, 2)}
        except Exception as exc:  # noqa: BLE001 - relu puis nomme avec sa cause (C2)
            derniere_erreur = f"{type(exc).__name__}: {exc}"[:300]
            if essai < REPRISES:
                time.sleep(PAUSE_S)
            continue
        try:
            cik = str(Company(symbol).cik).zfill(10)
            row = sec_read(symbol)
            a = assemble(row)
        except Exception as exc:  # noqa: BLE001
            derniere_erreur = f"{type(exc).__name__}: {exc}"[:300]
            if essai < REPRISES:
                time.sleep(PAUSE_S)
            continue
        membres: dict[tuple, dict] = {}
        for fy in a["fiscal_years"][:1]:
            for f in fy["facts"]:
                for d in f["dimensions"]:
                    classe = a["axes"].get(d["axis"])
                    if classe in ("segment", "produit"):
                        membres[(d["axis"], d["member"])] = {
                            "axis": d["axis"], "classe": classe, "member": d["member"],
                            "member_label": d["member_label"],
                        }
        return {
            "deposant": True, "cik": cik, "form": row["form"], "filing_date": row["filing_date"],
            "accession_no": row["accession_no"], "covered": a["covered"],
            "exercice": a["fiscal_years"][0]["end"] if a["fiscal_years"] else None,
            "membres": sorted(membres.values(), key=lambda m: (m["axis"], m["member"])),
            "secondes": round(time.perf_counter() - t0, 2),
        }
    # Deposant reconnu mais depot illisible, ou index illisible : nomme, jamais « pas deposant ».
    return {"deposant": None, "illisible": derniere_erreur}


def fetch(univers: dict) -> dict:
    cache = _charger(CACHE) or {}
    symboles = [x["symbol"] for x in univers["lignes"]]
    debut = time.perf_counter()
    for i, s in enumerate(symboles):
        if s in cache and cache[s].get("deposant") is not None:
            continue
        cache[s] = lire_un(s)
        if i % 10 == 0:
            _ecrire(CACHE, cache, compact=True)
            sys.stdout.write(f"{i + 1}/{len(symboles)} {int(time.perf_counter() - debut)} s\n")
            sys.stdout.flush()
    _ecrire(CACHE, cache, compact=True)
    return {"lu_le": _maintenant(), "origine": "SEC EDGAR (edgartools), code du job revenue_segments",
            "titres": {s: cache[s] for s in symboles}}


# --- mesure, sans reseau ---------------------------------------------------------


def mesurer(univers: dict, seg: dict) -> dict:
    lignes = {x["symbol"]: x for x in univers["lignes"]}
    titres = seg["titres"]
    deposants = {s: t for s, t in titres.items() if t.get("deposant")}
    illisibles = {s: t.get("illisible") for s, t in titres.items() if t.get("deposant") is None}
    # C2 : une societe = un CIK
    societes: dict[str, dict] = {}
    for s, t in sorted(deposants.items()):
        e = societes.setdefault(t["cik"], {"cik": t["cik"], "symboles": [], "t": t})
        e["symboles"].append(s)
    rangees = []
    par_metal: dict[str, dict] = {m: {"societes": [], "hors_redevance": []} for m in METAUX}
    for cik, e in sorted(societes.items()):
        t = e["t"]
        metaux: dict[str, list[dict]] = {}
        for m in t.get("membres", []):
            lib = m["member_label"] or ""
            for metal in _nomme(lib):
                metaux.setdefault(metal, []).append({"libelle": lib, "classe": m["classe"], "nature": nature(lib)})
        if not metaux:
            continue
        sym = e["symboles"][0]
        rangees.append({
            "cik": cik, "symboles": e["symboles"], "name": lignes[sym]["name"], "country": lignes[sym]["country"],
            "mic": lignes[sym]["mic"], "form": t["form"], "exercice": t["exercice"],
            "metaux": {k: v for k, v in sorted(metaux.items())},
        })
        for metal, libs in metaux.items():
            par_metal[metal]["societes"].append(sym)
            if any(n != "redevance" for x in libs for n in x["nature"]):
                par_metal[metal]["hors_redevance"].append(sym)
    resume_metal = {}
    for m in METAUX:
        natures: dict[str, int] = {}
        for r in rangees:
            for x in r["metaux"].get(m, []):
                for n in x["nature"]:
                    natures[n] = natures.get(n, 0) + 1
        nh = len(par_metal[m]["hors_redevance"])
        resume_metal[m] = {
            "societes": len(par_metal[m]["societes"]),
            "hors_redevance_seule": nh,
            "libelles_par_nature": natures,
            "symboles": sorted(par_metal[m]["societes"]),
            "C6_R174": "se_code" if nh >= SEUIL_R174 else "grise",
        }
    secs = [t["secondes"] for t in titres.values() if t.get("secondes") is not None]
    secs_dep = [t["secondes"] for t in deposants.values() if t.get("secondes") is not None]
    lent = max(((s, t["secondes"]) for s, t in deposants.items() if t.get("secondes")), key=lambda x: x[1], default=None)
    forms: dict[str, int] = {}
    for e in societes.values():
        forms[e["t"]["form"]] = forms.get(e["t"]["form"], 0) + 1
    avec_membres = sum(1 for e in societes.values() if e["t"].get("membres"))
    return {
        "rangees": rangees,
        "illisibles": illisibles,
        "resume": {
            "C1": {"total_monde": univers["total_monde"], "places_americaines": len(lignes),
                   "par_place": univers["par_place"], "hors_places_americaines": univers["total_monde"] - len(lignes)},
            "C2": {"lignes_deposantes": len(deposants), "societes_cik": len(societes),
                   "pas_deposant": sum(1 for t in titres.values() if t.get("deposant") is False),
                   "illisibles": len(illisibles), "par_formulaire": forms,
                   "deposants_sans_ratio_sec": sum(1 for s in deposants if lignes[s]["metrics_source"] != "sec_xbrl"),
                   "lignes_avec_ratio_sec": sum(1 for x in lignes.values() if x["metrics_source"] == "sec_xbrl"),
                   "societes_avec_membre_segment_ou_produit": avec_membres},
            "C3": {"societes_rangees": len(rangees), "par_metal": resume_metal},
            "C5": {"secondes_total": round(sum(secs), 1), "secondes_deposants": round(sum(secs_dep), 1),
                   "plus_lent": lent},
        },
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--univers", nargs="*")
    ap.add_argument("--total-monde", type=int, default=8451)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args(argv)
    if a.univers:
        u = figer_univers([Path(p) for p in a.univers], a.total_monde)
        _ecrire(GEL_UNIVERS, u)
        sys.stdout.write(json.dumps({k: u[k] for k in ("par_place", "total_servi_par_place", "complet")}) + "\n")
        return 0 if all(u["complet"].values()) else 3
    univers = _charger(GEL_UNIVERS)
    if univers is None:
        sys.stdout.write("gel univers absent\n")
        return 3
    if a.fetch:
        from scripts.refresh_presented_statements import _identity

        identite = _identity()
        if not identite:
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT\n")
            return 2
        from edgar import set_identity

        set_identity(identite)  # jamais imprimee
        _ecrire(GEL_SEG, fetch(univers))
    seg = _charger(GEL_SEG)
    if seg is None:
        sys.stdout.write("gel SEC absent : lancer --fetch depuis le pilote\n")
        return 3
    r = mesurer(univers, seg)
    sys.stdout.write(json.dumps(r["resume"], ensure_ascii=True, indent=1) + "\n")
    if a.freeze:
        _ecrire(RESULTATS, r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
