"""Phase 0 de la dette D25 — recouper un trimestre 10-Q par le neuf-mois d'un autre tag.

Protocole : `docs/phase0/trimestres-neuf-mois-coalesce.md` (commité avant toute
lecture). Deux temps :

    python -m scripts.measure_trimestres_neuf_mois --archive <companyfacts.zip>   # lit, fige
    python -m scripts.measure_trimestres_neuf_mois [--json <f>]                    # relit le figé

Hors réseau : l'archive est celle que la SEC publie, téléchargée sur le poste.
Sort en 3 sans rien écrire si elle manque, n'est pas un zip ou n'a aucun membre
`CIK*.json`. Les trimestres servis sont ceux de `xbrl_quarters.build_quarters`,
la fonction même de la route ; le recoupement coalescé est la règle candidate
du protocole §2, écrite ici pour être mesurée avant d'entrer dans `app/`.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import statistics
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

from app.services import xbrl_facts, xbrl_quarters as xq

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "trimestres-neuf-mois-coalesce-brut.json.gz"
OUT = DOCS / "trimestres-neuf-mois-coalesce.json"

#: Protocole §4, fixé avant la lecture.
WITNESS = ("0000002186", "revenues", "2024-03-31")
K2_MIN_CONCORDANT = 0.90
K3_MIN_CONFIRMED = 0.95
#: Protocole §3, N4 : un chiffre en milliers est hors de [1/100 ; 100] de ses voisins.
CONFIRM_RATIO = 100.0

_MEMBER_RE = re.compile(r"^(?:.*/)?CIK(\d{10})\.json$")


class ReadError(Exception):
    """L'archive ne peut pas être lue : sortie 3, rien d'écrit."""


# ------------------------------------------------------------------ la règle candidate


def coalesced_nines(facts: dict[str, Any], concept: str) -> list[dict[str, Any]]:
    """Par (début, fin), le neuf-mois du premier tag de la chaîne qui le porte."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for tag in xbrl_facts.CONCEPTS[concept].usgaap:
        for row in xq._strict(xq._usd_rows(facts, tag), xq.NINE):
            key = (str(row["start"])[:10], str(row["end"])[:10])
            out.setdefault(key, {**row, "tag": tag})
    return list(out.values())


def coalesced_triplets(points: list[dict[str, Any]], nines: list[dict[str, Any]]
                       ) -> list[dict[str, Any]]:
    """Les triplets du concept coalescé, avec le trimestre fautif quand il y en a un.

    Même appariement que `xq._nine_month_checks`, sur les valeurs SERVIES.
    """
    ordered = sorted(
        ({"start": p["start"], "end": p["end"], "val": p["value"], "point": p}
         for p in points if p.get("value") is not None and p.get("start")),
        key=lambda r: r["start"])
    out = []
    for nine in nines:
        q1 = next((q for q in ordered if xq._near(q["start"], nine["start"])), None)
        q2 = q1 and next((q for q in ordered if xq._follows(q1["end"], q["start"])), None)
        q3 = q2 and next((q for q in ordered if xq._follows(q2["end"], q["start"])), None)
        if not q3 or not xq._near(q3["end"], nine["end"]):
            continue
        vals = [float(q["val"]) for q in (q1, q2, q3)]
        n = float(nine["val"])
        status = xq.CHECK_CONCORDANT if xq.concordant(sum(vals), n) else xq.CHECK_DIVERGENT
        faulty = None
        for i in range(3):
            if xq.at_scale(vals[i], n - sum(v for j, v in enumerate(vals) if j != i)):
                status, faulty = xq.CHECK_SCALE, i
                break
        out.append({"members": [q["point"] for q in (q1, q2, q3)], "nine": nine,
                    "status": status, "faulty": faulty, "quarters_sum": sum(vals)})
    return out


# ------------------------------------------------------------------ un émetteur


def measure_entity(cik: str, facts: dict[str, Any]) -> dict[str, Any] | None:
    payload = xq.extract_quarters(facts)
    if not payload.get("available"):
        return None
    counts = Counter()
    hits: list[dict[str, Any]] = []
    for concept in xq.QUARTER_CONCEPTS:
        points = payload["concepts"][concept]["quarters"]
        served = [p for p in points if p.get("mode") == xq.REPORTED]
        counts["N0"] += len(served)
        unchecked = {p["end"] for p in served if p.get("nine_month_check") is None}
        counts["N1"] += len(unchecked)
        if not unchecked:
            continue
        others = [abs(p["value"]) for p in served if p["value"]]
        for t in coalesced_triplets(points, coalesced_nines(facts, concept)):
            ends = [m["end"] for m in t["members"]]
            reached = [e for e in ends if e in unchecked]
            if not reached:
                continue
            hit = {
                "cik": cik, "concept": concept, "status": t["status"],
                "ends": ends, "reached": reached,
                "tags": [m["tag"] for m in t["members"]],
                "values": [m["value"] for m in t["members"]],
                "nine": {"end": str(t["nine"]["end"])[:10], "value": t["nine"]["val"],
                         "tag": t["nine"]["tag"]},
                "quarters_sum": t["quarters_sum"],
            }
            if t["faulty"] is not None:
                bad = t["members"][t["faulty"]]
                rest = [v for v in others if v != abs(bad["value"])] or [None]
                med = statistics.median(rest) if rest[0] is not None else None
                ratio = abs(bad["value"]) / med if med and bad["value"] else None
                hit.update(faulty_end=bad["end"], faulty_value=bad["value"],
                           median_others=med, ratio_to_median=ratio)
            hits.append(hit)
    return {"cik": cik, "counts": dict(counts), "hits": hits}


def iter_archive(path: Path) -> Iterator[tuple[str, dict[str, Any] | None]]:
    if not path.is_file():
        raise ReadError(f"archive absente : {path}")
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ReadError(f"pas un zip : {path}") from exc
    with zf:
        members = [(m, _MEMBER_RE.match(m)) for m in zf.namelist()]
        members = [(m, mt.group(1)) for m, mt in members if mt]
        if not members:
            raise ReadError(f"aucun membre CIK*.json : {path}")
        for name, cik in members:
            try:
                payload = json.loads(zf.read(name))
            except (ValueError, zipfile.BadZipFile, OSError):
                yield cik, None
                continue
            yield cik, payload if isinstance(payload, dict) else None


def read(archive: Path) -> dict[str, Any]:
    totals = Counter()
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
        hits.extend(res["hits"])
    return {"archive": archive.name, "totals": dict(totals), "hits": hits}


# ------------------------------------------------------------------ synthèse


def summarize(frozen: dict[str, Any]) -> dict[str, Any]:
    hits = frozen["hits"]
    reached = Counter()
    issuers: dict[str, set[str]] = {}
    for h in hits:
        reached[h["status"]] += len(h["reached"])
        issuers.setdefault(h["status"], set()).add(h["cik"])
    n2 = sum(reached.values())
    scale = [h for h in hits if h["status"] == xq.CHECK_SCALE]
    # N3 : le fautif et ses voisins sans recoupement propre.
    n3 = sum(len(h["reached"]) for h in scale)
    confirmed = [h for h in scale if h.get("ratio_to_median") is not None and not (
        1 / CONFIRM_RATIO <= h["ratio_to_median"] <= CONFIRM_RATIO)]
    witness = next((h for h in hits if h["cik"] == WITNESS[0] and h["concept"] == WITNESS[1]
                    and WITNESS[2] in h["reached"]), None)
    k1 = bool(witness and witness["status"] == xq.CHECK_SCALE)
    k2 = reached[xq.CHECK_CONCORDANT] / n2 if n2 else None
    k3 = len(confirmed) / len(scale) if scale else None
    verdicts = {
        "K1": k1,
        "K2": {"value": k2, "threshold": K2_MIN_CONCORDANT,
               "holds": k2 is not None and k2 >= K2_MIN_CONCORDANT},
        "K3": {"value": k3, "threshold": K3_MIN_CONFIRMED,
               "holds": k3 is not None and k3 >= K3_MIN_CONFIRMED},
    }
    return {
        "universe": frozen["totals"],
        "N2_quarters_by_status": dict(reached),
        "N2_quarters": n2,
        "N2_issuers_by_status": {k: len(v) for k, v in issuers.items()},
        "N3_quarters_refused": n3,
        "N4_scale_triplets": len(scale),
        "N4_confirmed": len(confirmed),
        "witness": witness,
        "verdicts": verdicts,
        "scale_cases": scale,
        "unconfirmed_scale_cases": [h for h in scale if h not in confirmed],
        "divergent_sample": [h for h in hits if h["status"] == xq.CHECK_DIVERGENT][:20],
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
        {k: summary[k] for k in ("universe", "N2_quarters_by_status", "N2_issuers_by_status",
                                 "N3_quarters_refused", "N4_scale_triplets", "N4_confirmed",
                                 "verdicts")}, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
