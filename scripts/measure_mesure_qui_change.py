"""Phase 0 de D220-4 - une mesure qui change d'echelle au milieu d'une circulaire.

Protocole et criteres : `docs/phase0/mesure-qui-change-d-echelle.md`.

    python -m scripts.measure_mesure_qui_change --fetch companyfacts.zip  # fige le panel neuf
    python -m scripts.measure_mesure_qui_change                 # les circulaires deja lues
    python -m scripts.measure_mesure_qui_change --panel neuf    # les circulaires d'avant

Panel lu : la derniere circulaire de chaque societe (gel de D220-3). Panel neuf : toutes
ses circulaires precedentes dans la meme archive de la SEC. Sortie 3 sans rien ecrire si
l'archive ne porte pas Haemonetics.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from app.services import governance
from scripts import measure_mesure_choisie as d2203

FROZEN = d2203.FROZEN.with_name("mesure-qui-change-brut.json")
WITNESS = "313143"  # Haemonetics
GAP = 50


def _read(path: str, names: list[str]) -> dict[str, dict]:
    found = {}
    with zipfile.ZipFile(path) as archive:
        for name in names:
            raw = archive.read(name)
            if b'"CoSelectedMeasureAmt"' not in raw:
                continue
            body = json.loads(raw)
            rows = [r for facts in body["facts"]["ecd"]["CoSelectedMeasureAmt"]["units"].values()
                    for r in facts if r["form"].startswith("DEF 14A") or r["form"] == "DEFR14A"]
            if not rows:
                continue
            last = max(rows, key=lambda r: (r["filed"], r["accn"]))["accn"]
            gaap = {c: body["facts"].get("us-gaap", {}).get(c, {}).get("units", {}).get("USD", [])
                    for c in d2203.CONCEPTS}
            circulars: dict[str, dict] = {}
            for r in rows:
                if r["accn"] != last:
                    circulars.setdefault(r["accn"], {"years": {}, "net": {}})["years"][r["end"]] = r["val"]
            for r in gaap["NetIncomeLoss"]:
                if r["accn"] in circulars:
                    circulars[r["accn"]]["net"][r["end"]] = r["val"]
            if not circulars:
                continue
            reports = {c: governance.reported_by_year(facts) for c, facts in gaap.items()}
            years = {e for circular in circulars.values() for e in circular["years"]}
            ends = years | {governance.neighbour_end(e, r, sign)
                            for e in years for r in reports.values() for sign in (1, -1)}
            found[str(body["cik"]).lstrip("0")] = {
                "name": body["entityName"], "circulars": circulars,
                "reports": {c: kept for c, r in reports.items()
                            if (kept := {e: v for e, v in sorted(r.items()) if e in ends})},
            }
    return found


def fetch(path: str) -> dict | None:
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if re.fullmatch(r"CIK\d+\.json", n)]
    chunks = [names[i::d2203.WORKERS * 8] for i in range(d2203.WORKERS * 8)]
    firms: dict[str, dict] = {}
    with ProcessPoolExecutor(d2203.WORKERS) as pool:
        for part in pool.map(_read, [path] * len(chunks), chunks):
            firms.update(part)
    return dict(sorted(firms.items(), key=lambda f: int(f[0]))) if WITNESS in firms else None


def circulars(panel: str) -> list[tuple[str, dict]]:
    if panel == "lu":
        firms = json.loads(d2203.FROZEN.read_text(encoding="utf-8"))["firms"]
        return [(firm["name"], firm) for firm in firms.values()]
    firms = json.loads(FROZEN.read_text(encoding="utf-8"))
    return [(f"{firm['name']} {accn}", {**circular, "reports": firm["reports"]})
            for firm in firms.values() for accn, circular in firm["circulars"].items()]


def analyse(panel: str) -> dict:
    seen = circulars(panel)
    equal, withheld, kept = 0, {}, {}
    after = {name: d2203.judged(firm) for name, firm in seen}
    rule, governance.broken_scale = governance.broken_scale, lambda shares: set()
    try:
        before = {name: d2203.judged(firm)[0] for name, firm in seen}
    finally:
        governance.broken_scale = rule
    lost = {name: sorted(before[name] - after[name][0]) for name, _ in seen if before[name] - after[name][0]}
    for name, firm in seen:
        wrong, dated, _ = after[name]
        sizes = [abs(v) for end, v in dated.items() if v and end not in wrong]
        equal += sum(v == dated[end] for end in wrong for r in firm["reports"].values() for v in r.get(end) or ())
        row = {"years": dated, "sales": {end: max((abs(v) for c, r in firm["reports"].items()
               if c in governance.MEASURE_CONCEPTS for v in r.get(end) or ()), default=None) for end in dated}}
        if wrong - before[name]:
            withheld[name] = {**row, "withheld": sorted(wrong - before[name])}
        elif sizes and max(sizes) >= GAP * min(sizes):
            kept[name] = row
    return {"panel": panel, "circulars": len(seen), "equal_but_withheld": equal,
            "no_longer_withheld": lost, "newly_withheld": withheld, "gap_kept": kept}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", metavar="ARCHIVE")
    parser.add_argument("--panel", choices=("lu", "neuf"), default="lu")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch(args.fetch)
        if raw is None:
            sys.stdout.write("temoin absent de l'archive : rien d'ecrit\n")
            return 3
        FROZEN.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    if args.panel == "neuf" and not FROZEN.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    for key, value in analyse(args.panel).items():
        if isinstance(value, dict):
            sys.stdout.write(f"{key}: {len(value)}\n")
            for name, row in value.items():
                sys.stdout.write(f"   {name}: {json.dumps(row)}\n".encode("ascii", "replace").decode())
        else:
            sys.stdout.write(f"{key}: {value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
