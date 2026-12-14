"""Phase 0 de D180 - le ratio de paie dont edgartools ne garde qu'un morceau.

Protocole et criteres : `docs/phase0/ratio-tronque.md`, ecrits avant la lecture.

    python -m scripts.measure_ratio_tronque            # relit les gels
    python -m scripts.measure_ratio_tronque --fetch    # lit le panel neuf a la SEC

Sortie 3 si un gel manque, si `EDGAR_IDENTITY` manque a la lecture, ou si
`AVGO`, le controle, n'a pas repondu.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from app.services.governance import repair_ratio, written_ratios
from scripts import measure_mediane_salarie as d173
from scripts import measure_ratio_mal_lu as d176
from scripts import measure_remuneration_dirigeant as d171

OUT = d171.RAW.with_name("ratio-tronque.json")
FRESH = d171.RAW.with_name("ratio-tronque-brut.json")
CONTROLS = ["AVGO", "HOOD", "BE", "XYZ", "USB"]
FIRST_RANK, LAST_RANK = 361, 480


def analyse(raw: dict) -> dict:
    changed, unwritten, judged = [], [], 0
    for symbol, row in raw["symbols"].items():
        read = (row.get("ratio") or {}).get("ratio")
        if not read:
            continue
        judged += 1
        section = row.get("ratio_excerpt", "")
        new, reason = repair_ratio(read, section)
        if new != read:
            changed.append({"symbol": symbol, "read": read, "served": new,
                            "reason": reason, "passage": section})
        elif float(read) not in written_ratios(section):
            unwritten.append({"symbol": symbol, "read": read})
    return {
        "read_at": raw["read_at"],
        "titles_read": sum(1 for r in raw["symbols"].values() if "facts" in r),
        "ratios_read": judged,
        "changed_by_T": changed,
        "kept_without_written_form": unwritten,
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
        FRESH.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    # Les gels de D171 et D173 gardent 1 500 caracteres du passage, ceux de
    # D176 et d'ici 3 000, la longueur que la route lit.
    gels = {"panel_d171": d171.RAW, "panel_d173": d173.FRESH,
            "panel_r": d176.FRESH, "panel_r2": d176.FRESH_R2, "panel_neuf": FRESH}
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
