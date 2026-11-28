"""D73 : un point de bilan servi a une date qui n'est pas une cloture d'exercice.

    python -m scripts.measure_fin_exercice --archive mesures/companyfacts.zip

Lit l'archive `companyfacts.zip` de la SEC (hors depot), passe chaque emetteur
par `extract_fundamentals` lui-meme, et ecrit `docs/phase0/fin-exercice.json`.
Aucun reseau.

Ecrit AVANT la lecture. Les clotures d'un emetteur sont les `end` de ses faits
de DUREE annuelle (350-400 j) deposes dans un rapport annuel, toutes
taxonomies us-gaap / ifrs-full confondues. Un point d'INSTANT servi est
« hors cloture » quand son `end` n'en fait pas partie. Pour chacun on dit :
- `recoverable` : le meme tag porte, dans un rapport annuel, un instant date
  d'une cloture de la meme annee civile ;
- `near` : une cloture est a 7 jours ou moins (date voisine, pas un trimestre) ;
- `no_fye_in_year` : aucune cloture connue cette annee civile (exercice
  transitoire, comparatif ancien).
Controle : `MPWR` 2025, `shares_outstanding_end` servi au 2025-03-31 (MCP,
2026-11-28) ; s'il n'est pas hors cloture, la mesure ne mesure rien : sortie 3.
"""
import argparse
import json
import sys
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path

from app.services.xbrl_facts import (
    CONCEPTS,
    INSTANT,
    SUPPORTED_TAXONOMIES,
    _is_annual_duration,
    _is_annual_report,
    _is_annual_instant,
    extract_fundamentals,
)
from scripts.measure_year_ago_revenue import FIRST_PEERS, HELD_AND_WATCHED

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "phase0" / "fin-exercice.json"
TICKERS = ROOT / "mesures" / "company_tickers_exchange.json"
NEAR_DAYS = 7
CONTROL = (1280452, "shares_outstanding_end", 2025, "2025-03-31")


def fiscal_year_ends(facts):
    ends = set()
    for taxonomy in SUPPORTED_TAXONOMIES:
        for node in ((facts.get("facts") or {}).get(taxonomy) or {}).values():
            for rows in ((node or {}).get("units") or {}).values():
                for row in rows or ():
                    if _is_annual_report(row) and _is_annual_duration(row):
                        ends.add(row["end"])
    return ends


def instants_at(facts, point, unit, fyes):
    node = ((facts.get("facts") or {}).get(point["taxonomy"]) or {}).get(point["tag_used"]) or {}
    return [
        row for row in (node.get("units") or {}).get(unit) or ()
        if _is_annual_report(row) and _is_annual_instant(row)
        and row.get("end") in fyes and str(row["end"])[:4] == str(point["year"])
    ]


def measure(facts, cik):
    fyes = fiscal_year_ends(facts)
    body = extract_fundamentals(facts)
    out = []
    served = 0
    for name, concept in CONCEPTS.items():
        if concept.period_type != INSTANT:
            continue
        block = body["concepts"][name]
        for point in block["series"]:
            served += 1
            end = str(point.get("end"))
            if end in fyes:
                continue
            year_fyes = [f for f in fyes if f[:4] == end[:4]]
            gap = min(
                (abs((date.fromisoformat(f) - date.fromisoformat(end)).days) for f in fyes),
                default=None,
            )
            out.append({
                "cik": cik, "concept": name, "year": point["year"], "end": end,
                "filed": point["filed"], "form": point["form"], "tag": point["tag_used"],
                "recoverable": bool(instants_at(facts, point, block["unit"], fyes)),
                "near": gap is not None and gap <= NEAR_DAYS,
                "no_fye_in_year": not year_fyes,
            })
    return served, out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", default=str(ROOT / "mesures" / "companyfacts.zip"))
    args = parser.parse_args()
    tickers = json.loads(TICKERS.read_text(encoding="utf-8"))
    by_ticker = {row[2]: row[0] for row in tickers["data"]}
    panel = {by_ticker[t]: t for t in HELD_AND_WATCHED + FIRST_PEERS if t in by_ticker}

    served_total = 0
    issuers = 0
    off = []
    with zipfile.ZipFile(args.archive) as zf:
        for info in zf.infolist():
            if not info.filename.startswith("CIK"):
                continue
            cik = int(info.filename[3:13])
            try:
                facts = json.loads(zf.read(info))
            except ValueError:
                continue
            served, rows = measure(facts, cik)
            if served:
                issuers += 1
            served_total += served
            off.extend(rows)

    cik_ctrl, concept_ctrl, year_ctrl, end_ctrl = CONTROL
    if not any(
        r["cik"] == cik_ctrl and r["concept"] == concept_ctrl
        and r["year"] == year_ctrl and r["end"] == end_ctrl for r in off
    ):
        print("controle MPWR 2025 non retrouve : rien d'ecrit")
        sys.exit(3)

    def kind(r):
        if r["no_fye_in_year"]:
            return "no_fye_in_year"
        if r["near"]:
            return "near"
        return "recoverable" if r["recoverable"] else "not_recoverable"

    by_kind = Counter(kind(r) for r in off)
    by_year = Counter(r["year"] for r in off if kind(r) in ("recoverable", "not_recoverable"))
    by_concept = Counter(r["concept"] for r in off if kind(r) in ("recoverable", "not_recoverable"))
    issuers_off = len({r["cik"] for r in off if kind(r) in ("recoverable", "not_recoverable")})
    summary = {
        "measured": date.today().isoformat(),
        "issuers_with_instants": issuers,
        "instant_points_served": served_total,
        "off_fye_points": len(off),
        "by_kind": dict(by_kind),
        "issuers_quarter_like": issuers_off,
        "quarter_like_by_year": {str(k): v for k, v in sorted(by_year.items(), reverse=True)[:12]},
        "quarter_like_by_concept": dict(by_concept.most_common()),
        "panel": [dict(r, ticker=panel[r["cik"]]) for r in off if r["cik"] in panel],
        "examples": {
            k: [r for r in off if kind(r) == k][:8]
            for k in ("recoverable", "not_recoverable", "near", "no_fye_in_year")
        },
    }
    OUT.write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("ecrit", OUT.name, len(off), dict(by_kind))


if __name__ == "__main__":
    main()
