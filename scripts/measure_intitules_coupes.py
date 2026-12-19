"""Phase 0 de D212-11 - l'intitule coupe a la ligne du sommaire, ou qui deborde.

Protocole et criteres : `docs/phase0/intitules-coupes.md`.

    python -m scripts.measure_intitules_coupes --fetch neuf19  # lit la SEC, une fois (puis neuf20)
    python -m scripts.measure_intitules_coupes --panel neuf19  # un panel, compare avant et apres
    python -m scripts.measure_intitules_coupes                 # tous les textes, ecrit docs/ (2 min)

« Avant » est le `governance.py` de `BEFORE`, relu dans l'historique git ; sa lecture est gardee
dans `mesures/`. Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque, si un document reste
illisible, ou sans aucun texte.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from scripts import measure_avis_conseil_numero as d212
from scripts import measure_avis_en_liste as d21210
from scripts import measure_chiffres_romains as d2125
from scripts import measure_numero_du_bulletin as d2127

QUERIES = ("Stockholder Proposal Requesting", "FOR each nominee", "Plurality of votes cast",
           "Election of Directors beginning on page")
NEW = {"neuf19": ("2025-01-01", "2026-12-18"), "neuf20": ("2023-01-01", "2024-12-31")}
SIZE = 120
WORKERS = 7
BEFORE = "4d8fc8b2"
BEFORE_FILE = d212.TEXTS.parent / "governance_avant_d21211.py"
BEFORE_READ = d212.TEXTS.parent / "d21211_avant_lu.json"


def _old(accession: str) -> dict:
    d21210.BEFORE_FILE = BEFORE_FILE  # chaque processus du lot recharge le module
    return d21210._old(accession)


def report(accessions: list[str]) -> dict:
    known = json.loads(BEFORE_READ.read_text(encoding="utf-8")) if BEFORE_READ.exists() else {}
    # Les plus longs d'abord : aucun ne finit seul.
    accessions = sorted(accessions, key=lambda a: -(d212.TEXTS / f"{a}.txt").stat().st_size)
    missing = [a for a in accessions if a not in known]
    with ProcessPoolExecutor(WORKERS) as pool:
        known |= zip(missing, pool.map(_old, missing), strict=True)
        after = dict(zip(accessions, pool.map(d21210._new, accessions), strict=True))
    BEFORE_READ.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
    count = dict.fromkeys(("circulaires", "resolutions", "ajoutees", "retirees", "prolonges",
                           "raccourcis", "autres", "avis_changes"), 0)
    lines = []
    for accession in sorted(after):
        now, old = after[accession], {int(n): row for n, row in known[accession].items()}
        count["circulaires"] += 1
        count["resolutions"] += len(now)
        count["ajoutees"] += len(now.keys() - old.keys())
        count["retirees"] += len(old.keys() - now.keys())
        for n in sorted(old.keys() & now.keys()):
            (was, said), (title, says) = old[n], now[n]
            count["avis_changes"] += said != says
            if was != title:
                kind = ("prolonges" if len(title or "") > len(was or "") else
                        "raccourcis" if (was or "").startswith(title or "?") else "autres")
                count[kind] += 1
            if [was, said] != [title, says]:
                lines.append({"depot": accession, "numero": n, "avant": [was, said],
                              "apres": [title, says]})
    return {"count": count, "lignes": lines}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=sorted(NEW))
    parser.add_argument("--panel")
    args = parser.parse_args()
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stderr.write("EDGAR_IDENTITY absente\n")
            return 3
        listing = d212.TEXTS / f"{args.fetch}.json"
        if not listing.exists():
            seen = {path.stem for path in d212.TEXTS.glob("*.txt")}
            found: dict[str, str] = {}
            for query in QUERIES:
                # La recherche ne pagine pas au-dela de 10 000 reponses : deux pages suffisent.
                d2127.QUERIES = (query,)
                found |= _first_pages(*NEW[args.fetch])
            found = {who: acc for who, acc in found.items() if acc not in seen}
            panel = dict(sorted(found.items(), key=lambda f: f[1][::-1])[:SIZE])
            listing.write_text(json.dumps(panel, ensure_ascii=False), encoding="utf-8")
            sys.stdout.write(f"{len(panel)} circulaires sur {len(found)}\n")
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(d2125._save, json.loads(listing.read_text(encoding="utf-8")).values()))
        return d212.fetch(args.fetch)
    if args.panel:
        wanted = list(json.loads(
            (d212.TEXTS / f"{args.panel}.json").read_text(encoding="utf-8")).values())
    else:
        wanted = [path.stem for path in d212.TEXTS.glob("*.txt")]
    if not wanted:
        sys.stderr.write("aucun texte lu\n")
        return 3
    BEFORE_FILE.write_bytes(subprocess.run(  # noqa: S603, S607 - version figee du module
        ["git", "show", f"{BEFORE}:app/services/governance.py"],
        capture_output=True, check=True, cwd=d212.ROOT).stdout)
    result = report(wanted)
    sys.stdout.write(json.dumps(result["count"]) + "\n")
    target = (d212.TEXTS.parent / f"intitules-coupes-{args.panel}.json" if args.panel
              else d212.PHASE0 / "intitules-coupes.json")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def _first_pages(start: str, end: str, pages: int = 3) -> dict[str, str]:
    """Les trois premieres pages de la recherche : `d2127._panel` les lirait toutes."""
    import time
    import urllib.parse
    import urllib.request

    found: dict[str, str] = {}
    for page in range(pages):
        url = d2127.SEARCH + urllib.parse.urlencode({
            "q": f'"{d2127.QUERIES[0]}"', "forms": "DEF 14A", "dateRange": "custom",
            "startdt": start, "enddt": end, "from": 100 * page})
        request = urllib.request.Request(url, headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
        with urllib.request.urlopen(request, timeout=60) as answer:
            hits = json.load(answer)["hits"]["hits"]
        for hit in hits:
            if hit["_source"]["form"] == "DEF 14A":
                found[hit["_source"]["display_names"][0]] = hit["_source"]["adsh"]
        if not hits:
            break
        time.sleep(0.5)
    return found


if __name__ == "__main__":
    sys.exit(main())
