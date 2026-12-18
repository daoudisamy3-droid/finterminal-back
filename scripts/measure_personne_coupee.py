"""Phase 0 de D219-3 - une personne coupee en deux, un verse balise en total.

Protocole et criteres : `docs/phase0/personne-coupee.md`.

    python -m scripts.measure_personne_coupee --fetch   # circulaires de 2024, fige le brut
    python -m scripts.measure_personne_coupee           # gel de D219 (developpement)
    python -m scripts.measure_personne_coupee --neuf    # circulaires de 2024, regles figees

Le gel neuf garde les faits des seules societes ou un exercice a plusieurs lignes non
nulles dont l'une n'a qu'une colonne : sans cela, aucune des deux regles ne peut jouer.
Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque ou si plus d'un depot sur vingt
est en erreur ; sortie 3 aussi si le gel demande n'existe pas.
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

FRESH = KNOWN.with_name("personne-coupee-2024-brut.json")
TOTAL, PAID = governance._PEO_CONCEPTS.values()


def _filings() -> dict[str, dict]:
    """Le dernier DEF 14A depose en 2024 par chaque societe des cadres `ecd`."""
    firms = _frames()
    found: dict[str, dict] = {}
    for quarter in range(1, 5):
        index = _get(f"https://www.sec.gov/Archives/edgar/full-index/2024/QTR{quarter}/master.idx")
        for line in index.decode("latin-1").splitlines():
            parts = line.split("|")
            if len(parts) == 5 and parts[2] == "DEF 14A" and parts[0] in firms:
                row = {"name": parts[1], "filed": parts[3],
                       "accession": parts[4].rsplit("/", 1)[-1].removesuffix(".txt")}
                if row["filed"] >= found.get(parts[0], row)["filed"]:
                    found[parts[0]] = row
    return found


def _half_tagged(facts: list[dict]) -> bool:
    years = (people(facts, e) for e in {f["end"] for f in facts})
    return any(len(lines) > 1 and any(len(a) < 2 for a in lines.values()) for lines in years)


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
        return {**row, "facts": facts} if _half_tagged(facts) else {"state": "nothing_half_tagged"}

    with ThreadPoolExecutor(8) as pool:
        rows = dict(zip(filings, pool.map(one, filings)))
    errors = sum("_error" in r for r in rows.values())
    if not rows or errors > len(rows) / 20:
        return None
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "counts": {"filings": len(rows), "errors": errors,
                       **{s: sum(r.get("state") == s for r in rows.values())
                          for s in ("no_instance", "nothing_half_tagged")}},
            "firms": {c: r for c, r in rows.items() if "state" not in r}}


def _served(year: dict) -> list[list]:
    return [[p.get("executive_member"), p["peo_total_comp"], p["peo_actually_paid_comp"]]
            for p in year["peos"] or [year]]


def analyse(raw: dict) -> dict:
    """Compare la regle servie a la meme chaine sans R1 ni R2."""
    out: dict = {"years_half_tagged": 0, "changed": [], "left": []}
    for cik, firm in raw["firms"].items():
        rows = records(firm.get("facts", []))
        after = governance.build_peo_years(rows)
        rule, governance._repair_tagging = governance._repair_tagging, lambda lines: lines
        try:
            before = governance.build_peo_years(rows)
        finally:
            governance._repair_tagging = rule
        for end, year in sorted(after.items()):
            lines = people(firm["facts"], end)
            out["years_half_tagged"] += len(lines) > 1 and any(len(a) < 2 for a in lines.values())
            row = {"cik": cik, "key": f"{firm['name']} ({cik}) {end}",
                   "lines": [[who, a.get(TOTAL), a.get(PAID)] for who, a in lines.items()],
                   "before": _served(before[end]), "after": _served(year), "combined": year["peos_combined"]}
            if year != before[end]:
                out["changed"].append(row)
            kept = year["peos"] or []
            if any(p["peo_total_comp"] is None for p in kept) and any(
                p["peo_actually_paid_comp"] is None for p in kept
            ):
                out["left"].append(row)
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
    sys.stdout.write(f"exercices a ligne incomplete : {result['years_half_tagged']}\n"
                     f"exercices changes : {len(result['changed'])}, "
                     f"societes : {len({r['cik'] for r in result['changed']})}\n")
    for group in ("changed", "left"):
        for row in result[group]:
            sys.stdout.write(f"{group} {ascii(row['key'])}\n   lues {row['lines']}\n   avant {row['before']}\n"
                             f"   apres {row['after']}\n   somme {row['combined']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
