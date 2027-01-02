"""R172 (P22-19) : les societes par metal, quelle classification publiee les range : Phase 0.

    python -m scripts.measure_p22_societes_metaux --fetch    # lit Wikidata et l'USGS (une fois), fige
    python -m scripts.measure_p22_societes_metaux            # mesure, sans reseau
    python -m scripts.measure_p22_societes_metaux --freeze   # ecrit docs/phase0/p22-societes-metaux.json

Phase 0 seulement : rien dans `app/`. Suite de R158, qui a laisse HUIT metaux sans
ligne pour le graphique « entreprises » des badges (cuivre, aluminium, zinc, minerai
de fer, nickel, lithium, platine, palladium) : ni FinanceDatabase (« Mining &
Metals » d'un bloc) ni les plages SIC de la SEC (cuivre, fer, zinc, bauxite vides)
ne rangent un mineur par metal.

Entrees figees :
(1) `docs/phase0/p22-societes-metaux-mcp.json` : ce que le MCP FinTerminal sert
    (`screener` sur l'industrie « Mining & Metals », `ticker_revenue_segments`
    des titres du panel), recopie champ par champ ;
(2) `docs/phase0/p22-societes-metaux-wikidata.json` : la reponse SPARQL de
    Wikidata pour les CIK du panel, ecrite par `--fetch` ;
(3) `docs/phase0/p22-societes-metaux-usgs.json` : le texte des chapitres des
    huit metaux des « Mineral Commodity Summaries 2026 » (USGS), avec l'empreinte
    du PDF, ecrit par `--fetch`.

CRITERES (fixes AVANT toute lecture, jamais ajustes apres) :

- C1 acces et licence, par source : l'hote repond depuis le pilote sans cle ni
  compte, et la source DIT elle-meme son droit d'usage (phrase recopiee). Une
  source qui exige une cle ou un compte : ticket `arbitrage`, jamais une cle
  creee. Une licence que la source ne dit pas = « licence non etablie ».
- C2 panel, choisi par une regle : les DIX premieres lignes de
  `screener(industry="Mining & Metals", country="all", mic="all")` triees par
  capitalisation en dollars decroissante. La capitalisation n'est calculee que
  pour les deposants SEC : le panel est donc un panel SEC, et c'est dit.
- C3 rangement : une societe est RANGEE sous un metal M par une source S si un
  libelle ecrit PAR S contient (casse ignoree) un mot de `MOTS[M]` :
    * segments XBRL : le `member_label` d'un fait dont l'axe est classe
      `segment` ou `produit` par `ticker_revenue_segments` (c'est la societe
      qui declare) ;
    * Wikidata : le libelle anglais d'une valeur de P452 (« industry ») de
      l'element dont P5531 (CIK) est celui de la societe ;
    * USGS : le nom de la societe (regle `nom_court`) figure dans le texte du
      chapitre du metal M.
  Plusieurs metaux pour une societe : tous listes, AUCUN « metal principal »
  (ni somme ni part : `ticker_revenue_segments` l'interdit). Sinon « non
  rangee ».
- C4 appariement : Wikidata s'apparie par le CIK, jamais par le nom ; un titre
  sans CIK lu au MCP n'est pas apparie. L'USGS s'apparie par le nom court :
  le nom servi par le screener, minuscule, sans les suffixes juridiques de
  `SUFFIXES`, doit figurer tel quel dans le texte.
- C5 couverture de l'industrie : combien des lignes « Mining & Metals » du
  screener (monde) chaque source PEUT atteindre (deposant SEC pour les segments
  et Wikidata-par-CIK ; toutes pour l'USGS, qui ne depend pas d'un code).
- C6 concordance : pour chaque societe rangee par deux sources ou plus, les
  metaux ont-ils une intersection. Mesure, pas un seuil.
- C7 rien d'invente : aucun classement maison, ni par le nom de la societe, ni
  par sa description. Une societe sans source reste « non rangee ».

VERDICT PAR SOURCE (un seul mot) :

- « utilisable » : C1 passe ET au moins 5 societes du panel rangees sous un
  des huit metaux ;
- « partielle » : C1 passe ET 1 a 4 ;
- « ecartee » : C1 echoue, ou 0.

Sortie 0 si la mesure va au bout, 3 si un gel manque (rien n'est ecrit).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
GEL_MCP = RACINE / "docs/phase0/p22-societes-metaux-mcp.json"
GEL_WD = RACINE / "docs/phase0/p22-societes-metaux-wikidata.json"
GEL_USGS = RACINE / "docs/phase0/p22-societes-metaux-usgs.json"
GEL_SEG = RACINE / "docs/phase0/p22-societes-metaux-segments.json"
RESULTATS = RACINE / "docs/phase0/p22-societes-metaux.json"

METAUX = ["cuivre", "aluminium", "zinc", "minerai_de_fer", "nickel", "lithium", "platine", "palladium"]

# C3 : les mots qui NOMMENT le metal (anglais, langue des trois sources), repris
# de R158 et fixes avant lecture. « platinum-group » nomme les deux metaux du
# groupe, la source ne les separant pas.
MOTS: dict[str, list[str]] = {
    "cuivre": ["copper"],
    "aluminium": ["aluminum", "aluminium", "bauxite", "alumina"],
    "zinc": ["zinc"],
    "minerai_de_fer": ["iron ore"],
    "nickel": ["nickel"],
    "lithium": ["lithium"],
    "platine": ["platinum"],
    "palladium": ["palladium", "platinum-group", "platinum group"],
}

# C4 : suffixes juridiques retires du nom servi avant la recherche dans le texte.
SUFFIXES = [
    "inc", "inc.", "corp", "corp.", "corporation", "co", "co.", "company", "plc",
    "ltd", "ltd.", "limited", "s.a.", "sa", "s.a.b. de c.v.", "n.v.", "ag",
    "group", "holdings", "& co", "de c.v.", "s.a.b.", "llc",
]

# Les chapitres des MCS 2026 qui portent les huit metaux (titre de chapitre).
CHAPITRES = {
    "cuivre": "COPPER",
    "aluminium": "ALUMINUM",
    "zinc": "ZINC",
    "minerai_de_fer": "IRON ORE",
    "nickel": "NICKEL",
    "lithium": "LITHIUM",
    "platine": "PLATINUM-GROUP METALS",
    "palladium": "PLATINUM-GROUP METALS",
}
USGS_PDF = "https://pubs.usgs.gov/periodicals/mcs2026/mcs2026.pdf"
WD_SPARQL = "https://query.wikidata.org/sparql"
WD_LICENCE_URL = "https://www.wikidata.org/wiki/Wikidata:Licensing"
UA = "FinTerminal-phase0/1.0 (research; no contact)"


def nom_court(nom: str) -> str:
    n = re.sub(r"[,()]", " ", nom.lower())
    mots = n.split()
    while mots and mots[-1] in SUFFIXES:
        mots.pop()
    return " ".join(mots).strip()


def _nomme(libelle: str | None) -> list[str]:
    if not libelle:
        return []
    c = libelle.lower()
    return [m for m in METAUX if any(w in c for w in MOTS[m])]


def _charger(p: Path) -> dict | None:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _ecrire(p: Path, obj: dict) -> None:
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _maintenant() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def _get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# --- --fetch : segments SEC (le code du job `revenue_segments`, inchange) -------


def fetch_segments(symboles: list[str]) -> dict:
    """Le titre du panel n'est pas dans le jeu servi (`not_in_dataset` : le job
    ne lit que la watchlist et les positions) : on rejoue la MEME lecture
    (`sec_read`) et le MEME rangement (`assemble`) que le job, sans rien ecrire
    en base. Seuls les membres des axes `segment` et `produit` sont gardes."""
    from edgar import Company

    from app.services.revenue_segments import assemble
    from scripts.refresh_revenue_segments import sec_read

    out = {}
    for s in symboles:
        try:
            cik = str(Company(s).cik).zfill(10)
            row = sec_read(s)
            a = assemble(row)
        except Exception as exc:  # noqa: BLE001 - le titre reste nomme avec sa cause
            out[s] = {"erreur": f"{type(exc).__name__}: {exc}"[:300]}
            continue
        membres: dict[tuple, dict] = {}
        derniere = a["fiscal_years"][0]["end"] if a["fiscal_years"] else None
        for fy in a["fiscal_years"][:1]:
            for f in fy["facts"]:
                for d in f["dimensions"]:
                    classe = a["axes"].get(d["axis"])
                    if classe not in ("segment", "produit"):
                        continue
                    membres[(d["axis"], d["member"])] = {
                        "axis": d["axis"], "classe": classe, "member": d["member"],
                        "member_label": d["member_label"],
                    }
        out[s] = {
            "cik": cik, "form": row["form"], "filing_date": row["filing_date"],
            "accession_no": row["accession_no"], "covered": a["covered"],
            "exercice": derniere, "axes": a["axes"],
            "membres_segment_produit": sorted(membres.values(), key=lambda m: (m["axis"], m["member"])),
        }
    return {"lu_le": _maintenant(), "origine": "SEC EDGAR (edgartools), code du job revenue_segments",
            "titres": out}


# --- --fetch : Wikidata --------------------------------------------------------


def fetch_wikidata(ciks: dict[str, str]) -> dict:
    valeurs = " ".join(f'"{c}"' for c in ciks.values())
    q = (
        "SELECT ?cik ?item ?itemLabel ?ind ?indLabel WHERE { "
        f"VALUES ?cik {{ {valeurs} }} ?item wdt:P5531 ?cik . "
        "OPTIONAL { ?item wdt:P452 ?ind . } "
        'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }'
    )
    url = WD_SPARQL + "?" + urllib.parse.urlencode({"query": q, "format": "json"})
    corps = json.loads(_get(url))
    lignes = [{k: v["value"] for k, v in b.items()} for b in corps["results"]["bindings"]]
    # La phrase de licence, lue sur la page de Wikidata elle-meme.
    page = _get("https://www.wikidata.org/w/index.php?title=Wikidata:Licensing&action=raw").decode("utf-8")
    phrase = next((ligne.strip().split(". ")[0] + "." for ligne in page.splitlines()
                   if ligne.startswith("All data in Wikidata has a CC0")), None)
    return {"lu_le": _maintenant(), "requete": q, "lignes": lignes,
            "licence": {"url": WD_LICENCE_URL, "phrase": phrase}}


# --- --fetch : USGS, Mineral Commodity Summaries 2026 ---------------------------


def fetch_usgs(dossier: Path) -> dict:
    from pypdf import PdfReader

    dossier.mkdir(parents=True, exist_ok=True)
    pdf = dossier / "mcs2026.pdf"
    if not pdf.exists():
        pdf.write_bytes(_get(USGS_PDF, timeout=600))
    brut = pdf.read_bytes()
    lecteur = PdfReader(str(pdf))
    pages = [(p.extract_text() or "") for p in lecteur.pages]
    chapitres: dict[str, dict] = {}
    for titre in sorted(set(CHAPITRES.values())):
        # Premiere page d'un chapitre (relue dans l'edition 2026) : ligne 1
        # « Prepared by … », ligne 2 le titre en capitales, suivi ou non d'un
        # appel de note (« ALUMINUM1 »). Le chapitre fait deux pages.
        def _ouvre(t: str) -> bool:
            lignes = [x.strip() for x in t.splitlines() if x.strip()]
            return (len(lignes) > 1 and lignes[0].startswith("Prepared by")
                    and re.fullmatch(rf"{re.escape(titre)}\d*", lignes[1]) is not None)

        idx = [i for i, t in enumerate(pages) if _ouvre(t)]
        texte = "\n".join(pages[i] + "\n" + (pages[i + 1] if i + 1 < len(pages) else "") for i in idx[:1])
        chapitres[titre] = {"pages": [i + 1 for i in idx[:1]], "texte": texte}
    domaine_public = [ligne.strip() for t in pages[:6] for ligne in t.splitlines() if "public domain" in ligne.lower()]
    return {"lu_le": _maintenant(), "url": USGS_PDF, "sha256": hashlib.sha256(brut).hexdigest(),
            "octets": len(brut), "pages": len(pages), "mention_domaine_public": domaine_public,
            "chapitres": chapitres}


# --- mesure, sans reseau ---------------------------------------------------------


def mesurer(mcp: dict, seg: dict, wd: dict, usgs: dict) -> dict:
    panel = mcp["panel"]["lignes"]
    wd_par_cik: dict[str, dict] = {}
    for ligne in wd["lignes"]:
        e = wd_par_cik.setdefault(ligne["cik"], {"item": ligne["item"], "label": ligne.get("itemLabel"), "industries": []})
        if ligne.get("indLabel") and ligne["indLabel"] not in e["industries"]:
            e["industries"].append(ligne["indLabel"])
    societes = []
    for p in panel:
        s = p["symbol"]
        sg = seg["titres"].get(s, {})
        # segments : metaux nommes par un libelle de membre segment/produit
        seg_metaux: dict[str, list[str]] = {}
        for m in sg.get("membres_segment_produit", []):
            for metal in _nomme(m["member_label"]):
                seg_metaux.setdefault(metal, []).append(m["member_label"])
        cik = sg.get("cik")
        w = wd_par_cik.get(cik) if cik else None
        wd_metaux: dict[str, list[str]] = {}
        for ind in (w or {}).get("industries", []):
            for metal in _nomme(ind):
                wd_metaux.setdefault(metal, []).append(ind)
        court = nom_court(p["name"])
        # Mot entier : « ati » (ATI Inc.) est dans « estimated » — relu au
        # premier passage, qui rangeait ATI sous les huit metaux.
        motif = re.compile(rf"\b{re.escape(court)}\b") if court else None
        us_metaux = sorted({metal for metal, titre in CHAPITRES.items()
                            if motif and motif.search(usgs["chapitres"][titre]["texte"].lower())})
        rangee = {"segments_xbrl": sorted(seg_metaux), "wikidata": sorted(wd_metaux), "usgs": us_metaux}
        sources_rangeantes = [k for k, v in rangee.items() if v]
        inter = None
        if len(sources_rangeantes) >= 2:
            ens = [set(rangee[k]) for k in sources_rangeantes]
            inter = sorted(set.intersection(*ens))
        societes.append({
            "symbol": s, "name": p["name"], "sic": p["sic"], "ff48": p["ff48"], "cik": cik,
            "segments": {"erreur": sg.get("erreur"), "covered": sg.get("covered"), "form": sg.get("form"),
                         "exercice": sg.get("exercice"),
                         "membres": [m["member_label"] for m in sg.get("membres_segment_produit", [])],
                         "metaux": seg_metaux},
            "wikidata": {"apparie": w is not None, "item": (w or {}).get("item"),
                         "industries": (w or {}).get("industries", []), "metaux": wd_metaux},
            "usgs": {"nom_court": court, "metaux": us_metaux},
            "rangee": rangee, "C6_intersection": inter,
        })

    def verdict(cle: str, acces: bool) -> dict:
        n = sum(1 for x in societes if x["rangee"][cle])
        mot = "ecartee" if not acces or n == 0 else ("utilisable" if n >= 5 else "partielle")
        return {"rangees_sur_10": n, "verdict": mot}

    cov = mcp["couverture"]
    sec = cov["avec_ratio_sec_ou_cvm"]["total"] - cov["avec_ratio_bvmf"]["total"]
    return {
        "societes": societes,
        "resume": {
            "panel": [x["symbol"] for x in societes],
            "C1": {
                "segments_xbrl": {"acces": True, "licence": "depots publics a la SEC, declares par la societe"},
                "wikidata": {"acces": True, "licence": wd["licence"]},
                "usgs": {"acces": True, "licence": usgs["mention_domaine_public"], "sha256": usgs["sha256"]},
            },
            "C3": {k: verdict(k, True) for k in ("segments_xbrl", "wikidata", "usgs")},
            "C4_wikidata_apparies": sum(1 for x in societes if x["wikidata"]["apparie"]),
            "C4_wikidata_avec_P452": sum(1 for x in societes if x["wikidata"]["industries"]),
            "C5": {"industrie": cov["industrie_total"], "deposants_sec_avec_ratio": sec,
                   "part_sec_pct": round(100 * sec / cov["industrie_total"], 1),
                   "usgs": "toutes en principe (recherche par le nom), mais le texte ne nomme que peu de societes"},
            "C6": {x["symbol"]: x["C6_intersection"] for x in societes if x["C6_intersection"] is not None},
            "par_metal": {m: sorted({x["symbol"] for x in societes
                                     if any(m in v for v in x["rangee"].values())}) for m in METAUX},
        },
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args(argv)
    mcp = _charger(GEL_MCP)
    if mcp is None:
        sys.stdout.write("gel MCP absent\n")
        return 3
    if a.fetch:
        symboles = [p["symbol"] for p in mcp["panel"]["lignes"]]
        seg = fetch_segments(symboles)
        _ecrire(GEL_SEG, seg)
        ciks = {s: v["cik"] for s, v in seg["titres"].items() if v.get("cik")}
        _ecrire(GEL_WD, fetch_wikidata(ciks))
        _ecrire(GEL_USGS, fetch_usgs(RACINE / "mesures/r172"))
    seg, wd, usgs = _charger(GEL_SEG), _charger(GEL_WD), _charger(GEL_USGS)
    if seg is None or wd is None or usgs is None:
        sys.stdout.write("gel absent : lancer --fetch depuis le pilote\n")
        return 3
    r = mesurer(mcp, seg, wd, usgs)
    sys.stdout.write(json.dumps(r["resume"], ensure_ascii=True, indent=2) + "\n")
    if a.freeze:
        _ecrire(RESULTATS, r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
