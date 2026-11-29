"""Phase 0 de D77 - un changement de signe servi comme un retraitement.

Protocole : `docs/phase0/etats-presentes-signe.md`.

    python -m scripts.measure_etats_presentes_signe

Relit les deux gels de D76, sans reseau. Sortie 3 si un gel manque.
"""

from __future__ import annotations

import json
import sys

from app.services.presented_statements import RESTATED_TOLERANCE, assemble
from scripts.measure_etats_presentes_faits import (
    PANEL,
    PANEL_NEW,
    RAW,
    RAW_NEW,
    ROOT,
    _as_read,
    _filtered,
    _readable,
    keep_columns,
)

OUT = ROOT / "etats-presentes-signe.json"
S1 = ("VOXR", "ifrs-full_OperatingExpense", "2024")


def gap_opposite(value: float, first: float) -> float | None:
    """Ecart relatif entre la valeur et l'OPPOSE du premier chiffre ; None si meme signe."""
    if value * first >= 0:
        return None
    return abs(value + first) / max(abs(value), abs(first))


def analyse() -> dict:
    res: dict = {"titles": {}, "flips": [], "opposite_not_flip": [], "exact_flips": 0}
    for panel, path in ((PANEL, RAW), (PANEL_NEW, RAW_NEW)):
        titles = json.loads(path.read_text(encoding="utf-8"))["titles"]
        for sym in panel:
            filings = _readable(titles.get(sym, {}).get("filings", []))
            table = assemble(_as_read(_filtered(filings, keep_columns)))
            t = {"restated": 0, "sign_flip": 0, "lines_both_signs": 0, "lines_both_signs_with_flip": 0}
            for st, data in table.items():
                years = [c["fiscal_year_end"] for c in data["columns"]]
                for row in data["rows"]:
                    if row["abstract"]:
                        continue
                    flipped = False
                    for r in row["restated"]:
                        t["restated"] += 1
                        value = row["values"][r["column"]]
                        gap = gap_opposite(value, r["first_reported"])
                        if gap is None:
                            continue
                        case = {"symbol": sym, "statement": st, "concept": row["concept"],
                                "fiscal_year_end": years[r["column"]], "value": value,
                                "first_reported": r["first_reported"], "gap": gap}
                        if gap <= RESTATED_TOLERANCE:
                            flipped = True
                            t["sign_flip"] += 1
                            res["exact_flips"] += gap == 0
                            res["flips"].append(case)
                        else:
                            res["opposite_not_flip"].append(case)
                    signs = {v > 0 for v in row["values"] if v}
                    if len(signs) == 2:
                        t["lines_both_signs"] += 1
                        t["lines_both_signs_with_flip"] += flipped
            res["titles"][sym] = t
    res["S1"] = any((c["symbol"], c["concept"], c["fiscal_year_end"][:4]) == S1 for c in res["flips"])
    return res


def main() -> int:
    if not (RAW.exists() and RAW_NEW.exists()):
        sys.stderr.write("gel de D76 absent\n")
        return 3
    res = analyse()
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    w = sys.stdout.write
    w(f"S1 {res['S1']} changements={len(res['flips'])} dont_exacts={res['exact_flips']} "
      f"signe_contraire_hors_seuil={len(res['opposite_not_flip'])}\n")
    for sym, t in res["titles"].items():
        w(f"{sym:5} {t}\n")
    for key in ("flips", "opposite_not_flip"):
        w(f"--- {key}\n")
        for c in res[key]:
            w(f"  {c['symbol']} {c['statement']} {c['concept']} {c['fiscal_year_end']} : "
              f"{c['value']} / {c['first_reported']} ({c['gap']:.2e})\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
