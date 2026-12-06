"""D111 — des déposants à jour gardent des actions de plus de 200 jours.

    python -m scripts.measure_capitalisation_actions_entites --freeze   # lit SEC + disque, fige
    python -m scripts.measure_capitalisation_actions_entites            # relit le gel

Protocole, règles Sa et Sb, critères C0 à C3 :
`docs/phase0/capitalisation-actions-entites.md` §2, poussé avant la lecture.

`--freeze` relit le gel de D110-0 (populations S et T), les jeux SEC
« Financial Statement and Notes » 2026_08 à 2026_11 déjà sur disque
(`mesures/fsn/`) et quatre cadres SEC `frames` (contact SEC lu dans
l'environnement, jamais imprimé). Sortie 3, rien d'écrit, si une source manque.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

D110_GEL = Path("docs/phase0/capitalisation-perimee-gel.json")
GEL = Path("docs/phase0/capitalisation-actions-entites-gel.json")
OUT = Path("docs/phase0/capitalisation-actions-entites.json")
FSN = Path("mesures/fsn")
MONTHS = ("2026_08", "2026_09", "2026_10", "2026_11")
FRAME = "https://data.sec.gov/api/xbrl/frames/dei/EntityCommonStockSharesOutstanding/shares/{}.json"
OPEN_QUARTER = "CY2026Q4I"
CLOSED_QUARTERS = ("CY2026Q3I", "CY2026Q2I", "CY2026Q1I")
TAG = "EntityCommonStockSharesOutstanding"

RS_DAYS = 200
C0_MIN = 35
C1_MIN = 0.90
C2_MAX = 0.01
BAND = (0.8, 1.25)


class SourceMissing(RuntimeError):
    """Une source manque : on n'écrit rien."""


def _day(value: str | None) -> date | None:
    if not value:
        return None
    value = value.replace("-", "")
    return date(int(value[:4]), int(value[4:6]), int(value[6:8]))


def populations(d110: dict) -> tuple[list[dict], list[dict]]:
    ref = _day(d110["market_snapshot_date"])
    s, t = [], []
    for r in d110["rows"]:
        if r["market_cap_status"] != "computed" or r["cik"] is None:
            continue
        age = (ref - _day(r["shares_as_of"])).days if r["shares_as_of"] else None
        filer = r["last_periodic_filed"] is not None
        (s if filer and age is not None and age > RS_DAYS else t).append(r)
    return s, t


def fetch_frame(quarter: str) -> list[dict]:
    agent = os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")
    if not agent:
        raise SourceMissing("aucun contact SEC dans l'environnement")
    for attempt in range(3):
        try:
            req = urllib.request.Request(FRAME.format(quarter), headers={"User-Agent": agent})
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read()).get("data") or []
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            time.sleep(2 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(2 * (attempt + 1))
    raise SourceMissing(f"cadre {quarter} illisible")


def read_fsn(ciks: set[int]) -> list[dict]:
    facts: list[dict] = []
    for month in MONTHS:
        path = FSN / f"{month}_notes.zip"
        if not path.exists():
            raise SourceMissing(f"{path} absent (D109-0 --fetch)")
        with zipfile.ZipFile(path) as zf:
            subs: dict[str, dict] = {}
            reader = csv.DictReader(
                io.TextIOWrapper(zf.open("sub.tsv"), encoding="utf-8", errors="replace"),
                delimiter="\t", quoting=csv.QUOTE_NONE,
            )
            for row in reader:
                filer = int(row["cik"])
                co = {int(c) for c in re.findall(r"\d+", row.get("aciks") or "")}
                if filer in ciks or co & ciks:
                    subs[row["adsh"]] = {
                        "filer": filer, "aciks": sorted(co), "form": row["form"],
                        "filed": row["filed"], "period": row["period"],
                    }
            # Les jeux « Notes » ne portent pas `segments` dans `num.tsv` : la
            # dimension y est `dimn` (nombre d'axes) et `dimh`, dont `dim.tsv`
            # rend le texte. Défaut de la première lecture (2026-12-06), où
            # `segments` lu absent classait tout fait « sans dimension ».
            month_facts: list[dict] = []
            with zf.open("num.tsv") as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
                header = text.readline().rstrip("\r\n").split("\t")
                idx = {name: i for i, name in enumerate(header)}
                for line in text:
                    if TAG not in line:
                        continue
                    cells = line.rstrip("\r\n").split("\t")
                    sub = subs.get(cells[idx["adsh"]])
                    if cells[idx["tag"]] != TAG or sub is None:
                        continue
                    month_facts.append({
                        "month": month, "adsh": cells[idx["adsh"]], **sub,
                        "ddate": cells[idx["ddate"]], "value": cells[idx["value"]],
                        "dimn": int(cells[idx["dimn"]] or 0), "dimh": cells[idx["dimh"]],
                        "coreg": cells[idx["coreg"]],
                    })
            wanted = {f["dimh"] for f in month_facts if f["dimn"]}
            segments: dict[str, str] = {}
            with zf.open("dim.tsv") as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
                text.readline()
                for line in text:
                    cells = line.rstrip("\r\n").split("\t")
                    if cells[0] in wanted:
                        segments[cells[0]] = cells[1]
            for f in month_facts:
                f["segments"] = segments.get(f["dimh"], "?") if f["dimn"] else ""
                facts.append(f)
    return facts


def freeze() -> dict:
    d110 = json.loads(D110_GEL.read_text(encoding="utf-8"))
    s, t = populations(d110)
    ciks_s = {r["cik"] for r in s}
    ciks_all = ciks_s | {r["cik"] for r in t}
    frames: dict[str, dict[str, dict]] = {}
    for quarter in (OPEN_QUARTER, *CLOSED_QUARTERS):
        rows = fetch_frame(quarter)
        frames[quarter] = {
            str(row["cik"]): {"val": row.get("val"), "end": row.get("end"), "accn": row.get("accn")}
            for row in rows if row.get("cik") in ciks_all
        }
        frames[quarter + "_size"] = len(rows)
        time.sleep(0.5)
    return {
        "read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "market_snapshot_date": d110["market_snapshot_date"],
        "fsn_months": list(MONTHS),
        "frames": frames,
        "fsn_facts_S": read_fsn(ciks_s),
    }


def shape(fact: dict) -> str:
    if fact["segments"]:
        return "segments"
    if fact["coreg"]:
        return "coreg"
    return "nu"


def rule_sb(cik: int, facts: list[dict]) -> dict | None:
    """Le fait nu (ni `segments` ni `coreg`) du dernier dépôt où le CIK déclare."""
    own = [f for f in facts if f["filer"] == cik]
    if not own:
        return None
    last = max(own, key=lambda f: (f["filed"], f["adsh"]))
    nude = [f for f in own if f["adsh"] == last["adsh"] and shape(f) == "nu"]
    if not nude:
        return None
    top = max(f["ddate"] for f in nude)
    values = {f["value"] for f in nude if f["ddate"] == top}
    if len(values) != 1:
        return None
    return {"val": float(values.pop()), "end": top, "adsh": last["adsh"]}


def rule_sa(cik: int, frames: dict) -> dict | None:
    for quarter in (OPEN_QUARTER, *CLOSED_QUARTERS):
        hit = frames[quarter].get(str(cik))
        if hit:
            return {**hit, "quarter": quarter}
    return None


def analyse(gel: dict) -> dict:
    d110 = json.loads(D110_GEL.read_text(encoding="utf-8"))
    s, t = populations(d110)
    ref = _day(gel["market_snapshot_date"])
    frames = gel["frames"]
    by_cik: dict[int, list[dict]] = {}
    for f in gel["fsn_facts_S"]:
        for cik in {f["filer"], *f["aciks"]}:
            by_cik.setdefault(cik, []).append(f)

    detail = []
    seen_fresher = 0
    for r in s:
        cik = r["cik"]
        facts = by_cik.get(cik, [])
        served = _day(r["shares_as_of"])
        fresher = [f for f in facts if _day(f["ddate"]) and _day(f["ddate"]) > served]
        seen_fresher += bool(fresher)
        own = [f for f in facts if f["filer"] == cik]
        last = max(own, key=lambda f: (f["filed"], f["adsh"])) if own else None
        last_facts = [f for f in own if last and f["adsh"] == last["adsh"]]
        sa, sb = rule_sa(cik, frames), rule_sb(cik, facts)
        detail.append({
            "symbol": r["symbol"], "cik": cik, "served": r["shares_outstanding"],
            "served_as_of": r["shares_as_of"],
            "last_filing": None if last is None else {
                "adsh": last["adsh"], "form": last["form"], "filed": last["filed"],
                "coregistrants": len(last["aciks"]),
            },
            "last_filing_shapes": sorted({shape(f) for f in last_facts}),
            "last_filing_axes": sorted({
                seg.split("=")[0] for f in last_facts if f["segments"]
                for seg in f["segments"].rstrip(";").split(";") if seg
            }),
            "last_filing_in_frame": next(
                (q for q in (OPEN_QUARTER, *CLOSED_QUARTERS)
                 if last and (frames[q].get(str(cik)) or {}).get("accn") == last["adsh"]),
                None,
            ),
            "frames": {q: frames[q].get(str(cik)) for q in (OPEN_QUARTER, *CLOSED_QUARTERS)},
            "Sa": sa, "Sb": sb,
            "Sa_fresh": bool(sa and (ref - _day(sa["end"])).days <= RS_DAYS),
            "Sb_fresh": bool(sb and (ref - _day(sb["end"])).days <= RS_DAYS),
        })

    def side_effects(rule: str) -> dict:
        changed, outside = 0, []
        for r in t:
            if rule == "Sa":
                new = rule_sa(r["cik"], frames)
                if not new or new["end"] == r["shares_as_of"]:
                    continue
            else:
                return {"note": "Sb non mesurable sur T : faits lus pour S seulement"}
            changed += 1
            ratio = float(new["val"]) / float(r["shares_outstanding"])
            if not BAND[0] <= ratio <= BAND[1]:
                outside.append({"symbol": r["symbol"], "served": r["shares_outstanding"],
                                "served_as_of": r["shares_as_of"], "new": new, "ratio": round(ratio, 4)})
        share = len(outside) / changed if changed else 0.0
        return {"changed": changed, "outside_band": len(outside), "share": round(share, 4),
                "pass": share <= C2_MAX, "outside": outside}

    n = len(s)
    sa_fresh = sum(d["Sa_fresh"] for d in detail)
    sb_fresh = sum(d["Sb_fresh"] for d in detail)
    c2_sa = side_effects("Sa")
    criteria = {
        "C0": {"value": seen_fresher, "min": C0_MIN, "pass": seen_fresher >= C0_MIN},
        "C1_Sa": {"value": sa_fresh, "of": n, "pass": n > 0 and sa_fresh / n >= C1_MIN},
        "C1_Sb": {"value": sb_fresh, "of": n, "pass": n > 0 and sb_fresh / n >= C1_MIN},
        "C2_Sa": {k: v for k, v in c2_sa.items() if k != "outside"},
        "C2_Sb": side_effects("Sb"),
    }
    shapes: dict[str, int] = {}
    for d in detail:
        key = "+".join(d["last_filing_shapes"]) or "aucun fait"
        shapes[key] = shapes.get(key, 0) + 1
    return {
        "read_at": gel["read_at"],
        "market_snapshot_date": gel["market_snapshot_date"],
        "S": n, "T": len(t),
        "frame_sizes": {q: gel["frames"][q + "_size"] for q in (OPEN_QUARTER, *CLOSED_QUARTERS)},
        "last_filing_shapes": shapes,
        "last_filing_in_frame": {
            str(q): sum(1 for d in detail if d["last_filing_in_frame"] == q)
            for q in (OPEN_QUARTER, *CLOSED_QUARTERS, None)
        },
        "criteria": criteria,
        "C2_Sa_outside": c2_sa.get("outside", [])[:40],
        "detail": detail,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        try:
            gel = freeze()
        except SourceMissing as exc:
            print(f"source manquante : {exc}", file=sys.stderr)
            return 3
        GEL.write_text(json.dumps(gel, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    result = analyse(gel)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    crit = result["criteria"]
    print(f"S={result['S']} T={result['T']} formes={result['last_filing_shapes']}")
    print(f"dans un cadre={result['last_filing_in_frame']}")
    for key in ("C0", "C1_Sa", "C1_Sb", "C2_Sa"):
        print(key, crit[key])
    return 0


if __name__ == "__main__":
    sys.exit(main())
