"""D210-10 : une fonction servie pour un administrateur, avec la paie de l'annee d'avant (GRUSF, OPTX).

    python -m scripts.measure_administrateurs_deux_exercices --read gel     # les grilles gelees
    python -m scripts.measure_administrateurs_deux_exercices --read vu      # les panels de D210-9
    python -m scripts.measure_administrateurs_deux_exercices --read neuf    # les circulaires de D220-5
    python -m scripts.measure_administrateurs_deux_exercices --panel        # fixe la liste du panel cible
    python -m scripts.measure_administrateurs_deux_exercices --download     # en garde les pages, une fois
    python -m scripts.measure_administrateurs_deux_exercices --read cible
    python -m scripts.measure_administrateurs_deux_exercices                # reunit les lectures, ecrit docs/

« Avant » est la meme chaine sans la relecture de D210-10. Elle ne joue que si rien n'est servi ou si une fonction
l'est. Protocole et criteres : docs/phase0/administrateurs-deux-exercices.md.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import urllib.parse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from typing import Any

import lxml.html

from app.services import governance
from scripts import measure_administrateurs_derniers_vides as board
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

board.STEP = "read_latest_year_directors"  # les processus du pool reimportent ce module
OUT = ROOT / "administrateurs-deux-exercices.json"
MESURES = ROOT.parent.parent / "mesures"
LIST = ROOT / "administrateurs-deux-exercices-panel.json"
PAGES = {"vu": MESURES / "d2109_pages", "neuf": MESURES / "d2205_pages", "cible": MESURES / "d21010_pages"}
WORKERS = 6
FILED = (2022, 2023, 2024, 2025)
PER_YEAR = 50


def panel() -> list[dict[str, Any]]:
    """Les circulaires ou la SEC trouve « Director » suivi de l'exercice d'AVANT : la forme cherchee.

    Les premieres de chaque annee dans l'ordre de la recherche, une seule par societe.
    """
    rows: dict[str, dict[str, Any]] = {}
    for year in FILED:
        kept = 0
        for start in (0, 100):
            query = urllib.parse.urlencode({"q": f'"Director {year - 2}"', "forms": "DEF 14A", "dateRange": "custom",
                                            "startdt": f"{year}-01-01", "enddt": f"{year}-12-31", "from": start})
            for hit in json.loads(get(f"https://efts.sec.gov/LATEST/search-index?{query}"))["hits"]["hits"]:
                accession, document = hit["_id"].split(":")
                cik = hit["_source"]["ciks"][0].lstrip("0")
                if kept < PER_YEAR and cik not in rows and document.endswith((".htm", ".html")):
                    rows[cik] = {"symbol": hit["_source"]["display_names"][0].split("  (")[0], "cik": int(cik),
                                 "filed": hit["_source"]["file_date"], "accession": accession, "document": document}
                    kept += 1
    return list(rows.values())


def _read(job: tuple[str, str, Any]) -> dict[str, Any]:
    folder, name, source = job
    if folder == "cible":
        board.PAGES = PAGES[folder]
    if folder != "neuf":
        return board._read((name, source))
    board._CHAIN = board._CHAIN or board._chain()
    tree = lxml.html.fromstring(gzip.decompress((PAGES[folder] / f"{source}.htm.gz").read_bytes()))
    return {"symbol": name, **board.compare(*board._CHAIN, tree)}


def jobs(name: str) -> list[tuple[str, str, Any]]:
    if name == "gel":
        return [("", s, g) for s, t, g in base.cases._seen() if t == "directors"]
    if name == "cible":
        return [(name, r["symbol"], r["accession"]) for r in json.loads(LIST.read_text(encoding="utf-8"))]
    seen = {p.stem for p in PAGES["vu"].glob("*.html")}
    if name == "vu":
        return [(name, accn, accn) for accn in sorted(seen)]
    accns = sorted(p.name.removesuffix(".htm.gz") for p in PAGES[name].glob("*.htm.gz"))
    return [(name, accn, accn) for accn in accns if accn not in seen]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--read", choices=("gel", *PAGES))
    parser.add_argument("--panel", action="store_true")
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if (args.panel or args.download) and not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
        return 3
    if args.panel:
        if not LIST.exists():  # une liste fixee ne se refait pas
            LIST.write_text(json.dumps(panel(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    if args.download:
        board.PAGES = PAGES["cible"]
        board.PAGES.mkdir(parents=True, exist_ok=True)
        rows = json.loads(LIST.read_text(encoding="utf-8"))
        with ThreadPoolExecutor(6) as web:
            missed = [m for m in web.map(board.download, rows) if m]
        sys.stdout.write(f"{len(rows)} circulaires, manquees {missed}\n")
        return 3 if missed else 0
    if args.read:
        with ProcessPoolExecutor(WORKERS) as pool:
            result = board.analyse(list(pool.map(_read, jobs(args.read), chunksize=4)))
        # C1 : une fonction servie pour une personne doit partir ; une personne, jamais.
        result["C1_just_rows_changed"] = {s: people for s, names in result["C1_just_rows_changed"].items()
                                          if (people := [n for n in names if not governance._is_function(n)])}
        (MESURES / f"deux-exercices-{args.read}.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8")
        sys.stdout.write(json.dumps({k: v for k, v in result.items() if k != "changed"}, ensure_ascii=False) + "\n")
        return 0
    found = {n: MESURES / f"deux-exercices-{n}.json" for n in ("gel", *PAGES)}
    if not all(p.exists() for p in found.values()):
        sys.stdout.write("lectures manquantes : rien ecrit\n")
        return 3
    OUT.write_text(json.dumps({n: json.loads(p.read_text(encoding="utf-8")) for n, p in found.items()},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
