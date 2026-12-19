"""Phase 0 de D212-14 - le titre du corps colle a l'avis du conseil (Mastercard).

Protocole et criteres : `docs/phase0/titre-colle-a-l-avis.md`.

    python -m scripts.measure_titre_colle_a_l_avis --fetch neuf25  # lit la SEC, une fois
    python -m scripts.measure_titre_colle_a_l_avis --panel neuf25  # un panel, avant et apres
    python -m scripts.measure_titre_colle_a_l_avis                 # tous les textes, ecrit docs/

« Avant » est le meme code, la regle neuve desactivee ; un texte ou elle ne rend rien ne peut pas
changer et n'est pas relu. Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque, si un document
reste illisible, ou sans aucun texte.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_chiffres_romains as d2125
from scripts import measure_intitules_coupes as d21211
from scripts import measure_numero_du_bulletin as d2127

QUERIES = ("Board unanimously recommends that stockholders vote AGAINST this proposal",
           "Board unanimously recommends that shareholders vote AGAINST this proposal",
           "unanimously recommends that stockholders vote FOR each nominee to serve as director")
NEW = {"neuf25": ("2025-01-01", "2026-12-18")}
MASTERCARD = "0001141391"
SIZE = 100
WORKERS = 6


def _one(accession: str) -> tuple[str, tuple[dict, dict] | None]:
    text = (d212.TEXTS / f"{accession}.txt").read_text(encoding="utf-8")
    if not governance._titles_beside_advice(governance._in_digits(text), str):
        return accession, None
    rule = governance._titles_beside_advice
    after = d2127._read(text, governance)
    governance._titles_beside_advice = lambda *args: {}
    try:
        return accession, (d2127._read(text, governance), after)
    finally:
        governance._titles_beside_advice = rule


def report(accessions: list[str]) -> dict:
    accessions = sorted(accessions, key=lambda a: -(d212.TEXTS / f"{a}.txt").stat().st_size)
    with ProcessPoolExecutor(WORKERS) as pool:
        read = dict(pool.map(_one, accessions, chunksize=4))
    count = dict.fromkeys(("circulaires", "de_cette_forme", "touchees", "ajoutees", "retirees",
                           "renommees", "avis_changes"), 0)
    count["circulaires"] = len(read)
    lines = []
    for accession, row in sorted(read.items()):
        if row is None:
            continue
        old, now = row
        count["de_cette_forme"] += 1
        count["touchees"] += old != now
        count["ajoutees"] += len(now.keys() - old.keys())
        count["retirees"] += len(old.keys() - now.keys())
        for n in sorted(old.keys() | now.keys()):
            before, after = old.get(n), now.get(n)
            if before and after:
                count["renommees"] += before[0] != after[0]
                count["avis_changes"] += before[1] != after[1]
            if before != after:
                lines.append({"depot": accession, "numero": n, "avant": before, "apres": after})
    return {"count": count, "lignes": lines}


def _draw(name: str) -> dict[str, str]:
    seen = {path.stem for path in d212.TEXTS.glob("*.txt")}
    found: dict[str, str] = {}
    for query in QUERIES:
        d2127.QUERIES = (query,)
        found |= d21211._first_pages(*NEW[name])
    found = {who: acc for who, acc in found.items() if acc not in seen}
    # Tirage par numero de depot : ni l'ordre ni le score de la recherche.
    panel = dict(sorted(found.items(), key=lambda f: f[1][::-1])[:SIZE])
    sys.stdout.write(f"{len(panel)} circulaires sur {len(found)}\n")
    import edgar

    for filing in edgar.Company(MASTERCARD).get_filings(form="DEF 14A"):
        if 2022 <= filing.filing_date.year <= 2025:
            panel[f"MASTERCARD {filing.filing_date.year}"] = filing.accession_no
    return panel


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
            listing.write_text(json.dumps(_draw(args.fetch), ensure_ascii=False), encoding="utf-8")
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
    result = report(wanted)
    sys.stdout.write(json.dumps(result["count"]) + "\n")
    target = (d212.TEXTS.parent / f"titre-colle-a-l-avis-{args.panel}.json" if args.panel
              else d212.PHASE0 / "titre-colle-a-l-avis.json")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
