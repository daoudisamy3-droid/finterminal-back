"""R86 -- GDELT DOC 2.0 sert-il ce que `ticker_news` ne sert pas ?

Criteres ecrits avant lecture dans `docs/phase0/gdelt.md`.

    python -m scripts.measure_gdelt collecte          # 22 requetes, ~3 min
    python -m scripts.measure_gdelt news <fichiers>   # ajoute les reponses `ticker_news`
    python -m scripts.measure_gdelt                   # rejoue la mesure sur le gel

Sortie 3 : aucun reseau, rien d'ecrit.
"""

from __future__ import annotations

import json
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

GEL = Path("docs/phase0/gdelt.json")
LECTURE = Path("docs/phase0/gdelt-lecture.json")
API = "https://api.gdeltproject.org/api/v2/doc/doc"
PAUSE_S = 6
TOURS = 2
ECHANTILLON = 10
# Nom sans forme juridique ; releve au MCP le 2026-12-13 (portefeuille puis watchlist).
PANEL = {
    "RIO": "Rio Tinto",
    "AIXA.DE": "Aixtron",
    "EOG": "EOG Resources",
    "TMDX": "TransMedics",
    "TTAN": "ServiceTitan",
    "BSX": "Boston Scientific",
    "ADBE": "Adobe",
    "PODD": "Insulet",
    "NAVN": "Navan",
    "RS": "Reliance Steel",
    "MPWR": "Monolithic Power",
}


def norme(texte: str) -> str:
    plat = unicodedata.normalize("NFKD", texte or "").casefold()
    plat = "".join(c for c in plat if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in plat).split())


def nomme(titre: str, nom: str) -> bool:
    return f" {norme(nom)} " in f" {norme(titre)} "


def adresse(url: str) -> str:
    u = urllib.parse.urlsplit(url or "")
    return (u.netloc.removeprefix("www.") + u.path).rstrip("/").casefold()


def lire(nom: str) -> tuple[str, list[dict] | None]:
    params = {"query": f'"{nom}"', "mode": "artlist", "maxrecords": 250,
              "timespan": "1week", "sort": "datedesc", "format": "json"}
    requete = urllib.request.Request(f"{API}?{urllib.parse.urlencode(params)}",
                                     headers={"User-Agent": "gdelt-probe"})
    try:
        with urllib.request.urlopen(requete, timeout=60) as reponse:
            corps = reponse.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as erreur:
        return f"http_{erreur.code}", None
    except (urllib.error.URLError, TimeoutError, OSError) as erreur:
        return f"reseau:{type(erreur).__name__}", None
    try:
        return "ok", json.loads(corps, strict=False).get("articles", [])
    except ValueError:
        # GDELT rend ses refus de requete en texte, avec un statut 200.
        return "non_json:" + corps.strip()[:120], None


def collecte() -> int:
    essais, articles = [], {}
    for tour in range(1, TOURS + 1):
        for ticker, nom in PANEL.items():
            statut, lus = lire(nom)
            essais.append({"tour": tour, "ticker": ticker, "statut": statut,
                           "rendus": None if lus is None else len(lus)})
            print(tour, ticker, statut.encode("ascii", "replace").decode(),
                  "-" if lus is None else len(lus), flush=True)
            if lus is not None:
                articles.setdefault(ticker, {}).update({a["url"]: a for a in lus})
            time.sleep(PAUSE_S)
    if not articles:
        print("aucune reponse : rien d'ecrit")
        return 3
    gel = {"lu_a": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "essais": essais, "titres": {}}
    for ticker, lus in articles.items():
        retenus = [a for a in lus.values() if nomme(a.get("title", ""), PANEL[ticker])]
        ecartes = Counter(a.get("language") or "?" for a in lus.values()
                          if not nomme(a.get("title", ""), PANEL[ticker]))
        gel["titres"][ticker] = {
            "lus": len(lus),
            "ecartes_par_langue": dict(ecartes),
            "retenus": sorted(
                ({k: a.get(k) for k in ("url", "title", "seendate", "domain",
                                        "language", "sourcecountry")} for a in retenus),
                key=lambda a: (a["seendate"] or "", a["url"]), reverse=True),
        }
    ecrire(gel)
    return 0


def ecrire(gel: dict) -> None:
    GEL.write_text(json.dumps(gel, ensure_ascii=False, separators=(",", ":")) + "\n",
                   encoding="utf-8")


def articles_news(chemin: str) -> tuple[str, list[dict]]:
    charge = json.loads(Path(chemin).read_text(encoding="utf-8"))
    corps = charge.get("body", charge)
    donnees = corps["data"]
    if isinstance(donnees, dict):
        donnees = donnees.get("articles") or donnees.get("items") or []
    ticker = corps.get("symbol") or corps.get("ticker") or Path(chemin).stem
    return ticker, donnees


def news(chemins: list[str]) -> int:
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    for chemin in chemins:
        ticker, donnees = articles_news(chemin)
        gel.setdefault("ticker_news", {})[ticker] = [
            {"title": a.get("headline") or a.get("title"), "url": a.get("url") or a.get("link")}
            for a in donnees]
        print(ticker, len(donnees))
    ecrire(gel)
    return 0


def neufs(gel: dict, ticker: str) -> list[dict]:
    connus = gel.get("ticker_news", {}).get(ticker, [])
    titres = {norme(a["title"]) for a in connus}
    adresses = {adresse(a["url"]) for a in connus}
    sortie, vus = [], set()
    for a in gel["titres"].get(ticker, {}).get("retenus", []):
        cle = norme(a["title"])
        if cle in titres or cle in vus or adresse(a["url"]) in adresses:
            continue
        vus.add(cle)
        sortie.append(a)
    return sortie


def analyse() -> int:
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    manquants = [t for t in PANEL if t not in gel.get("ticker_news", {})]
    ratés = [e for e in gel["essais"] if e["statut"] != "ok"]
    part = len(ratés) / len(gel["essais"])
    print(f"lu a {gel['lu_a']}")
    print(f"C1 rates {len(ratés)}/{len(gel['essais'])} = {part:.0%} -> "
          f"{'tenu' if part <= 0.05 else 'MANQUE'}")
    if manquants:
        print("ticker_news manquant :", ", ".join(manquants))
    assez = 0
    langues, pays = Counter(), Counter()
    for ticker in PANEL:
        bloc = gel["titres"].get(ticker)
        if bloc is None:
            print(f"{ticker:8} aucune reponse")
            continue
        n = neufs(gel, ticker)
        assez += len(n) >= 3
        langues.update(a["language"] for a in n)
        pays.update(a["sourcecountry"] for a in n)
        print(f"{ticker:8} lus {bloc['lus']:4} retenus {len(bloc['retenus']):4} "
              f"neufs {len(n):4} ticker_news "
              f"{'non lu' if ticker in manquants else len(gel['ticker_news'][ticker])}")
    # Un emetteur sans reponse peut encore atteindre le seuil : C2 ne se juge pas.
    sans_reponse = len(PANEL) - len(gel["titres"])
    verdict = ("tenu" if assez >= 6 else
               "non mesurable" if assez + sans_reponse >= 6 else "MANQUE")
    print(f"C2 emetteurs avec >= 3 neufs : {assez}/{len(PANEL)}, "
          f"{sans_reponse} sans reponse -> {verdict}")
    print("langues des neufs :", dict(langues.most_common(8)))
    print("pays des neufs :", len(pays))
    if not LECTURE.exists():
        for ticker in PANEL:
            for i, a in enumerate(neufs(gel, ticker)[:ECHANTILLON]):
                ligne = f"{ticker} {i} [{a['domain']}] {a['title']}"
                print(ligne.encode("ascii", "replace").decode())
        return 0
    lecture = json.loads(LECTURE.read_text(encoding="utf-8"))
    classes = Counter()
    for ticker in PANEL:
        attendu = len(neufs(gel, ticker)[:ECHANTILLON])
        lus = lecture.get(ticker, [])
        if len(lus) != attendu:
            print(f"lecture incomplete {ticker} : {len(lus)}/{attendu}")
            return 1
        classes.update(lus)
    total = sum(classes.values())
    print("lecture :", dict(classes))
    print(f"C3 faits {classes['fait']}/{total} -> "
          f"{'tenu' if total and classes['fait'] * 2 >= total else 'MANQUE'}")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["collecte"]:
        return collecte()
    if argv[:1] == ["news"]:
        return news(argv[1:])
    return analyse()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
