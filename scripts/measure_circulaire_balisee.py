"""D203-27 : l'annuelle cachee par une lettre, ou par une convocation balisee.

    python -m scripts.measure_circulaire_balisee --fetch 2026   # lit la SEC, fige ce que disent les documents
    python -m scripts.measure_circulaire_balisee --fetch 2024   # le panel neuf, une fois la regle figee
    python -m scripts.measure_circulaire_balisee --panel 2022   # le troisieme panel : l'index de 2021 et 2022
    python -m scripts.measure_circulaire_balisee --fetch 2022   # puis ses documents
    python -m scripts.measure_circulaire_balisee                # rejoue le choix sur les gels
    python -m scripts.measure_circulaire_balisee --chain        # C2 : lit quinze circulaires en entier

Protocole : docs/phase0/circulaire-balisee.md. Population : le gel de D203-18. « Avant » est la regle de
D203-26, rejouee sur les memes documents.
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
from scripts.measure_circulaire_lue import choice, index_of
from scripts.measure_mauvaise_circulaire import RAW, ROOT, fetch_panel, get, read_both

OUT = ROOT / "circulaire-balisee.json"
CHAIN = ROOT / "circulaire-balisee-lecture.json"
INDEX_2022 = ROOT / "circulaire-balisee-panel-2022.json"


def frozen(panel: str) -> Any:
    return ROOT / f"circulaire-balisee-{panel}.json"


def describe(text: str) -> dict[str, Any]:
    start = text[:20_000]
    return {"kind": governance.circular_kind(text), "chars": len(text),
            "annual": len(governance._ANNUAL_MEETING.findall(start)),
            "special": len(governance._SPECIAL_MEETING.findall(start)),
            "pay": len(governance._PAY_TABLE_TITLE.findall(text))}


def read_panel(companies: dict[str, Any]) -> dict[str, Any]:
    """Les documents que l'API lirait, dans son ordre."""

    def company(item: tuple[str, dict[str, Any]]) -> tuple[str, dict[str, Any]]:
        ticker, entry = item
        read: dict[str, Any] = {}
        for row in governance.circulars_to_read(index_of(entry)):
            started = time.monotonic()
            text = governance.document_text(get(row["document_url"]).decode("utf-8", "replace"))
            seen = describe(text)
            read[row["accession_number"]] = seen | {
                "filed": row["filed_date"], "form": row["form"],
                "seconds": round(time.monotonic() - started, 2),
                "start": "" if seen["kind"] == "annual" else text[600:1800]}
            recent = entry["recent"]
            at = recent["accessionNumber"].index(row["accession_number"])
            if len(read) == 1 and recent["isInlineXBRL"][at] and seen["kind"] not in governance.NOT_ANNUAL:
                break  # balisee et annuelle : rien d'autre ne peut etre choisi
        return ticker, read

    with ThreadPoolExecutor(12) as pool:  # le debit reste celui de `get`, sept requetes par seconde
        return {ticker: read for ticker, read in pool.map(company, companies.items()) if read}


def before_choice(entry: dict[str, Any], read: dict[str, Any]) -> dict[str, Any]:
    """La regle de D203-26 : rien de lu chez une balisee, et `None` la ou elle ne tranchait pas."""
    recent = entry["recent"]
    latest = recent["accessionNumber"].index(next(iter(read)))
    index = index_of(entry)
    if recent["isInlineXBRL"][latest]:
        return governance.select_proxy(index)
    kinds = {a: None if d["kind"] == "partial" or (d["kind"] == "special" and d["pay"]) else d["kind"]
             for a, d in read.items()}
    return governance.select_proxy(index, kinds)


def analyse(companies: dict[str, Any], documents: dict[str, Any]) -> dict[str, Any]:
    changed, undecided, marked = {}, {}, 0
    for ticker, read in documents.items():
        entry = companies[ticker]
        latest = next(iter(read))
        is_marked = bool(entry["recent"]["isInlineXBRL"][entry["recent"]["accessionNumber"].index(latest)])
        marked += is_marked
        before = before_choice(entry, read)
        after = governance.select_proxy(index_of(entry), {a: d["kind"] for a, d in read.items()})
        row = {"marked": is_marked, "before": before["accession_number"], "before_filed": before["filed_date"],
               "after": after["accession_number"], "after_filed": after["filed_date"],
               "kinds": [[d["filed"], d["form"], d["kind"], d["chars"], d["pay"]] for d in read.values()]}
        if before["accession_number"] != after["accession_number"]:
            changed[ticker] = row
        elif read[latest]["kind"] != "annual":
            undecided[ticker] = row
    seconds = sorted(next(iter(read.values()))["seconds"] for read in documents.values())
    return {"read": len(documents), "marked_read": marked, "changed": changed, "latest_not_annual_kept": undecided,
            "seconds_first": {"median": seconds[len(seconds) // 2], "p95": seconds[len(seconds) * 95 // 100],
                              "max": seconds[-1]}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=("2022",))
    parser.add_argument("--fetch", choices=("2026", "2024", "2022"))
    parser.add_argument("--chain", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.panel:
        if INDEX_2022.exists():
            return 0
        if not os.environ.get("SEC_EDGAR_USER_AGENT"):
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
            return 3
        try:
            tickers: dict[int, str] = {}
            for row in json.loads(get("https://www.sec.gov/files/company_tickers.json")).values():
                tickers.setdefault(row["cik_str"], row["ticker"])
            with ThreadPoolExecutor(12) as pool:
                panel = fetch_panel((2021, 2022), tickers, pool)
        except OSError as e:
            sys.stdout.write(f"SEC illisible ({type(e).__name__}) : rien ecrit\n")
            return 3
        INDEX_2022.write_text(json.dumps(panel, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    panels = json.loads(RAW.read_text(encoding="utf-8"))["panels"]
    if INDEX_2022.exists():
        panels["2022"] = json.loads(INDEX_2022.read_text(encoding="utf-8"))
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
    for panel in ("2026", "2024", "2022"):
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
        sys.stdout.write(f"{panel}: lues {r['read']} dont balisees {r['marked_read']}, changees {len(r['changed'])}, "
                         f"{r['seconds_first']}\n")
        for label in ("changed", "latest_not_annual_kept"):
            sys.stdout.write(f" {label}\n")
            for ticker, row in sorted(r[label].items()):
                sys.stdout.write(f"  {ticker} balisee={row['marked']} {row['before_filed']} -> {row['after_filed']} "
                                 f"{row['kinds']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
