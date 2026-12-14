"""Phase 0 de D176 - le ratio de paie lu contre le ratio publie.

Protocole et criteres : `docs/phase0/ratio-mal-lu.md`, ecrits avant la lecture.

    python -m scripts.measure_ratio_mal_lu            # relit les gels
    python -m scripts.measure_ratio_mal_lu --fetch    # lit le panel neuf a la SEC

Sortie 3 si un gel manque, si `EDGAR_IDENTITY` manque a la lecture, ou si
`AVGO`, le controle, n'a pas repondu.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services.governance import published_ratios, reread_ratio
from scripts import measure_mediane_salarie as d173
from scripts import measure_remuneration_dirigeant as d171

OUT = d171.RAW.with_name("ratio-mal-lu.json")
FRESH = d171.RAW.with_name("ratio-mal-lu-brut.json")
FRESH_R2 = d171.RAW.with_name("ratio-mal-lu-r2-brut.json")
CONTROLS = ["AVGO", "C", "RDDT"]
FIRST_RANK, LAST_RANK = 241, 360  # R : 121 a 240, deja gele


def analyse(raw: dict) -> dict:
    changed, unpublished, judged = [], [], 0
    for symbol, row in raw["symbols"].items():
        ratio = row.get("ratio") or {}
        read, median = ratio.get("ratio"), ratio.get("median")
        if not read:
            continue
        judged += 1
        section = row.get("ratio_excerpt", "")
        last = max((y["end"] for y in row["served"]), default=None)
        witnesses = sorted(d171.rule(row["facts"], d171.TOTAL, last)[2].values()) if last else []
        new = reread_ratio(float(read), median and float(median), witnesses, section)
        if new != float(read):
            changed.append({"symbol": symbol, "read": read, "served": new, "median": median,
                            "witnesses": witnesses, "passage": section})
        elif float(read) not in published_ratios(section):
            unpublished.append({"symbol": symbol, "read": read})
    return {
        "read_at": raw["read_at"],
        "titles_read": sum(1 for r in raw["symbols"].values() if "facts" in r),
        "ratios_read": judged,
        "changed_by_R": changed,
        "kept_without_published_form": unpublished,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien d'ecrit\n")
            return 3
        d173.CONTROLS, d173.FIRST_RANK, d173.LAST_RANK = CONTROLS, FIRST_RANK, LAST_RANK
        raw = d173.fetch()
        if "facts" not in raw["symbols"].get("AVGO", {}):
            sys.stdout.write("controle AVGO muet : rien d'ecrit\n")
            return 3
        FRESH_R2.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    gels = {"panel_d171": d171.RAW, "panel_d173": d173.FRESH,
            "panel_r": FRESH, "panel_r2": FRESH_R2}
    if not all(path.exists() for path in gels.values()):
        sys.stdout.write("gel absent\n")
        return 3
    result = {name: analyse(json.loads(path.read_text(encoding="utf-8")))
              for name, path in gels.items()}
    OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, indent=1, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
