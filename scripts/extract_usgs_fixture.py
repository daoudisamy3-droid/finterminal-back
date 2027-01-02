"""Tire l'extrait de test de R162 du vrai fichier de l'USGS (aucune ligne écrite à la main).

    python -m scripts.extract_usgs_fixture mesures/usgs/MCS2026_Commodities_Data.csv

Garde, octet pour octet (cp1252), l'en-tête et :
- toutes les lignes mondiales du lithium (`W`, tirets), du nickel (réserves en
  borne basse `>9,100,000`) et du zinc (`NA`) ;
- les lignes mondiales du cuivre de la mine, du Chili au Japon (tiret), pour
  l'ordre du classement ;
- deux lignes « Salient Statistics » des États-Unis, qui ne doivent pas être lues.
"""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "fixtures" / "usgs_minerals" / "extrait.csv"
FULL = {"Lithium", "Nickel", "Zinc"}


def keep(row: dict) -> bool:
    world = row["Section"].startswith("World")
    if row["Commodity"] in FULL:
        return world or row["Section"].startswith("Salient")
    if row["Commodity"] == "Copper":
        return world and row["Statistics_detail"] in ("Mine production", "Reserves")
    return False


def main(argv: list[str]) -> int:
    raw = Path(argv[0]).read_bytes().decode("cp1252")
    lines = raw.splitlines(keepends=True)
    header = lines[0]
    fields = next(csv.reader([header]))
    kept = [header]
    salient = 0
    # Les lignes physiques = les enregistrements CSV (aucun champ à retour à la
    # ligne dans ce fichier, vérifié par le compte ci-dessous).
    records = list(csv.reader(io.StringIO(raw, newline="")))
    if len(records) != len(lines):
        sys.stdout.write("des champs portent un retour a la ligne : extraction refusee\n")
        return 1
    for line, rec in zip(lines[1:], records[1:]):
        row = dict(zip(fields, rec))
        if not keep(row):
            continue
        if row["Section"].startswith("Salient"):
            if salient >= 2:
                continue
            salient += 1
        kept.append(line)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes("".join(kept).encode("cp1252"))
    sys.stdout.write(f"{len(kept) - 1} lignes -> {OUT.relative_to(ROOT)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
