"""Phase 0 de D219-2 - la somme de deux dirigeants servie comme un troisieme.

Protocole et criteres : `docs/phase0/somme-de-patrons.md`.

    python -m scripts.measure_somme_peo --fetch   # circulaires de 2025, fige le brut
    python -m scripts.measure_somme_peo           # gel de D219 (developpement)
    python -m scripts.measure_somme_peo --neuf    # circulaires de 2025, regle figee

Le gel neuf garde les faits des seules societes ou un exercice a au moins trois
lignes non nulles : en dessous, aucune ne peut etre la somme des autres. Sortie 3
sans rien ecrire si `EDGAR_IDENTITY` manque ou si plus d'un depot sur vingt est en
erreur ; sortie 3 aussi si le gel demande n'existe pas.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from app.services import governance
from scripts.measure_ajustements_peo import FROZEN as KNOWN
from scripts.measure_ajustements_peo import _read
from scripts.measure_dirigeant_repete import people, records
from scripts.measure_echelle_balises import _frames, _get

FRESH = KNOWN.with_name("somme-de-patrons-2025-brut.json")
COLUMNS = governance._PEO_CONCEPTS


def _filings() -> dict[str, dict]:
    """Le dernier DEF 14A depose en 2025 par chaque societe des cadres `ecd`."""
    firms = _frames()
    found: dict[str, dict] = {}
    for quarter in range(1, 5):
        index = _get(f"https://www.sec.gov/Archives/edgar/full-index/2025/QTR{quarter}/master.idx")
        for line in index.decode("latin-1").splitlines():
            parts = line.split("|")
            if len(parts) == 5 and parts[2] == "DEF 14A" and parts[0] in firms:
                row = {"name": parts[1], "filed": parts[3],
                       "accession": parts[4].rsplit("/", 1)[-1].removesuffix(".txt")}
                if row["filed"] >= found.get(parts[0], row)["filed"]:
                    found[parts[0]] = row
    return found


def fetch() -> dict | None:
    filings = _filings()

    def one(cik: str) -> dict:
        row = filings[cik]
        try:
            facts = _read(cik, row["accession"])
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            return {**row, "_error": f"{type(exc).__name__}: {exc}"[:200]}
        if facts is None:
            return {"state": "no_instance"}
        several = any(len(people(facts, e)) > 2 for e in {f["end"] for f in facts})
        return {**row, "facts": facts} if several else {"state": "under_three_lines"}

    with ThreadPoolExecutor(8) as pool:
        rows = dict(zip(filings, pool.map(one, filings)))
    errors = sum("_error" in r for r in rows.values())
    if not rows or errors > len(rows) / 20:
        return None
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "counts": {"filings": len(rows), "errors": errors,
                       **{s: sum(r.get("state") == s for r in rows.values())
                          for s in ("no_instance", "under_three_lines")}},
            "firms": {c: r for c, r in rows.items() if "state" not in r}}


def near_sums(served: list[dict]) -> list:
    """C3 : lignes servies a moins de 1 % de la somme des autres, sur une colonne."""
    out = []
    for row in served:
        for column in COLUMNS:
            others = [p[column] for p in served if p is not row and p[column]]
            if row[column] and len(others) > 1 and abs(sum(others) - row[column]) <= abs(row[column]) / 100:
                out.append([row["executive_member"], column, row[column], sum(others)])
    return out


def analyse(raw: dict) -> dict:
    out: dict = {"years_with_three_lines": 0, "firms": set(), "changed": [], "near": []}
    for cik, firm in raw["firms"].items():
        for end, year in sorted(governance.build_peo_years(records(firm.get("facts", []))).items()):
            lines = people(firm["facts"], end)
            out["years_with_three_lines"] += len(lines) > 2
            key = f"{firm['name']} ({cik}) {end}"
            if year.get("peos_combined"):
                out["firms"].add(cik)
                out["changed"].append({
                    "key": key, "lines": [[who, *(a.get(c) for c in COLUMNS.values())] for who, a in lines.items()],
                    "served": [list(p.values()) for p in year["peos"] or [{c: year[c] for c in COLUMNS}]],
                    "combined": list(year["peos_combined"].values())})
            if near := near_sums(year["peos"] or []):
                out["near"].append({"key": key, "near": near})
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--neuf", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch() if os.environ.get("EDGAR_IDENTITY") else None
        if raw is None:
            sys.stdout.write("identite absente ou trop d'erreurs : rien d'ecrit\n")
            return 3
        FRESH.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        sys.stdout.write(f"{raw['counts']}\n")
        return 0
    path = FRESH if args.neuf else KNOWN
    if not path.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    result = analyse(json.loads(path.read_text(encoding="utf-8")))
    sys.stdout.write(f"exercices a trois lignes ou plus : {result['years_with_three_lines']}\n"
                     f"societes changees : {len(result['firms'])}\n")
    for row in result["changed"]:
        sys.stdout.write(f"change {ascii(row['key'])}\n   lues {row['lines']}\n   servies {row['served']}\n"
                         f"   somme {row['combined']}\n")
    for row in result["near"]:
        sys.stdout.write(f"proche {ascii(row['key'])} {row['near']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
