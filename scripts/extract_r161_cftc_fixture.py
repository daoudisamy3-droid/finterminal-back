"""R161 : ajoute au gel `cftc_rows.json.gz` les lignes REELLES des douze contrats neufs.

    python -m scripts.extract_r161_cftc_fixture     # Socrata depuis le pilote

Meme fenetre que les cinq contrats deja gelés (du 2023-06-01 au dernier rapport du gel,
2026-09-08), pour que `today` et les attentes des tests n'aient pas a changer. Les
lignes sont celles du jeu, champs de `cot_positioning.select_fields`, rien d'ecrit a la
main. Relancer ne double rien : les lignes des codes visés sont remplacées.
"""

from __future__ import annotations

import gzip
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from app.services import cot_positioning as cot

CHEMIN = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "macro_extended" / "cftc_rows.json.gz"
NEUFS = ("ZW", "KE", "ZC", "ZS", "SB", "KC", "CC", "CT", "LE", "GF", "PL", "PA")
DEBUT, FIN = "2023-06-01", "2026-09-08"


def main() -> int:
    gel = json.load(gzip.open(CHEMIN, "rt", encoding="utf-8"))
    bloc = gel["reports"][cot.REPORT_DISAGGREGATED]
    codes = {c.code for c in cot.CONTRACTS if c.key in NEUFS}
    assert len(codes) == len(NEUFS)
    quoted = ",".join(f"'{c}'" for c in sorted(codes))
    params = {
        "$select": cot.select_fields(cot.REPORT_DISAGGREGATED),
        "$where": (
            f"cftc_contract_market_code in({quoted}) AND "
            f"report_date_as_yyyy_mm_dd >= '{DEBUT}T00:00:00' AND "
            f"report_date_as_yyyy_mm_dd <= '{FIN}T00:00:00'"
        ),
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": "5000",
    }
    url = f"https://publicreporting.cftc.gov/resource/{cot.DATASETS[cot.REPORT_DISAGGREGATED]}.json"
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                 headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 — URL fixe, https
            rows = json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        sys.stdout.write(f"lecture impossible : {type(e).__name__}\n")
        return 3
    bloc["rows"] = [r for r in bloc["rows"] if r["cftc_contract_market_code"] not in codes] + rows
    with gzip.open(CHEMIN, "wt", encoding="utf-8") as fh:
        json.dump(gel, fh, ensure_ascii=False)
    sys.stdout.write(f"{len(rows)} lignes ajoutees, {len(bloc['rows'])} au total\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
