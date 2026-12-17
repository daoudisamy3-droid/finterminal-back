"""Phase 0 de D212-7 - la resolution numerotee par la ligne du bulletin.

Protocole et criteres : `docs/phase0/numero-du-bulletin.md`.

    python -m scripts.measure_numero_du_bulletin --fetch neuf11  # lit la SEC, une fois (puis neuf12)
    python -m scripts.measure_numero_du_bulletin                 # rejoue la regle

« Avant » est le `governance.py` de `BEFORE`, relu dans l'historique git. Les textes sont
ceux de `scripts.measure_avis_conseil_numero` (`mesures/`, hors du depot). Sortie 3 sans
rien ecrire si `EDGAR_IDENTITY` manque, si un document reste illisible, ou sans aucun texte.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from types import ModuleType

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_numero_apres_titre as d2126

BEFORE = "81890773"
HD = {"HOME DEPOT, INC. (controle)": "0000354950-26-000090"}
QUERIES = ("Item 1 on the proxy card", "Item 1 on the ballot")
NEW = {"neuf11": ("2026-01-01", "2026-12-16"), "neuf12": ("2024-01-01", "2025-12-31")}
KNOWN = (*d2126.KNOWN, *d2126.NEW)
SEARCH = "https://efts.sec.gov/LATEST/search-index?"


def _panel(start: str, end: str) -> dict[str, str]:
    """Les circulaires que la recherche plein texte rend pour ces deux phrases."""
    panel: dict[str, str] = {}
    for query in QUERIES:
        at, total = 0, 1
        while at < total:
            url = SEARCH + urllib.parse.urlencode({
                "q": f'"{query}"', "forms": "DEF 14A", "dateRange": "custom",
                "startdt": start, "enddt": end, "from": at})
            request = urllib.request.Request(
                url, headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
            with urllib.request.urlopen(request, timeout=60) as answer:
                hits = json.load(answer)["hits"]
            total = hits["total"]["value"]
            for hit in hits["hits"]:
                if hit["_source"]["form"] == "DEF 14A":
                    panel[hit["_source"]["display_names"][0]] = hit["_source"]["adsh"]
            if not hits["hits"]:
                break
            at += len(hits["hits"])
            time.sleep(0.5)
    return panel


def _before() -> ModuleType:
    source = subprocess.run(  # noqa: S603, S607 - version figee du module
        ["git", "show", f"{BEFORE}:app/services/governance.py"],
        capture_output=True, check=True, cwd=d212.ROOT).stdout
    path = d212.TEXTS.parent / "governance_avant_d2127.py"
    path.write_bytes(source)
    spec = importlib.util.spec_from_file_location("governance_avant_d2127", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read(text: str, rules: ModuleType) -> dict[int, list]:
    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    extractor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extractor)
    rules.read_every_proposal(extractor)
    rules.read_board_sentence(extractor)
    return {p.number: [p.description, p.board_recommendation]
            for p in extractor.extract_voting_proposals(text)}


def report(targets: dict[str, str], before: ModuleType) -> dict:
    count = dict.fromkeys(("depots", "touches", "ajoutees", "retirees", "renommees",
                           "avis_changes"), 0)
    lines = []
    for who, accession in targets.items():
        path = d212.TEXTS / f"{accession}.txt"
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        old, new = _read(text, before), _read(text, governance)
        both = old.keys() & new.keys()
        count["depots"] += 1
        count["ajoutees"] += len(new.keys() - old.keys())
        count["retirees"] += len(old.keys() - new.keys())
        count["renommees"] += sum(old[n][0] != new[n][0] for n in both)
        count["avis_changes"] += sum(old[n][1] != new[n][1] for n in both)
        if old != new:
            count["touches"] += 1
            lines.append({"titre": who, "depot": accession, "avant": old, "apres": new})
    return {"count": count, "lignes": lines}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=sorted(NEW))
    args = parser.parse_args()
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stderr.write("EDGAR_IDENTITY absente\n")
            return 3
        listing = d212.TEXTS / f"{args.fetch}.json"
        if not listing.exists():
            read = [n for n in (*KNOWN, *NEW) if (d212.TEXTS / f"{n}.json").exists()]
            seen = set(HD.values()) | {acc for n in read for acc in json.loads(
                (d212.TEXTS / f"{n}.json").read_text(encoding="utf-8")).values()}
            panel = {who: acc for who, acc in _panel(*NEW[args.fetch]).items()
                     if acc not in seen}
            listing.write_text(json.dumps(panel, ensure_ascii=False), encoding="utf-8")
            sys.stdout.write(f"{len(panel)} circulaires\n")
        return d212.fetch(args.fetch)
    panels = {name: json.loads((d212.TEXTS / f"{name}.json").read_text(encoding="utf-8"))
              for name in (*KNOWN, *NEW) if (d212.TEXTS / f"{name}.json").exists()}
    if not panels:
        sys.stderr.write("aucun texte lu\n")
        return 3
    before = _before()
    results = {name: report(targets, before)
               for name, targets in {"HD": HD, **panels}.items()}
    for name, result in results.items():
        sys.stdout.write(f"{name}: {json.dumps(result['count'])}\n")
    (d212.PHASE0 / "numero-du-bulletin.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
