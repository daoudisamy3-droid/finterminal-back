"""Phase 0 de D212-8 - un « pour » du conseil servi sur un vote de frequence.

Protocole et criteres : `docs/phase0/vote-de-frequence.md`.

    python -m scripts.measure_vote_de_frequence --fetch neuf13  # lit la SEC, une fois
    python -m scripts.measure_vote_de_frequence                 # rejoue la regle (20 min)

« Avant » est la meme lecture, la regle coupee. Les textes sont ceux de
`scripts.measure_avis_conseil_numero` (`mesures/`, hors du depot). Sortie 3 sans rien
ecrire si `EDGAR_IDENTITY` manque, si un document reste illisible, ou sans aucun texte.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_numero_du_bulletin as d2127
from scripts import measure_recommandation_conseil as d207

NEW = {"neuf13": ("2023/QTR2", 150)}
KNOWN = (*d2127.KNOWN, *d2127.NEW)
# Une phrase d'avis qui parle de duree, sous un intitule qui n'en dit rien (C3).
DURATION = re.compile(
    r"(?:one|two|three|1|2|3|every|each)[\W_]*years?\b|frequency"
    r"|\bannual(?:ly)?\b(?! (?:meeting|report|general|incentive|stock|cash|bonus))", re.I)


def report(name: str) -> dict:
    count = dict.fromkeys(("depots", "votes_de_frequence", "retires", "autres_changes",
                           "a_relire"), 0)
    removed, others, doubtful = [], [], []
    rule = governance._chooses_a_frequency
    for who, accession in json.loads(
            (d212.TEXTS / f"{name}.json").read_text(encoding="utf-8")).items():
        path = d212.TEXTS / f"{accession}.txt"
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        count["depots"] += 1
        governance._chooses_a_frequency = lambda _: False
        try:
            before = d2127._read(text, governance)
        finally:
            governance._chooses_a_frequency = rule
        votes = {n for n, (title, _) in before.items() if rule(title)}
        count["votes_de_frequence"] += len(votes)
        # Sans vote de frequence, la regle ne joue pas : une lecture suffit.
        after = d2127._read(text, governance) if votes else before
        advice = governance.board_advice(text)
        for number, (title, said) in before.items():
            sentences = [" ".join(s.split())[:300] for _, s in advice.get(number, ())]
            line = {"titre": who, "depot": accession, "numero": number, "intitule": title,
                    "avant": said, "apres": after[number][1], "phrases": sentences[:3]}
            if after[number] != before[number]:
                (removed if number in votes else others).append(line)
            elif name in NEW and said and any(DURATION.search(s) for s in sentences):
                doubtful.append(line)
    count |= {"retires": len(removed), "autres_changes": len(others), "a_relire": len(doubtful)}
    return {"count": count, "retires": removed, "autres": others, "a_relire": doubtful}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=sorted(NEW))
    parser.add_argument("--panel", help="un seul panel, sans rien ecrire dans docs/")
    args = parser.parse_args()
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stderr.write("EDGAR_IDENTITY absente\n")
            return 3
        listing = d212.TEXTS / f"{args.fetch}.json"
        if not listing.exists():
            quarter, d207.SIZE = NEW[args.fetch]
            d207.PANELS["d2128"] = [quarter]
            seen = {acc for n in KNOWN for acc in json.loads(
                (d212.TEXTS / f"{n}.json").read_text(encoding="utf-8")).values()}
            panel = {who: acc for who, acc in d207._panel("d2128").items() if acc not in seen}
            listing.write_text(json.dumps(panel, ensure_ascii=False), encoding="utf-8")
            sys.stdout.write(f"{len(panel)} circulaires\n")
        return d212.fetch(args.fetch)
    names = [n for n in ([args.panel] if args.panel else (*KNOWN, *NEW))
             if (d212.TEXTS / f"{n}.json").exists()]
    if not names:
        sys.stderr.write("aucun texte lu\n")
        return 3
    results = {name: report(name) for name in names}
    for name, result in results.items():
        sys.stdout.write(f"{name}: {json.dumps(result['count'])}\n")
    target = (d212.TEXTS.parent / f"vote-de-frequence-{args.panel}.json" if args.panel
              else d212.PHASE0 / "vote-de-frequence.json")
    target.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
