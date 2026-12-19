"""D203-26 (3) : lire la derniere circulaire quand l'index ne dit pas si elle est l'annuelle.

    python -m scripts.measure_circulaire_lue --fetch 2026   # lit la SEC, fige les textes utiles
    python -m scripts.measure_circulaire_lue --fetch 2024   # le panel neuf, a ouvrir une fois la regle figee
    python -m scripts.measure_circulaire_lue                # rejoue le choix sur les gels
    python -m scripts.measure_circulaire_lue --chain        # C2 : lit quinze circulaires en entier

Protocole : docs/phase0/circulaire-lue.md. Population : le gel de D203-18.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from typing import Any

from app.services import governance
from scripts.measure_mauvaise_circulaire import COLUMNS, RAW, ROOT, get, read_both

OUT = ROOT / "circulaire-lue.json"
CHAIN = ROOT / "circulaire-lue-lecture.json"


def frozen(panel: str) -> Any:
    return ROOT / f"circulaire-lue-{panel}.json"


def index_of(company: dict[str, Any]) -> dict[str, Any]:
    return {"cik": company["cik"], "filings": {"recent": company["recent"]}}


def read_panel(companies: dict[str, Any]) -> dict[str, Any]:
    """Chaque document que la regle demande, dans l'ordre ou elle le demande."""

    def company(item: tuple[str, dict[str, Any]]) -> tuple[str, dict[str, Any]]:
        ticker, entry = item
        read: dict[str, Any] = {}
        for row in governance.circulars_to_read(index_of(entry)):
            started = time.monotonic()
            raw = get(row["document_url"])
            text = governance.document_text(raw.decode("utf-8", "replace"))
            read[row["accession_number"]] = {
                "kind": governance.circular_kind(text), "chars": len(text), "bytes": len(raw),
                "seconds": round(time.monotonic() - started, 2), "filed": row["filed_date"],
                "form": row["form"], "start": text[:1500]}
        return ticker, read

    with ThreadPoolExecutor(12) as pool:  # le debit reste celui de `get`, sept requetes par seconde
        return {ticker: read for ticker, read in pool.map(company, companies.items()) if read}


def analyse(companies: dict[str, Any], documents: dict[str, Any]) -> dict[str, Any]:
    changed, kept = {}, {}
    for ticker, read in documents.items():
        index = index_of(companies[ticker])
        kinds = {accession: d["kind"] for accession, d in read.items()}
        before = governance.select_proxy(index)
        after = governance.select_proxy(index, kinds)
        row = {"before": before["accession_number"], "before_filed": before["filed_date"],
               "after": after["accession_number"], "after_filed": after["filed_date"],
               "kinds": [[d["filed"], d["form"], d["kind"]] for d in read.values()]}
        (kept if before["accession_number"] == after["accession_number"] else changed)[ticker] = row
    return {"read": len(documents), "changed": changed, "kept": kept}


def choice(company: dict[str, Any], accession: str) -> dict[str, Any]:
    """L'index reduit a une circulaire, pour que `read_both` la lise telle quelle."""
    recent = company["recent"]
    at = recent["accessionNumber"].index(accession)
    return {c: [recent[c][at]] for c in COLUMNS} | {"form": [governance.PROXY_FORM]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", choices=("2026", "2024"))
    parser.add_argument("--chain", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    panels = json.loads(RAW.read_text(encoding="utf-8"))["panels"]
    if args.fetch:
        target = frozen(args.fetch)
        if target.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("SEC_EDGAR_USER_AGENT"):
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
            return 3
        try:
            documents = read_panel(panels[args.fetch]["companies"])
        except OSError as e:
            sys.stdout.write(f"SEC illisible ({type(e).__name__}) : rien ecrit\n")
            return 3
        target.write_text(json.dumps(
            {"read_at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "documents": documents},
            ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
        return 0
    result = {}
    for panel in ("2026", "2024"):
        if frozen(panel).exists():
            documents = json.loads(frozen(panel).read_text(encoding="utf-8"))["documents"]
            result[panel] = analyse(panels[panel]["companies"], documents)
    if args.chain:
        changed = sorted(result["2026"]["changed"].items())
        step = max(1, len(changed) / 15)
        sample = [changed[int(i * step)] for i in range(min(15, len(changed)))]
        companies = panels["2026"]["companies"]
        jobs = [(f"{t} {side}", {"cik": companies[t]["cik"], "recent": choice(companies[t], row[side])})
                for t, row in sample for side in ("before", "after")]
        with ProcessPoolExecutor(3) as pool:  # trois lecteurs : sous le debit de la SEC
            read = {label: r["after"] for label, r in pool.map(read_both, jobs)}
        CHAIN.write_text(json.dumps(read, indent=1) + "\n", encoding="utf-8")
        return 0
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel, r in result.items():
        sys.stdout.write(f"{panel}: lues {r['read']}, changees {len(r['changed'])}\n")
        for ticker, row in sorted(r["changed"].items()):
            sys.stdout.write(f"  {ticker} {row['before_filed']} -> {row['after_filed']} {row['kinds']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
