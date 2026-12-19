"""Phase 0 de D220-5 - l'unite imprimee en tete de colonne, contre l'echelle balisee.

Protocole et criteres : `docs/phase0/unite-en-tete.md`.

    python -m scripts.measure_unite_en_tete --fetch                # lit et fige
    python -m scripts.measure_unite_en_tete --panel neuf --fetch
    python -m scripts.measure_unite_en_tete --panel neuf           # juge le gel

Panel lu : la derniere circulaire de chaque societe (gel de D220-3) dont une mesure sous
100 millions n'est prouvee par aucun rapport annuel. Panel neuf : la circulaire deposee en
2025, si elle balise une mesure entre 20 et 100 millions. Deux ou trois lectures SEC par circulaire, huit par seconde (SEC_EDGAR_USER_AGENT requise) ;
chaque page est gardee dans `mesures/d2205_pages`, une lecture coupee reprend. Sortie 3 sans
rien ecrire si plus de 2 % des lectures echouent.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

from lxml import html

from app.services import governance
from scripts import measure_mesure_choisie as d2203
from scripts import measure_mesure_qui_change as d2204

PAGES = Path("mesures/d2205_pages")
CONCEPT = "ecd:CoSelectedMeasureAmt"


def frozen(panel: str) -> Path:
    return d2203.FROZEN.with_name(f"unite-en-tete-{panel}-brut.json")


def unproven(firm: dict) -> bool:
    """Une mesure encore servie, sous 100 millions, et rien ne montre que la serie est juste."""
    wrong, dated, _ = d2203.judged(firm)
    left = {e: abs(v) for e, v in dated.items() if v and e not in wrong}
    return any(v < 1e8 for v in left.values()) and not any(
        0 in governance.matching_powers(v, r.get(e)) for e, v in left.items() for r in firm["reports"].values())


def page(cik: str, accn: str, sift: bool) -> Path | None:
    """La page principale balisee, en gzip sur disque. `None` : rien a y lire (`sift` : panel neuf)."""
    kept, none = PAGES / f"{accn}.htm.gz", PAGES / f"{accn}.none"
    if kept.exists():
        return kept
    if none.exists():
        return None
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik.lstrip('0')}/{accn.replace('-', '')}"
    listing = json.loads(d2204._get(f"{folder}/index.json") or b'{"directory": {"item": []}}')
    name = next((i["name"] for i in listing["directory"]["item"] if i["name"].endswith("_htm.xml")), None)
    if name and sift:
        years = d2204._amounts(ElementTree.fromstring(d2204._get(f"{folder}/{name}")))["years"]
        name = name if any(20 <= abs(v) < 1e8 for v in years.values()) else None
    raw = d2204._get(f"{folder}/{name.removesuffix('_htm.xml')}.htm") if name else None
    if raw is None:
        none.write_text("", encoding="utf-8")
        return None
    kept.write_bytes(gzip.compress(raw, 3))
    return kept


def facts(path: Path) -> list[dict]:
    """Chaque montant balise de la mesure choisie : date, texte, echelle, en-tetes de sa colonne."""
    tree = html.fromstring(gzip.decompress(path.read_bytes()))
    ends = {}
    for context in tree.iter("{*}context", "xbrli:context"):
        body = {str(n.tag).rpartition(":")[2].lower(): (n.text or "").strip() for n in context.iter() if isinstance(n.tag, str)}
        if "explicitmember" not in body:
            ends[context.get("id")] = body.get("enddate")
    found = []
    for node in tree.iter("ix:nonfraction"):
        end = ends.get(node.get("contextref"))
        if node.get("name") == CONCEPT and end:
            found.append({"end": end, "text": " ".join(node.text_content().split()),
                          "scale": int(node.get("scale") or 0), "unit": node.get("unitref"),
                          "headers": governance.column_headers(node)})
    return found


def circulars(panel: str) -> dict[str, tuple[str, str]]:
    firms = json.loads(d2203.FROZEN.read_text(encoding="utf-8"))["firms"]
    if panel == "lu":
        return {c: (f["name"], f["accn"]) for c, f in firms.items() if unproven(f)}
    filed = {}
    for quarter in range(1, 5):
        index = d2204._get(f"https://www.sec.gov/Archives/edgar/full-index/2025/QTR{quarter}/master.idx")
        for line in (index or b"").decode("latin-1").splitlines():
            cells = line.split("|")
            if len(cells) == 5 and cells[2] == "DEF 14A":
                filed[cells[0]] = cells[4].rpartition("/")[2].removesuffix(".txt")
    return {c: (f["name"], accn) for c, f in firms.items()
            if (accn := filed.get(c.lstrip("0"))) and accn != f["accn"]}


def fetch(panel: str) -> dict | None:
    PAGES.mkdir(exist_ok=True)
    wanted = circulars(panel)
    with ThreadPoolExecutor(8) as web, ProcessPoolExecutor(d2203.WORKERS) as pool:
        jobs = {c: web.submit(page, c, accn, panel == "neuf") for c, (_, accn) in wanted.items()}
        missing, parsed = {}, {}
        for cik, job in jobs.items():
            try:
                path = job.result()
            except (OSError, ValueError) as e:
                missing[cik] = type(e).__name__
                continue
            if path is None:
                missing[cik] = "no_candidate"
            else:
                parsed[cik] = pool.submit(facts, path)
        firms = {c: {"name": wanted[c][0], "accn": wanted[c][1], "facts": p.result()} for c, p in parsed.items()}
    counts = Counter(missing.values())
    sys.stdout.write(f"{len(wanted)} circulaires, {len(firms)} lues, {dict(counts)}\n")
    if sum(n for why, n in counts.items() if why != "no_candidate") > len(wanted) / 50:
        return None
    return {"asked": len(wanted), "missing": dict(counts), "firms": firms}


def analyse(panel: str) -> dict:
    """La regle servie sur le gel. `kept` : unite dite, autre echelle, et pourtant servie."""
    raw = json.loads(frozen(panel).read_text(encoding="utf-8"))["firms"]
    base = json.loads(d2203.FROZEN.read_text(encoding="utf-8"))["firms"]
    equal, withheld, kept = 0, {}, {}
    for cik, firm in raw.items():
        for fact in firm["facts"]:
            title = " ".join(fact["headers"])
            said = [p for p, unit in governance._PRINTED_UNITS.items() if unit.search(title)]
            wrong = governance.contradicts_printed_unit(fact["text"], fact["scale"], fact["headers"])
            if not wrong and (not said or said == [fact["scale"]]):
                continue
            digits = re.sub(r"[^\d.]", "", fact["text"])
            value = float(digits) * 10 ** fact["scale"] if re.fullmatch(r"\d+(?:\.\d+)?", digits) else None
            reports = [v for r in base[cik]["reports"].values() for v in r.get(fact["end"]) or ()]
            equal += wrong and any(abs(v) == value for v in reports)
            (withheld if wrong else kept).setdefault(firm["name"], []).append(
                [fact["end"], fact["text"], fact["scale"], title[-120:], max(map(abs, reports), default=None)])
    return {"circulars": len(raw), "unit_said": sum(any(u.search(" ".join(x["headers"])) for x in f["facts"]
            for u in governance._PRINTED_UNITS.values()) for f in raw.values()),
            "equal_but_withheld": equal, "withheld": withheld, "kept": kept}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--panel", choices=("lu", "neuf"), default="lu")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch(args.panel)
        if raw is None:
            sys.stdout.write("trop de lectures en echec : rien d'ecrit\n")
            return 3
        frozen(args.panel).write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    if not frozen(args.panel).exists():
        sys.stdout.write("aucun gel\n")
        return 3
    for key, value in analyse(args.panel).items():
        sys.stdout.write(f"{key}: {len(value) if isinstance(value, dict) else value}\n")
        for name, rows in value.items() if isinstance(value, dict) else ():
            sys.stdout.write(f"   {name}: {json.dumps(rows)}\n".encode("ascii", "replace").decode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
