"""Gel de test de R2-1 : les faits bruts du panel de R2-0b, tirés de l'archive SEC.

Le gel de R2-0b (`docs/phase0/trimestriels-10q-apparies-brut.json`) porte les
valeurs lues et Yahoo, pas les faits : un module qui doit les relire a besoin
des faits eux-mêmes. Ce script les extrait, pour les douze CIK du gel et les
seuls tags des cinq concepts appariés (USD, us-gaap), réduits aux champs lus.

    python -m scripts.freeze_xbrl_quarters_panel --archive mesures/companyfacts.zip

Sortie 3 sans rien écrire si l'archive ou un membre du panel manque.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import zipfile
from pathlib import Path

from app.services import xbrl_facts
from app.services.xbrl_quarters import QUARTER_CONCEPTS

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "phase0" / "trimestriels-10q-apparies-brut.json"
OUT = ROOT / "tests" / "fixtures" / "xbrl_quarters" / "panel-r2-0b.json.gz"
FIELDS = ("start", "end", "val", "form", "filed", "accn")


def reduce(facts: dict) -> dict:
    gaap = (facts.get("facts") or {}).get(xbrl_facts.USGAAP) or {}
    tags = {t for c in QUARTER_CONCEPTS for t in xbrl_facts.CONCEPTS[c].usgaap}
    kept = {}
    for tag in sorted(tags):
        rows = ((gaap.get(tag) or {}).get("units") or {}).get("USD")
        if rows:
            kept[tag] = {"units": {"USD": [{k: r.get(k) for k in FIELDS if k in r}
                                           for r in rows]}}
    return {"cik": facts.get("cik"), "entityName": facts.get("entityName"),
            "facts": {xbrl_facts.USGAAP: kept}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args(argv)
    panel = json.loads(SOURCE.read_text(encoding="utf-8"))["panel"]
    if not args.archive.is_file():
        sys.stderr.write("archive absente, rien d'ecrit\n")
        return 3
    out = {}
    with zipfile.ZipFile(args.archive) as zf:
        names = {Path(n).name: n for n in zf.namelist()}
        for symbol, entry in sorted(panel.items()):
            name = names.get(f"CIK{entry['cik']}.json")
            if name is None:
                sys.stderr.write(f"membre absent : {symbol}, rien d'ecrit\n")
                return 3
            out[symbol] = reduce(json.loads(zf.read(name)))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(gzip.compress(
        json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8"),
        mtime=0))
    sys.stdout.write(f"{len(out)} emetteurs, {OUT.stat().st_size} octets\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
