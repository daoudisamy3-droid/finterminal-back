"""Phase 0 de D212-3 - les resolutions sautees, sans intitule, ou qui n'en sont pas.

Protocole et criteres : `docs/phase0/resolutions-sautees.md`.

    python -m scripts.measure_resolutions_sautees --fetch neuf4  # lit la SEC, une fois
    python -m scripts.measure_resolutions_sautees                # rejoue la regle

Les textes viennent de `scripts.measure_avis_conseil_numero` (`mesures/`, hors du
depot). Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque, si un document reste
illisible, ou si aucun texte n'a ete lu.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_recommandation_conseil as d207

NEW = {"neuf4": "2024/QTR2", "neuf5": "2024/QTR3"}


def _read(text: str, ruled: bool) -> dict[int, str]:
    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    extractor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extractor)
    if ruled:
        governance.read_every_proposal(extractor)
    return {p.number: p.description for p in extractor.extract_voting_proposals(text)}


def report(name: str) -> dict:
    count = dict.fromkeys(("depots", "vides_avant", "vides_apres", "resolutions_avant",
                           "resolutions_apres", "ajoutees", "retirees", "renommees"), 0)
    lines = []
    for who, accession in json.loads(
            (d212.TEXTS / f"{name}.json").read_text(encoding="utf-8")).items():
        text = (d212.TEXTS / f"{accession}.txt").read_text(encoding="utf-8")
        old, new = _read(text, False), _read(text, True)
        count["depots"] += 1
        count["vides_avant"] += not old
        count["vides_apres"] += not new
        count["resolutions_avant"] += len(old)
        count["resolutions_apres"] += len(new)
        count["ajoutees"] += len(new.keys() - old.keys())
        count["retirees"] += len(old.keys() - new.keys())
        count["renommees"] += sum(old[n] != new[n] for n in old.keys() & new.keys())
        changed = {n: [(old.get(n) or "")[:120] or None, new.get(n)]
                   for n in sorted(old.keys() | new.keys()) if old.get(n) != new.get(n)}
        if changed or not new:
            lines.append({"titre": who, "depot": accession, "avant_apres": changed,
                          "titres_vus": sorted(
                              {n for s in governance._proposal_sections(text) for n in s[1]})})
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
            d212.TEXTS.mkdir(parents=True, exist_ok=True)
            d207.PANELS["d2123"] = [NEW[args.fetch]]
            listing.write_text(
                json.dumps(d207._panel("d2123"), ensure_ascii=False), encoding="utf-8")
        return d212.fetch(args.fetch)
    names = [n for n in (*d212.PANELS, *NEW) if (d212.TEXTS / f"{n}.json").exists()]
    if not names:
        sys.stderr.write("aucun texte lu\n")
        return 3
    for name in names:
        result = report(name)
        (d212.PHASE0 / f"resolutions-sautees-{name}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        sys.stdout.write(f"{name}: {json.dumps(result['count'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
