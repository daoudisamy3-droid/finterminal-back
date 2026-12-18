"""Phase 0 de D219-4 - un patron repete sous un second nom, une moyenne comptee comme un patron.

Protocole et criteres : `docs/phase0/patron-repete.md`.

    python -m scripts.measure_patron_repete --fetch   # circulaires de 2023, fige le brut
    python -m scripts.measure_patron_repete           # gel de D219 (developpement)
    python -m scripts.measure_patron_repete --neuf    # circulaires de 2023, regles figees

Le gel neuf garde les faits des seules societes ou un exercice a plusieurs lignes non
nulles : sans cela, aucune regle ne peut jouer. Sortie 3 sans rien ecrire si
`EDGAR_IDENTITY` manque ou si plus d'un depot sur vingt est en erreur ; sortie 3 aussi
si le gel demande n'existe pas.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest import mock

from app.services import governance
from scripts.measure_ajustements_peo import FROZEN as KNOWN
from scripts.measure_ajustements_peo import _read
from scripts.measure_dirigeant_repete import averages, people, records
from scripts.measure_echelle_balises import _frames, _get

FRESH = KNOWN.with_name("patron-repete-2023-brut.json")
TOTAL, PAID = governance._PEO_CONCEPTS.values()
AVERAGES = {TOTAL: "ecd:NonPeoNeoAvgTotalCompAmt", PAID: "ecd:NonPeoNeoAvgCompActuallyPaidAmt"}


def _filings() -> dict[str, dict]:
    """Le dernier DEF 14A depose en 2023 par chaque societe des cadres `ecd`."""
    firms = _frames()
    found: dict[str, dict] = {}
    for quarter in range(1, 5):
        index = _get(f"https://www.sec.gov/Archives/edgar/full-index/2023/QTR{quarter}/master.idx")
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
        several = any(len(people(facts, e)) > 1 for e in {f["end"] for f in facts})
        return {**row, "facts": facts} if several else {"state": "single"}

    with ThreadPoolExecutor(8) as pool:
        rows = dict(zip(filings, pool.map(one, filings)))
    errors = sum("_error" in r for r in rows.values())
    if not rows or errors > len(rows) / 20:
        return None
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "counts": {"filings": len(rows), "errors": errors,
                       **{s: sum(r.get("state") == s for r in rows.values()) for s in ("no_instance", "single")}},
            "firms": {c: r for c, r in rows.items() if "state" not in r}}


def _served(year: dict) -> list[list]:
    return [[p.get("executive_member"), p["peo_total_comp"], p["peo_actually_paid_comp"]]
            for p in year["peos"] or [year]]


def _before(lines: dict, avg: dict) -> dict:
    """`_distinct_peos` de D206, avant D219-4 : egalite stricte, aucun nom lu."""
    kept = dict(lines)
    untagged = kept.get(None)
    if untagged:
        completes = len(kept) == 2 and not any(v in avg.get(c, ()) for c, v in untagged.items())
        for who, amounts in kept.items():
            shared = untagged.keys() & amounts.keys()
            if who is not None and (shared or completes) and all(untagged[c] == amounts[c] for c in shared):
                kept[who] = {**untagged, **amounts}
                del kept[None]
                break
    others = {w: a for w, a in kept.items()
              if not all(a.get(c) in avg.get(c, ()) for c in governance._PEO_CONCEPTS)}
    return others or kept


def _lost(firm: dict, end: str, before: list, after: list) -> list:
    """Montants servis avant et absents apres, hors repetition a 1 $ et moyenne publiee (C1)."""
    avg = averages(firm["facts"], end)
    return [value for row in before for column, value in zip((TOTAL, PAID), row[1:]) if value is not None
            and not any(r[1 if column == TOTAL else 2] is not None
                        and abs(r[1 if column == TOTAL else 2] - value) <= 1 for r in after)
            and value not in avg.get(AVERAGES[column], [])]


def analyse(raw: dict) -> dict:
    """Compare la regle servie a la meme chaine avec la regle de D206."""
    out: dict = {"years": 0, "changed": [], "left": []}
    for cik, firm in raw["firms"].items():
        rows = records(firm.get("facts", []))
        after = governance.build_peo_years(rows)
        with mock.patch.object(governance, "_distinct_peos", _before):
            before = governance.build_peo_years(rows)
        for end, year in sorted(after.items()):
            out["years"] += len(people(firm["facts"], end)) > 1
            row = {"cik": cik, "key": f"{firm['name']} ({cik}) {end}",
                   "before": _served(before[end]), "after": _served(year)}
            if year != before[end]:
                out["changed"].append({**row, "lost": _lost(firm, end, row["before"], row["after"])})
            kept = year["peos"] or []
            if any(a[c] and a[c] == b[c] for i, a in enumerate(kept) for b in kept[i + 1:]
                   for c in governance._PEO_CONCEPTS):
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
    sys.stdout.write(f"exercices a plusieurs lignes : {result['years']}\n")
    for group in ("changed", "left"):
        sys.stdout.write(f"{group} : {len(result[group])} exercices, "
                         f"{len({r['cik'] for r in result[group]})} societes\n")
        for row in result[group]:
            sys.stdout.write(f"{group} {ascii(row['key'])}\n   avant {row['before']}\n   apres {row['after']}\n"
                             + (f"   PERDU {row['lost']}\n" if row.get("lost") else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
