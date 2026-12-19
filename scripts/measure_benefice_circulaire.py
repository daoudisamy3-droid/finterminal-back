"""Phase 0 de D220 - le benefice net balise dans la circulaire, contre le rapport annuel.

Protocole et criteres : `docs/phase0/benefice-circulaire.md`.

    python -m scripts.measure_benefice_circulaire --fetch companyfacts.zip  # fige le brut
    python -m scripts.measure_benefice_circulaire                # moitie qui a fait la regle
    python -m scripts.measure_benefice_circulaire --moitie neuf  # moitie jugee une fois

`companyfacts.zip` est l'archive publique de la SEC (1,4 Go). Population : toute
societe dont une circulaire balise un benefice net. Moitie : CIK pair = dev,
impair = neuf. Sortie 3 sans rien ecrire si l'archive ne porte pas JAKKS.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from app.services import governance

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "benefice-circulaire-brut.json"
WITNESS = "1009829"  # JAKKS Pacific
WORKERS = max(2, min(6, (os.cpu_count() or 4) - 2))


def _facts(body: dict) -> list[dict]:
    concepts = body["facts"].get("us-gaap", {})
    return [r for c in governance.NET_INCOME_CONCEPTS
            for r in concepts.get(c, {}).get("units", {}).get("USD", ())]


def _circular(body: dict) -> dict | None:
    """La derniere circulaire annuelle et ses benefices, par fin d'exercice."""
    rows = body["facts"].get("us-gaap", {}).get("NetIncomeLoss", {}).get("units", {}).get("USD", ())
    rows = [r for r in rows if r["form"].startswith("DEF 14A") or r["form"] == "DEFR14A"]
    if not rows:
        return None
    last = max(rows, key=lambda r: (r["filed"], r["accn"]))
    return {"accn": last["accn"], "filed": last["filed"],
            "years": {r["end"]: r["val"] for r in rows if r["accn"] == last["accn"]}}


def _read(path: str, names: list[str]) -> dict[str, dict]:
    """Par societe : la derniere circulaire, et les benefices des rapports aux memes dates."""
    found = {}
    with zipfile.ZipFile(path) as archive:
        for name in names:
            raw = archive.read(name)
            # La taxonomie `ecd` absente, aucune circulaire balisee : rien a lire.
            if b'"ecd"' not in raw:
                continue
            body = json.loads(raw)
            circular = _circular(body)
            if circular:
                ends = set(circular["years"])
                reports = governance.reported_net_income(_facts(body))
                # D220-2 : les exercices voisins aussi, une circulaire peut etre decalee d'un an.
                ends |= {governance.neighbour_end(e, reports, sign) for e in ends for sign in (1, -1)}
                found[str(body["cik"])] = {
                    "name": body["entityName"], **circular,
                    "reports": {e: v for e, v in sorted(reports.items()) if e in ends},
                }
    return found


def fetch(path: str) -> dict | None:
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if re.fullmatch(r"CIK\d+\.json", n)]
    chunks = [names[i::WORKERS * 8] for i in range(WORKERS * 8)]
    firms: dict[str, dict] = {}
    with ProcessPoolExecutor(WORKERS) as pool:
        for part in pool.map(_read, [path] * len(chunks), chunks):
            firms.update(part)
    if WITNESS not in firms:
        return None
    return {"archive_bytes": os.path.getsize(path), "firms": dict(sorted(firms.items(), key=lambda f: int(f[0])))}


def analyse(raw: dict, half: str) -> dict:
    firms = {c: f for c, f in raw["firms"].items() if (int(c) % 2 == 0) == (half == "dev")}
    years = equal = unknown = 0
    withheld, far = {}, {}
    for firm in firms.values():
        wrong = governance.misscaled_net_income(firm["years"], firm["reports"])
        for end, value in firm["years"].items():
            years += 1
            reports = firm["reports"].get(end) or []
            equal += value in reports
            unknown += not reports
            if end in wrong:
                withheld.setdefault(firm["name"], []).append([end, value, reports])
            elif reports and value and not any(r and 0.1 < abs(value / r) < 10 for r in reports):
                far.setdefault(firm["name"], []).append([end, value, reports])
    return {"half": half, "firms": len(firms), "years": years, "equal_to_report": equal,
            "no_report": unknown, "withheld_firms": len(withheld),
            "withheld_years": sum(map(len, withheld.values())), "withheld": withheld,
            "kept_but_far": far}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", metavar="ARCHIVE")
    parser.add_argument("--moitie", choices=("dev", "neuf"), default="dev")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch(args.fetch)
        if raw is None:
            sys.stdout.write("temoin absent de l'archive : rien d'ecrit\n")
            return 3
        FROZEN.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    result = analyse(json.loads(FROZEN.read_text(encoding="utf-8")), args.moitie)
    for key, value in result.items():
        if isinstance(value, dict):
            sys.stdout.write(f"{key}: {len(value)}\n")
            for name, rows in value.items():
                sys.stdout.write(f"   {name}: {json.dumps(rows)}\n".encode("ascii", "replace").decode())
        else:
            sys.stdout.write(f"{key}: {value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
