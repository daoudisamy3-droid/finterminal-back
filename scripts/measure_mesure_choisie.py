"""Phase 0 de D220-3 - la mesure choisie par la societe, contre ses rapports annuels.

Protocole et criteres : `docs/phase0/mesure-choisie.md`.

    python -m scripts.measure_mesure_choisie --fetch companyfacts.zip  # fige le brut
    python -m scripts.measure_mesure_choisie                # moitie qui a fait la regle
    python -m scripts.measure_mesure_choisie --moitie neuf  # moitie jugee une fois

`companyfacts.zip` est l'archive publique de la SEC (1,4 Go, lue en une minute).
Population : toute societe dont une circulaire balise `ecd:CoSelectedMeasureAmt`.
Moitie : CIK pair = dev, impair = neuf. Sortie 3 sans rien ecrire si l'archive ne
porte pas American Superconductor.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from app.services import governance

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "mesure-choisie-brut.json"
WITNESS = "880807"  # American Superconductor
WORKERS = max(2, min(6, (os.cpu_count() or 4) - 2))
CONCEPTS = (*governance.NET_INCOME_CONCEPTS, *governance.MEASURE_CONCEPTS)


def _read(path: str, names: list[str]) -> dict[str, dict]:
    found = {}
    with zipfile.ZipFile(path) as archive:
        for name in names:
            raw = archive.read(name)
            if b'"CoSelectedMeasureAmt"' not in raw:
                continue
            body = json.loads(raw)
            rows = [{**r, "unit": unit}
                    for unit, facts in body["facts"]["ecd"]["CoSelectedMeasureAmt"]["units"].items()
                    for r in facts if r["form"].startswith("DEF 14A") or r["form"] == "DEFR14A"]
            if not rows:
                continue
            accn = max(rows, key=lambda r: (r["filed"], r["accn"]))["accn"]
            mine = [r for r in rows if r["accn"] == accn]
            gaap = {c: body["facts"].get("us-gaap", {}).get(c, {}).get("units", {}).get("USD", [])
                    for c in CONCEPTS}
            years = {r["end"]: r["val"] for r in mine}
            reports = {c: governance.reported_net_income(facts) for c, facts in gaap.items()}
            # D220-2 : les exercices voisins aussi, une circulaire peut etre decalee d'un an.
            ends = set(years) | {governance.neighbour_end(e, r, sign)
                                 for e in years for r in reports.values() for sign in (1, -1)}
            found[str(body["cik"])] = {
                "name": body["entityName"], "accn": accn, "units": sorted({r["unit"] for r in mine}),
                "years": years,
                "net": {r["end"]: r["val"] for r in gaap["NetIncomeLoss"] if r["accn"] == accn},
                "reports": {c: kept for c, r in reports.items()
                            if (kept := {e: v for e, v in sorted(r.items()) if e in ends})},
            }
    return found


def fetch(path: str) -> dict | None:
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if re.fullmatch(r"CIK\d+\.json", n)]
    chunks = [names[i::WORKERS * 8] for i in range(WORKERS * 8)]
    firms: dict[str, dict] = {}
    with ProcessPoolExecutor(WORKERS) as pool:
        for part in pool.map(_read, [path] * len(chunks), chunks):
            firms.update(part)
    if WITNESS not in firms:
        return None
    return {"archive_bytes": os.path.getsize(path), "firms": dict(sorted(firms.items(), key=lambda f: int(f[0])))}


def judged(firm: dict) -> tuple[set[str], dict[str, float], set[int]]:
    """Par le code servi : exercices retires, mesures aux vraies dates, puissances du benefice."""
    ends = sorted({*firm["years"], *firm["net"]})
    rows = [{"fiscal_year_end": e, "net_income": firm["net"].get(e), "scale_errors": [],
             "company_selected_measure_value": firm["years"].get(e)} for e in ends]
    years = governance.withhold_against_reports(rows, firm["reports"])
    wrong = {y["fiscal_year_end"] for y in years
             if "company_selected_measure_value" in y["scale_errors"]}
    dated = {y["fiscal_year_end"]: r["company_selected_measure_value"] for y, r in zip(years, rows)}
    return wrong, dated, {e for y in years for e in [y["fiscal_year_end"]] if "net_income" in y["scale_errors"]}


def analyse(raw: dict, half: str) -> dict:
    firms = {c: f for c, f in raw["firms"].items() if (int(c) % 2 == 0) == (half == "dev")}
    years = witnessed = equal_withheld = 0
    withheld, kept = {}, {}
    for firm in firms.values():
        wrong, dated, net_wrong = judged(firm)
        years += len(dated)
        last = max(dated)
        row = {"units": firm["units"], "years": dated, "last_reports": {
            c.replace("FromContractWithCustomer", "")[:28]: r[last]
            for c, r in firm["reports"].items() if last in r}}
        for end, value in dated.items():
            same = [v for r in firm["reports"].values() for v in r.get(end) or () if v == value]
            witnessed += bool(same)
            equal_withheld += bool(same) and end in wrong
        if wrong:
            withheld[firm["name"]] = {**row, "withheld": sorted(wrong), "net_wrong": bool(net_wrong)}
        elif net_wrong:
            kept[firm["name"]] = row
    return {"half": half, "firms": len(firms), "years": years, "equal_to_report": witnessed,
            "withheld_firms": len(withheld), "equal_but_withheld": equal_withheld,
            "withheld": withheld, "net_wrong_measure_kept": kept}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", metavar="ARCHIVE")
    parser.add_argument("--moitie", choices=("dev", "neuf"), default="dev")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch(args.fetch)
        if raw is None:
            sys.stdout.write("temoin absent de l'archive : rien d'ecrit\n")
            return 3
        FROZEN.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    result = analyse(json.loads(FROZEN.read_text(encoding="utf-8")), args.moitie)
    for key, value in result.items():
        if isinstance(value, dict):
            sys.stdout.write(f"{key}: {len(value)}\n")
            for name, row in value.items():
                sys.stdout.write(f"   {name}: {json.dumps(row)}\n".encode("ascii", "replace").decode())
        else:
            sys.stdout.write(f"{key}: {value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
