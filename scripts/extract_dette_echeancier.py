"""D224-2 : pour chaque exercice où `LongTermDebt` est seul à côté d'une part
courante, l'échéancier et le bilan déposés à la même clôture. Aucun réseau.

Et, comme témoin, le dernier exercice de chaque autre déposant qui publie aussi
la part non courante : lui dit si son `LongTermDebt` est un total.

Les candidats viennent du relevé de D224 ; seuls leurs fichiers sont relus dans
l'archive (quelques secondes au lieu de deux minutes).

    python -m scripts.extract_dette_postes --archive mesures/companyfacts.zip
    python -m scripts.extract_dette_echeancier --archive mesures/companyfacts.zip
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import xbrl_facts as xf  # noqa: E402
from scripts.extract_dette_postes import OUT as POSTES  # noqa: E402

OUT = Path("mesures/dette-echeancier.json")
TICKERS = Path("mesures/company_tickers_exchange.json")
FIRST_YEAR = 2019
MIN_CURRENT = 0.05
SHEET = ("Assets", "Liabilities", "LiabilitiesCurrent", "StockholdersEquity")
NC, T, CL = "LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"
C, CLC, DC, ST = ("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent",
                  "DebtCurrent", "ShortTermBorrowings")


def point(line: dict[str, Any], tag: str, year: int) -> list[Any] | None:
    return line["tags"].get(tag, {}).get(str(year))


def alone(line: dict[str, Any], year: int) -> bool:
    return (point(line, NC, year) is None and point(line, CL, year) is None
            and bool((point(line, T, year) or [0])[0])
            and any((point(line, t, year) or [0])[0] for t in (C, CLC, DC)))


def answered(line: dict[str, Any], year: int) -> bool:
    """`LongTermDebt`, sa part non courante et une part courante qui pèse assez
    pour distinguer les deux lectures."""
    t, nc = point(line, T, year), point(line, NC, year)
    cur = point(line, C, year) or point(line, CLC, year)
    return bool(t and nc and cur and t[0] and cur[0] >= MIN_CURRENT * t[0]
                and t[1] == nc[1] == cur[1])


def balance(raw: dict[str, Any], currency: str) -> dict[str, Any]:
    closings = xf.fiscal_year_ends(raw)
    out: dict[str, Any] = {}
    for tag in SHEET:
        rows, _ = xf.series_for_tag(raw["facts"]["us-gaap"], tag, xf.INSTANT, currency,
                                    closings=closings)
        for row in rows.values():
            out.setdefault(row["end"], {})[tag] = row["value"]
    return out


def schedules(raw: dict[str, Any], currency: str) -> dict[str, Any]:
    """Par clôture et par famille : les tranches déposées dans un rapport annuel,
    la dernière version de chacune."""
    gaap = raw["facts"]["us-gaap"]
    out: dict[str, Any] = {}
    for family, suffixes in xf._MATURITY_FAMILIES.items():
        for tranche, suffix in zip(xf.MATURITY_TRANCHES, suffixes):
            units = (gaap.get(xf._MATURITY_PREFIX + suffix) or {}).get("units") or {}
            for row in units.get(currency) or ():
                if row.get("val") is None or not row.get("end") or not xf._is_annual_report(row):
                    continue
                slot = out.setdefault(row["end"], {}).setdefault(family, {})
                if tranche not in slot or str(row.get("filed")) >= slot[tranche][1]:
                    slot[tranche] = [row["val"], str(row.get("filed"))]
    return {end: {f: {t: v[0] for t, v in tr.items()} for f, tr in fams.items()}
            for end, fams in out.items()}


def read(job: tuple[str, list[int]]) -> dict[int, Any]:
    archive, ciks = job
    out = {}
    with zipfile.ZipFile(archive) as zf:
        for cik in ciks:
            raw = json.loads(zf.read(f"CIK{cik:010d}.json"))
            currency = xf.profile(raw)[1]
            out[cik] = (schedules(raw, currency), balance(raw, currency))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()
    symbols: dict[int, str] = {}
    for row in json.loads(TICKERS.read_text(encoding="utf-8"))["data"]:
        symbols.setdefault(int(row[0]), str(row[2]))
    found = []
    for line in json.loads(POSTES.read_text(encoding="utf-8"))["lines"]:
        years = [y for y in range(FIRST_YEAR, line["year"] + 1) if alone(line, y)]
        if years:
            found.append((line, years))
            continue
        years = [y for y in range(FIRST_YEAR, line["year"] + 1) if answered(line, y)]
        if years:
            found.append((line, years[-1:]))
    ciks = [line["cik"] for line, _ in found]
    plans: dict[int, Any] = {}
    with ProcessPoolExecutor(4) as pool:
        for got in pool.map(read, [(str(args.archive), ciks[i::4]) for i in range(4)]):
            plans.update(got)
    rows = []
    for line, years in found:
        for year in years:
            end = point(line, T, year)[1]
            rows.append({
                "cik": line["cik"], "symbol": symbols.get(line["cik"]), "entity": line["entity"],
                "year": year, "latest": year == line["year"], "end": end,
                "latest_alone": line["year"] in years and point(line, NC, year) is None,
                "NC": (point(line, NC, year) or [None])[0],
                **{k: (p[0] if (p := point(line, t, year)) and p[1] == end else None)
                   for k, t in (("T", T), ("C", C), ("CLC", CLC), ("DC", DC), ("ST", ST))},
                "schedule": plans[line["cik"]][0].get(end) or {},
                "sheet": plans[line["cik"]][1].get(end) or {},
            })
    OUT.write_text(json.dumps(rows), encoding="utf-8")
    sys.stdout.write(f"{len(ciks)} deposants, {len(rows)} exercices, "
                     f"{sum(r['NC'] is not None for r in rows)} temoins, "
                     f"{sum(bool(r['schedule']) for r in rows)} avec echeancier, "
                     f"{time.monotonic() - started:.0f} s\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
