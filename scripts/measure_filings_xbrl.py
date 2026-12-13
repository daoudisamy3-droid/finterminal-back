"""R80 (P5-1) : que couvre filings.xbrl.org sur NOS lignes européennes ?

Phase 0 rejouable. `--fetch` relit le réseau et gèle `docs/phase0/filings-xbrl.json` ;
sans option, les critères sont rejoués sur le gel. Aucune clé.

Sortie : 0 critères rendus (tenus ou non), 3 contrôle réseau ou gel absent
(rien n'est écrit, et surtout pas « couverture nulle »).

Critères fixés AVANT la première lecture :
  C1  chaque ligne DÉTENUE européenne a un rapport annuel d'exercice >= 2025 indexé
  C2  délai médian période -> indexation (exercices 2025) <= 150 jours
  C3  le xBRL-JSON d'une ligne couverte porte chiffre d'affaires, actif et capitaux propres
  C4  la licence publiée n'interdit pas l'usage
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
GEL = RACINE / "docs" / "phase0" / "filings-xbrl.json"
BASE = "https://filings.xbrl.org"
GLEIF = "https://api.gleif.org/api/v1/lei-records?filter[isin]="
# Pas de contact dans l'en-tête : le site en demande un aux usagers réguliers,
# une mesure ponctuelle ne publie pas l'adresse de Daoudi.
UA = {"User-Agent": "finterminal-measure"}

# Portefeuille et watchlist lus au MCP le 2026-12-13 : les lignes européennes.
# La watchlist n'en porte aucune (BSX, ADBE, PODD, NAVN, RS, MPWR : toutes US).
LIGNES = [
    {"ticker": "AIXA", "isin": "DE000A0WMPJ6", "statut": "détenue"},
    {"ticker": "RIO", "isin": "US7672041008", "statut": "détenue"},
    {"ticker": "NVO", "isin": "US6701002056", "statut": "vendue"},
]
ANNEES = range(2019, 2027)
CONCEPTS = {
    "chiffre_affaires": ("ifrs-full:Revenue", "ifrs-full:RevenueFromContractsWithCustomers"),
    "resultat_net": ("ifrs-full:ProfitLoss",),
    "actif": ("ifrs-full:Assets",),
    "capitaux_propres": ("ifrs-full:Equity",),
    "dette": ("ifrs-full:Borrowings", "ifrs-full:LongtermBorrowings", "ifrs-full:NoncurrentPortionOfNoncurrentBorrowings"),
    "charges_interets": ("ifrs-full:InterestExpense", "ifrs-full:FinanceCosts"),
}


class SourceMuette(Exception):
    pass


def lire(url: str) -> tuple[int, str, bytes]:
    """(statut, type de contenu, octets). Une panne réseau lève : elle n'est pas un 404."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
            return r.status, r.headers.get("content-type", ""), r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return 404, e.headers.get("content-type", ""), b""
        raise SourceMuette(f"{url} : HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise SourceMuette(f"{url} : {e}") from e


def delai_jours(filing: dict) -> int:
    ajout = datetime.fromisoformat(filing["date_added"]).date()
    return (ajout - date.fromisoformat(filing["period_end"])).days


def resumer_index(filings: list[dict]) -> dict:
    """Par pays : dépôts, et couples (émetteur, période) distincts ; délai médian global."""
    pays: dict[str, set] = {}
    delais = []
    for f in filings:
        a = f["attributes"]
        emetteur = f["relationships"]["entity"]["data"]["id"]
        pays.setdefault(a["country"], set()).add((emetteur, a["period_end"]))
        delais.append(delai_jours(a))
    return {
        "depots": len(filings),
        "par_pays": {p: len(v) for p, v in sorted(pays.items())},
        "delai_median_jours": statistics.median(delais) if delais else None,
    }


def faits_presents(document: dict) -> dict:
    """Concept retenu -> nombre de faits SANS axe (le total, pas une ventilation)."""
    compte: dict[str, int] = {}
    for fait in document.get("facts", {}).values():
        dims = fait.get("dimensions", {})
        if set(dims) - {"concept", "entity", "period", "unit", "language"}:
            continue
        compte[dims.get("concept", "")] = compte.get(dims.get("concept", ""), 0) + 1
    return {nom: sum(compte.get(c, 0) for c in concepts) for nom, concepts in CONCEPTS.items()}


def fetch() -> dict:
    statut, type_, octets = lire(f"{BASE}/api/filings?page[size]=1")
    if statut != 200:
        raise SourceMuette(f"contrôle API : {statut}")
    gel: dict = {
        "releve": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_api": json.loads(octets)["meta"]["count"],
        "lignes": [],
        "index": {},
    }

    statut, type_, octets = lire(f"{BASE}/docs/about")
    texte = " ".join(re.sub(r"<[^>]+>", " ", octets.decode("utf-8")).split())
    gel["a_propos"] = {
        "url": f"{BASE}/docs/about",
        "sha256": hashlib.sha256(octets).hexdigest(),
        "licence": _phrase(texte, "no restrictions on the ways"),
        "exhaustivite": _phrase(texte, "repository is not complete"),
        "absents": _extrait(texte, "These countries include", 80),
    }

    for annee in ANNEES:
        statut, type_, octets = lire(f"{BASE}/indexes/filings-{annee}.json")
        if statut == 404:
            gel["index"][str(annee)] = {"statut": 404}
            continue
        gel["index"][str(annee)] = {
            "statut": statut,
            "type": type_,
            "octets": len(octets),
            **resumer_index(json.loads(octets)["data"]),
        }

    for ligne in LIGNES:
        statut, _, octets = lire(GLEIF + ligne["isin"])
        fiches = json.loads(octets)["data"]
        lei = fiches[0]["id"]
        rendu = {**ligne, "lei": lei, "emetteur": fiches[0]["attributes"]["entity"]["legalName"]["name"]}
        statut, _, octets = lire(f"{BASE}/api/entities/{lei}/filings?page[size]=100")
        depots = json.loads(octets)["data"] if statut == 200 else []
        rendu["statut_api"] = statut
        rendu["depots"] = sorted(
            (
                {k: d["attributes"][k] for k in ("period_end", "country", "date_added", "published", "error_count", "json_url", "report_url")}
                for d in depots
            ),
            key=lambda d: d["period_end"],
        )
        avec_json = [d for d in rendu["depots"] if d["json_url"]]
        if avec_json:
            dernier = avec_json[-1]
            statut, type_, octets = lire(BASE + dernier["json_url"])
            rendu["xbrl_json"] = {
                "period_end": dernier["period_end"],
                "statut": statut,
                "type": type_,
                "octets": len(octets),
                "faits": faits_presents(json.loads(octets)) if statut == 200 else None,
            }
        gel["lignes"].append(rendu)
    return gel


def _phrase(texte: str, marque: str) -> str | None:
    return next((p.strip() for p in re.split(r"(?<=\.)\s", texte) if marque in p), None)


def _extrait(texte: str, marque: str, longueur: int) -> str | None:
    i = texte.find(marque)
    return None if i < 0 else texte[i : i + longueur]


def juger(gel: dict) -> dict:
    detenues = [l for l in gel["lignes"] if l["statut"] == "détenue"]
    couvertes = [l["ticker"] for l in detenues if any(d["period_end"] >= "2025-01-01" for d in l["depots"])]
    delai = gel["index"].get("2025", {}).get("delai_median_jours")
    lus = [l for l in gel["lignes"] if (l.get("xbrl_json") or {}).get("faits")]
    complets = [
        l["ticker"]
        for l in lus
        if all(l["xbrl_json"]["faits"][k] for k in ("chiffre_affaires", "actif", "capitaux_propres"))
    ]
    return {
        "C1": {"tenu": len(couvertes) == len(detenues), "couvertes": couvertes, "detenues": len(detenues)},
        "C2": {"tenu": delai is not None and delai <= 150, "delai_median_jours": delai},
        "C3": {"tenu": bool(lus) and len(complets) == len(lus), "complets": complets, "lus": len(lus)},
        "C4": {"tenu": bool(gel["a_propos"]["licence"])},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args(argv)
    if args.fetch:
        try:
            gel = fetch()
        except SourceMuette as e:
            print(f"source muette, rien d'ecrit : {e}".encode("ascii", "replace").decode())
            return 3
        gel["jugement"] = juger(gel)
        GEL.write_text(json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not GEL.exists():
        print("gel absent : lancer avec --fetch")
        return 3
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    print(json.dumps(juger(gel)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
