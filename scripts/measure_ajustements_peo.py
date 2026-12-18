"""Phase 0 de D219 - des lignes d'ajustement de paie servies comme des dirigeants.

Protocole et criteres : `docs/phase0/ajustements-pas-patrons.md`.

    python -m scripts.measure_ajustements_peo --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_ajustements_peo           # CIK pairs (developpement)
    python -m scripts.measure_ajustements_peo --neuf    # CIK impairs, regle figee

Population : toutes les societes des cadres `ecd` de la SEC. Le gel garde les faits
des societes ou un exercice a plusieurs lignes non nulles ou un fait sur un autre
axe, et compte les autres. Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque, si
SoundHound ne repond pas, ou si plus d'un depot sur vingt est en erreur.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from app.services import governance
from scripts.measure_dirigeant_repete import _facts, people, records
from scripts.measure_echelle_balises import _frames, _get

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "ajustements-pas-patrons-brut.json"
WITNESS = "1840856"  # SoundHound
TOTAL, PAID = governance._PEO_CONCEPTS.values()
AXIS = "ecd:IndividualAxis"
WORDS = re.compile(r"award|equity|stock|option|value|adjust|deduct|pension|vest|less|add(?!i)|chang|sct|comp", re.I)


def _read(cik: str, accession: str) -> list[dict] | None:
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}"
    items = json.loads(_get(f"{folder}/index.json"))["directory"]["item"]
    names = [i["name"] for i in items if i["name"].endswith("_htm.xml")]
    return _facts(_get(f"{folder}/{names[0]}")) if names else None


def _kept(facts: list[dict]) -> bool:
    ends = {f["end"] for f in facts}
    return any(set(f["dims"]) - {AXIS} for f in facts) or any(len(people(facts, e)) > 1 for e in ends)


def fetch() -> dict | None:
    firms = _frames()

    def one(cik: str) -> dict:
        row = {"name": firms[cik]["name"], "accession": firms[cik]["accn"]}
        try:
            facts = _read(cik, firms[cik]["accn"])
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            return {**row, "_error": f"{type(exc).__name__}: {exc}"[:200]}
        if facts is None:
            return {**row, "no_instance": True}
        return {**row, "facts": facts} if _kept(facts) else {"single": True}

    with ThreadPoolExecutor(8) as pool:
        rows = dict(zip(firms, pool.map(one, firms)))
    failed = sum("_error" in r for r in rows.values())
    if not rows[WITNESS].get("facts") or failed > len(rows) / 20:
        return None
    halves = {name: [r for c, r in rows.items() if int(c) % 2 == odd] for name, odd in (("dev", 0), ("neuf", 1))}
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "counts": {name: {"filings": len(half), "single": sum("single" in r for r in half),
                              "no_instance": sum("no_instance" in r for r in half),
                              "errors": sum("_error" in r for r in half)} for name, half in halves.items()},
            "firms": {c: r for c, r in rows.items() if "single" not in r}}


def suspect(lines: dict) -> bool:
    return any(len(a) < 2 or a.get(TOTAL, 0) < 0 or WORDS.search((who or "").split(":")[-1].removesuffix("Member"))
               for who, a in lines.items())


def analyse(raw: dict, odd: int) -> dict:
    out: dict = {"years_with_several_lines": 0, "other_axis": {}, "changed": [], "left": []}
    for cik, firm in raw["firms"].items():
        if int(cik) % 2 != odd or "facts" not in firm:
            continue
        facts = firm["facts"]
        axes = sorted({a for f in facts for a in f["dims"]} - {AXIS})
        if axes:
            out["other_axis"][f"{firm['name']} ({cik})"] = axes
        for end, year in sorted(governance.build_peo_years(records(facts)).items()):
            lines = people(facts, end)
            if len(lines) < 2:
                continue
            out["years_with_several_lines"] += 1
            if not suspect(lines):
                continue
            served = year["peos"] or [year]
            row = {"key": f"{firm['name']} ({cik}) {end}", "reason": year["peo_unavailable_reason"],
                   "lines": [[who, a.get(TOTAL), a.get(PAID)] for who, a in lines.items()],
                   "served": [[p.get("executive_member"), p["peo_total_comp"], p["peo_actually_paid_comp"]]
                              for p in served]}
            out["left" if year["peos"] or year["peo_unavailable_reason"] else "changed"].append(row)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--neuf", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch() if os.environ.get("EDGAR_IDENTITY") else None
        if raw is None:
            sys.stdout.write("identite absente, temoin muet ou trop d'erreurs : rien d'ecrit\n")
            return 3
        FROZEN.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        sys.stdout.write(f"{raw['counts']}\n")
        return 0
    if not FROZEN.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    raw = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = analyse(raw, int(args.neuf))
    sys.stdout.write(f"{raw['counts']['neuf' if args.neuf else 'dev']}\n")
    sys.stdout.write(f"exercices a plusieurs lignes : {result['years_with_several_lines']}\n")
    for firm, axes in result["other_axis"].items():
        sys.stdout.write(f"autre axe {ascii(firm)} {axes}\n")
    for group in ("changed", "left"):
        for row in result[group]:
            sys.stdout.write(f"{group} {ascii(row['key'])} {row['reason']}\n   lues {row['lines']}\n"
                             f"   servies {row['served']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
