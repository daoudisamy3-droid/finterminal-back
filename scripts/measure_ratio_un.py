"""Phase 0 de D215 - « 1:12 » compte comme « 1: 1 ».

Protocole et criteres : `docs/phase0/ratio-un.md`, ecrits avant la lecture.

    python -m scripts.measure_ratio_un            # relit les gels
    python -m scripts.measure_ratio_un --fetch    # lit le panel neuf a la SEC

Sortie 3 si un gel manque, si `EDGAR_IDENTITY` manque a la lecture, ou si
`DASH`, le controle, n'a pas repondu.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

from app.services import governance
from scripts import measure_mediane_salarie as d173
from scripts import measure_ratio_mal_lu as d176
from scripts import measure_ratio_tronque as d180
from scripts import measure_remuneration_dirigeant as d171

OUT = d171.RAW.with_name("ratio-un.json")
FRESH = d171.RAW.with_name("ratio-un-brut.json")
CONTROLS = ["AVGO", "DASH", "USB", "WM"]
FIRST_RANK, LAST_RANK = 481, 600

# Le motif d'avant D215, garde ici pour que « avant » reste rejouable.
BEFORE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?::|to\s|-to-)\s*(?:1(?![\d.,]\d)|one\b)")
AFTER = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?::|to\s|-to-)\s*(?:1(?![.,]?\d)|one\b)")


def _serve(row: dict, pattern: re.Pattern) -> dict:
    """Le bloc pay ratio tel que la route le batit, avec ce motif."""
    ratio = row["ratio"]
    last = max((y["end"] for y in row.get("served", [])), default=None)
    witnesses = sorted(d171.rule(row["facts"], d171.TOTAL, last)[2].values()) if last else []
    saved = governance._PUBLISHED_RATIO
    governance._PUBLISHED_RATIO = pattern
    try:
        block = governance.build_pay_ratio(
            ratio=ratio.get("ratio"),
            ceo_compensation=ratio.get("ceo"),
            median_employee_compensation=ratio.get("median"),
            peo_total_comp=None,
            peo_totals=witnesses,
            ratio_section=row.get("ratio_excerpt"),
            executive_totals=[governance.coerce_money(t["total"]) for t in row.get("table", [])
                              if governance.coerce_money(t.get("total"))]
            + witnesses,
        )
    finally:
        governance._PUBLISHED_RATIO = saved
    return {k: block.get(k) for k in ("ratio", "median_employee_compensation",
                                      "ratio_unavailable_reason", "median_unavailable_reason")}


def analyse(raw: dict) -> dict:
    passages, served, ones, read = [], [], [], 0
    for symbol, row in raw["symbols"].items():
        section = row.get("ratio_excerpt")
        if not section:
            continue
        read += 1
        old, new = set(BEFORE.findall(section)), set(AFTER.findall(section))
        if old != new:
            found = [section[max(0, m.start() - 80):m.end() + 40]
                     for m in BEFORE.finditer(section) if not AFTER.match(section, m.start())]
            passages.append({"symbol": symbol, "removed": sorted(old - new), "around": found})
        if not (row.get("ratio") or {}).get("ratio") or "facts" not in row:
            continue
        before, after = _serve(row, BEFORE), _serve(row, AFTER)
        if before != after:
            served.append({"symbol": symbol, "before": before, "after": after})
        if after["ratio"] == 1:
            ones.append({"symbol": symbol, "passage": section})
    return {"read_at": raw["read_at"], "passages_read": read, "passages_changed": passages,
            "served_changed": served, "served_at_1": ones}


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
        if "facts" not in raw["symbols"].get("DASH", {}):
            sys.stdout.write("controle DASH muet : rien d'ecrit\n")
            return 3
        FRESH.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    gels = {"panel_d171": d171.RAW, "panel_d173": d173.FRESH, "panel_r": d176.FRESH,
            "panel_r2": d176.FRESH_R2, "panel_d180": d180.FRESH, "panel_neuf": FRESH}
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
