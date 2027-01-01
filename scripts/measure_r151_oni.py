"""R151 : quelle règle de seuil reproduit le tableau ONI v6 de la NOAA ?

    python -m scripts.measure_r151_oni --freeze <page ONI v6 .html>   # fige le tableau
    python -m scripts.measure_r151_oni                                # rejoue la mesure

Le tableau (`https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/oni/v6/`)
colore en rouge (bleu) chaque saison d'un épisode El Niño (La Niña). Le gel
`docs/phase0/climat-oni-tableau.json` garde, pour les 922 cellules, la valeur
ÉCRITE et la couleur. La mesure rejoue deux règles sur le fichier
`oni.ascii.txt` (fixture des tests, réelle) et compte les cellules où la
couleur diffère :

- A : valeur brute du fichier, ±0,5, au moins cinq saisons consécutives ;
- B : la même, sur la valeur arrondie au dixième, demie vers le haut.

Critère fixé avant la mesure : la règle retenue reproduit 100 % des cellules.
Sortie 0 si B le fait, 1 sinon, 3 si le gel est absent.
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sys
from pathlib import Path

from app.services import climat_oni

ROOT = Path(__file__).resolve().parents[1]
GEL = ROOT / "docs" / "phase0" / "climat-oni-tableau.json"
ONI = ROOT / "tests" / "fixtures" / "climat_oni" / "oni.ascii.txt"
COLORS = {"red": "warm", "blue": "cold", "none": "neutral"}


def freeze(page: Path) -> int:
    raw = page.read_text(encoding="utf-8", errors="replace")
    cells = []
    for row in re.findall(r"<tr>(.*?)</tr>", raw, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if not tds:
            continue
        year = re.sub(r"<[^>]+>", "", tds[0]).strip()
        if not re.fullmatch(r"\d{4}", year):
            continue
        for i, td in enumerate(tds[1:13]):
            value = html_lib.unescape(re.sub(r"<[^>]+>", "", td)).strip()
            if not value:
                continue
            color = "red" if "color:red" in td else "blue" if "color:blue" in td else "none"
            cells.append([int(year), climat_oni.SEASONS[i], float(value), color])
    GEL.write_text(json.dumps({
        "source": climat_oni.TABLE_URL,
        "read_on": "2027-01-01",
        "cells_format": ["year", "season", "value_written", "color"],
        "cells": cells,
    }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    sys.stdout.write(f"{len(cells)} cellules figees dans {GEL.name}\n")
    return 0


def _colors(rows: list[climat_oni.Season], side) -> dict[tuple[int, str], str]:
    """Les cellules d'épisode selon `side`, par la règle des cinq saisons."""
    out = {(r.year, r.season): "neutral" for r in rows}
    run: list[climat_oni.Season] = []
    for r in rows + [None]:
        if r is not None and run and side(r.anomaly) == side(run[-1].anomaly):
            run.append(r)
            continue
        if run and side(run[0].anomaly) != "neutral" and len(run) >= climat_oni.EPISODE_MIN_SEASONS:
            for x in run:
                out[(x.year, x.season)] = side(x.anomaly)
        run = [r] if r is not None else []
    return out


def _raw_side(value: float) -> str:
    return "warm" if value >= climat_oni.THRESHOLD else "cold" if value <= -climat_oni.THRESHOLD else "neutral"


def measure() -> int:
    if not GEL.exists():
        sys.stdout.write("gel absent : lancer --freeze d'abord\n")
        return 3
    table = {(y, s): (v, COLORS[c]) for y, s, v, c in json.loads(GEL.read_text(encoding="utf-8"))["cells"]}
    rows = climat_oni.parse_text(ONI.read_text(encoding="utf-8"))
    out = {"cells": len(table), "file_rows": len(rows)}
    for name, side in (("A_brut", _raw_side), ("B_arrondi", climat_oni.side)):
        got = _colors(rows, side)
        diff = [(y, s) for (y, s), (_, c) in table.items() if got.get((y, s)) != c]
        out[name] = {"desaccords": len(diff), "exemples": diff[:5]}
    written = [(r.year, r.season, r.anomaly, table[(r.year, r.season)][0]) for r in rows
               if (r.year, r.season) in table and climat_oni.tenth(r.anomaly) != table[(r.year, r.season)][0]]
    out["valeurs_ecrites_differentes_de_l_arrondi"] = written
    sys.stdout.write(json.dumps(out, ensure_ascii=True, indent=1) + "\n")
    return 0 if out["B_arrondi"]["desaccords"] == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--freeze", type=Path, help="page HTML du tableau ONI v6, telechargee")
    args = parser.parse_args(argv)
    return freeze(args.freeze) if args.freeze else measure()


if __name__ == "__main__":
    raise SystemExit(main())
