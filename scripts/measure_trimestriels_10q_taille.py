"""R2-2 : la taille servie du témoin trimestriel 10-Q, pour borner sa profondeur.

Rejoue `xbrl_quarters.extract_quarters` sur les vingt émetteurs des panels de
R2-0 et R2-0b (CIK lus dans leurs gels), depuis l'archive `companyfacts.zip`,
et mesure le payload au format SERVI (JSON compact, comme Starlette) :
complet, puis coupé aux N dernières fins de trimestre par concept.

    python -m scripts.measure_trimestriels_10q_taille --archive mesures/companyfacts.zip

Sortie 3 sans rien écrire si l'archive ou un membre manque.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import zipfile
from pathlib import Path

from app.services import xbrl_quarters as xq

ROOT = Path(__file__).resolve().parents[1]
PANELS = (
    ROOT / "docs" / "phase0" / "trimestriels-10q-brut.json.gz",
    ROOT / "docs" / "phase0" / "trimestriels-10q-apparies-brut.json",
)
OUT = ROOT / "docs" / "phase0" / "trimestriels-10q-taille.json"
DEPTHS = (8, 12, 20, 40, 80)
XOM_TABLE = "0002115436"
XOM_REPORTING = "0000034088"


def _panel(path: Path) -> dict:
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    return json.loads(raw)["panel"]


def _size(obj: object) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args(argv)
    if not args.archive.is_file():
        sys.stderr.write("archive absente, rien d'ecrit\n")
        return 3
    ciks: dict[str, str] = {}
    for path in PANELS:
        ciks.update({s: e["cik"] for s, e in _panel(path).items()})
    rows = {}
    with zipfile.ZipFile(args.archive) as zf:
        names = {Path(n).name: n for n in zf.namelist()}
        for symbol, cik in sorted(ciks.items()):
            name = names.get(f"CIK{cik}.json")
            if name is None:
                sys.stderr.write(f"membre absent : {symbol}, rien d'ecrit\n")
                return 3
            full = xq.extract_quarters(json.loads(zf.read(name)))
            ends = max((len(c["quarters"]) for c in full["concepts"].values()), default=0)
            rows[symbol] = {
                "cik": cik,
                "quarter_ends_max": ends,
                "bytes_full": _size(full),
                "bytes_at_depth": {
                    str(n): _size(xq.limit_depth(full, n)) for n in DEPTHS
                },
            }
        # XOM : la holding de la table (2115436) et l'entité qui dépose les
        # comptes (34088, décision de `cik_resolution`, `#124`), fusionnées.
        table = xq.extract_quarters(json.loads(zf.read(names[f"CIK{XOM_TABLE}.json"])))
        other = xq.extract_quarters(json.loads(zf.read(names[f"CIK{XOM_REPORTING}.json"])))
        merged = xq.merge_reporting_entity(table, other, {"cik": XOM_REPORTING})
        rev = merged["concepts"]["revenues"]["quarters"]
        xom = {
            "table_cik": XOM_TABLE,
            "reporting_cik": XOM_REPORTING,
            "overlap": merged["cik_source"]["overlap"],
            "merged": merged["cik_source"]["merged"],
            "quarter_ends_table": len(table["concepts"]["revenues"]["quarters"]),
            "quarter_ends_reporting": len(other["concepts"]["revenues"]["quarters"]),
            "quarter_ends_merged": len(rev),
            "revenues_latest_4": [
                {k: p.get(k) for k in ("end", "value", "reason", "cik")} for p in rev[:4]
            ],
            "counts_merged": {c: b["counts"] for c, b in merged["concepts"].items()},
            "bytes_full": _size(merged),
            "bytes_at_depth": {str(n): _size(xq.limit_depth(merged, n)) for n in DEPTHS},
        }
    worst = {str(n): max(r["bytes_at_depth"][str(n)] for r in rows.values()) for n in DEPTHS}
    sys.stdout.write(f"XOM fusionne : {json.dumps(xom['overlap'])} fins={xom['quarter_ends_merged']}\n")
    OUT.write_text(json.dumps(
        {"archive": args.archive.name, "depths": list(DEPTHS),
         "worst_bytes_at_depth": worst, "xom_merged": xom,
         "worst_bytes_full": max(r["bytes_full"] for r in rows.values()),
         "panel": rows},
        ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    for symbol, r in rows.items():
        sys.stdout.write(f"{symbol:5} fins={r['quarter_ends_max']:3} complet={r['bytes_full']:7} "
                         + " ".join(f"{n}:{v}" for n, v in r["bytes_at_depth"].items()) + "\n")
    sys.stdout.write(f"pire par profondeur : {worst}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
