"""D201 : un autre tableau est lu a la place du tableau de paie.

    python -m scripts.measure_tableau_de_cibles --fetch   # lit la SEC, fige les deux panels
    python -m scripts.measure_tableau_de_cibles           # analyse le gel

Le choix du tableau depend de la page entiere, pas d'une grille : chaque circulaire est
lue deux fois, avec la chaine de l'application d'avant le lot (`BEFORE`) et la courante.
Protocole et criteres : docs/phase0/tableau-de-cibles.md.
"""

from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from types import ModuleType

from app.services import edgar as service
from app.services import governance
from scripts import measure_cases_voisines as cases
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_actions_plusieurs_colonnes import read
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAW = ROOT / "tableau-de-cibles-brut.json"
OUT = ROOT / "tableau-de-cibles.json"
BEFORE = "c6a0574c"
CONTROL = ("CRUS", "NRG", "AIRO", "OLMA", "SAIL", "SHOE", "ISTR", "BCTF")
CHAIN = re.findall(r"governance\.(\w+)\(html_extractor\)",
                   inspect.getsource(service._fetch_governance_sync))


def _is_pay_table(grid: list) -> bool:
    head = " ".join(c for row in grid[:8] for c in row).lower()
    return ("salary" in head and "total" in head
            and bool(re.search(r"other|stock|award|bonus|compensation", head))
            and bool(re.search(r"year|period|fiscal|20\d\d|fy\s*\d\d", head))
            and any(re.fullmatch(r"\W*(FY\s*)?(20)?\d\d\W*", c.strip()) for r in grid for c in r))


def panels() -> dict[str, list[str]]:
    """`vu` : grille gelee qui n'est pas la paie et ne rend rien. Les autres : aucune grille.

    `neuf` a fait resserrer R4 (BCAL) ; `neuf_2`, lu apres, juge la regle resserree.
    """
    frozen: dict[str, list] = {}
    absent: set[str] = set()
    for path in sorted(ROOT.glob("*.json")):
        if path == RAW:
            continue
        for symbol, tables in cases._grids(path).items():
            if "executives" in tables:
                frozen.setdefault(symbol, []).append(tables["executives"])
            else:
                absent.add(symbol)
    seen = sorted(s for s, grids in frozen.items()
                  if any(not _is_pay_table(g) and not read("executives", g, True) for g in grids))
    unseen = sorted(absent - set(frozen))
    return {"vu": seen, "neuf": unseen[::5], "neuf_2": unseen[1::5]}


def _governance_before() -> ModuleType:
    source = subprocess.run(["git", "show", f"{BEFORE}:app/services/governance.py"],
                            capture_output=True, check=True).stdout.decode("utf-8")
    module = ModuleType("governance_before")
    sys.modules["governance_before"] = module
    exec(compile(source, "governance_before", "exec"), module.__dict__)
    return module


def _extractor(rules: ModuleType) -> ModuleType:
    """Une copie a part d'edgartools, pour que les deux chaines ne se melangent pas."""
    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"extractor_{rules.__name__}"] = module
    spec.loader.exec_module(module)
    for step in CHAIN:
        if rules is governance or hasattr(rules, step):  # l'etape mesuree manque a la chaine d'avant
            getattr(rules, step)(module)
    return module


def _rows(entries) -> list[dict]:
    return [dict(vars(e)) for e in entries or []]


def _fetch_one(symbol: str, before: ModuleType, after: ModuleType) -> dict:
    from edgar import Company

    filing = Company(symbol).get_filings(form="DEF 14A", amendments=False)
    filing = filing.latest(1) if filing is not None and len(filing) else None
    if filing is None:
        return {"no_proxy": True}
    statement = filing.obj()
    tree = statement._html_tree
    result = {"filed": str(filing.filing_date), "accession": filing.accession_no}
    for table, name in (("executives", "extract_summary_compensation"),
                        ("directors", "extract_director_compensation")):
        old = _rows(getattr(before, name)(tree))
        started = time.perf_counter()
        new = _rows(getattr(after, name)(tree))
        result[table] = {"before": len(old), "after": len(new), "same": old == new,
                         "seconds": round(time.perf_counter() - started, 2)}
        if old != new:
            result[table] |= {"old": old, "rows": new}
    if not result["executives"]["same"]:
        frame = statement._facts_dataframe
        facts = [] if frame is None else frame.to_dict("records")
        result["tagged_totals"] = governance.latest_peo_totals(governance.build_peo_years(facts))
    return result


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair.
    logging.getLogger("edgar").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    before, after = _extractor(_governance_before()), _extractor(governance)
    frozen: dict[str, dict] = {}
    for panel, symbols in panels().items():
        rows = frozen[panel] = {}
        for symbol in symbols:
            for attempt in range(ATTEMPTS):
                try:
                    rows[symbol] = _fetch_one(symbol, before, after)
                    break
                except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
                    rows[symbol] = {"_error": type(exc).__name__}
                    time.sleep(5 * (attempt + 1))
            sys.stdout.write(f"{panel} {symbol} {json.dumps(rows[symbol])[:150]}\n")
            sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "panels": frozen}


def _paid(row: dict, columns: tuple[str, ...]) -> bool:
    return any(row.get(c) is not None for c in columns)


def analyse(rows: dict[str, dict]) -> dict:
    read_ = {s: r for s, r in rows.items() if "executives" in r}
    result: dict = {
        "titles": len(rows), "errors": sorted(s for s, r in rows.items() if "_error" in r),
        "no_proxy": sum("no_proxy" in r for r in rows.values()), "read": len(read_),
        "slowest_seconds": max(r["executives"]["seconds"] for r in read_.values()),
    }
    for table, columns in (("executives", governance._COMPENSATION_COLUMNS),
                           ("directors", governance._DIRECTOR_COLUMNS)):
        parts = [c for c in columns if c != "total"]
        changed = {s: r[table] for s, r in read_.items() if not r[table]["same"]}
        result[table] = {
            "served_before": sum(bool(r[table]["before"]) for r in read_.values()),
            "served_after": sum(bool(r[table]["after"]) for r in read_.values()),
            "gained_rows": {s: t["after"] for s, t in changed.items() if not t["before"]},
            "C1_changed_while_served": sorted(s for s, t in changed.items() if t["before"]),
            "C0_paid_rows_off_total": [
                [s, r["name"], r.get("year")] for s, t in changed.items() for r in t["rows"]
                if _paid(r, columns) and (
                    r["total"] is None
                    or abs(sum(r.get(c) or 0 for c in parts) - r["total"]) > 2)],
        }
    result["C3_chief_total_tagged"] = {
        s: (None if not r["tagged_totals"] else sorted(
            set(r["tagged_totals"]) & {e["total"] for e in r["executives"]["rows"]}))
        for s, r in read_.items() if not r["executives"]["same"]}
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        if RAW.exists():  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        raw = fetch()
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
        return 0
    panels_ = json.loads(RAW.read_text(encoding="utf-8"))["panels"]
    result = {panel: analyse(rows) for panel, rows in panels_.items()}
    result["C0_control"] = {s: panels_["vu"][s]["executives"]["after"] for s in CONTROL}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
