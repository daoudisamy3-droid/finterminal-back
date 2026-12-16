"""Phase 0 de D212-6 - le numero de la resolution ecrit apres son intitule.

Protocole et criteres : `docs/phase0/numero-apres-titre.md`.

    python -m scripts.measure_numero_apres_titre --fetch neuf10  # lit la SEC, une fois
    python -m scripts.measure_numero_apres_titre                 # rejoue la regle

« Avant » est la meme lecture, la regle D212-6 coupee. Les textes sont ceux de
`scripts.measure_avis_conseil_numero` (`mesures/`, hors du depot). Sortie 3 sans rien
ecrire si `EDGAR_IDENTITY` manque, si un document reste illisible, ou sans aucun texte.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_intitules_phrases as d2124
from scripts import measure_recommandation_conseil as d207

NEW = {"neuf10": ("2025/QTR2", 360)}
KNOWN = (*d2124.KNOWN, *d2124.NEW)


def _read(text: str) -> dict[int, list]:
    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    extractor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extractor)
    governance.read_every_proposal(extractor)
    governance.read_board_sentence(extractor)
    return {p.number: [p.description, p.board_recommendation]
            for p in extractor.extract_voting_proposals(text)}


def _before(text: str) -> dict[int, list]:
    rule, governance._titles_before_number = governance._titles_before_number, lambda _: []
    try:
        return _read(text)
    finally:
        governance._titles_before_number = rule


def report(name: str) -> dict:
    count = dict.fromkeys(("depots", "numero_apres", "touches", "ajoutees", "retirees",
                           "renommees", "avis_changes"), 0)
    lines, unread = [], []
    for who, accession in json.loads(
            (d212.TEXTS / f"{name}.json").read_text(encoding="utf-8")).items():
        path = d212.TEXTS / f"{accession}.txt"
        if not path.exists():
            unread.append([who, accession])
            continue
        text = path.read_text(encoding="utf-8")
        count["depots"] += 1
        after = governance._titles_before_number(text.replace("\xa0", " "))
        if not after:
            continue
        count["numero_apres"] += 1
        old, new = _before(text), _read(text)
        both = old.keys() & new.keys()
        count["touches"] += old != new
        count["ajoutees"] += len(new.keys() - old.keys())
        count["retirees"] += len(old.keys() - new.keys())
        count["renommees"] += sum(old[n][0] != new[n][0] for n in both)
        count["avis_changes"] += sum(old[n][1] != new[n][1] for n in both)
        lines.append({"titre": who, "depot": accession, "avant": old,
                      "apres": new if new != old else "identique",
                      "numeros_apres": sorted({n for s in after for n in s[1]})})
    return {"count": count, "lignes": lines, "illisibles": unread}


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
            quarter, d207.SIZE = NEW[args.fetch]
            d207.PANELS["d2126"] = [quarter]
            seen = {acc for n in KNOWN for acc in json.loads(
                (d212.TEXTS / f"{n}.json").read_text(encoding="utf-8")).values()}
            panel = {who: acc for who, acc in d207._panel("d2126").items() if acc not in seen}
            listing.write_text(json.dumps(panel, ensure_ascii=False), encoding="utf-8")
        return d212.fetch(args.fetch)
    names = [n for n in (*KNOWN, *NEW) if (d212.TEXTS / f"{n}.json").exists()]
    if not names:
        sys.stderr.write("aucun texte lu\n")
        return 3
    results = {name: report(name) for name in names}
    for name, result in results.items():
        sys.stdout.write(f"{name}: {json.dumps(result['count'])}\n")
    (d212.PHASE0 / "numero-apres-titre.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
