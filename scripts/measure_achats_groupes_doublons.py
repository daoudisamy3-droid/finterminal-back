"""D43-2 — les achats groupés, avant et après la règle des doublons.

    python -m scripts.measure_achats_groupes_doublons [--json <f>]

LECTURE SEULE du jeu trimestriel SEC (`SEC_EDGAR_USER_AGENT` requise, jamais
imprimée). Le jeu est lu par `read_form345`, le code servi ; « avant » recompte
les mêmes achats sans écarter de doublon (acheteurs = déclarants de chaque
achat non nul). Rien n'est écrit en base. Sortie 3, rien d'écrit, si le jeu ne
se lit pas.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import date

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm

OUT = "docs/phase0/achats-groupes-doublons-mesure.json"
# Les émetteurs relus à la main en D43-0 (`docs/phase0/ventes-doublees.md` §3).
WATCH = ["AHCO", "SABR", "GAM", "HTGC", "OSUR", "FMBM", "NBRG", "XSLLU", "REEMF", "GSM", "MLYS"]


def download() -> tuple[str, bytes] | None:
    for quarter in rdm.calendar_quarters(date.today(), 4):
        request = urllib.request.Request(
            rdm.FORM345_URL.format(quarter=quarter),
            headers={"User-Agent": os.environ["SEC_EDGAR_USER_AGENT"]},
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return quarter, response.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            raise
    return None


def before(payload: bytes) -> tuple[dict[int, set[str]], dict[int, int]]:
    """Acheteurs par émetteur, sans écarter de doublon (le code d'avant D43-2)."""
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:

        def rows(name: str):
            with zf.open(name) as handle:
                yield from csv.DictReader(
                    io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
                )

        submissions = {r["ACCESSION_NUMBER"]: r for r in rows("SUBMISSION.tsv")}
        owners: dict[str, set[str]] = {}
        for r in rows("REPORTINGOWNER.tsv"):
            owners.setdefault(r["ACCESSION_NUMBER"], set()).add(
                (r.get("RPTOWNERCIK") or "").strip()
            )
        out: dict[int, set[str]] = {}
        lines: dict[int, int] = {}
        for r in rows("NONDERIV_TRANS.tsv"):
            if (r.get("TRANS_CODE") or "").strip() != "P":
                continue
            if dm._dec(r.get("TRANS_SHARES")) == 0:
                continue
            sub = submissions.get(r["ACCESSION_NUMBER"])
            try:
                cik = int(str((sub or {}).get("ISSUERCIK")).strip())
            except (TypeError, ValueError):
                continue
            out.setdefault(cik, set()).update(o for o in owners.get(r["ACCESSION_NUMBER"], ()) if o)
            lines[cik] = lines.get(cik, 0) + 1
    return out, lines


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default=OUT)
    args = parser.parse_args()
    if not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absente, rien de mesure.\n")
        return 3
    try:
        got = download()
    except Exception as e:  # noqa: BLE001
        sys.stdout.write(f"jeu illisible ({type(e).__name__}), rien d'ecrit.\n")
        return 3
    if got is None:
        sys.stdout.write("aucun jeu publie, rien d'ecrit.\n")
        return 3
    quarter, payload = got

    old_buyers, old_lines = before(payload)
    after, window = rdm.read_form345(payload)

    crossed = sorted(
        (
            {
                "issuer_cik": cik,
                "symbol": after[cik]["symbol"],
                "avant": len(old_buyers[cik]),
                "apres": len(after[cik]["buyers"]),
                "doublons_ecartes": after[cik]["duplicates_excluded"],
            }
            for cik in old_buyers
            if len(old_buyers[cik]) >= 2 and len(after[cik]["buyers"]) < 2
        ),
        key=lambda c: c["issuer_cik"],
    )
    watched = {
        a["symbol"]: {
            "acheteurs_avant": len(old_buyers[cik]),
            "acheteurs_apres": len(a["buyers"]),
            "achats_avant": old_lines[cik],
            "achats_apres": a["transactions"],
            "doublons_ecartes": a["duplicates_excluded"],
            "valeur_apres": float(a["value"]),
        }
        for cik, a in after.items()
        if a["symbol"] in WATCH
    }
    result = {
        "jeu": quarter,
        "fenetre_depots": [str(window[0]), str(window[1])],
        "emetteurs_acheteurs": len(after),
        "achats_avant": sum(old_lines.values()),
        "achats_apres": sum(a["transactions"] for a in after.values()),
        "doublons_ecartes": sum(a["duplicates_excluded"] for a in after.values()),
        "deux_acheteurs_ou_plus_avant": sum(len(b) >= 2 for b in old_buyers.values()),
        "deux_acheteurs_ou_plus_apres": sum(len(a["buyers"]) >= 2 for a in after.values()),
        "passent_sous_deux": len(crossed),
        "emetteurs_passes_sous_deux": crossed,
        "relus_en_d43_0": watched,
    }
    with open(args.json, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    sys.stdout.write(
        f"{quarter} achats {result['achats_avant']} -> {result['achats_apres']} "
        f"doublons {result['doublons_ecartes']} "
        f"deux+ {result['deux_acheteurs_ou_plus_avant']} -> {result['deux_acheteurs_ou_plus_apres']} "
        f"sous_deux {result['passent_sous_deux']}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
