"""Phase 0 de D206 - un meme dirigeant compte deux fois, une moyenne comptee comme un dirigeant.

Protocole et criteres : `docs/phase0/dirigeant-repete.md`, ecrits avant la
premiere lecture.

    python -m scripts.measure_dirigeant_repete --fetch dev    # lit la SEC, fige le brut
    python -m scripts.measure_dirigeant_repete --fetch neuf   # une seule fois, regle figee
    python -m scripts.measure_dirigeant_repete                # relit les gels

Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque ou si un temoin n'a pas
repondu ; sortie 3 aussi si aucun gel n'existe.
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
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from app.services import governance

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
PANELS = {"dev": ["2026/QTR2"], "neuf": ["2026/QTR3", "2026/QTR4"]}
SIZE = 300
# ENTX depuis son payload MCP ; PODD par son dernier DEF 14A fige a D171.
CONTROLS = {"ENTX": ("1638097", "0001178913-26-004771")}
CONCEPTS = {
    "PeoTotalCompAmt", "PeoActuallyPaidCompAmt",
    "NonPeoNeoAvgTotalCompAmt", "NonPeoNeoAvgCompActuallyPaidAmt",
}
ARCHIVES = "https://www.sec.gov/Archives/edgar"
PAUSE = 0.15
ATTEMPTS = 4


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
    for attempt in range(ATTEMPTS):
        time.sleep(PAUSE)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404 or attempt == ATTEMPTS - 1:
                raise
        except OSError:
            if attempt == ATTEMPTS - 1:
                raise
        time.sleep(5 * (attempt + 1))
    raise AssertionError("inatteignable")


def _controls() -> dict[str, tuple[str, str]]:
    frozen = json.loads((ROOT / "remuneration-dirigeant-brut.json").read_text(encoding="utf-8"))
    return {**CONTROLS, "PODD": ("1145197", frozen["symbols"]["PODD"]["accession"])}


def _panel(name: str) -> dict[str, tuple[str, str]]:
    found: dict[str, tuple[str, str]] = {}
    for quarter in PANELS[name]:
        index = _get(f"{ARCHIVES}/full-index/{quarter}/master.idx").decode("latin-1")
        for line in index.splitlines():
            parts = line.split("|")
            if len(parts) == 5 and parts[2] == "DEF 14A":
                accession = parts[4].rsplit("/", 1)[-1].removesuffix(".txt")
                found.setdefault(parts[0], (parts[1], accession))
    rows = sorted(((acc, cik, who) for cik, (who, acc) in found.items()))
    step = len(rows) / SIZE
    chosen = [rows[int(i * step)] for i in range(SIZE)] if len(rows) > SIZE else rows
    return {f"{who} ({cik})": (cik, acc) for acc, cik, who in chosen}


def _facts(xml: bytes) -> list[dict]:
    """Les faits utiles de l'instance, sous la forme que rend edgartools."""
    root = ET.fromstring(xml)
    contexts: dict[str, dict] = {}
    for node in root.iter("{http://www.xbrl.org/2003/instance}context"):
        end = node.find(".//{http://www.xbrl.org/2003/instance}endDate")
        dims = {m.get("dimension"): (m.text or "").strip()
                for m in node.iter("{http://xbrl.org/2006/xbrldi}explicitMember")}
        contexts[node.get("id")] = {"end": None if end is None else (end.text or "")[:10],
                                    "dims": dims}
    facts = []
    for node in root:
        name = re.sub(r"^\{.*\}", "", str(node.tag))
        if name not in CONCEPTS or not (node.text or "").strip():
            continue
        context = contexts[node.get("contextRef")]
        facts.append({"concept": f"ecd:{name}", "end": context["end"],
                      "value": float(node.text), "dims": context["dims"]})
    return facts


def _fetch_one(cik: str, accession: str) -> dict:
    folder = f"{ARCHIVES}/data/{cik}/{accession.replace('-', '')}"
    items = json.loads(_get(f"{folder}/index.json"))["directory"]["item"]
    names = [i["name"] for i in items if i["name"].endswith("_htm.xml")]
    if not names:
        return {"accession": accession, "no_instance": True}
    return {"accession": accession, "facts": _facts(_get(f"{folder}/{names[0]}"))}


def fetch(name: str) -> dict | None:
    targets = _panel(name)
    controls = _controls() if name == "dev" else {}
    rows: dict[str, dict] = {}
    for symbol, (cik, accession) in {**controls, **targets}.items():
        try:
            rows[symbol] = _fetch_one(cik, accession)
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rows[symbol] = {"accession": accession, "_error": f"{type(exc).__name__}: {exc}"[:200]}
        if symbol in controls and not rows[symbol].get("facts"):
            return None
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "panel": name, "symbols": rows}


def records(facts: list[dict]) -> list[dict]:
    return [{"concept": f["concept"], "period_end": f["end"], "numeric_value": f["value"],
             "dim_ecd_IndividualAxis": f["dims"].get("ecd:IndividualAxis")} for f in facts]


def people(facts: list[dict], end: str) -> dict[str | None, dict[str, float]]:
    """Montants non nuls par membre, lus dans le gel et non par la regle."""
    out: dict[str | None, dict[str, float]] = {}
    for f in facts:
        if f["end"] == end and f["concept"] in governance._PEO_CONCEPTS.values():
            out.setdefault(f["dims"].get("ecd:IndividualAxis"), {}).setdefault(
                f["concept"], f["value"])
    return {who: a for who, a in out.items() if any(a.values())}


def averages(facts: list[dict], end: str) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for f in facts:
        if f["end"] == end and f["concept"].startswith("ecd:NonPeo"):
            out.setdefault(f["concept"], []).append(f["value"])
    return out


def analyse(raw: dict) -> dict:
    read = {s: r for s, r in raw["symbols"].items() if r.get("facts")}
    broken, changed, left, total, several = [], [], [], 0, 0
    for symbol, row in read.items():
        for end, year in sorted(governance.build_peo_years(records(row["facts"])).items()):
            total += 1
            who = people(row["facts"], end)
            if year["peo_unavailable_reason"] == "ambiguous_peo":
                continue
            if len(who) < 2:
                # Un montant servi hier l'est a l'identique aujourd'hui.
                for amounts in who.values():
                    for column, concept in governance._PEO_CONCEPTS.items():
                        if year[column] != amounts.get(concept):
                            broken.append(f"{symbol} {end} {column}")
                continue
            several += 1
            kept = year["peos"] or [year]
            line = {"key": f"{symbol} {end}", "before": {str(k): list(v.values())
                                                         for k, v in who.items()},
                    "averages": averages(row["facts"], end),
                    "after": [[p.get("executive_member"), p["peo_total_comp"],
                               p["peo_actually_paid_comp"]] for p in kept]}
            if len(kept) < len(who):
                changed.append(line)
            elif _suspect(line):
                left.append(line)
    return {"panel": raw["panel"], "read_at": raw["read_at"], "filings": len(raw["symbols"]),
            "with_facts": len(read),
            "no_instance": sum(1 for r in raw["symbols"].values() if r.get("no_instance")),
            "no_fact": sum(1 for r in raw["symbols"].values() if r.get("facts") == []),
            "errors": {s: r["_error"] for s, r in raw["symbols"].items() if "_error" in r},
            "years": total, "years_with_several_lines": several, "C2_broken": broken,
            "C3_companies": sorted({c["key"].rsplit(" ", 1)[0] for c in changed}),
            "C3_changed": changed, "C4_left": left}


def _suspect(line: dict) -> bool:
    """C4 : deux lignes gardees se ressemblent encore, ou l'une vaut une moyenne."""
    rows = [tuple(r[1:]) for r in line["after"]]
    mean = {v for values in line["averages"].values() for v in values}
    return len(set(rows)) < len(rows) or any(v in mean for r in rows for v in r if v)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", choices=sorted(PANELS))
    args = parser.parse_args(argv)
    if args.fetch:
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien d'ecrit\n")
            return 3
        raw = fetch(args.fetch)
        if raw is None:
            sys.stdout.write("temoin muet : rien d'ecrit\n")
            return 3
        (ROOT / f"dirigeant-repete-{args.fetch}-brut.json").write_text(
            json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    gels = [p for n in PANELS if (p := ROOT / f"dirigeant-repete-{n}-brut.json").exists()]
    if not gels:
        sys.stdout.write("aucun gel\n")
        return 3
    for path in gels:
        result = analyse(json.loads(path.read_text(encoding="utf-8")))
        sys.stdout.write(json.dumps(result, indent=1, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
