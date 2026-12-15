"""Phase 0 de D207 - la recommandation du conseil, lue dans une phrase du conseil.

Protocole et criteres : `docs/phase0/recommandation-conseil.md`, ecrits avant la
premiere lecture.

    python -m scripts.measure_recommandation_conseil --fetch dev    # lit la SEC, fige le brut
    python -m scripts.measure_recommandation_conseil --fetch neuf   # une seule fois, regle figee
    python -m scripts.measure_recommandation_conseil                # relit les gels

Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque ou si le temoin GME n'a
pas repondu ; sortie 3 aussi si aucun gel n'existe.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
PANELS = {"dev": ["2026/QTR2"], "neuf": ["2026/QTR3", "2026/QTR4"]}
SIZE = 60
CONTROL = ("GME", "0001193125-26-235130")
ARCHIVES = "https://www.sec.gov/Archives/edgar"
WINDOW = 5000  # la fenetre d'edgartools apres « Proposal N »


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
    for attempt in range(4):
        time.sleep(0.15)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404 or attempt == 3:
                raise
        except OSError:
            if attempt == 3:
                raise
        time.sleep(5 * (attempt + 1))
    raise AssertionError("inatteignable")


def _panel(name: str) -> dict[str, str]:
    found: dict[str, tuple[str, str]] = {}
    for quarter in PANELS[name]:
        index = _get(f"{ARCHIVES}/full-index/{quarter}/master.idx").decode("latin-1")
        for line in index.splitlines():
            parts = line.split("|")
            if len(parts) == 5 and parts[2] == "DEF 14A":
                accession = parts[4].rsplit("/", 1)[-1].removesuffix(".txt")
                found.setdefault(parts[0], (parts[1], accession))
    rows = sorted((acc, cik, who) for cik, (who, acc) in found.items())
    step = len(rows) / SIZE
    chosen = [rows[int(i * step)] for i in range(SIZE)] if len(rows) > SIZE else rows
    return {f"{who} ({cik})": acc for acc, cik, who in chosen}


def _read(text: str, ruled: bool) -> list[dict]:
    """Les resolutions telles qu'edgartools les rend, avec ou sans la regle R."""
    from edgar.proxy import html_extractor

    from app.services import governance

    saved = (html_extractor._RECOMMENDATION_PATTERNS, html_extractor._extract_recommendation,
             getattr(html_extractor, "_reads_board_sentence", False))
    if ruled:
        governance.read_board_sentence(html_extractor)
    try:
        found = html_extractor.extract_voting_proposals(text)
    finally:
        (html_extractor._RECOMMENDATION_PATTERNS, html_extractor._extract_recommendation,
         html_extractor._reads_board_sentence) = saved
    return [{"number": p.number, "description": p.description, "type": p.proposal_type,
             "recommendation": p.board_recommendation} for p in found]


def _extract(text: str, description: str, number: int, patterns: list) -> list[dict]:
    """Les phrases qui portent un motif, dans la fenetre de la resolution."""
    flat = text.replace(" ", " ")
    flat = re.sub(r" {2,}", " ", flat)
    low = flat.lower()
    starts = [m.start() for m in re.finditer(rf"proposal\s+(?:no\.?\s*)?{number}\b", low)][:4]
    out: list[dict] = []
    for start in starts:
        window = flat[start:start + WINDOW]
        for rank, pattern in enumerate(patterns):
            hit = pattern.search(window)
            if hit:
                a = max(0, hit.start() - 140)
                out.append({"motif": rank, "valeur": hit.group(1).upper(),
                            "extrait": window[a:hit.end() + 60].replace("\n", " | ")})
                break
    return out[:2]


def fetch_one(accession: str) -> dict:
    import edgar
    from edgar.proxy import html_extractor

    from app.services import governance

    old = list(html_extractor._RECOMMENDATION_PATTERNS)
    filing = edgar.find(accession)
    text = filing.text()
    served, ruled = _read(text, False), _read(text, True)
    keyed = {p["number"]: p for p in ruled}
    for row in served:
        row["apres"] = keyed.get(row["number"], {}).get("recommendation")
        if row["apres"] != row["recommendation"]:
            row["extraits"] = _extract(
                text, row["description"], row["number"], [*old, *governance._BOARD_SAYS])
    return {"accession": accession, "form": filing.form, "proposals": served}


def fetch(name: str) -> dict | None:
    targets = _panel(name)
    controls = {f"{CONTROL[0]} (controle)": CONTROL[1]} if name == "dev" else {}
    rows: dict[str, dict] = {}
    for who, accession in {**controls, **targets}.items():
        try:
            rows[who] = fetch_one(accession)
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rows[who] = {"accession": accession, "_error": f"{type(exc).__name__}: {exc}"[:200]}
        if who in controls and not rows[who].get("proposals"):
            return None
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "panel": name, "symbols": rows}


def report(frozen: dict) -> dict:
    """Les criteres C0 a C5, comptes sur le gel."""
    count = {"depots": 0, "illisibles": 0, "sans_resolution": 0, "resolutions": 0,
             "contre_avant": 0, "contre_apres": 0, "changent": 0, "pour_vers_null": 0,
             "contre_vers_pour": 0, "contre_vers_null": 0, "pour_vers_contre": 0,
             "null_vers_valeur": 0}
    changed: list[dict] = []
    left_against: list[dict] = []
    for who, row in frozen["symbols"].items():
        if "_error" in row:
            count["illisibles"] += 1
            continue
        count["depots"] += 1
        if not row["proposals"]:
            count["sans_resolution"] += 1
        for p in row["proposals"]:
            count["resolutions"] += 1
            before, after = p["recommendation"], p["apres"]
            count["contre_avant"] += before == "AGAINST"
            count["contre_apres"] += after == "AGAINST"
            if after == "AGAINST":
                left_against.append({"titre": who, "numero": p["number"], "type": p["type"],
                                     "description": p["description"][:90]})
            if before == after:
                continue
            count["changent"] += 1
            kind = (before, after)
            count["pour_vers_null"] += kind == ("FOR", None)
            count["contre_vers_pour"] += kind == ("AGAINST", "FOR")
            count["contre_vers_null"] += kind == ("AGAINST", None)
            count["pour_vers_contre"] += kind == ("FOR", "AGAINST")
            count["null_vers_valeur"] += before is None
            changed.append({"titre": who, "numero": p["number"], "type": p["type"],
                            "description": p["description"][:90], "avant": before,
                            "apres": after, "extraits": p.get("extraits", [])})
    return {"count": count, "changed": changed, "left_against": left_against}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=sorted(PANELS))
    args = parser.parse_args()
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stderr.write("EDGAR_IDENTITY absente\n")
            return 3
        frozen = fetch(args.fetch)
        if frozen is None:
            sys.stderr.write("temoin GME illisible, rien d'ecrit\n")
            return 3
        (ROOT / f"recommandation-conseil-{args.fetch}-brut.json").write_text(
            json.dumps(frozen, ensure_ascii=False, indent=1), encoding="utf-8")
    frozen_files = sorted(ROOT.glob("recommandation-conseil-*-brut.json"))
    if not frozen_files:
        sys.stderr.write("aucun gel\n")
        return 3
    for path in frozen_files:
        result = report(json.loads(path.read_text(encoding="utf-8")))
        out = ROOT / path.name.replace("-brut", "")
        out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        sys.stdout.write(f"{path.name}: {json.dumps(result['count'])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
