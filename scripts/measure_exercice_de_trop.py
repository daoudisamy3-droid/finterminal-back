"""Phase 0 de D219-6 - un exercice de trop, a la date ou un patron est parti.

Protocole et criteres : `docs/phase0/exercice-de-trop.md`.

    python -m scripts.measure_exercice_de_trop --fetch          # place des balises, gel de D219
    python -m scripts.measure_exercice_de_trop --fetch --neuf   # les societes que D219 n'a pas gardees
    python -m scripts.measure_exercice_de_trop [--neuf]         # rejoue la regle sur le gel

Une date « hors exercice » porte la paie d'un patron mais pas la moyenne des autres
dirigeants, alors que la circulaire en publie pour d'autres dates. Le gel garde ces
seules societes : leurs faits, et chaque ligne de tableau ou la paie d'un patron est
balisee. Sortie 3 sans rien ecrire si l'identite SEC manque ou si plus d'une lecture
sur vingt echoue.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest import mock

from lxml import html

from app.services import governance
from scripts.measure_ajustements_peo import FROZEN as KNOWN
from scripts.measure_ajustements_peo import _read as read_facts
from scripts.measure_dirigeant_repete import records
from scripts.measure_echelle_balises import _frames, _get

OUT = {False: KNOWN.with_name("exercice-de-trop-brut.json"),
       True: KNOWN.with_name("exercice-de-trop-neuf-brut.json")}


def stray_ends(facts: list[dict]) -> set[str]:
    """Les dates qui portent la paie d'un patron et pas la moyenne des autres."""
    paid = {f["end"] for f in facts if f["concept"] in governance._PEO_CONCEPTS.values() and f["value"]}
    full = {f["end"] for f in facts if f["concept"] in governance._NEO_AVERAGE_CONCEPTS}
    return paid - full if full else set()


def _document(cik: str, accession: str) -> bytes:
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}"
    items = json.loads(_get(f"{folder}/index.json"))["directory"]["item"]
    pages = [i for i in items if i["name"].endswith(".htm") and "index" not in i["name"]]
    return _get(f"{folder}/{max(pages, key=lambda i: int(i['size'] or 0))['name']}")


def tagged_rows(tree) -> list[dict]:
    """Chaque ligne de tableau ou une paie de patron est balisee, dans l'ordre du document."""
    contexts: dict[str, list[str]] = {}
    rows: dict = {}
    for node in tree.iter():
        tag = node.tag.lower() if isinstance(node.tag, str) else ""
        if tag.endswith(":context"):
            parts = {n.tag.lower().split(":")[-1]: n.text_content().strip()
                     for n in node.iter() if isinstance(n.tag, str)}
            contexts[node.get("id")] = [parts.get("startdate", ""), parts.get("enddate", "")[:10],
                                        parts.get("explicitmember", "")]
        elif tag.endswith("nonfraction") and node.get("name") in (
                *governance._PEO_CONCEPTS.values(), governance._MAIN_ROW_CONCEPT):
            row = next(node.iterancestors("tr"), None)
            rows.setdefault(row, []).append((node.get("name"), node.get("contextref"), node.text_content().strip()))
    out = []
    for row, tags in rows.items():
        if any(name != governance._MAIN_ROW_CONCEPT for name, _, _ in tags):
            out.append({"text": "" if row is None else " ".join(row.text_content().split())[:160],
                        "tags": [[name[4:], *contexts.get(ref, ["", "", ""]), text] for name, ref, text in tags]})
    return out


def _one(item: tuple[str, dict]) -> tuple[str, dict]:
    cik, firm = item
    row = {"name": firm["name"], "accession": firm["accession"]}
    try:
        facts = firm.get("facts") or read_facts(cik, firm["accession"]) or []
        if not stray_ends(facts):
            return cik, {}
        tree = html.fromstring(_document(cik, firm["accession"]))
        return cik, {**row, "facts": facts, "rows": tagged_rows(tree)}
    except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
        return cik, {**row, "_error": f"{type(exc).__name__}: {exc}"[:200]}


def fetch(fresh: bool) -> dict | None:
    known = json.loads(KNOWN.read_text(encoding="utf-8"))["firms"]
    firms = known
    if fresh:
        firms = {c: {"name": f["name"], "accession": f["accn"]} for c, f in _frames().items() if c not in known}
    else:
        firms = {c: f for c, f in known.items() if f.get("facts")}
    with ThreadPoolExecutor(8) as pool:
        read = dict(pool.map(_one, firms.items()))
    errors = sum("_error" in r for r in read.values())
    if not read or errors > len(read) / 20:
        sys.stdout.write(f"{errors} erreurs sur {len(read)}\n")
        return None
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "filings": len(read),
            "errors": errors, "firms": {c: r for c, r in read.items() if r}}


def printed_years(rows: list[dict]) -> dict[tuple[str, str, str | None], str]:
    """Ce que rend `governance.main_row_years`, relu dans le gel."""
    out = {}
    for row in rows:
        ends = {end for name, _, end, _, _ in row["tags"] if f"ecd:{name}" == governance._MAIN_ROW_CONCEPT}
        for name, _, end, who, _ in row["tags"]:
            if len(ends) == 1 and f"ecd:{name}" != governance._MAIN_ROW_CONCEPT:
                out[(end, f"ecd:{name}", who or None)] = next(iter(ends))
    return out


def replay(firm: dict) -> tuple[set[str], set[str], dict, dict]:
    """(dates hors exercice, dates videes, exercices avant, exercices apres).

    Le gel ne garde pas les faits de rendement : leurs dates viennent des lignes lues.
    """
    ends = {end for row in firm["rows"] for name, _, end, _, _ in row["tags"]
            if f"ecd:{name}" == governance._MAIN_ROW_CONCEPT}
    facts = records(firm["facts"])
    marks = [{"concept": governance._MAIN_ROW_CONCEPT, "period_end": end, "numeric_value": 1.0} for end in ends]
    with mock.patch.object(governance, "main_row_years", lambda tree: printed_years(firm["rows"])):
        settled, emptied = governance.settle_departures(facts + marks, None)
    return (stray_ends(firm["facts"]) - ends, emptied,
            governance.build_peo_years(facts), governance.build_peo_years(settled))


def _served(year: dict | None) -> list[list] | None:
    return year and [[p.get("executive_member"), p["peo_total_comp"], p["peo_actually_paid_comp"]]
                     for p in year["peos"] or [year]]


def _amounts(years: dict) -> set[float]:
    return {v for year in years.values() for _, *pay in _served(year) for v in pay if v}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--neuf", action="store_true")
    args = parser.parse_args(argv)
    out = OUT[args.neuf]
    if args.fetch:
        raw = fetch(args.neuf) if os.environ.get("EDGAR_IDENTITY") else None
        if raw is None:
            sys.stdout.write("identite absente ou trop d'erreurs : rien d'ecrit\n")
            return 3
        out.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        sys.stdout.write(f"{raw['filings']} circulaires, {raw['errors']} erreurs, {len(raw['firms'])} gardees\n")
        return 0
    if not out.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    raw = json.loads(out.read_text(encoding="utf-8"))
    firms = {c: f for c, f in raw["firms"].items() if "facts" in f}
    read = {c: replay(f) for c, f in firms.items()}
    out_of_year = {c: r for c, r in read.items() if r[0]}
    changed = {c: r for c, r in out_of_year.items() if r[2] != r[3]}
    sys.stdout.write(f"{raw['filings']} circulaires, {raw['errors']} en erreur ; dates hors exercice : "
                     f"{sum(len(r[0]) for r in out_of_year.values())} chez {len(out_of_year)} societes ; "
                     f"videes : {sum(len(r[1]) for r in read.values())} chez {len(changed)} societes\n")
    for cik, (stray, emptied, before, after) in out_of_year.items():
        sys.stdout.write(f"\n{cik} {ascii(firms[cik]['name'])} hors exercice {sorted(stray)} videes {sorted(emptied)}\n")
        for end in sorted(before.keys() | after):
            if before.get(end) != after.get(end):
                sys.stdout.write(f"   {end}\n      avant {_served(before.get(end))}\n      apres {_served(after.get(end))}\n")
        lost = _amounts(before) - _amounts(after)
        if lost:
            sys.stdout.write(f"   C1 : montants disparus {sorted(lost)}\n")
        years = {end[:4] for end in stray} | {str(int(end[:4]) + 1) for end in stray}
        for row in firms[cik]["rows"]:
            if any(end in stray or (name.startswith("Total") and end[:4] in years) for name, _, end, _, _ in row["tags"]):
                main_row = any(f"ecd:{t[0]}" == governance._MAIN_ROW_CONCEPT for t in row["tags"])
                sys.stdout.write(f"      {'PRINCIPALE' if main_row else 'detail'} {ascii(row['text'][:70])} "
                                 f"{ascii([[t[0][3:8], t[2], t[3].split(':')[-1], t[4]] for t in row['tags']])}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
