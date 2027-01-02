"""R160 (P22-10) : la courbe des echeances, plusieurs contrats cotes par matiere : Phase 0.

    python -m scripts.measure_p22_courbe --fetch     # Yahoo depuis le pilote (un historique par echeance)
    python -m scripts.measure_p22_courbe             # mesure, sans reseau
    python -m scripts.measure_p22_courbe --freeze    # ecrit docs/phase0/p22-courbe-echeances.json

Phase 0 seulement : rien dans `app/`. Yahoo est ferme depuis le cloud : lecture depuis le
pilote (`--fetch`, fichiers dans `mesures/courbe-echeances/`, gitignore), puis la mesure se
rejoue sans reseau. Le vrai Yahoo, une requete a la fois, une seconde d'intervalle (pas de
doublure `proxies`, piege de D304-3).

CRITERES (fixes AVANT la premiere lecture, jamais ajustes apres) :

- C1 echeances sondees : pour chacune des 21 matieres de `MATIERES` (les 9 du catalogue
  + les 12 de R159), les symboles dates `<racine><mois><aa>.<bourse>` de `PASSE` mois
  echus (6) a `FUTUR` mois a venir (24), les douze codes de mois (FGHJKMNQUVXZ). Un mois
  que le contrat ne cote pas (ex. l'or n'a que GJMQVZ) rend une reponse vide : c'est
  « non cote », pas une erreur.
- C2 « cote » : le symbole rend au moins une ligne de cours `Close` non nul. Une reponse
  vide est une mesure. Une exception reseau est relue deux fois, puis sortie 3 sans rien
  ecrire.
- C3 profondeur : par contrat, nombre de lignes, premiere et derniere date. Profondeur
  mediane des contrats a venir cotes.
- C4 « a jour » : dernier cours a cinq jours ou moins du dernier jour servi par
  l'ensemble des contrats (jour de reference = date maximale de toutes les lignes).
- C5 contrats echus : un mois echu dont le symbole ne rend plus rien est « disparu ». Un
  echu qui rend encore ses lignes est « conserve ». On dit le compte des deux : c'est ce
  qui tranche si une courbe passee se reconstruit ou se constitue jour apres jour.
- C6 code par mois : liste des codes de mois qui cotent, pour chaque matiere.

VERDICT PAR MATIERE (un seul mot, sur les contrats A VENIR cotes ET a jour) :

- « courbe longue » : au moins 12 contrats ;
- « courbe » : de 6 a 11 ;
- « courbe courte » : de 3 a 5 ;
- « un ou deux contrats » : 1 ou 2 ;
- « aucune echeance » : aucun.

Jamais de valeur inventee : un mois sans ligne reste absent. Aucun verdict de cherte, aucune
lecture de contango ou de backwardation. Sortie 0 si la mesure va au bout, 3 si Yahoo est
injoignable ou si un fichier manque.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
import warnings
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOSSIER = ROOT / "mesures" / "courbe-echeances"
META = DOSSIER / "meta.json"
FREEZE = ROOT / "docs" / "phase0" / "p22-courbe-echeances.json"
PASSE = 6
FUTUR = 24
SEUIL_A_JOUR = 5
PAUSE = 1.0
CODES_MOIS = "FGHJKMNQUVXZ"
# (matiere, racine, suffixe de bourse) : les 9 du catalogue, puis les 12 de R159
MATIERES = [
    ("petrole WTI", "CL", "NYM"),
    ("petrole Brent", "BZ", "NYM"),
    ("gaz naturel", "NG", "NYM"),
    ("cuivre", "HG", "CMX"),
    ("or", "GC", "CMX"),
    ("argent", "SI", "CMX"),
    ("ble", "ZW", "CBT"),
    ("mais", "ZC", "CBT"),
    ("platine", "PL", "NYM"),
    ("gaz TTF", "TTF", "NYM"),
    ("palladium", "PA", "NYM"),
    ("aluminium", "ALI", "CMX"),
    ("soja", "ZS", "CBT"),
    ("riz", "ZR", "CBT"),
    ("sucre", "SB", "NYB"),
    ("cafe", "KC", "NYB"),
    ("cacao", "CC", "NYB"),
    ("coton", "CT", "NYB"),
    ("huile de soja", "ZL", "CBT"),
    ("boeuf", "LE", "CME"),
    ("porc", "HE", "CME"),
]


def _mois(depuis: date) -> list[tuple[int, int]]:
    """(annee, mois) de `PASSE` mois avant `depuis` a `FUTUR` mois apres, `depuis` compris."""
    base = depuis.year * 12 + depuis.month - 1
    return [divmod(base + k, 12) for k in range(-PASSE, FUTUR + 1)]


def _symbole(racine: str, suffixe: str, annee: int, mois0: int) -> str:
    return f"{racine}{CODES_MOIS[mois0]}{str(annee)[2:]}.{suffixe}"


def _fichier(symbole: str) -> Path:
    return DOSSIER / f"{symbole}.csv"


def _lire(symbole: str) -> list[tuple[str, float | None]]:
    import yfinance as yf

    derniere = None
    for tentative in range(3):
        try:
            h = yf.Ticker(symbole).history(period="max", interval="1d", auto_adjust=False)
            lignes = [(d.date().isoformat(), None if c != c else float(c)) for d, c in zip(h.index, h["Close"])]
            time.sleep(PAUSE)
            return lignes
        except Exception as e:  # reseau : on relit
            derniere = e
            time.sleep(5 * (tentative + 1))
    raise RuntimeError(f"{symbole} : {type(derniere).__name__} apres trois essais")


def fetch() -> int:
    warnings.filterwarnings("ignore")
    DOSSIER.mkdir(parents=True, exist_ok=True)
    aujourdhui = date.today()
    meta = {"recupere_le": datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"), "sondes": 0, "cotes": 0}
    try:
        for nom, racine, suffixe in MATIERES:
            for annee, m0 in _mois(aujourdhui):
                s = _symbole(racine, suffixe, annee, m0)
                if _fichier(s).exists():
                    continue
                lignes = _lire(s)
                with _fichier(s).open("w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    w.writerow(["date", "close"])
                    for d, c in lignes:
                        w.writerow([d, "" if c is None else repr(c)])
                meta["sondes"] += 1
                meta["cotes"] += 1 if lignes else 0
            sys.stdout.write(f"{nom} : fait ({meta['sondes']} sondes, {meta['cotes']} cotes)\n")
            sys.stdout.flush()
    except RuntimeError as e:
        sys.stdout.write(f"Yahoo injoignable : {e}\n")
        return 3
    if meta["cotes"] == 0:
        sys.stdout.write("aucun contrat ne cote : Yahoo ne repond pas\n")
        return 3
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def _relire(symbole: str) -> list[tuple[str, float | None]]:
    p = _fichier(symbole)
    if not p.exists():
        raise FileNotFoundError(p)
    with p.open(encoding="utf-8") as f:
        return [(x["date"], float(x["close"]) if x["close"] else None) for x in csv.DictReader(f)]


def _verdict(n: int) -> str:
    if n >= 12:
        return "courbe longue"
    if n >= 6:
        return "courbe"
    if n >= 3:
        return "courbe courte"
    if n >= 1:
        return "un ou deux contrats"
    return "aucune echeance"


def mesurer() -> dict:
    try:
        meta = json.loads(META.read_text(encoding="utf-8"))
        aujourdhui = date.fromisoformat(meta["recupere_le"][:10])
        toutes = {}
        for _nom, racine, suffixe in MATIERES:
            for annee, m0 in _mois(aujourdhui):
                s = _symbole(racine, suffixe, annee, m0)
                toutes[s] = _relire(s)
    except FileNotFoundError as e:
        sys.stdout.write(f"fichier absent : {e} (lancer --fetch depuis le pilote)\n")
        raise SystemExit(3)
    dernier_ref = max((l[-1][0] for l in toutes.values() if l), default=None)
    if dernier_ref is None:
        sys.stdout.write("aucune ligne : relancer --fetch\n")
        raise SystemExit(3)
    ref = date.fromisoformat(dernier_ref)
    courant = aujourdhui.year * 12 + aujourdhui.month - 1
    out = {"recupere_le": meta["recupere_le"], "jour_de_reference": dernier_ref, "matieres": []}
    for nom, racine, suffixe in MATIERES:
        avenir, echus, codes = [], [], set()
        for annee, m0 in _mois(aujourdhui):
            s = _symbole(racine, suffixe, annee, m0)
            lignes = [l for l in toutes[s] if l[1] is not None and l[1] > 0]
            echu = annee * 12 + m0 < courant
            if not lignes:
                if echu:
                    echus.append({"symbole": s, "etat": "disparu"})
                continue
            fiche = {
                "symbole": s,
                "mois": f"{annee}-{m0 + 1:02d}",
                "lignes": len(lignes),
                "premier_cours": lignes[0][0],
                "dernier_cours": lignes[-1][0],
                "a_jour": (ref - date.fromisoformat(lignes[-1][0])).days <= SEUIL_A_JOUR,
            }
            if echu:
                echus.append({**fiche, "etat": "conserve"})
            else:
                avenir.append(fiche)
                codes.add(CODES_MOIS[m0])
        a_jour = [c for c in avenir if c["a_jour"]]
        out["matieres"].append(
            {
                "matiere": nom,
                "racine": racine,
                "verdict": _verdict(len(a_jour)),
                "contrats_a_venir_cotes": len(avenir),
                "contrats_a_venir_a_jour": len(a_jour),
                "mois_les_plus_lointains": a_jour[-1]["mois"] if a_jour else None,
                "profondeur_mediane_lignes": int(statistics.median(c["lignes"] for c in a_jour)) if a_jour else None,
                "codes_de_mois_qui_cotent": "".join(c for c in CODES_MOIS if c in codes),
                "echus_conserves": sum(1 for e in echus if e["etat"] == "conserve"),
                "echus_disparus": sum(1 for e in echus if e["etat"] == "disparu"),
                "contrats": avenir,
                "echus": echus,
            }
        )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args()
    if a.fetch:
        return fetch()
    res = mesurer()
    sys.stdout.write(f"jour de reference : {res['jour_de_reference']}\n")
    for m in res["matieres"]:
        sys.stdout.write(
            f"{m['matiere']} ({m['racine']}) : {m['verdict']}, {m['contrats_a_venir_a_jour']}/{m['contrats_a_venir_cotes']} a jour, "
            f"jusqu'a {m['mois_les_plus_lointains']}, mediane {m['profondeur_mediane_lignes']} lignes, "
            f"mois {m['codes_de_mois_qui_cotent']}, echus conserves {m['echus_conserves']} / disparus {m['echus_disparus']}\n"
        )
    if a.freeze:
        FREEZE.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        sys.stdout.write("gel ecrit\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
