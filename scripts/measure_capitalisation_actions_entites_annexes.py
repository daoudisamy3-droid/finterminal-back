"""D111-0, mesures hors critère (`docs/phase0/capitalisation-actions-entites.md` §3).

    python -m scripts.measure_capitalisation_actions_entites_annexes

1. Sur tout le périmètre du gel, un dépôt 10-Q / 10-K d'août à novembre portant
   un fait nu de page de garde entre-t-il dans un cadre, selon qu'il a des
   co-déclarants (`aciks`) ou non. Hors réseau : gel D111-0 et `mesures/fsn/`.
2. `companyfacts` de quatre émetteurs : leur dernier point de page de garde.
   Quatre requêtes SEC, contact lu dans l'environnement, jamais imprimé.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import urllib.request
import zipfile

GEL = "docs/phase0/capitalisation-actions-entites-gel.json"
TAG = "EntityCommonStockSharesOutstanding"
MONTHS = ("2026_08", "2026_09", "2026_10", "2026_11")
WITNESSES = (("DUK", 1326160), ("PLD", 1045609), ("NEE", 753308), ("CTNT", 1951667))


def frames_by_coregistrants() -> dict[str, list[int]]:
    gel = json.load(open(GEL, encoding="utf-8"))
    accns: dict[int, set[str]] = {}
    for quarter, rows in gel["frames"].items():
        if quarter.endswith("_size"):
            continue
        for cik, row in rows.items():
            accns.setdefault(int(cik), set()).add(row["accn"])
    stats: dict[str, list[int]] = {}
    for month in MONTHS:
        with zipfile.ZipFile(f"mesures/fsn/{month}_notes.zip") as zf:
            subs = {}
            reader = csv.DictReader(
                io.TextIOWrapper(zf.open("sub.tsv"), encoding="utf-8", errors="replace"),
                delimiter="\t", quoting=csv.QUOTE_NONE,
            )
            for row in reader:
                if row["form"] in ("10-Q", "10-K") and int(row["cik"]) in accns:
                    subs[row["adsh"]] = (int(row["cik"]), bool(re.findall(r"\d+", row.get("aciks") or "")))
            nude: set[str] = set()
            with zf.open("num.tsv") as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
                idx = {n: i for i, n in enumerate(text.readline().rstrip("\r\n").split("\t"))}
                for line in text:
                    if TAG not in line:
                        continue
                    c = line.rstrip("\r\n").split("\t")
                    if c[idx["tag"]] == TAG and c[idx["adsh"]] in subs \
                            and c[idx["dimn"]] in ("", "0") and not c[idx["coreg"]]:
                        nude.add(c[idx["adsh"]])
            for adsh in nude:
                cik, co = subs[adsh]
                s = stats.setdefault("with_coregistrants" if co else "without_coregistrant", [0, 0])
                s[0] += 1
                s[1] += adsh in accns[cik]
    return stats


def companyfacts_tail() -> dict[str, list]:
    agent = os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")
    if not agent:
        return {}
    out = {}
    for symbol, cik in WITNESSES:
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
        req = urllib.request.Request(url, headers={"User-Agent": agent})
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read())
        points = data["facts"]["dei"][TAG]["units"]["shares"]
        out[symbol] = [(p["end"], p["val"], p.get("form"), p.get("frame"))
                       for p in sorted(points, key=lambda p: p["end"])[-2:]]
    return out


def main() -> int:
    for key, (n, framed) in frames_by_coregistrants().items():
        print(f"{key}: {framed} / {n} depots dans un cadre")
    for symbol, tail in companyfacts_tail().items():
        print(symbol, tail)
    return 0


if __name__ == "__main__":
    sys.exit(main())
