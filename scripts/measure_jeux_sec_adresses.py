"""D56 — où la SEC range-t-elle ses jeux trimestriels (Form 345 et 13F) ?

    python -m scripts.measure_jeux_sec_adresses

LECTURE SEULE de `www.sec.gov` (`SEC_EDGAR_USER_AGENT` requise, jamais
imprimée). Trois relevés : les liens ZIP des deux pages officielles, le statut
`HEAD` de chaque jeu récent aux deux racines, et les colonnes des TSV lus par le
code, jeu déplacé contre jeu resté en place. Sortie 3, rien d'écrit, si une page
ou un jeu ne se lit pas.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile

OUT = "docs/phase0/jeux-sec-adresses.json"
SITE = "https://www.sec.gov"
PAGES = {
    "form345": SITE + "/data-research/sec-markets-data/insider-transactions-data-sets",
    "13f": SITE + "/data-research/sec-markets-data/form-13f-data-sets",
}
ROOTS = ("datastandardsinnovation", "structureddata")
FOLDERS = {"form345": "insider-transactions-data-sets", "13f": "form-13f-data-sets"}
NAMES = {
    "form345": ("2025q4_form345", "2026q1_form345", "2026q2_form345", "2026q3_form345"),
    "13f": (
        "01sep2025-30nov2025_form13f",
        "01dec2025-28feb2026_form13f",
        "01mar2026-31may2026_form13f",
        "01jun2026-31aug2026_form13f",
    ),
}
# Le dernier jeu à l'ancienne adresse, puis les jeux déplacés.
COMPARED = {
    "form345": ("2026q1_form345", "2026q2_form345", "2026q3_form345"),
    "13f": ("01mar2026-31may2026_form13f", "01jun2026-31aug2026_form13f"),
}
TABLES = {
    "form345": (
        "SUBMISSION.tsv",
        "REPORTINGOWNER.tsv",
        "NONDERIV_TRANS.tsv",
        "FOOTNOTES.tsv",
    ),
    "13f": ("SUBMISSION.tsv", "INFOTABLE.tsv"),
}


def open_sec(url: str, method: str = "GET"):
    time.sleep(0.2)  # bien sous la limite SEC de 10 requêtes par seconde
    request = urllib.request.Request(
        url, method=method, headers={"User-Agent": os.environ["SEC_EDGAR_USER_AGENT"]}
    )
    return urllib.request.urlopen(request, timeout=300)


def status(url: str) -> int:
    try:
        with open_sec(url, "HEAD") as response:
            return response.status
    except urllib.error.HTTPError as e:
        return e.code


def url_of(kind: str, root: str, name: str) -> str:
    return f"{SITE}/files/{root}/data/{FOLDERS[kind]}/{name}.zip"


def headers_of(kind: str, name: str) -> dict:
    for root in ROOTS:
        try:
            with open_sec(url_of(kind, root, name)) as response:
                payload = response.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            raise
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            tables = {}
            for table in TABLES[kind]:
                with zf.open(table) as handle:
                    line = handle.readline().decode("utf-8", "replace")
                tables[table] = line.rstrip("\r\n").split("\t")
        return {"root": root, "octets": len(payload), "colonnes": tables}
    raise RuntimeError(f"{name} : 404 aux deux adresses")


def main() -> int:
    out: dict = {"pages": {}, "statuts": {}, "colonnes": {}}
    try:
        for kind, page in PAGES.items():
            with open_sec(page) as response:
                html = response.read().decode("utf-8", "replace")
            links = re.findall(r'href="([^"]+\.zip)"', html)
            if not links:
                raise RuntimeError(f"{page} : aucun lien ZIP")
            out["pages"][kind] = {"liens": len(links), "premiers": links[:6]}
            out["statuts"][kind] = {
                name: {root: status(url_of(kind, root, name)) for root in ROOTS}
                for name in NAMES[kind]
            }
            out["colonnes"][kind] = {n: headers_of(kind, n) for n in COMPARED[kind]}
    except (OSError, RuntimeError, KeyError, zipfile.BadZipFile) as exc:
        sys.stderr.write(f"lecture impossible : {type(exc).__name__} {exc}\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(out, handle, ensure_ascii=False, indent=1)
    for kind, columns in out["colonnes"].items():
        names = list(columns)
        before = columns[names[0]]["colonnes"]
        for name in names[1:]:
            for table, header in columns[name]["colonnes"].items():
                added = sorted(set(header) - set(before[table]))
                removed = sorted(set(before[table]) - set(header))
                sys.stdout.write(f"{name} {table} ajoutees={added} retirees={removed}\n")
        sys.stdout.write(json.dumps(out["pages"][kind]) + "\n")
        sys.stdout.write(json.dumps(out["statuts"][kind]) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
