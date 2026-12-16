"""D210-2 : les tableaux d'administrateurs publies et encore refuses (PG, RMNI, FRT...).

    python -m scripts.measure_administrateurs_restants --fetch vu     # lit la SEC, fige un panel
    python -m scripts.measure_administrateurs_restants --fetch neuf
    python -m scripts.measure_administrateurs_restants                # analyse les gels

Le lot ne joue que quand rien n'est servi, et lit une grille a la fois : seules les grilles
d'honoraires des circulaires sans administrateurs sont figees.
Protocole et criteres : docs/phase0/administrateurs-restants.md.
"""

from __future__ import annotations

import argparse
import itertools
import json
import logging
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import lxml.html

from app.services import governance
from scripts import measure_administrateurs_sans_titre as d210
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_remuneration_dirigeant import ATTEMPTS

OPEN = ("PG", "RMNI", "FRT", "KRMN", "PRKA", "GECC", "BIRD")
RANKS = {"neuf": 2, "neuf_2": 3, "neuf_3": 4, "neuf_4": 5, "neuf_5": 6}
# D210-3 juge sur les rangs 4 et 5 : le rang 4 n'a rendu que quatre tableaux d'honoraires.
BEFORE = "e111c4af"  # D210-4 : le dernier main avant le correctif
HEAD_ROWS = 14
OUT = ROOT / "administrateurs-restants.json"


def _raw(panel: str):
    return ROOT / f"administrateurs-restants-{panel.replace('_', '-')}-brut.json"


def panel_symbols(panel: str) -> list[str]:
    """`vu` : ce que D210 a laisse vide. Les neufs : les rangs que D210 n'a pas lus."""
    frozen = json.loads(d210.RAW.read_text(encoding="utf-8"))["panels"]
    read = {**frozen["vu"], **frozen["neuf"]}
    if panel == "vu":
        empty = [s for s, row in read.items() if not (row.get("directors") or {}).get("after")]
        return sorted({*empty, *OPEN})
    with_grid: set[str] = set()
    absent: set[str] = set()
    for path in sorted(ROOT.glob("*.json")):
        for symbol, tables in base.cases._grids(path).items():
            (with_grid if "directors" in tables else absent).add(symbol)
    unseen = sorted(absent - with_grid)
    return [s for s in unseen[RANKS[panel]::6] if s not in read and s not in OPEN]


def _fee_table(grid: list[list[str]]) -> bool:
    """Un tableau d'honoraires de personnes, au sens le plus large ; les honoraires d'audit non."""
    rows = [row for row in grid if any(c.strip() for c in row)]
    head = " ".join(c for row in rows[:HEAD_ROWS] for c in row).lower()
    paid = [row for row in rows if sum(bool(re.search(r"\d,\d{3}", c)) for c in row) > 1]
    return (bool(re.search(r"fees?\b|retainer", head)) and len(paid) > 1
            and (bool(re.search(r"\bname\b|director|trustee|stock|cash", head))
                 and not re.search(r"audit[\s-]*(?:related\s*)?fees", head)))


def _markup(table) -> str:
    """Le tableau, son texte et ses cases fusionnees seulement."""
    table = lxml.html.fromstring(lxml.html.tostring(table, with_tail=False))
    for el in table.iter():
        for key in [k for k in el.attrib if k not in ("colspan", "rowspan")]:
            del el.attrib[key]
    return re.sub(r"\s+", " ", lxml.html.tostring(table, encoding="unicode"))


def _fetch_one(symbol: str, extractor) -> dict:
    from edgar import Company

    filings = Company(symbol).get_filings(form="DEF 14A", amendments=False)
    filing = filings.latest(1) if filings is not None and len(filings) else None
    if filing is None:
        return {"no_proxy": True}
    tree = filing.obj()._html_tree
    result = {"filed": str(filing.filing_date), "accession": filing.accession_no}
    served = extractor.extract_director_compensation(tree) or []
    if served:
        return {**result, "served": len(served)}
    kept: list = []
    for table in tree.iter("table"):
        # Un tableau dans un tableau deja fige y est deja.
        if not any(a in kept for a in table.iterancestors("table")) and _fee_table(
                extractor._extract_table_grid(table)):
            kept.append(table)
    return {**result, "served": 0, "tables": [_markup(t) for t in kept]}


def fetch(panel: str) -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    base.BEFORE = BEFORE
    extractor = base._extractor(base._governance_before())

    def one(symbol: str) -> dict:
        for attempt in range(ATTEMPTS):
            try:
                return _fetch_one(symbol, extractor)
            except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                row = {"_error": type(exc).__name__}
                time.sleep(5 * (attempt + 1))
        return row

    symbols = panel_symbols(panel)
    with ThreadPoolExecutor(3) as pool:
        rows = dict(zip(symbols, pool.map(one, symbols)))
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def _cells(row: list[str]) -> list[int]:
    found = (re.match(r"\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(?!\.\d)", c.strip()) for c in row)
    return [int(m.group(1).replace(",", "")) for m in found if m]


def analyse(rows: dict[str, dict], extractor) -> dict:
    """Les tableaux gagnes, et C2 / C4 contre les lignes publiees."""
    gained, refused, off_row, summed, untied, lost, slowest = {}, [], [], [], [], [], 0.0
    for symbol, row in rows.items():
        if not row.get("tables"):
            continue
        page = lxml.html.fromstring("<html><body>" + "".join(row["tables"]) + "</body></html>")
        started = time.perf_counter()
        entries = extractor.extract_director_compensation(page) or []
        slowest = max(slowest, time.perf_counter() - started)
        if not entries:
            refused.append(symbol)
            continue
        lines = [{"name": e.name, **{c: getattr(e, c) for c in governance._DIRECTOR_COLUMNS}}
                 for e in entries]
        gained[symbol], _ = governance.add_unsettled_awards(lines, extractor, page, True)
        untied += [[symbol, r["name"]] for r in gained[symbol] if abs((r["total"] or 0) - sum(
            r[c] or 0 for c in ("equity_awards", *governance._DIRECTOR_COLUMNS) if c != "total")) > 2]
        tables = [extractor._extract_table_grid(t) for t in page.iter("table")]
        grid = next(g for g in tables if all(
            any(e.name in " ".join(map(governance._flat_cell, r)) for r in g) for e in entries))
        for e in entries:
            line = next(r for r in grid if e.name in " ".join(map(governance._flat_cell, r)))
            amounts = _cells(line)
            for column in governance._DIRECTOR_COLUMNS:
                value = getattr(e, column)
                if not value or value in amounts:
                    continue
                sums = {sum(c) for n in (2, 3) for c in itertools.combinations(amounts, n)}
                (summed if column in ("fees_earned", "stock_awards") and value in sums else off_row).append(
                    [symbol, e.name, column, value])
        # Une ligne payee commence par un nom : ni total, ni « 2024 Fees | 2025 Fees » (AQB).
        paid = [r for r in grid if sum(a > 0 for a in _cells(r)) > 1 and not re.match(
            r"total|\d", governance._flat_cell(next(c for c in r if c.strip())), re.I)]
        if len(paid) > len(entries):
            lost.append([symbol, len(paid), len(entries)])
    return {"read": len(rows), "errors": sum("_error" in r for r in rows.values()),
            "with_fee_table": len(gained) + len(refused), "gained": len(gained), "refused": refused,
            "C2_off_row": off_row, "C2_summed": summed, "off_total": untied, "C4_rows_lost": lost,
            "slowest_seconds": round(slowest, 2), "rows": gained}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", choices=("vu", *RANKS))
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        path = _raw(args.fetch)
        if path.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch(args.fetch)
        rows = raw["symbols"].values()
        if sum("_error" in r for r in rows) > len(rows) // 4:
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        path.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                        encoding="utf-8")
        sys.stdout.write(f"{args.fetch} {len(rows)}\n")
        return 0
    extractor = base._extractor(governance)
    result = {panel: analyse(json.loads(_raw(panel).read_text(encoding="utf-8"))["symbols"], extractor)
              for panel in ("vu", *RANKS) if _raw(panel).exists()}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps({p: {k: v for k, v in r.items() if k != "rows"}
                                 for p, r in result.items()}, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
