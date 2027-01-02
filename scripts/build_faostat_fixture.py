"""Extrait RÉEL de l'archive FAOSTAT pour les tests de R154 et R163 (aucune ligne écrite à la main).

    python -m scripts.measure_p22_faostat --fetch    # l'archive, une fois (mesures/, gitignoré)
    python -m scripts.build_faostat_fixture          # écrit tests/fixtures/faostat/

Garde, dans l'ordre du fichier et sans rien modifier, les lignes de l'élément
`Production` des quinze produits pour les zones du panel (dix pays et le monde),
la Chine composite (351), et les onzième et douzième pays de chaque culture
(pour que le classement se rejoue) ; plus les 40 premières lignes du fichier
(autres produits et éléments, qui doivent être ignorés). La légende des
drapeaux est recopiée telle quelle.
"""

from __future__ import annotations

import csv
import io
import sys
import zipfile
from pathlib import Path

from app.services import faostat_production as f

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "mesures" / "faostat" / "Production_Crops_Livestock_E_All_Data_Normalized.zip"
OUT = ROOT / "tests" / "fixtures" / "faostat" / "Production_Crops_Livestock_E_All_Data_(Normalized).zip"
HEAD_LINES = 40


def _zones() -> set[int]:
    """Les zones du panel, plus 351, plus les 11e et 12e pays de chaque culture."""
    panel = f.parse_archive(ARCHIVE)
    keep = {r.area_code for r in panel.rows} | set(f.COMPOSITES)
    # La dernière année DE CHAQUE PRODUIT (R163 : 2024 pour la fibre de coton et les huiles).
    last: dict[str, int] = {}
    for r in panel.rows:
        last[r.crop] = max(last.get(r.crop, r.year), r.year)
    with zipfile.ZipFile(ARCHIVE) as z:
        data, _ = f._members(z)
        by: dict[str, dict[int, float]] = {}
        with z.open(data) as raw:
            for line in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")):
                crop = f._ITEMS.get(line["Item"])
                if crop and line["Element"] == f.ELEMENT and line["Year"] == str(last[crop]) and line["Value"].strip():
                    code = int(line["Area Code"])
                    if code < f.AGGREGATES_FROM and code not in f.COMPOSITES:
                        by.setdefault(crop, {})[code] = float(line["Value"])
    for values in by.values():
        keep |= set(sorted(values, key=lambda c: -values[c])[f.TOP:f.TOP + 2])
    return keep


def main() -> int:
    if not ARCHIVE.exists():
        sys.stdout.write("archive absente : python -m scripts.measure_p22_faostat --fetch\n")
        return 3
    zones = _zones()
    out = io.StringIO()
    with zipfile.ZipFile(ARCHIVE) as z:
        data, flags = f._members(z)
        with z.open(data) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            header = text.readline()
            out.write(header)
            names = next(csv.reader(io.StringIO(header)))
            for i, line in enumerate(text):
                row = next(csv.reader(io.StringIO(line)))
                d = dict(zip(names, row))
                if i < HEAD_LINES or (
                    f._ITEMS.get(d["Item"]) and d["Element"] == f.ELEMENT and int(d["Area Code"]) in zones
                ):
                    out.write(line)
        legend = z.read(flags)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED) as w:
        w.writestr(data, out.getvalue().encode("utf-8"))
        w.writestr(flags, legend)
    sys.stdout.write(f"{OUT.stat().st_size} octets, {len(zones)} zones\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
