"""D203-28 : l'exercice ecrit « Fiscal Year 2025 » ou « FY25 » dans un tableau de paie (MIR).

    python -m scripts.measure_exercice_en_lettres --panel      # fixe la liste du panel neuf
    python -m scripts.measure_exercice_en_lettres --download   # en garde les pages, une fois
    python -m scripts.measure_exercice_en_lettres --read gel   # puis disque, neuf, second
    python -m scripts.measure_exercice_en_lettres              # reunit les lectures, ecrit docs/

`--second` fait de meme pour le panel lu apres que le premier a fait resserrer la regle. « Avant » est la meme
chaine, les deux regles neuves desactivees ; la ou ni l'une ni l'autre ne peut jouer, la page n'est pas rejouee. Protocole et criteres : docs/phase0/exercice-en-lettres.md.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import time
import urllib.parse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

import lxml.html

from app.services import governance
from scripts import measure_exercices_omis as omis
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get

MESURES = ROOT.parent.parent / "mesures"
LIST = ROOT / "exercice-en-lettres-panel.json"
OUT = ROOT / "exercice-en-lettres.json"
LIST_2 = ROOT / "exercice-en-lettres-panel-2.json"
PAGES = MESURES / "d20328_neuf"
GEL = MESURES / "d20325_parts" / "grids.json"
WORKERS = 6
FILED = (2022, 2023, 2024, 2025, 2026)
FILED_2 = (2018, 2019, 2020, 2021)
R2_BEFORE = re.compile(r"(?:,|\b(?:and|of)|&)$")
READS = ("gel", "disque", "neuf", "second")
PER_QUERY = 20
_CHAIN: Any = None
_PRINTED: Any = None


def queries(filed: int) -> tuple[str, ...]:
    year = filed - 1
    return tuple(f'"Summary Compensation Table" "{a}" "{b}"' for a, b in (
        (f"FY {year}", f"FY {year - 1}"), (f"FY{year}", f"FY{year - 1}"),
        (f"FY{year % 100}", f"FY{year % 100 - 1}"), (f"Fiscal Year {year}", f"Fiscal Year {year - 1}")))


def on_disk() -> dict[str, Path]:
    return {p.name.split(".")[0]: p for d in sorted(MESURES.glob("*pages")) for p in sorted(d.rglob("*.htm*"))}


def panel(filed: tuple[int, ...]) -> list[dict[str, Any]]:
    """Les premieres de chaque ecriture et de chaque annee, une par societe, aucune deja sur disque."""
    known, chosen = set(on_disk()) | {p.stem for p in PAGES.glob("*.html")}, {}
    read = {r["cik"] for r in json.loads(LIST.read_text(encoding="utf-8"))} if LIST.exists() else set()

    def ask(job: tuple[int, str]) -> list[dict]:
        url = "https://efts.sec.gov/LATEST/search-index?" + urllib.parse.urlencode({
            "q": job[1], "forms": "DEF 14A", "dateRange": "custom",
            "startdt": f"{job[0]}-01-01", "enddt": f"{job[0]}-12-18"})
        for _ in range(5):  # la recherche rend parfois sa panne en 200, sans « hits »
            if "hits" in (found := json.loads(get(url))):
                return found["hits"]["hits"]
            time.sleep(4)
        raise OSError("recherche plein texte en panne")

    with ThreadPoolExecutor(3) as web:
        answers = list(web.map(ask, [(y, q) for y in filed for q in queries(y)]))
    for hits in answers:
        kept = 0
        for hit in hits:
            accession, document = hit["_id"].split(":", 1)
            cik = int(hit["_source"]["ciks"][0])
            if (kept < PER_QUERY and cik not in chosen and cik not in read and accession not in known
                    and document.endswith((".htm", ".html"))):
                kept += 1
                chosen[cik] = {"name": hit["_source"]["display_names"][0].split("  (CIK")[0], "cik": cik,
                               "filed": hit["_source"]["file_date"], "accession": accession, "document": document}
    return list(chosen.values())


def download(row: dict[str, Any]) -> str | None:
    path = PAGES / f"{row['accession']}.html"
    if not path.exists():
        try:
            path.write_bytes(get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                                 f"{row['accession'].replace('-', '')}/{row['document']}"))
        except OSError as e:
            return f"{row['name']} {type(e).__name__}"
    return None


def _may_change(tree: Any) -> bool:
    """R1 change une grille, ou R2 peut jouer (une case de poste finit par « the »)."""
    for table in tree.iter("table"):
        if any(len(text) < 120 and text.rstrip().endswith(" the")
               for cell in table.iter("td", "th") if (text := cell.text_content() or "")):
            return True
        if not any(len(text) < 60 and governance._LETTERED_YEAR.search(text)
                   for cell in table.iter("td", "th") if (text := cell.text_content() or "")):
            continue
        grid = _PRINTED._extract_table_grid(table)
        if governance._with_lettered_years(grid) != grid:
            return True
    return False


def _read(job: tuple[str, Any]) -> dict[str, Any]:
    global _CHAIN, _PRINTED
    name, source = job
    if _CHAIN is None:
        _CHAIN = base._extractor(governance)
        _PRINTED = base._extractor(type(governance)("sans_regle"))  # la grille telle qu'imprimee
    if isinstance(source, list):
        if governance._with_lettered_years(source) == source and not any(
                c.rstrip().endswith(" the") for row in source for c in row):
            return {"name": name}
        tree = omis._page(source)
    else:
        raw = Path(source).read_bytes()
        tree = lxml.html.fromstring(gzip.decompress(raw) if source.endswith(".gz") else raw)
        if not _may_change(tree):
            return {"name": name}
    rule, cut, result = governance._with_lettered_years, governance._TITLE_GOES_ON, {"name": name}
    for side in ("after", "before"):
        if side == "before":
            governance._with_lettered_years, governance._TITLE_GOES_ON = (lambda grid: grid), R2_BEFORE
        try:
            started = time.perf_counter()
            rows = base._rows(_CHAIN.extract_summary_compensation(tree))
            result[side] = {"rows": rows, "unread": governance.unread_pay_rows(rows, _CHAIN, tree),
                            "seconds": round(time.perf_counter() - started, 2)}
        finally:
            governance._with_lettered_years, governance._TITLE_GOES_ON = rule, cut
    return result


def jobs(name: str) -> list[tuple[str, Any]]:
    if name == "gel":
        return [(s, g) for s, kind, g in json.loads(GEL.read_text(encoding="utf-8")) if kind == "executives"]
    if name == "disque":
        return [(n, str(p)) for n, p in on_disk().items()]
    return [(r["name"], str(PAGES / f"{r['accession']}.html")) for r in json.loads(
        (LIST_2 if name == "second" else LIST).read_text(encoding="utf-8"))]


def analyse(read: list[dict[str, Any]]) -> dict[str, Any]:
    touched = [r for r in read if "after" in r]
    lost = []
    for r in touched:
        after = [json.dumps(row, sort_keys=True) for row in r["after"]["rows"]]
        lost += [[r["name"], row] for row in r["before"]["rows"] if json.dumps(row, sort_keys=True) not in after]
    return {"read": len(read), "replayed": len(touched), "lost_or_changed": lost,
            "gained": {r["name"]: r["after"] for r in touched if r["after"]["rows"] != r["before"]["rows"]},
            "unread_changed": {r["name"]: [r["before"]["unread"], r["after"]["unread"]] for r in touched
                               if r["before"]["unread"] != r["after"]["unread"]},
            "still_empty": [r["name"] for r in touched if not r["after"]["rows"]]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", action="store_true")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--read", choices=READS)
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if (args.panel or args.download) and not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
        return 3
    listed, filed = (LIST_2, FILED_2) if args.second else (LIST, FILED)
    if args.panel:
        if not listed.exists():  # une liste fixee ne se refait pas
            listed.write_text(json.dumps(panel(filed), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        sys.stdout.write(f"{len(json.loads(listed.read_text(encoding='utf-8')))} circulaires\n")
        return 0
    if args.download:
        PAGES.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(6) as web:
            missed = [m for m in web.map(download, json.loads(listed.read_text(encoding="utf-8"))) if m]
        sys.stdout.write(f"manquees {missed}\n")
        return 3 if missed else 0
    if args.read:
        with ProcessPoolExecutor(WORKERS) as pool:
            result = analyse(list(pool.map(_read, jobs(args.read), chunksize=4)))
        (MESURES / f"exercice-en-lettres-{args.read}.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8")
        sys.stdout.write(json.dumps({k: list(v) if k == "gained" else v for k, v in result.items()},
                                    ensure_ascii=False) + "\n")
        return 0
    found = {n: MESURES / f"exercice-en-lettres-{n}.json" for n in READS}
    if not all(p.exists() for p in found.values()):
        sys.stdout.write("lectures manquantes : rien ecrit\n")
        return 3
    OUT.write_text(json.dumps({n: json.loads(p.read_text(encoding="utf-8")) for n, p in found.items()},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
