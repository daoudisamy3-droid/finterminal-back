"""Ajoute THREEFYTP10 aux fixtures réelles de la macro étendue, sans les ré-extraire.

Ré-extraire tout (`extract_macro_extended_fixtures`) changerait les nombres
attendus de chaque test du registre. Ce script ne touche qu'UNE série : il
reprend les observations RÉELLES figées par la Phase 0 R58-0
(`docs/phase0/prime-de-terme-brut.json`, lues sur `fredgraph.csv`) et les coupe à
la même fenêtre que les séries quotidiennes de la fixture : 400 jours
calendaires avant `TODAY` (2026-09-17 dans les tests) jusqu'à cette date.

Usage :

    python -m scripts.extend_macro_fixture_term_premium

Rejouable : la série est remplacée, jamais dupliquée.
"""

from __future__ import annotations

import gzip
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "macro_extended" / "fred_observations.json.gz"
BRUT = ROOT / "docs" / "phase0" / "prime-de-terme-brut.json"
TODAY = date(2026, 9, 17)
SERIES_ID = "THREEFYTP10"
DAYS = 400


def main() -> None:
    brut = json.loads(BRUT.read_text(encoding="utf-8"))
    start = TODAY - timedelta(days=DAYS)
    rows = [
        [d, "." if v is None else repr(float(v))]
        for d, v in brut["premium"]["rows"]
        if start <= date.fromisoformat(d) <= TODAY
    ]
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as fh:
        payload = json.load(fh)
    payload["series"][SERIES_ID] = rows
    with gzip.open(FIXTURE, "wt", encoding="utf-8") as fh:
        json.dump(payload, fh, separators=(",", ":"))
    print(SERIES_ID, len(rows), "observations,", rows[0][0], "a", rows[-1][0])


if __name__ == "__main__":
    main()
