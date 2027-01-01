"""R149-5c / P25-5c — réserves prouvées de pétrole et de gaz des États : une source libre ?

    python -m scripts.measure_r149_5c_petrole_gaz

R149 (`etats-budget-dette.md`) et R149-5b (`etats-charbon-eia.md`) n'ont trouvé
aucune source libre sans compte : le fichier complet de l'EIA ne porte que le
charbon, l'API de l'EIA exige une clé, `asb.opec.org` et l'Energy Institute
répondent 403 (relevé du 2027-01-01 à 18:55 UTC). Reste à mesurer la seule
source joignable : le CIA World Factbook, dans sa copie JSON du dépôt
`factbook/factbook.json` (un fichier par pays, champs « crude oil estimated
reserves » et « proven reserves » du gaz, chacun portant l'année de son
estimation dans le texte). PHASE 0 : rien n'est servi, rien n'est écrit dans
`app/`.

Critères fixés d'avance (poussés avec ce script, avant la mesure) :

- C1 licence : le dépôt dit que ses fichiers sont dans le domaine public
  (phrase du README recopiée, `LICENSE.md` = CC0) ; la phrase est recopiée dans
  le gel avec l'URL. Illisible : C1 « non lu », la source ne se code pas ;
- C2 couverture : au moins 30 pays du panel de R149 sur 40 avec une valeur
  NUMÉRIQUE, pour le pétrole ET pour le gaz, comptés séparément. Un pays dont
  le nom ne se rapproche d'aucune fiche est compté « non apparié », jamais
  rempli par un voisin ;
- C3 forme : le texte se lit par une règle écrite d'avance (nombre, échelle
  `million` / `billion` / `trillion`, unité `barrels` ou `cubic meters`). Une
  unité ou une échelle hors de cette règle = « illisible », comptée à part,
  jamais devinée. Attendu : une seule unité par famille ;
- C4 âge : chaque valeur porte une année entre parenthèses (`(2021 est.)`).
  Au moins 30 pays avec une année lisible ; la répartition des années est
  écrite, et la médiane. Une valeur sans année est « âge inconnu » ;
- C5 zéro et absence : un `0` publié, une valeur `NA`/absente et un champ
  manquant sont comptés séparément ; aucun n'est remplacé par une valeur ;
- C6 fraîcheur de la copie : date du dernier commit qui touche un fichier de
  pays (le dépôt se met à jour chaque semaine) ; plus de 60 jours = signalé ;
- C7 réseau : chaque fichier arrive en 200 par httpx, moins de 1 Mo. Un refus
  ou un fichier manquant fait sortir en 3, rien n'est écrit.

Verdicts possibles, écrits avant la mesure : « utilisable » (C1, C2 pour les
deux familles, C3 et C4 remplis) ; « utilisable pour l'une seule » ; « à
arbitrer » (un critère manque : ticket `arbitrage`, avec le prix de la clé
EIA). Aucun recoupement par une seconde source n'est annoncé : aucune autre
source libre n'est joignable, et un chiffre de mémoire n'en est pas une.

Gel : `docs/phase0/etats-petrole-gaz.json`. Codes de sortie : 0 écrit ;
3 la source n'a pas répondu, rien n'est écrit.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

RACINE = Path(__file__).resolve().parents[1]
GEL = RACINE / "docs" / "phase0" / "etats-petrole-gaz.json"
PANEL_GEL = RACINE / "docs" / "phase0" / "etats-budget-dette.json"
AGENT = "FinTerminal/1.0 (measurement probe)"
RAW = "https://raw.githubusercontent.com/factbook/factbook.json/master/"
API = "https://api.github.com/repos/factbook/factbook.json"
README = RAW + "README.md"
LICENSE = RAW + "LICENSE.md"
PLAFOND = 1024 * 1024
SEUIL_PAYS = 30
FRAICHEUR_JOURS = 60

# Nom du panel (Banque mondiale) -> nom de la fiche du Factbook. Seuls les noms
# qui diffèrent sont écrits ; l'appariement se vérifie sur le nom publié.
ALIAS = {
    "Russian Federation": "Russia",
    "Korea, Rep.": "South Korea",
    "Turkiye": "Turkey",
    "Viet Nam": "Vietnam",
    "Iran, Islamic Rep.": "Iran",
    "United States": "United States",
}

ECHELLES = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
# `258.6 billion barrels (2021 est.)` ; `9.423 trillion cubic meters (2021 est.)` ;
# `0 bbl` ; `4,400 bbl`. Tout ce qui n'entre pas ici est « illisible ».
TEXTE = re.compile(
    r"^\s*(?P<n>[0-9][0-9,]*\.?[0-9]*)\s*(?P<e>thousand|million|billion|trillion)?\s*"
    r"(?P<u>barrels|bbl|cubic meters|cu m)\s*(?:\((?P<a>[^)]*)\))?\s*$",
    re.IGNORECASE,
)
ANNEE = re.compile(r"(19|20)[0-9]{2}")
CHAMPS = {
    "petrole": ("Petroleum", "crude oil estimated reserves", ("barrels", "bbl")),
    "gaz": ("Natural gas", "proven reserves", ("cubic meters", "cu m")),
}


def _panel() -> list[dict[str, str]]:
    gel = json.loads(PANEL_GEL.read_text(encoding="utf-8"))
    return [{"iso3": p["iso3"], "nom": p["nom"]} for p in gel["panel"]["pays"]]


def lire_texte(texte: str | None, unites: tuple[str, ...]) -> dict[str, Any]:
    """Une valeur publiée, selon la règle écrite d'avance."""
    if texte is None:
        return {"etat": "champ_absent"}
    brut = texte.strip()
    if brut.upper() in {"NA", "N/A", ""}:
        return {"etat": "na", "texte": brut}
    m = TEXTE.match(brut)
    if not m or m.group("u").lower() not in unites:
        return {"etat": "illisible", "texte": brut}
    valeur = float(m.group("n").replace(",", "")) * ECHELLES.get((m.group("e") or "").lower(), 1.0)
    a = ANNEE.search(m.group("a") or "")
    return {
        "etat": "zero" if valeur == 0 else "valeur",
        "valeur": valeur,
        "annee": int(a.group(0)) if a else None,
        "texte": brut,
    }


def noms_fiche(d: dict[str, Any]) -> list[str]:
    """Les noms que la fiche se donne (forme courte, puis forme longue)."""
    noms = []
    for cle in ("conventional short form", "conventional long form"):
        try:
            t = d["Government"]["Country name"][cle]["text"]
        except (KeyError, TypeError):
            continue
        if t and t.lower() != "none":
            noms.append(t)
    return noms


def main() -> int:
    panel = _panel()
    lu_le = datetime.now(timezone.utc)
    try:
        with httpx.Client(headers={"User-Agent": AGENT}, timeout=60.0, follow_redirects=True) as c:
            arbre = c.get(f"{API}/git/trees/master?recursive=1")
            if arbre.status_code != 200:
                sys.stdout.write(f"arbre refuse : HTTP {arbre.status_code}\n")
                return 3
            chemins = [
                t["path"] for t in arbre.json()["tree"]
                if re.fullmatch(r"[a-z0-9-]+/[a-z]{2}\.json", t["path"]) and not t["path"].startswith(("meta/", "world/"))
            ]
            fiches: dict[str, dict[str, Any]] = {}
            for chemin in chemins:
                r = c.get(RAW + chemin)
                if r.status_code != 200 or len(r.content) > PLAFOND:
                    sys.stdout.write(f"{chemin} : HTTP {r.status_code}, {len(r.content)} octets\n")
                    return 3
                fiches[chemin] = r.json()
            readme = c.get(README)
            licence = c.get(LICENSE)
            dernier = c.get(f"{API}/commits", params={"path": chemins[0], "per_page": 1})
    except httpx.HTTPError as exc:
        sys.stdout.write(f"source muette : {type(exc).__name__}\n")
        return 3

    par_nom: dict[str, str] = {}
    for chemin, d in fiches.items():
        for n in noms_fiche(d):
            par_nom.setdefault(n, chemin)
    phrases = []
    if readme.status_code == 200:
        phrases = [ligne.strip() for ligne in readme.text.splitlines() if "public domain" in ligne.lower()][:3]
    fermeture = [
        ligne.strip() for ligne in readme.text.splitlines() if "wiped out completely the World Factbook" in ligne
    ] if readme.status_code == 200 else []
    cc0 = licence.status_code == 200 and "CC0 1.0 Universal" in licence.text
    dernier_commit = None
    if dernier.status_code == 200 and dernier.json():
        dernier_commit = dernier.json()[0]["commit"]["committer"]["date"]
    age_copie = None
    if dernier_commit:
        age_copie = (lu_le - datetime.fromisoformat(dernier_commit.replace("Z", "+00:00"))).days

    resultat: dict[str, Any] = {}
    non_apparies = []
    for p in panel:
        cible = ALIAS.get(p["nom"], p["nom"])
        chemin = par_nom.get(cible)
        if chemin is None:
            non_apparies.append({"iso3": p["iso3"], "nom": p["nom"], "cherche": cible})
            continue
        energie = fiches[chemin].get("Energy") or {}
        ligne = {"fiche": chemin, "nom_fiche": cible}
        for famille, (groupe, champ, unites) in CHAMPS.items():
            brut = ((energie.get(groupe) or {}).get(champ) or {}).get("text")
            ligne[famille] = lire_texte(brut, unites)
        resultat[p["iso3"]] = ligne

    bilan: dict[str, Any] = {}
    for famille in CHAMPS:
        etats: dict[str, int] = {}
        annees = []
        for x in resultat.values():
            e = x[famille]["etat"]
            etats[e] = etats.get(e, 0) + 1
            if e in {"valeur", "zero"} and x[famille].get("annee"):
                annees.append(x[famille]["annee"])
        numeriques = etats.get("valeur", 0) + etats.get("zero", 0)
        bilan[famille] = {
            "etats": etats,
            "numeriques": numeriques,
            "avec_annee": len(annees),
            "annees": {str(a): annees.count(a) for a in sorted(set(annees))},
            "annee_mediane": statistics.median(annees) if annees else None,
        }

    c1 = "rempli" if phrases and cc0 else "non lu"
    c2 = {f: f"{b['numeriques']}/40 : " + ("rempli" if b["numeriques"] >= SEUIL_PAYS else "non rempli") for f, b in bilan.items()}
    c4 = {f: f"{b['avec_annee']}/40 avec annee : " + ("rempli" if b["avec_annee"] >= SEUIL_PAYS else "non rempli") for f, b in bilan.items()}
    c6 = "inconnue" if age_copie is None else f"dernier commit {dernier_commit}, {age_copie} jours : " + ("signale" if age_copie > FRAICHEUR_JOURS else "rempli")
    remplis = {f: bilan[f]["numeriques"] >= SEUIL_PAYS and bilan[f]["avec_annee"] >= SEUIL_PAYS for f in bilan}
    if c1 != "rempli":
        verdict = "a arbitrer"
    elif all(remplis.values()):
        verdict = "utilisable"
    elif any(remplis.values()):
        verdict = "utilisable pour l'une seule : " + ", ".join(f for f, ok in remplis.items() if ok)
    else:
        verdict = "a arbitrer"
    criteres = {
        "C1_licence": c1, "C2_couverture": c2, "C4_age": c4, "C6_fraicheur_copie": c6,
        "C7_reseau": f"{len(fiches)} fiches en 200 : rempli", "verdict": verdict,
    }
    gel = {
        "lu_le": lu_le.isoformat(timespec="seconds"),
        "criteres": criteres,
        "requetes": {
            "fiches_lues": len(fiches),
            "readme": {"url": README, "http": readme.status_code, "phrases": phrases, "fermeture": fermeture},
            "licence": {"url": LICENSE, "http": licence.status_code, "cc0": cc0},
            "dernier_commit": dernier_commit,
        },
        "bilan": bilan,
        "non_apparies": non_apparies,
        "panel": resultat,
    }
    GEL.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for k, v in criteres.items():
        sys.stdout.write(f"{k}: {v}\n".encode("ascii", "replace").decode("ascii"))
    sys.stdout.write(f"non apparies: {[x['iso3'] for x in non_apparies]}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
