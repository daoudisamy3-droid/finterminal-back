"""Phase 0 de D212-10 - l'avis du conseil donne en liste, et l'intitule coupe a « Inc. ».

Protocole et criteres : `docs/phase0/avis-en-liste.md`.

    python -m scripts.measure_avis_en_liste --fetch neuf17  # lit la SEC, une fois
    python -m scripts.measure_avis_en_liste --panel neuf17  # un panel, compare avant et apres
    python -m scripts.measure_avis_en_liste                 # tous les textes lus, ecrit docs/ (2 min)
    python -m scripts.measure_avis_en_liste --vite          # seulement les textes touchables

« Avant » est le `governance.py` de `BEFORE`, relu dans l'historique git ; sa lecture ne change
jamais, elle est gardee dans `mesures/`. Les textes sont ceux de
`scripts.measure_avis_conseil_numero` (hors du depot). Sortie 3 sans rien ecrire si
`EDGAR_IDENTITY` manque, si un document reste illisible, ou sans aucun texte.
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from types import ModuleType

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_chiffres_romains as d2125
from scripts import measure_numero_du_bulletin as d2127

QUERIES = {"neuf17": ("Board recommends that you vote",
                      "Amended and Restated Equity Incentive Plan Proposal"),
           "neuf18": tuple(f"Inc. Amended and Restated {year} Equity Incentive Plan"
                           for year in (2019, 2020, 2021, 2022))}
NEW = {"neuf17": ("2026-01-01", "2026-12-18"), "neuf18": ("2025-01-01", "2025-12-31")}
SIZE = {"neuf17": 120, "neuf18": 50}
WORKERS = 7
BEFORE = "31607fb2"
BEFORE_FILE = d212.TEXTS.parent / "governance_avant_d21210.py"
BEFORE_READ = d212.TEXTS.parent / "d21210_avant_lu.json"


@functools.cache
def _before() -> ModuleType:
    spec = importlib.util.spec_from_file_location("governance_avant_d21210", BEFORE_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _text(accession: str) -> str:
    return (d212.TEXTS / f"{accession}.txt").read_text(encoding="utf-8")


def _old(accession: str) -> dict:
    return d2127._read(_text(accession), _before())


def _new(accession: str) -> dict:
    return d2127._read(_text(accession), governance)


def _touchable(accession: str, old: dict) -> bool:
    """Un titre que la regle retouche, ou un avis absent que la liste donne."""
    titles = {int(n): title or "" for n, (title, _) in old.items()}
    if any(governance._CUT_AT_COMPANY.search(t) or governance._SAID_AT_END.search(t)
           for t in titles.values()):
        return True
    silent = {int(n) for n, (_, said) in old.items() if said is None}
    return bool(silent and silent & governance.listed_advice(_text(accession), titles).keys())


def report(accessions: list[str], quick: bool = False) -> dict:
    known = json.loads(BEFORE_READ.read_text(encoding="utf-8")) if BEFORE_READ.exists() else {}
    missing = [a for a in accessions if a not in known]
    with ProcessPoolExecutor(WORKERS) as pool:
        known |= zip(missing, pool.map(_old, missing, chunksize=4), strict=True)
        if quick:
            keep = pool.map(_touchable, accessions, [known[a] for a in accessions], chunksize=8)
            accessions = [a for a, kept in zip(accessions, keep, strict=True) if kept]
        after = dict(zip(accessions, pool.map(_new, accessions, chunksize=4), strict=True))
    BEFORE_READ.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
    count = dict.fromkeys(("circulaires", "resolutions", "sans_avis_avant", "sans_avis_apres",
                           "ajoutees", "retirees", "renommees", "avis_gagnes", "avis_perdus",
                           "avis_inverses"), 0)
    lines = []
    for accession, now in after.items():
        old = {int(n): row for n, row in known[accession].items()}
        both = old.keys() & now.keys()
        count["circulaires"] += 1
        count["resolutions"] += len(now)
        count["sans_avis_avant"] += sum(row[1] is None for row in old.values())
        count["sans_avis_apres"] += sum(row[1] is None for row in now.values())
        count["ajoutees"] += len(now.keys() - old.keys())
        count["retirees"] += len(old.keys() - now.keys())
        for n in sorted(both):
            (was, said), (title, says) = old[n], now[n]
            count["renommees"] += was != title
            count["avis_gagnes"] += said is None and says is not None
            count["avis_perdus"] += said is not None and says is None
            count["avis_inverses"] += None not in (said, says) and said != says
            if [was, said] != [title, says]:
                source = governance.listed_advice(
                    _text(accession), {k: row[0] or "" for k, row in now.items()}).get(n, [])
                lines.append({"depot": accession, "numero": n, "avant": [was, said],
                              "apres": [title, says]}
                             | ({"phrases": [" ".join(s.split())[:260] for _, s in source][:3]}
                                if said != says else {}))
    return {"count": count, "lignes": lines}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=sorted(NEW))
    parser.add_argument("--panel")
    parser.add_argument("--vite", action="store_true", help="seulement les textes touchables")
    args = parser.parse_args()
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stderr.write("EDGAR_IDENTITY absente\n")
            return 3
        listing = d212.TEXTS / f"{args.fetch}.json"
        if not listing.exists():
            seen = {path.stem for path in d212.TEXTS.glob("*.txt")}
            d2127.QUERIES = QUERIES[args.fetch]
            found = {who: acc for who, acc in d2127._panel(*NEW[args.fetch]).items()
                     if acc not in seen}
            # Tirage par numero de depot : ni l'ordre ni le score de la recherche.
            panel = dict(sorted(found.items(), key=lambda f: f[1][::-1])[:SIZE[args.fetch]])
            listing.write_text(json.dumps(panel, ensure_ascii=False), encoding="utf-8")
            sys.stdout.write(f"{len(panel)} circulaires sur {len(found)}\n")
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(d2125._save, json.loads(listing.read_text(encoding="utf-8")).values()))
        return d212.fetch(args.fetch)
    if args.panel:
        wanted = list(json.loads(
            (d212.TEXTS / f"{args.panel}.json").read_text(encoding="utf-8")).values())
    else:
        wanted = sorted(path.stem for path in d212.TEXTS.glob("*.txt"))
    if not wanted:
        sys.stderr.write("aucun texte lu\n")
        return 3
    BEFORE_FILE.write_bytes(subprocess.run(  # noqa: S603, S607 - version figee du module
        ["git", "show", f"{BEFORE}:app/services/governance.py"],
        capture_output=True, check=True, cwd=d212.ROOT).stdout)
    result = report(wanted, args.vite)
    sys.stdout.write(json.dumps(result["count"]) + "\n")
    target = (d212.TEXTS.parent / f"avis-en-liste-{args.panel or 'vite'}.json"
              if args.panel or args.vite
              else d212.PHASE0 / "avis-en-liste.json")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
