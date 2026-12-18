"""D203-22 : les passages d'une circulaire releves une fois, memes lectures, moins de temps.

    python -m scripts.measure_passages_relus --fetch 0/4   # lit une part a la SEC, deux chaines
    python -m scripts.measure_passages_relus               # reunit les parts et juge les criteres

Quatre parts au plus a la fois, pour la memoire du poste. Protocole et criteres :
docs/phase0/passages-relus.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any

from app.services import governance
from scripts import measure_paie_seul_montant as d21
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

OUT = ROOT / "passages-relus.json"
PARTS = ROOT.parent.parent / "mesures" / "d20322_parts"
BEFORE = "7265ec9f"
SLOWEST = ("FOCL", "EVFM", "SURG")


def panel() -> list[tuple[str, dict]]:
    """Les temoins de D203-21, ses trois plus lentes, puis une societe sur deux de son panel."""
    listed = json.loads(d21.LIST.read_text(encoding="utf-8"))
    first = [*d21.CONTROL, *SLOWEST]
    others = [s for s in listed if s not in first]
    return [(s, listed[s]) for s in (*first, *others[::2])]


def read(rules: Any, chain: Any, body: bytes) -> dict:
    import lxml.html

    tree = lxml.html.fromstring(body)  # un arbre neuf par chaine : rien n'est deja releve
    started = time.perf_counter()
    executives = base._rows(chain.extract_summary_compensation(tree))
    directors = base._rows(chain.extract_director_compensation(tree))
    unread = rules.unread_pay_rows(executives, chain, tree)
    return {"seconds": round(time.perf_counter() - started, 2), "unread": unread,
            "executives": executives, "directors": directors}


def fetch(part: int, parts: int) -> dict:
    base.BEFORE = BEFORE
    old = base._governance_before()
    chains = {"before": (old, base._extractor(old)), "after": (governance, base._extractor(governance))}
    found = {}
    for n, (symbol, row) in enumerate(panel()[part::parts]):
        body = get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                   f"{row['accession'].replace('-', '')}/{row['document']}")
        # L'ordre alterne : la seconde lecture profite sinon toujours d'un processus chaud.
        sides = ("before", "after") if n % 2 else ("after", "before")
        both = {side: read(*chains[side], body) for side in sides}
        fields = ("executives", "directors", "unread")
        found[symbol] = {"accession": row["accession"], "bytes": len(body),
                         "seconds": [both["before"]["seconds"], both["after"]["seconds"]],
                         "rows": [len(both["after"][f]) for f in fields[:2]],
                         "different": [f for f in fields if both["before"][f] != both["after"][f]]}
    return found


def analyse(companies: dict) -> dict:
    gaps = sorted((round(c["seconds"][1] - c["seconds"][0], 2), s) for s, c in companies.items())
    return {"companies": len(companies),
            "served": [sum(bool(c["rows"][i]) for c in companies.values()) for i in (0, 1)],
            "C1_different": {s: c["different"] for s, c in companies.items() if c["different"]},
            "C2_focl": companies["FOCL"]["seconds"],
            "C3_worst_gaps": gaps[-3:], "best_gaps": gaps[:3],
            "seconds_total": [round(sum(c["seconds"][i] for c in companies.values()), 1) for i in (0, 1)],
            "slowest_after": sorted(((c["seconds"][1], s) for s, c in companies.items()), reverse=True)[:3]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch")
    args = parser.parse_args(argv)
    PARTS.mkdir(parents=True, exist_ok=True)
    if args.fetch:
        if not os.environ.get("SEC_EDGAR_USER_AGENT"):
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
            return 3
        part, parts = map(int, args.fetch.split("/"))
        try:
            found = fetch(part, parts)
        except OSError as e:
            sys.stdout.write(f"SEC illisible ({type(e).__name__}: {e}) : rien ecrit\n")
            return 3
        (PARTS / f"fetch-{part}.json").write_text(json.dumps(found), encoding="utf-8")
        sys.stdout.write(f"part {args.fetch} : {len(found)} circulaires\n")
        return 0
    companies: dict = {}
    for path in sorted(PARTS.glob("fetch-*.json")):
        companies |= json.loads(path.read_text(encoding="utf-8"))
    if missing := {s for s, _ in panel()} - set(companies):
        sys.stdout.write(f"{len(missing)} circulaires pas encore lues : rien ecrit\n")
        return 3
    result = analyse(companies)
    OUT.write_text(json.dumps({"result": result, "companies": companies}, separators=(",", ":")) + "\n",
                   encoding="utf-8")
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
