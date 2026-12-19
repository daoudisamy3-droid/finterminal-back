"""Phase 0 de D212-13 - l'intitule continue par la colonne d'a cote (TETRA).

Protocole et criteres : `docs/phase0/intitules-deux-colonnes.md`.

    python -m scripts.measure_intitules_deux_colonnes --fetch neuf23  # lit la SEC, une fois (puis neuf24)
    python -m scripts.measure_intitules_deux_colonnes --panel neuf23  # un panel, avant et apres
    python -m scripts.measure_intitules_deux_colonnes                 # tous les textes, ecrit docs/

« Avant » est le meme code, la regle neuve desactivee ; un texte ou elle ne rend rien ne peut pas
changer et n'est lu qu'une fois. Sortie 3 sans rien
ecrire si `EDGAR_IDENTITY` manque, si un document reste illisible, ou sans aucun texte.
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

QUERIES = ("Extension Amendment Proposal", "Majority of votes cast",
           "Audit Committee Preapproval Policies", "Ratification of Selection of Independent Registered")
NEW = {"neuf23": ("2025-01-01", "2026-12-18"), "neuf24": ("2023-01-01", "2024-12-31")}
SIZE = 100
WORKERS = 7


def _one(accession: str) -> tuple[str, tuple[dict, dict]]:
    text = (d212.TEXTS / f"{accession}.txt").read_text(encoding="utf-8")
    rule = governance._first_column
    touched = False

    def watched(*args):
        nonlocal touched
        kept = rule(*args)
        touched = touched or kept is not None
        return kept

    governance._first_column = watched
    try:
        after = d2127._read(text, governance)
        governance._first_column = lambda *args: None
        before = d2127._read(text, governance) if touched else after
    finally:
        governance._first_column = rule
    return accession, (before, after)


def report(accessions: list[str]) -> dict:
    # Les plus longs d'abord : aucun ne finit seul.
    accessions = sorted(accessions, key=lambda a: -(d212.TEXTS / f"{a}.txt").stat().st_size)
    with ProcessPoolExecutor(WORKERS) as pool:
        read = dict(pool.map(_one, accessions))
    count = dict.fromkeys(("circulaires", "touchees", "ajoutees_ou_retirees",
                           "renommees", "avis_changes"), 0)
    count["circulaires"] = len(read)
    lines = []
    for accession, row in sorted(read.items()):
        old, now = row
        count["touchees"] += old != now
        count["ajoutees_ou_retirees"] += len(old.keys() ^ now.keys())
        for n in sorted(old.keys() & now.keys()):
            count["renommees"] += old[n][0] != now[n][0]
            count["avis_changes"] += old[n][1] != now[n][1]
            if old[n] != now[n]:
                lines.append({"depot": accession, "numero": n, "avant": old[n], "apres": now[n]})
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
                d2127.QUERIES = (query,)
                found |= d21211._first_pages(*NEW[args.fetch])
            found = {who: acc for who, acc in found.items() if acc not in seen}
            # Tirage par numero de depot : ni l'ordre ni le score de la recherche.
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
    result = report(wanted)
    sys.stdout.write(json.dumps(result["count"]) + "\n")
    target = (d212.TEXTS.parent / f"intitules-deux-colonnes-{args.panel}.json" if args.panel
              else d212.PHASE0 / "intitules-deux-colonnes.json")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
