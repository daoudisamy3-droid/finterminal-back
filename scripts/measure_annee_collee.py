"""D192 : « FiscalYear » en un mot vidait le tableau de paie des dirigeants.

    python -m scripts.measure_annee_collee      # rejoue tous les gels, sans reseau

Compare les lignes servies sans et avec `read_glued_year`, sur chaque grille des
dirigeants de chaque gel. Criteres : docs/phase0/annee-collee.md.
"""

from __future__ import annotations

import importlib.util
import json
import sys

from app.services import governance
from scripts.measure_actions_administrateurs import ROOT

OUT = ROOT / "annee-collee.json"
CONTROL = "TTAN"
CONTROL_PANEL = ROOT / "entete-etale-brut.json"
# La chaine de `_fetch_governance_sync`, sans la regle mesuree.
CHAIN = ("relax_proxy_headers", "read_people_names", "read_own_cells", "read_offset_amounts",
         "read_rowspan_headers", "read_shifted_years", "read_restricted_units",
         "read_option_headers", "read_far_table", "read_stacked_headers")
NAMES = ("name", "year", *governance._COMPENSATION_COLUMNS)


def _fresh_extractor():
    """Une copie neuve du lecteur d'edgartools : aucune regle posee avant."""
    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rows(row: dict, glued: bool) -> list[dict]:
    """Les lignes des dirigeants d'une societe gelee, par la chaine de l'application.

    Une grille gelee remplace la recherche du tableau ; des candidats geles sont
    ceux que la seconde lecture (D191) trouverait.
    """
    h = _fresh_extractor()
    grid = (row.get("grids") or {}).get("executives")
    candidates = [] if grid else (row.get("candidates") or {}).get("executives") or []
    titled = governance._titled_grids, governance._titled_sct_table
    try:
        h._find_section_table = lambda *a, **k: True if grid else None
        h._extract_table_grid = lambda _table: grid or []
        governance._titled_grids = lambda *a: candidates
        governance._titled_sct_table = lambda *a: None
        for step in CHAIN + (("read_glued_year",) if glued else ()):
            getattr(governance, step)(h)
        entries = h.extract_summary_compensation(True)
        return [{k: getattr(e, k) for k in NAMES} for e in entries or []]
    finally:
        governance._titled_grids, governance._titled_sct_table = titled


def _ties(row: dict) -> bool:
    parts = sum(row.get(c) or 0 for c in governance._COMPENSATION_COLUMNS if c != "total")
    return row.get("total") is not None and abs(parts - row["total"]) <= 2


def _title(name: str) -> bool:
    return bool(governance._TITLE_LINE.match(name) or governance._FUNCTION_WORD.search(name)
                or len(name.split()) < 2)


def analyse() -> dict:
    seen, lost, gained, untied, titles = 0, [], {}, [], []
    matched, unmatched = [], []
    for path in sorted(ROOT.glob("*-brut.json")):
        frozen = json.loads(path.read_text(encoding="utf-8"))
        symbols = frozen.get("symbols") if isinstance(frozen, dict) else None
        for symbol, row in (symbols.items() if isinstance(symbols, dict) else ()):
            if not isinstance(row, dict) or not (row.get("grids") or row.get("candidates")):
                continue
            seen += 1
            before, after = _rows(row, False), _rows(row, True)
            key = f"{path.name}:{symbol}"
            lost += [[key, r["name"], r["year"]] for r in before if r not in after]
            new = [r for r in after if r not in before]
            if not new:
                continue
            gained[key] = len(new)
            untied += [[key, r["name"], r["year"], r["total"]] for r in new if not _ties(r)]
            titles += [[key, r["name"]] for r in new if _title(r["name"])]
            peo = row.get("peo_total_comp")
            if peo:
                last = max(r["year"] for r in new)
                ok = any(abs((r["total"] or 0) - peo) <= 0.01 * peo for r in new if r["year"] == last)
                (matched if ok else unmatched).append(key)
    control = json.loads(CONTROL_PANEL.read_text(encoding="utf-8"))["symbols"][CONTROL]
    return {
        "companies_read": seen,
        "C1_lost_or_changed": lost,
        "companies_gaining": gained,
        "rows_gained": sum(gained.values()),
        "C2_untied": untied,
        "C3_titles": titles,
        "C4_matched": len(matched),
        "C4_unmatched": unmatched,
        "control": [[r["name"], r["year"], r["total"]] for r in _rows(control, True)],
    }


def main() -> int:
    result = analyse()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
