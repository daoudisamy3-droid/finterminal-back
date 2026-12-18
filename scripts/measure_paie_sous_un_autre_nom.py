"""Phase 0 de D219-5 - la paie d'un patron balisee aussi sous le nom d'un autre.

Protocole et criteres : `docs/phase0/paie-sous-un-autre-nom.md`.

    python -m scripts.measure_paie_sous_un_autre_nom --fetch          # tableaux de paie, gel de D219
    python -m scripts.measure_paie_sous_un_autre_nom --fetch --neuf   # circulaires de 2023, 2024 et 2025
    python -m scripts.measure_paie_sous_un_autre_nom [--neuf]         # rejoue la regle sur le gel

Les faits balises sont deja geles (D219, D219-2 a D219-4). `--fetch` lit, par la chaine du
service, le tableau de paie des seules circulaires ou deux patrons d'un meme exercice
partagent un montant. Sortie 3 sans rien ecrire si l'identite SEC manque, si une lecture
echoue, ou si le gel demande n'existe pas.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from unittest import mock

from app.services import governance
from scripts.measure_ajustements_peo import FROZEN as KNOWN
from scripts.measure_dirigeant_repete import records

FRESH = {
    "2025": KNOWN.with_name("somme-de-patrons-2025-brut.json"),
    "2024": KNOWN.with_name("personne-coupee-2024-brut.json"),
    "2023": KNOWN.with_name("patron-repete-2023-brut.json"),
}
OUT = {False: KNOWN.with_name("paie-sous-un-autre-nom-brut.json"),
       True: KNOWN.with_name("paie-sous-un-autre-nom-neuf-brut.json")}


def _twins(year: dict) -> bool:
    """Deux patrons servis, un montant commun a 1 $ pres."""
    rows = year["peos"] or []
    return any(a[c] and b[c] and abs(a[c] - b[c]) <= 1 for i, a in enumerate(rows) for b in rows[i + 1:]
               for c in governance._PEO_CONCEPTS)


def _concerned(fresh: bool) -> dict[str, dict]:
    """Les circulaires a lire, par cle `gel/cik`."""
    out = {}
    for name, path in (FRESH if fresh else {"dev": KNOWN}).items():
        for cik, firm in json.loads(path.read_text(encoding="utf-8"))["firms"].items():
            years = governance.build_peo_years(records(firm.get("facts", [])))
            if any(_twins(y) for y in years.values()):
                out[f"{name}/{cik}"] = firm
    return out


def _read_table(item: tuple[str, dict]) -> tuple[str, dict]:
    from app.services import edgar

    key, firm = item
    cik = key.split("/")[1]
    selection = {"form": "DEF 14A", "filed_date": firm.get("filed", ""), "accession_number": firm["accession"],
                 "cik": int(cik), "entity_name": firm["name"]}
    seen: list[dict] = []
    real = governance.main_table_people

    def spy(tree):
        seen.append(real(tree))
        return seen[-1]

    try:
        with mock.patch.object(governance, "main_table_people", spy):
            payload = edgar._fetch_governance_sync(firm["name"], selection, edgar.SEC_LIMITER)
    except Exception as exc:  # noqa: BLE001 - la cause est rendue, pas avalee
        return key, {"_error": f"{type(exc).__name__}: {exc}"[:200]}
    pay = payload["executive_compensation"]
    return key, {"name": firm["name"], "filed": firm.get("filed"), "accession": firm["accession"],
                 "rows_not_read": pay["rows_not_read"],
                 "main": [[end, column, sorted(who)] for (end, column), who in sorted(seen[0].items())],
                 "served": {y["fiscal_year_end"][:10]: _served(y) for y in payload["pay_vs_performance"]["years"]
                            if y["fiscal_year_end"]},
                 "rows": [[r["name"], r["title"], r["year"], r["total"]] for r in pay["rows"]]}


def fetch(fresh: bool) -> dict | None:
    with ProcessPoolExecutor(3) as pool:
        read = dict(pool.map(_read_table, _concerned(fresh).items()))
    errors = {k: r["_error"] for k, r in read.items() if "_error" in r}
    if not read or errors:
        sys.stdout.write(ascii(errors) + "\n")
        return None
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "firms": read}


def _served(year: dict) -> list[list]:
    return [[p.get("executive_member"), p["peo_total_comp"], p["peo_actually_paid_comp"]]
            for p in year["peos"] or [year]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--neuf", action="store_true")
    args = parser.parse_args(argv)
    out = OUT[args.neuf]
    if args.fetch:
        raw = fetch(args.neuf) if os.environ.get("EDGAR_IDENTITY") else None
        if raw is None:
            sys.stdout.write("identite absente ou lecture en erreur : rien d'ecrit\n")
            return 3
        out.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        sys.stdout.write(f"{len(raw['firms'])} circulaires\n")
        return 0
    if not out.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    tables = json.loads(out.read_text(encoding="utf-8"))["firms"]
    changed, kept = [], []
    for key, firm in _concerned(args.neuf).items():
        table = tables[key]
        main_rows = {(end, column): set(who) for end, column, who in table["main"]}
        rows = [{"name": n, "year": y, "total": t} for n, _, y, t in table["rows"]]
        before = governance.build_peo_years(records(firm["facts"]))
        with mock.patch.object(governance, "main_table_people", lambda tree, m=main_rows: m):
            after = governance.drop_borrowed_names(before, None, rows)
        for end, year in sorted(before.items()):
            if after[end] != year or _twins(year):
                group = changed if after[end] != year else kept
                group.append((key, firm["name"], end, _served(year), _served(after[end]),
                              [sorted(main_rows.get((end, c), [])) for c in governance._PEO_CONCEPTS],
                              [[n, t] for n, _, y, t in table["rows"] if y == int(end[:4])],
                              table["served"].get(end)))
    known = {k.split("/")[1] for k in _concerned(False)} if args.neuf else set()
    for title, group in (("modifies", changed), ("restent a plusieurs", kept)):
        ciks = {row[0].split("/")[1] for row in group}
        sys.stdout.write(f"\n{title} : {len(group)} exercices, {len(ciks)} societes, dont {len(ciks - known)} nouvelles\n")
        for key, name, end, was, now, main_row, pay, served in group:
            new = "" if not args.neuf or key.split("/")[1] in known else " NOUVELLE"
            sys.stdout.write(f"{key}{new} {ascii(name)} {end}\n   avant {was}\n   apres {now}\n"
                             f"   service {served}\n   ligne principale {main_row}\n   tableau de paie {ascii(pay)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
