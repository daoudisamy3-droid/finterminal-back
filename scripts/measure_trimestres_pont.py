"""Phase 0 de D25-1 — le même trimestre déposé sous deux tags, avec un pont.

Protocole : `docs/phase0/trimestres-pont-entre-tags.md` (commité avant toute
lecture). Deux temps :

    python -m scripts.measure_trimestres_pont --archive <companyfacts.zip>   # lit, fige
    python -m scripts.measure_trimestres_pont [--json <f>]                    # relit le figé

Hors réseau : l'archive est celle que la SEC publie, téléchargée sur le poste.
Sort en 3 sans rien écrire si elle manque, n'est pas un zip ou n'a aucun membre
`CIK*.json`. Les trimestres servis sont ceux de `xbrl_quarters.build_quarters`,
la fonction même de la route ; la règle du pont est celle du protocole §2,
écrite ici pour être mesurée avant d'entrer dans `app/`.
"""

from __future__ import annotations

import argparse
import gzip
import json
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from app.services import xbrl_facts, xbrl_quarters as xq
from scripts.measure_trimestres_neuf_mois import ReadError, iter_archive

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "trimestres-pont-entre-tags-brut.json.gz"
OUT = DOCS / "trimestres-pont-entre-tags.json"

#: Protocole §4, fixé avant la lecture.
WITNESS = ("0000002186", "revenues", "2024-03-31")
FALSE_REFUSAL = ("0000787253", "revenues", "2015-03-31")
K3_MIN_CONFIRMED = 0.95
K4_MIN_REFUSED = 10
K4_MIN_ISSUERS = 5
#: Protocole §3, M4 : un chiffre en milliers est hors de [1/100 ; 100] de ses voisins.
CONFIRM_RATIO = 100.0

CONCORDANT, DIVERGENT, SCALE = xq.CHECK_CONCORDANT, xq.CHECK_DIVERGENT, xq.CHECK_SCALE


# ------------------------------------------------------------------ la règle candidate


def same_bounds(rows: list[dict[str, Any]], start: str, end: str) -> dict[str, Any] | None:
    return next((r for r in rows
                 if xq._near(r["start"], start) and xq._near(r["end"], end)), None)


def relation(a: float, b: float) -> str:
    if xq.at_scale(a, b):
        return SCALE
    return CONCORDANT if xq.concordant(a, b) else DIVERGENT


def bridge(mine: list[dict[str, Any]], theirs: list[dict[str, Any]], end: str
           ) -> dict[str, Any] | None:
    """Un autre trimestre, mêmes bornes sous les deux tags, valeurs concordantes."""
    for row in mine:
        if xq._near(row["end"], end):
            continue
        other = same_bounds(theirs, row["start"], row["end"])
        if other and xq.concordant(float(row["val"]), float(other["val"])):
            return {"end": str(row["end"])[:10], "value": float(row["val"]),
                    "other_value": float(other["val"])}
    return None


def judge(point: dict[str, Any], strict: dict[str, list[dict[str, Any]]]) -> dict[str, Any] | None:
    """Le même trimestre sous les autres tags de la chaîne : relation et pont."""
    tag, v = point["tag"], float(point["value"])
    mine = strict.get(tag) or []
    seen: list[dict[str, Any]] = []
    for other_tag, rows in strict.items():
        if other_tag == tag:
            continue
        other = same_bounds(rows, point["start"], point["end"])
        if other is None:
            continue
        rel = relation(v, float(other["val"]))
        seen.append({"tag": other_tag, "value": float(other["val"]), "relation": rel,
                     "bridge": bridge(mine, rows, point["end"]) if rel == SCALE else None})
    if not seen:
        return None
    rels = {s["relation"] for s in seen}
    worst = SCALE if SCALE in rels else DIVERGENT if DIVERGENT in rels else CONCORDANT
    refused_by = next((s for s in seen if s["relation"] == SCALE and s["bridge"]), None)
    return {"relation": worst, "refused": refused_by is not None, "by": refused_by,
            "others": seen}


# ------------------------------------------------------------------ un émetteur


def measure_entity(cik: str, facts: dict[str, Any]) -> dict[str, Any] | None:
    payload = xq.extract_quarters(facts)
    if not payload.get("available"):
        return None
    counts: Counter[str] = Counter()
    hits: list[dict[str, Any]] = []
    for concept in xq.QUARTER_CONCEPTS:
        points = payload["concepts"][concept]["quarters"]
        served = [p for p in points if p.get("mode") == xq.REPORTED]
        counts["M0"] += len(served)
        unchecked = [p for p in served if p.get("nine_month_check") is None]
        counts["M1"] += len(unchecked)
        if not unchecked:
            continue
        strict = {}
        for tag in xbrl_facts.CONCEPTS[concept].usgaap:
            rows = xq._strict(xq._usd_rows(facts, tag), xq.QUARTER)
            if rows:
                strict[tag] = rows
        if len(strict) < 2:
            continue
        values = [abs(p["value"]) for p in served if p["value"]]
        for p in unchecked:
            verdict = judge(p, strict)
            if verdict is None:
                continue
            counts[f"M2_{verdict['relation']}"] += 1
            if verdict["relation"] == SCALE:
                counts["M3_refused" if verdict["refused"] else "M3_no_bridge"] += 1
            if verdict["relation"] == CONCORDANT:
                continue
            hit = {"cik": cik, "concept": concept, "end": p["end"], "start": p["start"],
                   "tag": p["tag"], "value": p["value"], **verdict}
            if verdict["relation"] == SCALE:
                rest = [x for x in values if x != abs(p["value"])]
                med = statistics.median(rest) if rest else None
                hit["median_others"] = med
                hit["ratio_to_median"] = abs(p["value"]) / med if med and p["value"] else None
            hits.append(hit)
    return {"cik": cik, "counts": dict(counts), "hits": hits}


def read(archive: Path) -> dict[str, Any]:
    totals: Counter[str] = Counter()
    issuers: dict[str, set[str]] = {}
    hits: list[dict[str, Any]] = []
    for cik, facts in iter_archive(archive):
        totals["members"] += 1
        if facts is None:
            totals["unreadable"] += 1
            continue
        res = measure_entity(cik, facts)
        if res is None:
            continue
        totals["us_gaap_usd"] += 1
        totals.update(res["counts"])
        for key in res["counts"]:
            issuers.setdefault(key, set()).add(cik)
        # Les divergents ne servent qu'à un échantillon : seuls les `scale` sont gardés entiers.
        hits.extend(h for h in res["hits"] if h["relation"] == SCALE)
        if sum(1 for h in hits if h["relation"] == DIVERGENT) < 40:
            hits.extend(h for h in res["hits"] if h["relation"] == DIVERGENT)
    return {"archive": archive.name, "totals": dict(totals),
            "issuers": {k: len(v) for k, v in issuers.items()}, "hits": hits}


# ------------------------------------------------------------------ synthèse


def confirmed(hit: dict[str, Any]) -> bool:
    r = hit.get("ratio_to_median")
    return r is not None and not (1 / CONFIRM_RATIO <= r <= CONFIRM_RATIO)


def summarize(frozen: dict[str, Any]) -> dict[str, Any]:
    hits = frozen["hits"]
    scale = [h for h in hits if h["relation"] == SCALE]
    refused = [h for h in scale if h["refused"]]
    ok = [h for h in refused if confirmed(h)]

    def find(key: tuple[str, str, str]) -> dict[str, Any] | None:
        return next((h for h in hits if (h["cik"], h["concept"], h["end"]) == key), None)

    witness, false_refusal = find(WITNESS), find(FALSE_REFUSAL)
    k3 = len(ok) / len(refused) if refused else None
    refused_issuers = len({h["cik"] for h in refused})
    verdicts = {
        "K1": bool(witness and witness["refused"]),
        "K2": not (false_refusal and false_refusal["refused"]),
        "K3": {"value": k3, "threshold": K3_MIN_CONFIRMED,
               "holds": k3 is not None and k3 >= K3_MIN_CONFIRMED},
        "K4": {"refused": len(refused), "issuers": refused_issuers,
               "holds": len(refused) >= K4_MIN_REFUSED and refused_issuers >= K4_MIN_ISSUERS},
    }
    return {
        "universe": frozen["totals"],
        "issuers": frozen["issuers"],
        "verdicts": verdicts,
        "witness": witness,
        "false_refusal_case": false_refusal,
        "refused": refused,
        "unconfirmed_refused": [h for h in refused if not confirmed(h)],
        "scale_without_bridge": [h for h in scale if not h["refused"]],
        "divergent_sample": [h for h in hits if h["relation"] == DIVERGENT][:20],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--json", type=Path, default=FROZEN)
    args = parser.parse_args(argv)
    if args.archive:
        try:
            frozen = read(args.archive)
        except ReadError as exc:
            sys.stderr.write(f"lecture impossible, rien d'ecrit : {exc}\n")
            return 3
        args.json.write_bytes(gzip.compress(
            json.dumps(frozen, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            mtime=0))
    if not args.json.is_file():
        sys.stderr.write(f"gel absent : {args.json}\n")
        return 3
    summary = summarize(json.loads(gzip.decompress(args.json.read_bytes())))
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(
        {k: summary[k] for k in ("universe", "issuers", "verdicts")}, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
