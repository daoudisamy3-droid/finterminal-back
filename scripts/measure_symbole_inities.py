"""D107 — sur quel symbole d'un émetteur tombent ses achats d'initiés.

    python -m scripts.measure_symbole_inities --zip <form345.zip> --tickers <f.json>
        [--json <f>]

LECTURE SEULE, hors réseau : le jeu trimestriel Form 345 et
`company_tickers_exchange.json` de la SEC, déjà téléchargés. Règles R0, R1, R2
et critères K0 à K3 : `docs/phase0/symbole-inities.md` §2, poussés avant la
lecture. Sortie 3, rien d'écrit, si un des deux fichiers ne se lit pas.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import zipfile
from collections import Counter

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm

LISTED = {"Nasdaq", "NYSE", "CBOE"}
# Les 50 premières lignes servies le 2026-12-06 (MCP, jeu `2026q1`).
SERVED = (
    "NAVN EIKN SGP ALKT SSP GENB AKTS LYEL ALMS LRMR SRZNW AHCO HTGC KRRO MANE "
    "EML ONCY SPG-PJ BLCO LXRX NEWTP OFIX BETRW CABA MPB RMCF CLYM CNVS CWBC FFIN "
    "NCDL PMN SNDA SPRU THM YORW AVBC COCHW ENR GO JAN KLTR NYC ONEW RAL RXO SONO "
    "TSLX AMRZ AUBN"
).split()
CONTROLS = ("HTGC", "SPG", "NEWT", "SRZN", "BETR", "COCH")
# Servi, mais sorti du fichier SEC depuis : remis pour L4.
EXTRA = ((1824893, "Surrozen, Inc./DE", "SRZNW", "Nasdaq"),)


def declared_counts(zf: zipfile.ZipFile) -> dict[int, list[set[str]]]:
    """Par CIK, les jetons du symbole déclaré de chaque dépôt."""
    out: dict[int, list[set[str]]] = {}
    with zf.open("SUBMISSION.tsv") as handle:
        for row in csv.DictReader(
            io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
        ):
            try:
                cik = int(row.get("ISSUERCIK") or "")
            except ValueError:
                continue
            text = (row.get("ISSUERTRADINGSYMBOL") or "").upper().replace(".", "-")
            out.setdefault(cik, []).append(set(re.findall(r"[A-Z0-9-]+", text)))
    return out


def r2(symbols: list[str], filings: list[set[str]]) -> str | None:
    named = Counter(s for tokens in filings for s in tokens if s in symbols)
    if not named:
        return None
    top = max(named.values())
    return min((s for s, n in named.items() if n == top), key=lambda s: (len(s), s))


def other_paper_shape(symbol: str, siblings: list[str]) -> bool:
    if re.search(r"-[PWUR]", symbol):
        return True
    return len(symbol) == 5 and symbol[-1] in "WPRU" and symbol[:4] in siblings


def r3(symbols: list[str], filings: list[set[str]]) -> str | None:
    """§3 : la forme d'abord, la déclaration entre ce qui reste."""
    kept = [s for s in symbols if not other_paper_shape(s, symbols)] or symbols
    return kept[0] if len(kept) == 1 else r2(kept, filings)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", required=True)
    parser.add_argument("--tickers", required=True)
    parser.add_argument("--json")
    args = parser.parse_args()
    try:
        payload = open(args.zip, "rb").read()
        listing = json.load(open(args.tickers, encoding="utf-8"))["data"]
        aggregates, window = rdm.read_form345(payload)
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            declared = declared_counts(zf)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        print(f"illisible : {type(exc).__name__}", file=sys.stderr)
        return 3

    by_cik: dict[int, list[str]] = {}
    for cik, _name, ticker, exchange in [*listing, *EXTRA]:
        if exchange in LISTED:
            by_cik.setdefault(int(cik), []).append(str(ticker).upper())
    for symbols in by_cik.values():
        symbols.sort()
    scope = sorted((s, c) for c, symbols in by_cik.items() for s in symbols)
    primary = dm.primary_tickers(scope)
    cik_of = {s: c for s, c in scope}

    present = [s for s in SERVED if s in cik_of]
    reproduced = [s for s in present if by_cik[cik_of[s]][-1] == s]
    buyers = [c for c in aggregates if c in by_cik]
    several = [c for c in buyers if len(by_cik[c]) > 1]
    rows = []
    for cik in several:
        symbols = by_cik[cik]
        rows.append(
            {
                "cik": cik,
                "symboles": symbols,
                "acheteurs": dm.count_buyers(aggregates[cik]),
                "r0": symbols[-1],
                "r1": next(s for s in symbols if s in primary),
                "r2": r2(symbols, declared.get(cik, [])),
                "r3": r3(symbols, declared.get(cik, [])),
                "declare": Counter(
                    " ".join(sorted(t)) for t in declared.get(cik, [])
                ).most_common(4),
            }
        )
    resolved = [r for r in rows if r["r2"]]
    picked = {r["r2"] for r in resolved}
    report = {
        "fenetre": [str(window[0]), str(window[1])],
        "perimetre_approche": {"symboles": len(scope), "cik": len(by_cik)},
        "emetteurs_acheteurs": len(aggregates),
        "dans_le_perimetre": len(buyers),
        "a_plusieurs_symboles": len(several),
        "K0": {
            "servis_presents": len(present),
            "reproduits_par_r0": len(reproduced),
            "non_reproduits": sorted(set(present) - set(reproduced)),
            "absents": sorted(set(SERVED) - set(present)),
        },
        "K1": {"resolus": len(resolved), "sur": len(rows)},
        "K2": {s: s in picked for s in CONTROLS},
        "K3": [r["r2"] for r in resolved if other_paper_shape(r["r2"], r["symboles"])],
        "r0_differe_de_r2": sum(1 for r in resolved if r["r0"] != r["r2"]),
        "r1_differe_de_r2": [r for r in resolved if r["r1"] != r["r2"]],
        "non_resolus": [r for r in rows if not r["r2"]],
        "L1": {"resolus": sum(1 for r in rows if r["r3"]), "sur": len(rows)},
        "L2": [
            r["r3"]
            for r in rows
            if r["r3"]
            and other_paper_shape(r["r3"], r["symboles"])
            and not all(other_paper_shape(s, r["symboles"]) for s in r["symboles"])
        ],
        "L3_r1_differe_de_r3": [r for r in rows if r["r3"] and r["r1"] != r["r3"]],
        "L4": {s: any(r["r3"] == s for r in rows) for s in CONTROLS},
        "r3_non_resolus": [r for r in rows if not r["r3"]],
    }
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text + "\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
