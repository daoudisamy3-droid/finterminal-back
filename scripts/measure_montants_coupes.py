"""D203-25 : « (15,949 » puis « ) », « 20,000- », « Option and Warrant Awards », « Options » seul.

    python -m scripts.measure_montants_coupes --panel        # fixe la liste, met les gels en cache
    python -m scripts.measure_montants_coupes --fetch 0/4    # lit une part a la SEC et la compare
    python -m scripts.measure_montants_coupes --replay 0/4   # rejoue une part des grilles gelees
    python -m scripts.measure_montants_coupes                # reunit les parts et les analyse

`--second` fait de meme pour le second panel, lu apres que le premier a fait resserrer R1.

Les parts sont independantes : quatre a la fois au plus, pour la memoire du poste et la SEC.
Les deux chaines ne sont rejouees que la ou une case peut declencher une regle neuve : ailleurs
rien ne peut differer. Protocole : docs/phase0/montants-coupes.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import lxml.html

from app.services import governance
from scripts import measure_exercices_omis as omis
from scripts import measure_nombre_de_titres as counts
from scripts import measure_paie_intitules_restants as titles
from scripts import measure_point_pour_virgule as points
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_mauvaise_circulaire import get
from scripts.measure_tableau_annonce import search

LIST = ROOT / "montants-coupes-panel.json"
RAW = ROOT / "montants-coupes-brut.json"
LIST_2 = ROOT / "montants-coupes-panel-2.json"
RAW_2 = ROOT / "montants-coupes-brut-2.json"
OUT = ROOT / "montants-coupes.json"
PARTS = ROOT.parent.parent / "mesures" / "d20325_parts"
BEFORE = "3be2a998"
CONTROL = {"JAKK": 6, "VENU": 6, "EDVA": 6, "NCRA": 0, "DYNR": None}
WEEKS = [date(2026, 3, 2) + timedelta(days=7 * i) for i in range(13)]
PANEL = 300
# Un intitule empile est la reunion de ses cases : « Options » seul y est forcement une case entiere.
_OPTIONS = re.compile(r"\s*options(?:\s*(?:\(\$\)|\$|\(\w{1,2}\)|\d{1,2}|\*))*\s*", re.I)


def chains() -> tuple[Any, Any]:
    base.BEFORE = BEFORE
    return base._extractor(base._governance_before()), base._extractor(governance)


def mended(grid: list[list[str]]) -> list[list[str]]:
    """Les lignes que R1 repare, telles qu'imprimees."""
    rows = map(governance._with_typed_commas, grid)
    return [[c for c in row if c.strip()] for row in rows if governance._with_mended_amounts(row) != row]


def may_title(cells: Any) -> bool:
    """R2 ou R3 peuvent jouer : un sur-ensemble, la comparaison des deux chaines tranche."""
    return any("warrant" in c.lower() or _OPTIONS.fullmatch(c) for c in cells if len(c) < 200)


def compare(both: tuple[Any, Any], page: Any, kinds: Any) -> dict:
    return {kind: found for kind in kinds if (found := points.compare(both, page, kind))}


def panel(second: bool) -> list[dict]:
    """Une circulaire par societe du printemps 2026, qu'aucun des derniers panels n'a lue."""
    known = {row["cik"] for row in json.loads(points.LIST.read_text(encoding="utf-8"))}
    known |= {row["cik"] for row in json.loads(titles.LIST.read_text(encoding="utf-8")).values()}
    if second:
        known |= {row["cik"] for row in json.loads(LIST.read_text(encoding="utf-8"))}
    with ThreadPoolExecutor(4) as pool:
        weeks = list(pool.map(lambda d: search(points.QUERY, str(d), str(d + timedelta(days=6))), WEEKS))
    chosen: dict[int, dict] = {}
    for rank in range(max(map(len, weeks))):
        for hits in weeks:
            if rank < len(hits) and len(chosen) < PANEL:
                accession, document = hits[rank]["_id"].split(":", 1)
                source = hits[rank]["_source"]
                cik = int(source["ciks"][0])
                if document.endswith(("htm", "html")) and cik not in known:
                    chosen.setdefault(cik, {"cik": cik, "name": source["display_names"][0],
                                            "filed": source["file_date"], "accession": accession,
                                            "document": document})
    control = json.loads(titles.LIST.read_text(encoding="utf-8"))
    return [{k: control[s][k] for k in ("cik", "filed", "accession", "document")} | {"name": s, "control": True}
            for s in CONTROL] + list(chosen.values())


def fetch(listed: Any, part: int, parts: int) -> list[dict]:
    both = chains()
    printed = base._extractor(type(governance)("sans_regle"))  # la grille telle qu'imprimee

    def download(row: dict) -> tuple[dict, bytes]:
        try:
            return row, get(f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
                            f"{row['accession'].replace('-', '')}/{row['document']}")
        except OSError as e:  # la cause est figee avec la societe
            return row | {"_error": f"{type(e).__name__} {getattr(e, 'code', '')}".strip()}, b""

    companies = []
    with ThreadPoolExecutor(2) as web:
        for row, body in web.map(download, json.loads(listed.read_text(encoding="utf-8"))[part::parts]):
            if body:
                tree = lxml.html.fromstring(body)
                grids = [printed._extract_table_grid(table) for table in tree.iter("table")]
                row["printed"] = [r for grid in grids for r in mended(grid)]
                row["titled"] = any(may_title(cells) for grid in grids for cells in grid[:12])
                if row["printed"] or row["titled"]:
                    row["served"] = compare(both, tree, points.READERS)
                if row.get("control"):
                    started = time.perf_counter()
                    rows = base._rows(both[1].extract_summary_compensation(tree))
                    row |= {"rows": len(rows), "seconds": round(time.perf_counter() - started, 2),
                            "unread": governance.unread_pay_rows(rows, both[1], tree)}
            companies.append(row)
    return companies


def replay(part: int, parts: int) -> dict:
    grids = json.loads((PARTS / "grids.json").read_text(encoding="utf-8"))[part::parts]
    both = chains()
    result: dict = {"grids": len(grids), "replayed": 0, "changed": []}
    for symbol, kind, grid in grids:
        repaired = mended(grid)
        if not repaired and (kind != "executives" or not any(map(may_title, grid[:12]))):
            continue
        result["replayed"] += 1
        page = omis._page(grid) if kind == "executives" else counts._page(grid)
        served = compare(both, page, [kind])
        if repaired or served:
            result["changed"].append([symbol, kind, repaired, served])
    return result


def wrong(served: dict) -> list:
    """Ce que C1 interdit : un montant servi qui change ou se perd, un ajout hors de son total."""
    bad = []
    for kind, (sides, _) in served.items():
        after = {(r["name"], r.get("year")): r for r in sides["after"]}
        for old in sides["before"]:
            new = after.get((old["name"], old.get("year")))
            if new is None or any(new.get(k) != v for k, v in old.items() if k not in ("off", "title")):
                bad.append([kind, old, new])
        bad += [[kind, None, r] for r in sides["after"] if r["off"] is None or abs(r["off"]) > 2]
    return bad


def read_panel(raw: Any) -> dict:
    companies = json.loads(raw.read_text(encoding="utf-8"))["companies"]
    neuf = [c for c in companies if not c.get("control") and "_error" not in c]
    return {"read": len(neuf), "errors": [[c["name"], c["_error"]] for c in companies if "_error" in c],
            "replayed": sum("served" in c for c in neuf),
            "changed": [[c["name"], c["printed"], c["served"]] for c in neuf if c.get("served")],
            "repaired_not_served": sum(bool(c["printed"] and not c["served"]) for c in neuf),
            "wrong": [[c["name"], w] for c in neuf if (w := wrong(c.get("served", {})))]}


def analyse() -> dict:
    frozen = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(PARTS.glob("replay-*.json"))]
    gel = [c for f in frozen for c in f["changed"]]
    last = RAW_2 if RAW_2.exists() else RAW
    control = {c["name"]: c for c in json.loads(last.read_text(encoding="utf-8"))["companies"] if c.get("control")}
    return {
        "C0_control": {s: [control[s]["rows"], n, control[s]["unread"]] for s, n in CONTROL.items()},
        "C1_gel": {"grids": sum(f["grids"] for f in frozen), "replayed": sum(f["replayed"] for f in frozen),
                   "changed": gel, "wrong": [[s, w] for s, _, _, served in gel if (w := wrong(served))]},
        "C2_panels": [read_panel(raw) for raw in (RAW, RAW_2) if raw.exists()],
        "C4_seconds": {s: c["seconds"] for s, c in control.items()}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", action="store_true")
    parser.add_argument("--fetch")
    parser.add_argument("--replay")
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if (args.panel or args.fetch) and not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : rien ecrit\n")
        return 3
    PARTS.mkdir(parents=True, exist_ok=True)
    listed, raw, prefix = (LIST_2, RAW_2, "second") if args.second else (LIST, RAW, "fetch")
    if args.panel:
        if not listed.exists():  # une liste fixee ne se refait pas
            listed.write_text(json.dumps(panel(args.second), ensure_ascii=False, separators=(",", ":")) + "\n",
                              encoding="utf-8")
        seen = PARTS / "grids.json"
        if not seen.exists():
            seen.write_text(json.dumps(list(base.cases._seen())), encoding="utf-8")
        sys.stdout.write(f"{len(json.loads(listed.read_text(encoding='utf-8')))} circulaires\n")
        return 0
    if asked := args.fetch or args.replay:
        started = time.perf_counter()
        part, parts = map(int, asked.split("/"))
        result = fetch(listed, part, parts) if args.fetch else replay(part, parts)
        (PARTS / f"{prefix if args.fetch else 'replay'}-{part}.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8")
        sys.stdout.write(f"{asked} : {time.perf_counter() - started:.0f} s\n")
        return 0
    if not raw.exists():
        companies = [r for p in sorted(PARTS.glob(f"{prefix}-*.json")) for r in json.loads(p.read_text(encoding="utf-8"))]
        wanted = len(json.loads(listed.read_text(encoding="utf-8")))
        if len(companies) != wanted or sum("_error" in r for r in companies) > wanted // 20:
            sys.stdout.write("panel incomplet ou illisible : rien ecrit\n")
            return 3
        raw.write_text(json.dumps({"read_at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "companies": companies},
                                  ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    result = analyse()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
