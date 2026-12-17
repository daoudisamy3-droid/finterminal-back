"""Phase 0 de D212-9 - les phrases du conseil que la regle ne lisait pas.

Protocole et criteres : `docs/phase0/avis-tournures.md`.

    python -m scripts.measure_avis_tournures --fetch neuf14  # lit la SEC, une fois
    python -m scripts.measure_avis_tournures                 # rejoue la regle, 6 processus
    python -m scripts.measure_avis_tournures --panel neuf14  # un panel, sans rien ecrire dans docs/

« Avant » est le `governance.py` de `BEFORE`, relu dans l'historique git. Les textes sont ceux
de `scripts.measure_avis_conseil_numero` (`mesures/`, hors du depot). Sortie 3 sans rien ecrire
si `EDGAR_IDENTITY` manque, si un document reste illisible, ou sans aucun texte.
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_numero_du_bulletin as d2127
from scripts import measure_recommandation_conseil as d207
from scripts import measure_vote_de_frequence as d2128

BEFORE = "e174fd67"
NEW = {"neuf14": ("2024/QTR2", 150), "neuf15": ("2025/QTR1", 150)}
KNOWN = (*d2128.KNOWN, *d2128.NEW)
BEFORE_FILE = d212.TEXTS.parent / "governance_avant_d2129.py"


@functools.cache
def _before() -> ModuleType:
    spec = importlib.util.spec_from_file_location("governance_avant_d2129", BEFORE_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _one(target: tuple[str, str]) -> dict | None:
    who, accession = target
    path = d212.TEXTS / f"{accession}.txt"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    old, new = d2127._read(text, _before()), d2127._read(text, governance)
    said = governance.board_advice(text)
    changed = [
        {"titre": who, "depot": accession, "numero": n, "intitule": (new.get(n) or old[n])[0],
         "avant": old[n][1] if n in old else "absente",
         "apres": new[n][1] if n in new else "absente",
         "phrases": [f"{v} <- " + " ".join(s.split())[:300] for v, s in said.get(n, ())][:4]}
        for n in sorted(old.keys() | new.keys()) if old.get(n) != new.get(n)]
    return {"resolutions": len(new), "avant": sum(v is not None for _, v in old.values()),
            "apres": sum(v is not None for _, v in new.values()), "changes": changed}


def report(name: str) -> dict:
    targets = json.loads((d212.TEXTS / f"{name}.json").read_text(encoding="utf-8"))
    with ProcessPoolExecutor(6) as pool:
        read = [r for r in pool.map(_one, targets.items(), chunksize=4) if r]
    lines = [line for r in read for line in r["changes"]]
    count = {"depots": len(read)} | {
        key: sum(r[key] for r in read) for key in ("resolutions", "avant", "apres")}
    count |= {
        "gagnes": sum(c["avant"] is None and c["apres"] in ("FOR", "AGAINST", "ABSTAIN")
                      for c in lines),
        "perdus": sum(c["apres"] is None and c["avant"] not in (None, "absente") for c in lines),
        "inverses": sum({c["avant"], c["apres"]} == {"FOR", "AGAINST"} for c in lines),
        "liste_changee": sum("absente" in (c["avant"], c["apres"])
                             or c["avant"] == c["apres"] for c in lines)}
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
            quarter, d207.SIZE = NEW[args.fetch]
            d207.PANELS["d2129"] = [quarter]
            seen = {path.stem for path in d212.TEXTS.glob("*.txt")}
            panel = {who: acc for who, acc in d207._panel("d2129").items() if acc not in seen}
            listing.write_text(json.dumps(panel, ensure_ascii=False), encoding="utf-8")
            sys.stdout.write(f"{len(panel)} circulaires\n")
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
    target = (d212.TEXTS.parent / f"avis-tournures-{args.panel}.json" if args.panel
              else d212.PHASE0 / "avis-tournures.json")
    target.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
