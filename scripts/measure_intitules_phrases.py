"""Phase 0 de D212-4 - une phrase du mode d'emploi servie comme intitule de resolution.

Protocole et criteres : `docs/phase0/intitules-phrases.md`.

    python -m scripts.measure_intitules_phrases --fetch neuf6  # lit la SEC, une fois
    python -m scripts.measure_intitules_phrases                # rejoue la regle

« Avant » est la meme lecture, la regle D212-4 coupee. Les textes sont ceux de
`scripts.measure_resolutions_sautees` (`mesures/`, hors du depot). Sortie 3 sans rien
ecrire si `EDGAR_IDENTITY` manque, si un document reste illisible, ou sans aucun texte.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_recommandation_conseil as d207
from scripts import measure_resolutions_sautees as d2123

NEW = {"neuf6": "2023/QTR2", "neuf7": "2023/QTR1", "neuf8": "2022/QTR2",
       "neuf9": "2022/QTR1"}
SIZES = {"neuf8": 120, "neuf9": 120}
KNOWN = (*d212.PANELS, *d2123.NEW)


def _before(text: str) -> dict[int, str]:
    rule, governance._names_no_subject = governance._names_no_subject, lambda _: False
    try:
        return d2123._read(text, True)
    finally:
        governance._names_no_subject = rule


def report(name: str) -> dict:
    count = dict.fromkeys(("depots", "resolutions", "phrases", "remplacees", "nulles"), 0)
    lines, kept, unread = [], [], []
    for who, accession in json.loads(
            (d212.TEXTS / f"{name}.json").read_text(encoding="utf-8")).items():
        path = d212.TEXTS / f"{accession}.txt"
        if not path.exists():  # edgartools ne rend pas ce depot, relu deux fois
            unread.append([who, accession])
            continue
        text = path.read_text(encoding="utf-8")
        old, new = _before(text), d2123._read(text, True)
        count["depots"] += 1
        count["resolutions"] += len(new)
        for n in sorted(old.keys() | new.keys()):
            if old.get(n) == new.get(n):
                if not governance._is_title(old[n]):
                    kept.append([who, n, old[n]])
                continue
            count["phrases"] += 1
            count["remplacees" if new.get(n) else "nulles"] += 1
            lines.append([who, accession, n, old.get(n), new.get(n)])
    # `gardees` : les intitules laisses tels quels qui ne se lisent pas comme un titre (C2).
    return {"count": count, "changees": lines, "gardees": kept, "illisibles": unread}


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
            d207.PANELS["d2124"] = [NEW[args.fetch]]
            d207.SIZE = SIZES.get(args.fetch, d207.SIZE)
            listing.write_text(
                json.dumps(d207._panel("d2124"), ensure_ascii=False), encoding="utf-8")
        return d212.fetch(args.fetch)
    names = [n for n in (*KNOWN, *NEW) if (d212.TEXTS / f"{n}.json").exists()]
    if not names:
        sys.stderr.write("aucun texte lu\n")
        return 3
    for name in names:
        result = report(name)
        (d212.PHASE0 / f"intitules-phrases-{name}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        sys.stdout.write(f"{name}: {json.dumps(result['count'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
