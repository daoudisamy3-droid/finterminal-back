"""D226 : un exercice de 52 ou 53 semaines en écrase un autre.

`docs/phase0/exercice-53-semaines.md` porte les critères, écrits avant lecture.
L'archive SEC (1,4 Go) n'est relue qu'une fois : `--extract` range à part les
déposants dont un fait est daté du 1er au 20 janvier. Aucun réseau.

    python -m scripts.measure_exercice_53_semaines --extract mesures/companyfacts.zip
    python -m scripts.measure_exercice_53_semaines --closings
    python -m scripts.measure_exercice_53_semaines --compare    # ceux qui changent
    python -m scripts.measure_exercice_53_semaines --controls   # tous les autres
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import xbrl_facts as xf  # noqa: E402

SUBSET = Path("mesures/d226")
WORKERS = 5
CHUNKS = 8  # parts par archive, pour équilibrer les processus
JOBS = [(part, chunk) for part in range(WORKERS) for chunk in range(CHUNKS)]
JANUARY = re.compile(rb'"end":\s*"\d{4}-01-(?:0[1-9]|1\d|20)"')


def extract_slice(job: tuple[str, int]) -> dict[str, int]:
    """Copie les octets, sans lire le JSON : la lecture est dans `--closings`."""
    archive, part = job
    counts: Counter[str] = Counter()
    out = SUBSET / f"janvier-{part}.zip"
    with zipfile.ZipFile(archive) as zf, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as dst:
        for name in sorted(n for n in zf.namelist() if n.startswith("CIK"))[part::WORKERS]:
            counts["files"] += 1
            body = zf.read(name)
            if JANUARY.search(body):
                counts["kept"] += 1
                dst.writestr(name, body)
    return dict(counts)


def _members(part: int, chunk: int, only: frozenset[str] | None = None,
             without: frozenset[str] = frozenset()) -> Any:
    with zipfile.ZipFile(SUBSET / f"janvier-{part}.zip") as zf:
        names = [n for n in sorted(zf.namelist()) if n not in without and (only is None or n in only)]
        for name in names[chunk::CHUNKS]:
            yield name, json.loads(zf.read(name))


def _filed_focus(facts: dict[str, Any]) -> dict[str, int]:
    """{clôture : exercice que l'émetteur se donne} : `fy` est celui du DOCUMENT,
    donc lisible seulement sur la durée annuelle la plus récente de chaque dépôt."""
    last: dict[str, tuple[str, int]] = {}
    for taxonomy in xf.SUPPORTED_TAXONOMIES:
        for node in (xf._facts_of(facts).get(taxonomy) or {}).values():
            for rows in ((node or {}).get("units") or {}).values():
                for row in rows or ():
                    if (row.get("fp") == "FY" and row.get("fy") and row.get("accn")
                            and xf._is_annual_report(row) and xf._is_annual_duration(row)):
                        held = last.get(row["accn"])
                        if held is None or row["end"] > held[0]:
                            last[row["accn"]] = (row["end"], int(row["fy"]))
    return dict(last.values())


def closings_slice(job: tuple[int, int]) -> list[dict[str, Any]]:
    out = []
    for name, facts in _members(*job):
        ends = sorted(xf.fiscal_year_ends(facts))
        if any(e[5:7] == "01" and int(e[8:]) <= 20 for e in ends):
            out.append({"file": name, "entity": facts.get("entityName"), "ends": ends,
                        "focus": _filed_focus(facts)})
    return out


def _civil(end: Any) -> int | None:
    """La règle d'avant D226 : l'année civile de la clôture."""
    try:
        return int(str(end)[:4])
    except (TypeError, ValueError):
        return None


def _points(facts: dict[str, Any]) -> dict[str, dict[int, tuple[str, float]]]:
    concepts = xf.extract_fundamentals(facts)["concepts"]
    return {n: {r["year"]: (r["end"], r["value"]) for r in b["series"]} for n, b in concepts.items()}


def _touched(facts: dict[str, Any]) -> bool:
    """Un fait de rapport annuel daté du 1er au 7 janvier. Sans lui, la règle est
    l'identité : rien à comparer."""
    for taxonomy in xf.SUPPORTED_TAXONOMIES:
        for node in (xf._facts_of(facts).get(taxonomy) or {}).values():
            for rows in ((node or {}).get("units") or {}).values():
                for row in rows or ():
                    if _spills(str(row.get("end"))) and xf._is_annual_report(row):
                        return True
    return False


def _shifted_files() -> frozenset[str]:
    lines = json.loads((SUBSET / "closings.json").read_text(encoding="utf-8"))
    return frozenset(r["file"] for r in lines if any(_spills(e) for e in r["ends"]))


def _spills(end: str) -> bool:
    return "-01-01" <= end[4:] <= "-01-07"


def _loss(point: tuple[str, float], new: dict[int, tuple[str, float]], ends: frozenset[str]) -> str:
    """Pourquoi un couple (clôture, valeur) n'est plus servi."""
    day = date.fromisoformat(point[0])
    near = [p for p in new.values() if abs((date.fromisoformat(p[0]) - day).days) <= 7]
    if near:
        return "same_value" if near[0][1] == point[1] else "same_exercise_other_value"
    return "two_closings_one_year" if point[0] in ends else "not_a_closing"


def compare_slice(job: tuple[int, int, bool]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"read": 0, "touched": 0}]
    part, chunk, controls = job
    files = _shifted_files()
    members = _members(part, chunk, without=files) if controls else _members(part, chunk, only=files)
    for name, facts in members:
        out[0]["read"] += 1
        if not _touched(facts):
            continue
        out[0]["touched"] += 1
        with mock.patch.object(xf, "fiscal_year_of", _civil):
            before = _points(facts)
        after = _points(facts)
        ends = xf.fiscal_year_ends(facts)
        line: dict[str, Any] = {"file": name, "entity": facts.get("entityName"),
                                "gained": 0, "lost": [], "relabelled": 0}
        for concept, old in before.items():
            new = after[concept]
            had, has = set(old.values()), set(new.values())
            line["gained"] += len(has - had)
            line["lost"] += [[concept, *p, _loss(p, new, ends)] for p in sorted(had - has)]
            year = {p: y for y, p in new.items()}
            line["relabelled"] += sum(1 for y, p in old.items() if p in year and year[p] != y)
        if line["gained"] or line["lost"] or line["relabelled"]:
            out.append(line)
    return out


def run(task: Any, jobs: list[Any]) -> list[Any]:
    with ProcessPoolExecutor(WORKERS) as pool:
        return list(pool.map(task, jobs))


def report_closings() -> None:
    lines = [r for part in run(closings_slice, JOBS) for r in part]
    days: Counter[int] = Counter()
    agree: defaultdict[int, Counter[str]] = defaultdict(Counter)
    late = []
    for r in lines:
        for end in r["ends"]:
            if end[5:7] == "01" and int(end[8:]) <= 20:
                day = int(end[8:])
                days[day] += 1
                focus = r["focus"].get(end)
                if focus is not None:
                    agree[day][{0: "civil", -1: "previous"}.get(focus - int(end[:4]), "other")] += 1
                if day > 7:
                    late.append([r["entity"], end])
    (SUBSET / "closings.json").write_text(json.dumps(lines), encoding="utf-8")
    print("deposants", len(lines))
    for day in sorted(days):
        print(day, days[day], dict(agree[day]))
    print("apres le 7:", ascii(late[:40]))


def report_compare(controls: bool) -> None:
    parts = run(compare_slice, [(*job, controls) for job in JOBS])
    lines = [r for p in parts for r in p[1:]]
    name = "controls.json" if controls else "compare.json"
    (SUBSET / name).write_text(json.dumps(lines), encoding="utf-8")
    print("temoins" if controls else "cloture du 1er au 7 janvier",
          "lus", sum(p[0]["read"] for p in parts), "touches", sum(p[0]["touched"] for p in parts),
          "changent", len(lines), "points gagnes", sum(r["gained"] for r in lines),
          "deposants qui gagnent", sum(1 for r in lines if r["gained"]),
          "reetiquetes", sum(r["relabelled"] for r in lines))
    why: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for r in lines:
        for concept, end, value, reason in r["lost"]:
            why[reason][f"{r['entity']} {end}"] += 1
    for reason, who in why.items():
        print(reason, sum(who.values()), ascii(who.most_common(40)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--extract", type=Path)
    parser.add_argument("--closings", action="store_true")
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--controls", action="store_true")
    args = parser.parse_args()
    started = time.monotonic()
    if args.extract:
        SUBSET.mkdir(parents=True, exist_ok=True)
        total: Counter[str] = Counter()
        for counts in run(extract_slice, [(str(args.extract), i) for i in range(WORKERS)]):
            total.update(counts)
        print(dict(total))
    if args.closings:
        report_closings()
    if args.compare:
        report_compare(controls=False)
    if args.controls:
        report_compare(controls=True)
    print(f"{time.monotonic() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
