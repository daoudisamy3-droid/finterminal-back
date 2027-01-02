"""R159 (P22-9) : le prix quotidien des contrats Yahoo que le catalogue ne couvre pas : Phase 0.

    python -m scripts.measure_p22_contrats_yahoo --fetch     # Yahoo depuis le pilote (recherche + historiques)
    python -m scripts.measure_p22_contrats_yahoo             # mesure, sans reseau
    python -m scripts.measure_p22_contrats_yahoo --freeze    # ecrit docs/phase0/p22-contrats-yahoo.json

Phase 0 seulement : rien dans `app/`. Yahoo est ferme depuis le cloud : la lecture se
fait depuis le pilote, une fois (`--fetch`, fichiers dans `mesures/contrats-yahoo/`,
gitignore), puis la mesure se rejoue sans reseau. Pas de doublure `proxies` de yfinance
(piege de D304-3) : on appelle le vrai Yahoo, une requete a la fois, une seconde
d'intervalle.

CRITERES (fixes AVANT la premiere lecture, jamais ajustes apres) :

- C1 symbole : pour chacune des douze matieres de `MATIERES`, Yahoo Search (`yf.Search`)
  est interroge avec le nom anglais de la matiere ; un symbole est « trouve » quand la
  recherche le rend en `FUTURE` ou `ALTSYMBOL`. Les symboles candidats sont ceux du
  tableau `MATIERES` (ecrit ici avant la lecture) ; un candidat que la recherche ne
  rend pas est dit « non trouve par la recherche » et mesure quand meme.
- C2 historique : on demande `period="max"`, `interval="1d"`, sans ajustement. Le
  symbole « sert » une serie quand il rend au moins `MIN_LIGNES` (250, un an de
  seances) sur les cinq dernieres annees. Une reponse vide ou d'une ligne est
  « ne sert pas » : c'est une mesure, pas une erreur. Une exception reseau est
  relue deux fois ; si elle persiste on sort en 3 sans rien ecrire.
- C3 premier et dernier cours : dates lues dans la reponse, jamais dans le titre. Le
  dernier cours est « a jour » s'il est a cinq jours ou moins du dernier jour du
  calendrier de reference.
- C4 jours manques sur cinq ans : calendrier de reference = les jours ou au moins 6
  des 9 contrats du catalogue (`REFERENCE`, ceux de `app/config_portfolio.py`) ont une
  ligne, sur les 1 826 jours qui precedent le dernier jour de reference. Un jour de
  reference sans ligne pour le contrat est « manque ». Le compte est rendu tel quel,
  et en pour cent du calendrier.
- C5 nature : `info["shortName"]` et `quoteType` relus. Un symbole en `=F` dont le nom
  porte un mois (« Cocoa May 27 ») est un **futur a echeance enchaine** : la serie
  saute au renouvellement, et on le dit. Un symbole date (`CCK27.NYB`) est UNE
  echeance. On compte et on date les jours de variation d'au moins 10 % (`SAUT`) :
  sans le calendrier des echeances on ne sait pas separer un renouvellement d'un
  vrai mouvement, et on ne le pretend pas. Cours nul, negatif ou absent : compte.
- C6 secours : quand le symbole continu ne « sert » pas (C2), on essaie les
  echeances datees des six prochains mois de cotation (`ECHEANCES`, racine et suffixe
  de bourse ecrits dans `MATIERES`) et on releve combien servent et depuis quand.

VERDICT PAR MATIERE (un seul mot, pour le meilleur symbole) :

- « servable » : C2 vrai, au moins cinq ans de lignes (premier cours a 1 826 jours ou
  plus du dernier), a jour (C3), moins de 5 % de jours manques (C4) ;
- « servable, historique court » : C2 vrai mais moins de cinq ans ;
- « servable, lacunes » : C2 vrai, au moins cinq ans, 5 % de jours manques ou plus, ou
  pas a jour ;
- « contrats dates seulement » : le continu ne sert pas, au moins une echeance datee oui ;
- « absent » : rien ne sert.

Jamais de valeur inventee : un jour sans ligne reste absent. Aucun verdict de cherte.
Sortie 0 si la mesure va au bout, 3 si Yahoo est injoignable ou si un fichier manque.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import warnings
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOSSIER = ROOT / "mesures" / "contrats-yahoo"
META = DOSSIER / "meta.json"
FREEZE = ROOT / "docs" / "phase0" / "p22-contrats-yahoo.json"
MIN_LIGNES = 250
FENETRE_JOURS = 1826
SEUIL_REFERENCE = 6
SEUIL_MANQUES_PCT = 5.0
SEUIL_A_JOUR = 5
SAUT = 0.10
PAUSE = 1.0
REFERENCE = ["CL=F", "BZ=F", "NG=F", "HG=F", "GC=F", "SI=F", "ZW=F", "ZC=F", "PL=F"]
# (nom, requete Yahoo Search, candidats continus, racine des echeances datees, suffixe de bourse)
MATIERES = [
    ("gaz TTF", "TTF gas", ["TTF=F"], "TTF", "NYM"),
    ("palladium", "palladium", ["PA=F"], "PA", "NYM"),
    ("aluminium", "aluminum", ["ALI=F"], "ALI", "CMX"),
    ("soja", "soybeans", ["ZS=F"], "ZS", "CBT"),
    ("riz", "rough rice", ["ZR=F"], "ZR", "CBT"),
    ("sucre", "sugar", ["SB=F"], "SB", "NYB"),
    ("cafe", "coffee", ["KC=F"], "KC", "NYB"),
    ("cacao", "cocoa", ["CC=F"], "CC", "NYB"),
    ("coton", "cotton", ["CT=F"], "CT", "NYB"),
    ("huile de soja", "soybean oil", ["ZL=F"], "ZL", "CBT"),
    ("boeuf", "live cattle", ["LE=F", "GF=F"], "LE", "CME"),
    ("porc", "lean hogs", ["HE=F"], "HE", "CME"),
]
CODES_MOIS = "FGHJKMNQUVXZ"
ECHEANCES = 6


def _echeances(racine: str, suffixe: str, depuis: date) -> list[str]:
    """Les `ECHEANCES` prochains mois de cotation en code Yahoo date (ex. CCK27.NYB)."""
    out = []
    y, m = depuis.year, depuis.month
    for _ in range(ECHEANCES):
        m += 1
        if m > 12:
            m, y = 1, y + 1
        out.append(f"{racine}{CODES_MOIS[m - 1]}{str(y)[2:]}.{suffixe}")
    return out


def _lire(symbole: str):
    """Historique quotidien d'un symbole : (lignes, info). Relit deux fois une exception reseau."""
    import yfinance as yf

    derniere = None
    for tentative in range(3):
        try:
            t = yf.Ticker(symbole)
            h = t.history(period="max", interval="1d", auto_adjust=False)
            lignes = [
                (d.date().isoformat(), None if c != c else float(c), None if v != v else float(v))
                for d, c, v in zip(h.index, h["Close"], h["Volume"])
            ]
            try:
                i = t.info
                info = {"shortName": i.get("shortName"), "quoteType": i.get("quoteType"), "exchange": i.get("exchange")}
            except Exception:
                info = {"shortName": None, "quoteType": None, "exchange": None}
            time.sleep(PAUSE)
            return lignes, info
        except Exception as e:  # reseau : on relit
            derniere = e
            time.sleep(5 * (tentative + 1))
    raise RuntimeError(f"{symbole} : {type(derniere).__name__} apres trois essais")


def _chercher(requete: str) -> list[dict]:
    import yfinance as yf

    derniere = None
    for tentative in range(3):
        try:
            q = yf.Search(requete, max_results=10, news_count=0).quotes
            time.sleep(PAUSE)
            return [
                {"symbole": x.get("symbol"), "type": x.get("quoteType"), "nom": x.get("shortname"), "bourse": x.get("exchDisp")}
                for x in q
                if x.get("quoteType") in ("FUTURE", "ALTSYMBOL") or str(x.get("symbol", "")).endswith("=F")
            ]
        except Exception as e:
            derniere = e
            time.sleep(5 * (tentative + 1))
    raise RuntimeError(f"recherche « {requete} » : {type(derniere).__name__} apres trois essais")


def _ecrire_csv(symbole: str, lignes) -> None:
    with (DOSSIER / f"{symbole.replace('=', '_')}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "close", "volume"])
        for d, c, v in lignes:
            w.writerow([d, "" if c is None else repr(c), "" if v is None else repr(v)])


def _lire_csv(symbole: str):
    p = DOSSIER / f"{symbole.replace('=', '_')}.csv"
    if not p.exists():
        raise FileNotFoundError(p)
    with p.open(encoding="utf-8") as f:
        r = csv.DictReader(f)
        return [(x["date"], float(x["close"]) if x["close"] else None) for x in r]


def fetch() -> int:
    warnings.filterwarnings("ignore")
    DOSSIER.mkdir(parents=True, exist_ok=True)
    meta: dict = {"recupere_le": datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"), "recherches": {}, "infos": {}}
    try:
        aujourdhui = date.today()
        symboles = list(REFERENCE)
        for nom, requete, candidats, racine, suffixe in MATIERES:
            meta["recherches"][nom] = _chercher(requete)
            symboles += candidats
        for s in symboles:
            lignes, info = _lire(s)
            _ecrire_csv(s, lignes)
            meta["infos"][s] = info
            sys.stdout.write(f"{s} : {len(lignes)} lignes\n")
        # secours (C6) : seulement pour les matieres dont le continu ne sert pas
        for nom, _requete, candidats, racine, suffixe in MATIERES:
            recents = [l for l in _lire_csv(candidats[0]) if l[0] >= (aujourdhui - timedelta(days=FENETRE_JOURS)).isoformat()]
            if len(recents) >= MIN_LIGNES:
                continue
            for s in _echeances(racine, suffixe, aujourdhui):
                lignes, info = _lire(s)
                _ecrire_csv(s, lignes)
                meta["infos"][s] = info
                sys.stdout.write(f"{s} (secours) : {len(lignes)} lignes\n")
    except RuntimeError as e:
        sys.stdout.write(f"Yahoo injoignable : {e}\n")
        return 3
    if sum(1 for s in REFERENCE if len(_lire_csv(s)) > 0) < 6:
        sys.stdout.write("le calendrier de reference est vide : Yahoo ne repond pas\n")
        return 3
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def _calendrier() -> tuple[list[str], str]:
    compte: dict[str, int] = {}
    for s in REFERENCE:
        for d, _c in _lire_csv(s):
            compte[d] = compte.get(d, 0) + 1
    jours = sorted(d for d, n in compte.items() if n >= SEUIL_REFERENCE)
    dernier = jours[-1]
    debut = (date.fromisoformat(dernier) - timedelta(days=FENETRE_JOURS)).isoformat()
    return [d for d in jours if d >= debut], dernier


def _mesurer_symbole(symbole: str, calendrier: list[str], dernier_ref: str, info: dict) -> dict:
    lignes = _lire_csv(symbole)
    debut = calendrier[0]
    recents = [(d, c) for d, c in lignes if d >= debut]
    jours = {d for d, _c in recents}
    manques = [d for d in calendrier if d not in jours]
    sert = len(recents) >= MIN_LIGNES
    sauts = []
    prec = None
    for d, c in lignes:
        if c is not None and prec is not None and prec > 0 and d >= debut and abs(c / prec - 1) >= SAUT:
            sauts.append({"date": d, "variation_pct": round((c / prec - 1) * 100, 1)})
        if c is not None:
            prec = c
    premier = lignes[0][0] if lignes else None
    dernier = lignes[-1][0] if lignes else None
    a_jour = bool(dernier) and (date.fromisoformat(dernier_ref) - date.fromisoformat(dernier)).days <= SEUIL_A_JOUR
    nom = (info or {}).get("shortName")
    return {
        "symbole": symbole,
        "nom_yahoo": nom,
        "type_yahoo": (info or {}).get("quoteType"),
        "lignes_total": len(lignes),
        "lignes_5_ans": len(recents),
        "premier_cours": premier,
        "dernier_cours": dernier,
        "a_jour": a_jour,
        "sert": sert,
        "cinq_ans_de_lignes": bool(premier) and (date.fromisoformat(dernier_ref) - date.fromisoformat(premier)).days >= FENETRE_JOURS,
        "jours_reference": len(calendrier),
        "jours_manques": len(manques) if sert else None,
        "jours_manques_pct": round(100 * len(manques) / len(calendrier), 2) if sert else None,
        "cours_nuls_ou_absents": sum(1 for _d, c in lignes if c is None or c <= 0),
        "sauts_10_pct_5_ans": sauts,
        "nature": "contrat date (une echeance)" if "." in symbole else "futur a echeance enchaine (saute au renouvellement)",
    }


def _verdict(m: dict) -> str:
    if not m["sert"]:
        return "ne sert pas"
    if not m["cinq_ans_de_lignes"]:
        return "servable, historique court"
    if m["jours_manques_pct"] >= SEUIL_MANQUES_PCT or not m["a_jour"]:
        return "servable, lacunes"
    return "servable"


def mesurer() -> dict:
    try:
        meta = json.loads(META.read_text(encoding="utf-8"))
        calendrier, dernier_ref = _calendrier()
    except FileNotFoundError as e:
        sys.stdout.write(f"fichier absent : {e} (lancer --fetch depuis le pilote)\n")
        raise SystemExit(3)
    infos = meta["infos"]
    out = {"recupere_le": meta["recupere_le"], "calendrier": {"jours": len(calendrier), "du": calendrier[0], "au": dernier_ref}, "matieres": []}
    for nom, _requete, candidats, racine, suffixe in MATIERES:
        trouves = {r["symbole"]: r for r in meta["recherches"][nom]}
        cand = []
        for s in candidats:
            m = _mesurer_symbole(s, calendrier, dernier_ref, infos.get(s))
            m["trouve_par_la_recherche"] = s in trouves
            m["recherche"] = trouves.get(s)
            m["verdict_symbole"] = _verdict(m)
            cand.append(m)
        dates = []
        for s in _echeances(racine, suffixe, date.fromisoformat(meta["recupere_le"][:10])):
            if (DOSSIER / f"{s.replace('=', '_')}.csv").exists():
                m = _mesurer_symbole(s, calendrier, dernier_ref, infos.get(s))
                dates.append({k: m[k] for k in ("symbole", "nom_yahoo", "lignes_total", "premier_cours", "dernier_cours", "sert")})
        meilleur = next((c for c in cand if c["verdict_symbole"] == "servable"), None) or next(
            (c for c in cand if c["sert"]), None
        )
        if meilleur is not None:
            verdict, symbole = meilleur["verdict_symbole"], meilleur["symbole"]
        elif any(d["sert"] for d in dates):
            verdict, symbole = "contrats dates seulement", None
        else:
            verdict, symbole = "absent", None
        out["matieres"].append({"matiere": nom, "verdict": verdict, "symbole_retenu": symbole, "candidats": cand, "echeances_datees": dates})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args()
    if a.fetch:
        return fetch()
    res = mesurer()
    sys.stdout.write(
        f"calendrier de reference : {res['calendrier']['jours']} jours du {res['calendrier']['du']} au {res['calendrier']['au']}\n"
    )
    for m in res["matieres"]:
        sys.stdout.write(f"{m['matiere']} : {m['verdict']} ({m['symbole_retenu']})\n")
        for c in m["candidats"]:
            sys.stdout.write(
                f"  {c['symbole']} {c['lignes_total']} lignes, {c['premier_cours']} -> {c['dernier_cours']}, "
                f"5 ans {c['lignes_5_ans']}, manques {c['jours_manques']} ({c['jours_manques_pct']} %), "
                f"sauts {len(c['sauts_10_pct_5_ans'])}, trouve {c['trouve_par_la_recherche']}, {c['nom_yahoo']}\n"
            )
        for d in m["echeances_datees"]:
            sys.stdout.write(f"  date {d['symbole']} {d['lignes_total']} lignes, {d['premier_cours']} -> {d['dernier_cours']}\n")
    if a.freeze:
        FREEZE.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        sys.stdout.write("gel ecrit\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
