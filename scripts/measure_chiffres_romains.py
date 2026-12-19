"""Phase 0 de D212-5 - le numero de la resolution en chiffres romains, ou apres « Number ».

Protocole et criteres : `docs/phase0/chiffres-romains.md`.

    python -m scripts.measure_chiffres_romains --fetch neuf15  # lit la SEC, une fois
    python -m scripts.measure_chiffres_romains                 # rejoue la regle, 6 processus
    python -m scripts.measure_chiffres_romains --panel neuf15  # un panel, sans rien ecrire dans docs/

« Avant » est le `governance.py` de `BEFORE`, relu dans l'historique git. Les textes sont ceux de
`scripts.measure_avis_conseil_numero` (`mesures/`, hors du depot). Sortie 3 sans rien ecrire si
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
from scripts import measure_avis_tournures as d2129
from scripts import measure_numero_du_bulletin as d2127

QUERIES = ("Proposal III", "Item III Ratification", "Proposal Number Two")
NEW = {"neuf15": ("2026-01-01", "2026-12-18"), "neuf16": ("2025-01-01", "2025-12-31")}
KNOWN = (*d2129.KNOWN, *d2129.NEW)
SIZE = 80
BEFORE = "282c8791"
BEFORE_FILE = d212.TEXTS.parent / "governance_avant_d2125.py"


@functools.cache
def _before() -> ModuleType:
    spec = importlib.util.spec_from_file_location("governance_avant_d2125", BEFORE_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _one(target: tuple[str, str]) -> dict | None:
    who, accession = target
    path = d212.TEXTS / f"{accession}.txt"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    if governance._in_digits(text) == text:  # meme texte, meme lecture : rien a comparer
        return {"forme": False, "avant": {}, "apres": {}}
    return {"titre": who, "depot": accession, "forme": True,
            "avant": d2127._read(text, _before()), "apres": d2127._read(text, governance)}


def _save(accession: str) -> None:
    import edgar

    path = d212.TEXTS / f"{accession}.txt"
    if not path.exists():
        try:
            path.write_text(edgar.find(accession).text() or "", encoding="utf-8")
        except Exception as exc:  # noqa: BLE001 - `d212.fetch` la relit, puis la nomme
            sys.stderr.write(f"{accession} {type(exc).__name__}\n")


def report(name: str) -> dict:
    targets = json.loads((d212.TEXTS / f"{name}.json").read_text(encoding="utf-8"))
    with ProcessPoolExecutor(6) as pool:
        read = [r for r in pool.map(_one, targets.items(), chunksize=4) if r]
    count = dict.fromkeys(("ajoutees", "retirees", "renommees", "avis_changes"), 0)
    for r in read:
        old, new = r["avant"], r["apres"]
        both = old.keys() & new.keys()
        count["ajoutees"] += len(new.keys() - old.keys())
        count["retirees"] += len(old.keys() - new.keys())
        count["renommees"] += sum(old[n][0] != new[n][0] for n in both)
        count["avis_changes"] += sum(old[n][1] != new[n][1] for n in both)
    count |= {"depots": len(read), "forme": sum(r["forme"] for r in read),
              "touches": sum(r["avant"] != r["apres"] for r in read),
              "vides_avant": sum(r["forme"] and not r["avant"] for r in read),
              "vides_apres": sum(r["forme"] and not r["apres"] for r in read)}
    return {"count": count, "lignes": [r for r in read if r["forme"]]}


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
            d2127.QUERIES = QUERIES
            found = {who: acc for who, acc in d2127._panel(*NEW[args.fetch]).items()
                     if acc not in seen}
            # Tirage par numero de depot : ni l'ordre ni le score de la recherche.
            panel = dict(sorted(found.items(), key=lambda f: f[1][::-1])[:SIZE])
            listing.write_text(json.dumps(panel, ensure_ascii=False), encoding="utf-8")
            sys.stdout.write(f"{len(panel)} circulaires sur {len(found)}\n")
        # Quatre lectures a la fois, sous le limiteur d'edgartools ; `fetch` relit les manquantes.
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(_save, json.loads(listing.read_text(encoding="utf-8")).values()))
        return d212.fetch(args.fetch)
    names = [n for n in ([args.panel] if args.panel else (*KNOWN, *NEW))
             if (d212.TEXTS / f"{n}.json").exists()]
    if not names:
        sys.stderr.write("aucun texte lu\n")
        return 3
    BEFORE_FILE.write_bytes(subprocess.run(  # noqa: S603, S607 - version figee du module
        ["git", "show", f"{BEFORE}:app/services/governance.py"],
        capture_output=True, check=True, cwd=d212.ROOT).stdout)
    results = {}
    for name in names:
        results[name] = report(name)
        sys.stdout.write(f"{name}: {json.dumps(results[name]['count'])}\n")
        sys.stdout.flush()
    target = (d212.TEXTS.parent / f"chiffres-romains-{args.panel}.json" if args.panel
              else d212.PHASE0 / "chiffres-romains.json")
    target.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
