"""D210-10 : une fonction servie pour un administrateur, avec la paie de l'annee d'avant (GRUSF, OPTX).

    python -m scripts.measure_administrateurs_deux_exercices --read gel     # les grilles gelees
    python -m scripts.measure_administrateurs_deux_exercices --read vu      # les panels de D210-9
    python -m scripts.measure_administrateurs_deux_exercices --read neuf    # les circulaires de D220-5
    python -m scripts.measure_administrateurs_deux_exercices                # reunit les lectures, ecrit docs/

« Avant » est la meme chaine sans la relecture de D210-10. Elle ne joue que si rien n'est servi ou si une fonction
l'est. Protocole et criteres : docs/phase0/administrateurs-deux-exercices.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from typing import Any

from app.services import governance
from scripts import measure_administrateurs_derniers_vides as board
from scripts import measure_tableau_de_cibles as base
from scripts.measure_actions_administrateurs import ROOT

board.STEP = "read_latest_year_directors"  # les processus du pool reimportent ce module
OUT = ROOT / "administrateurs-deux-exercices.json"
MESURES = ROOT.parent.parent / "mesures"
PAGES = {"vu": MESURES / "d2109_pages", "neuf": MESURES / "d2205_pages"}
WORKERS = 6


def _read(job: tuple[str, str, Any]) -> dict[str, Any]:
    folder, name, source = job
    if folder:
        board.PAGES = PAGES[folder]
    return board._read((name, source))


def jobs(name: str) -> list[tuple[str, str, Any]]:
    if name == "gel":
        return [("", s, g) for s, t, g in base.cases._seen() if t == "directors"]
    seen = {p.stem for p in PAGES["vu"].glob("*.html")} if name == "neuf" else set()
    return [(name, p.stem, p.stem) for p in sorted(PAGES[name].glob("*.html")) if p.stem not in seen]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--read", choices=("gel", *PAGES))
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.read:
        with ProcessPoolExecutor(WORKERS) as pool:
            result = board.analyse(list(pool.map(_read, jobs(args.read), chunksize=4)))
        # C1 : une fonction servie pour une personne doit partir ; une personne, jamais.
        result["C1_just_rows_changed"] = {s: people for s, names in result["C1_just_rows_changed"].items()
                                          if (people := [n for n in names if not governance._is_function(n)])}
        (MESURES / f"deux-exercices-{args.read}.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8")
        sys.stdout.write(json.dumps({k: v for k, v in result.items() if k != "changed"}, ensure_ascii=False) + "\n")
        return 0
    found = {n: MESURES / f"deux-exercices-{n}.json" for n in ("gel", *PAGES)}
    if not all(p.exists() for p in found.values()):
        sys.stdout.write("lectures manquantes : rien ecrit\n")
        return 3
    OUT.write_text(json.dumps({n: json.loads(p.read_text(encoding="utf-8")) for n, p in found.items()},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
