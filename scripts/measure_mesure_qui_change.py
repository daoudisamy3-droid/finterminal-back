"""Phase 0 de D220-4 - une mesure qui change d'echelle au milieu d'une circulaire.

Protocole et criteres : `docs/phase0/mesure-qui-change-d-echelle.md`.

    python -m scripts.measure_mesure_qui_change --panel neuf --fetch companyfacts.zip  # fige
    python -m scripts.measure_mesure_qui_change                 # les circulaires deja lues
    python -m scripts.measure_mesure_qui_change --panel neuf    # les circulaires de 2024
    python -m scripts.measure_mesure_qui_change --panel neuf2   # celles de 2023

Panel lu : la derniere circulaire de chaque societe (gel de D220-3). Panels neufs : celle que
ces societes ont deposee dans l'annee, lue a la SEC (environ 2 400 requetes, cinq minutes a froid ; la
variable SEC_EDGAR_USER_AGENT doit etre posee). Sortie 3 sans rien ecrire si Haemonetics
manque ou si plus de 2 % des lectures echouent.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

from app.services import governance
from scripts import measure_mesure_choisie as d2203

WITNESS = "313143"  # Haemonetics
GAP = 50
YEARS = {"neuf": 2024, "neuf2": 2023}


def frozen(panel: str) -> Path:
    name = {"lu": d2203.FROZEN.name, "neuf": "mesure-qui-change-brut.json"}
    return d2203.FROZEN.with_name(name.get(panel, f"mesure-qui-change-{panel}-brut.json"))


XBRLI = "{http://www.xbrl.org/2003/instance}"
XBRLDI = "{http://xbrl.org/2006/xbrldi}"
_LOCK, _NEXT = threading.Lock(), [0.0]


def _reports(path: str, ciks: list[str]) -> dict[str, dict]:
    """Par societe du gel, les montants annuels de ses rapports (archive de la SEC)."""
    found = {}
    with zipfile.ZipFile(path) as archive:
        for cik in ciks:
            facts = json.loads(archive.read(f"CIK{cik.zfill(10)}.json"))["facts"].get("us-gaap", {})
            found[cik] = {c: governance.reported_by_year(facts.get(c, {}).get("units", {}).get("USD", []))
                          for c in d2203.CONCEPTS}
    return found


def _get(url: str) -> bytes | None:
    """`None` si la SEC n'a pas le fichier ; huit requetes par seconde, trois essais."""
    for attempt in range(3):
        with _LOCK:
            wait = _NEXT[0] - time.monotonic()
            _NEXT[0] = max(_NEXT[0], time.monotonic()) + 1 / 8
        time.sleep(max(0.0, wait))
        try:
            request = urllib.request.Request(url, headers={
                "User-Agent": os.environ["SEC_EDGAR_USER_AGENT"], "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(request, timeout=30) as answer:
                body = answer.read()
                return gzip.decompress(body) if answer.headers.get("Content-Encoding") == "gzip" else body
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            error = e
        except OSError as e:
            error = e
        time.sleep(2 * (attempt + 1))
    raise error


def _circular(cik: str, accn: str, kept: Path) -> dict | None:
    """Les montants balises d'une circulaire, sans dimension. `None` : pas de fichier XBRL.

    Le fichier des montants seul : l'archive `-xbrl.zip` porte aussi les images (19 Mo chez
    Weatherford). Chaque reponse est gardee dans `kept`, une lecture coupee reprend.
    """
    file = kept / f"{accn}.json"
    if file.exists():
        return json.loads(file.read_text(encoding="utf-8"))
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}"
    listing = json.loads(_get(f"{folder}/index.json") or b'{"directory": {"item": []}}')
    name = next((i["name"] for i in listing["directory"]["item"] if i["name"].endswith("_htm.xml")), None)
    raw = _get(f"{folder}/{name}") if name else None
    found = _amounts(ElementTree.fromstring(raw)) if raw else None
    file.write_text(json.dumps(found), encoding="utf-8")
    return found


def _amounts(root: ElementTree.Element) -> dict:
    ends = {}
    for context in root.iter(f"{XBRLI}context"):
        end = context.find(f"{XBRLI}period/{XBRLI}endDate")
        if end is not None and context.find(f".//{XBRLDI}explicitMember") is None:
            ends[context.get("id")] = end.text.strip()[:10]
    found: dict[str, dict] = {"years": {}, "net": {}}
    for fact in root:
        column = {"CoSelectedMeasureAmt": "years", "NetIncomeLoss": "net"}.get(fact.tag.rpartition("}")[2])
        if column and fact.get("contextRef") in ends and (fact.text or "").strip():
            found[column][ends[fact.get("contextRef")]] = float(fact.text)
    return found


def fetch(path: str, year: int) -> dict | None:
    kept_in = Path(path).with_name(f"circulaires-{year}")
    kept_in.mkdir(exist_ok=True)
    ciks = list(json.loads(d2203.FROZEN.read_text(encoding="utf-8"))["firms"])
    names = {c: f["name"] for c, f in json.loads(d2203.FROZEN.read_text(encoding="utf-8"))["firms"].items()}
    filed: dict[str, str] = {}
    for quarter in range(1, 5):
        index = _get(f"https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{quarter}/master.idx")
        for line in (index or b"").decode("latin-1").splitlines():
            cells = line.split("|")
            if len(cells) == 5 and cells[2] == "DEF 14A":  # la derniere de l'annee
                filed[cells[0]] = cells[4].rpartition("/")[2].removesuffix(".txt")
    wanted = {c: filed[key] for c in ciks if (key := c.lstrip("0")) in filed}
    chunks = [ciks[i::d2203.WORKERS * 4] for i in range(d2203.WORKERS * 4)]
    reports: dict[str, dict] = {}
    with ThreadPoolExecutor(8) as web, ProcessPoolExecutor(d2203.WORKERS) as pool:
        read = {c: web.submit(_circular, c.lstrip("0"), accn, kept_in) for c, accn in wanted.items()}
        for part in pool.map(_reports, [path] * len(chunks), chunks):
            reports.update(part)
        firms, missing = {}, {}
        for cik, job in read.items():
            try:
                got = job.result()
            except (OSError, ValueError, ElementTree.ParseError) as e:
                missing[cik] = type(e).__name__
                continue
            if got is None or not got["years"]:
                missing[cik] = "no_xbrl" if got is None else "no_measure"
                continue
            ends = set(got["years"]) | {governance.neighbour_end(e, r, sign)
                                        for e in got["years"] for r in reports[cik].values() for sign in (1, -1)}
            firms[cik] = {"name": names[cik], "accn": wanted[cik], **got, "reports": {
                c: kept for c, r in reports[cik].items()
                if (kept := {e: v for e, v in sorted(r.items()) if e in ends})}}
    counts = Counter(missing.values())
    sys.stdout.write(f"{len(ciks)} societes, {len(wanted)} circulaires, {len(firms)} lues, {dict(counts)}\n")
    failed = sum(n for reason, n in counts.items() if not reason.startswith("no_"))
    if WITNESS not in firms or failed > len(wanted) / 50:
        return None
    return {"year": year, "asked": len(wanted), "missing": dict(counts), "firms": firms}


def circulars(panel: str) -> list[tuple[str, dict]]:
    return [(firm["name"], firm) for firm in json.loads(frozen(panel).read_text(encoding="utf-8"))["firms"].values()]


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
    parser.add_argument("--panel", choices=("lu", *YEARS), default="lu")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch(args.fetch, YEARS[args.panel])
        if raw is None:
            sys.stdout.write("temoin absent ou trop de lectures en echec : rien d'ecrit\n")
            return 3
        frozen(args.panel).write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    if not frozen(args.panel).exists():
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
