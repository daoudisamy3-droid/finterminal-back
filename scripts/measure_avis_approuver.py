"""Phase 0 de D212-12 - « The Board recommends a vote to approve », sans « FOR » ecrit.

Protocole et criteres : `docs/phase0/avis-approuver.md`.

    python -m scripts.measure_avis_approuver --fetch neuf21  # lit la SEC, une fois (puis neuf22)
    python -m scripts.measure_avis_approuver --panel neuf21  # un panel, compare avant et apres
    python -m scripts.measure_avis_approuver                 # tous les textes, ecrit docs/

« Avant » est le meme code, la tournure neuve desactivee : elle ne sert que les resolutions
restees sans avis, donc un texte qui ne la porte pas, ou dont chaque avis est lu, ne peut pas changer.
Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque, si un document reste illisible, ou sans
aucun texte.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_chiffres_romains as d2125
from scripts import measure_intitules_coupes as d21211
from scripts import measure_numero_du_bulletin as d2127

QUERIES = ("Board recommends a vote to approve", "Board recommends that you vote in favor",
           "Board recommends that stockholders ratify", "Board recommends that shareholders approve")
NEW = {"neuf21": ("2025-01-01", "2026-12-18"), "neuf22": ("2023-01-01", "2024-12-31")}
SIZE = 120
WORKERS = 7
_NEVER = re.compile(r"(?!)")


def _one(accession: str) -> tuple[str, dict | None]:
    """Avant, apres et les phrases ; `None` si le texte ne porte pas la tournure."""
    text = (d212.TEXTS / f"{accession}.txt").read_text(encoding="utf-8")
    rule = governance._SAYS_APPROVE
    if not rule.search(text):
        return accession, None
    governance._SAYS_APPROVE = _NEVER
    try:
        before = d2127._read(text, governance)
    finally:
        governance._SAYS_APPROVE = rule
    silent = any(said is None and not governance._chooses_a_frequency(title)
                 for title, said in before.values())
    after = d2127._read(text, governance) if silent else before
    said = governance.board_advice(text, rule) if before != after else {}
    return accession, {"avant": before, "apres": after, "phrases": {
        n: [" ".join(s.split())[:300] for _, s in rows][:3] for n, rows in said.items()}}


def report(accessions: list[str]) -> dict:
    accessions = sorted(accessions, key=lambda a: -(d212.TEXTS / f"{a}.txt").stat().st_size)
    with ProcessPoolExecutor(WORKERS) as pool:
        read = dict(pool.map(_one, accessions))
    count = dict.fromkeys(("circulaires", "avec_la_tournure", "resolutions", "sans_avis_avant",
                           "sans_avis_apres", "ajoutees_ou_retirees", "renommees", "avis_gagnes",
                           "avis_perdus_ou_inverses"), 0)
    count["circulaires"] = len(read)
    lines = []
    for accession, row in sorted(read.items()):
        if row is None:
            continue
        old, now = row["avant"], row["apres"]
        count["avec_la_tournure"] += 1
        count["resolutions"] += len(now)
        count["ajoutees_ou_retirees"] += len(old.keys() ^ now.keys())
        for n in sorted(old.keys() & now.keys()):
            (was, said), (title, says) = old[n], now[n]
            count["sans_avis_avant"] += said is None
            count["sans_avis_apres"] += says is None
            count["renommees"] += was != title
            count["avis_gagnes"] += said is None and says is not None
            count["avis_perdus_ou_inverses"] += said is not None and said != says
            if said != says:
                lines.append({"depot": accession, "numero": n, "intitule": title, "avant": said,
                              "apres": says, "phrases": row["phrases"].get(n, [])})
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
    target = (d212.TEXTS.parent / f"avis-approuver-{args.panel}.json" if args.panel
              else d212.PHASE0 / "avis-approuver.json")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
