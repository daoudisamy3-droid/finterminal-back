"""Phase 0 de R35-0b - la regle des decoupages croises, jugee sur un panel neuf.

Protocole : `docs/phase0/segments-revenus.md` §6 (ecrit et pousse avant la
lecture du panel neuf, `1177d03`).

    python -m scripts.measure_segments_croises --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_segments_croises           # relit les deux gels, rend K0-K7

Le gel du panel neuf porte, comme celui de R35-0, tous les faits de chiffre
d'affaires du dernier depot annuel, plus le libelle complet des dimensions
(`full_dimension_label`). K0 rejoue la regle sur le gel de R35-0, sans reseau.

Sortie 3 sans rien ecrire si aucun contact SEC n'est pose, si aucun titre n'a
repondu, ou si un gel manque.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import datetime, timezone

from scripts import measure_segments_revenus as r0

RAW = r0.ROOT / "segments-croises-brut.json"
OUT = r0.ROOT / "segments-croises.json"

# Protocole §6.2 : panel de measure_trimestriels_10q_apparies sans XOM, plus TTAN,
# plus les ADR 20-F de measure_ttm_non_us absents de R35-0.
PANEL = ["NAVN", "MSFT", "JNJ", "PG", "HD", "CAT", "NUE", "NEE", "PLD", "VZ", "JPM",
         "TTAN", "SAP", "TM", "SHEL"]

K0_EXPECTED = {"covered": 12, "uncovered": ["VOXR"]}
K1_MIN = 11
K3_MAX_BYTES = 50_000
K4_MIN_SHARE = 0.90
K5_MAX_SHARE = 0.05

# Une partie de libelle commence par « Nom d'axe: » ; une virgule dans un nom de
# membre n'est pas suivie d'un « Mot: ».
_PART_SPLIT = re.compile(r", (?=[^,:]+: )")
_TECHNICAL = re.compile(r"[A-Za-z0-9-]+:[A-Za-z]|Member\b")
_ELIMINATION = re.compile(r"Elimination", re.IGNORECASE)
CONSOLIDATION_AXIS = "srt:ConsolidationItemsAxis"


def _fetch_one(sym: str) -> dict:
    from edgar import Company

    filing = Company(sym).get_filings(form=r0.FORMS, amendments=False).latest()
    if filing is None:
        return {"_error": "aucun depot annuel 10-K, 20-F ou 40-F"}
    xbrl = filing.xbrl()
    row: dict = {
        "form": filing.form,
        "filing_date": str(filing.filing_date),
        "accession_no": filing.accession_no,
        "period_of_report": str(xbrl.period_of_report) if xbrl is not None else None,
        "facts": [],
    }
    if xbrl is None:
        row["_error"] = "depot sans XBRL"
        return row
    for f in xbrl.facts.get_facts():
        concept = r0._qname(str(f.get("concept", "")))
        if concept not in r0.REVENUE_CONCEPTS or f.get("period_type") != "duration":
            continue
        dims = {r0._qname(k[4:]): v for k, v in f.items() if k.startswith("dim_")}
        label = f.get("dimension_member_label") if len(dims) == 1 else None
        member = next(iter(dims.values())) if len(dims) == 1 else None
        row["facts"].append({
            "concept": concept,
            "start": str(f.get("period_start")),
            "end": str(f.get("period_end")),
            "value": f.get("numeric_value"),
            "currency": f.get("currency"),
            "dims": dims,
            "member_label": label if label and label != member else None,
            "full_label": (f.get("full_dimension_label") or None) if dims else None,
        })
    return row


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair (R34-1a).
    logging.getLogger("edgar").setLevel(logging.WARNING)
    from edgar import set_identity

    set_identity(r0._identity())
    rows: dict[str, dict] = {}
    for sym in PANEL:
        try:
            rows[sym] = _fetch_one(sym)
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rows[sym] = {"_error": f"{type(exc).__name__}: {exc}"}
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def _standard_axes(f: dict) -> list[str]:
    return [a for a in f["dims"] if r0.AXIS_CLASS.get(a) in r0.STANDARD]


def _facts(row: dict) -> list[dict]:
    return r0._distinct([f for f in row.get("facts", []) if r0._annual(f) and f.get("value") is not None])


def covered(row: dict) -> bool:
    """Regle amendee (§6.1) : deux membres distincts d'un meme axe segment ou
    zone sur l'exercice courant, que le fait soit a une dimension ou croise."""
    members: dict[str, set[str]] = {}
    for f in _facts(row):
        if f["end"] != row.get("period_of_report"):
            continue
        for a in _standard_axes(f):
            members.setdefault(a, set()).add(f["dims"][a])
    return any(len(v) >= 2 for v in members.values())


def served(row: dict) -> list[dict]:
    """Faits servis (§6.1) : au moins un axe segment ou zone, tout exercice annuel."""
    return [f for f in _facts(row) if _standard_axes(f)]


def label_parts(f: dict) -> list[str] | None:
    """Le libelle complet decoupe en une partie par dimension, `None` sinon."""
    full = f.get("full_label")
    if not full:
        return None
    parts = _PART_SPLIT.split(full)
    return parts if len(parts) == len(f["dims"]) else None


def label_readable(f: dict) -> bool:
    parts = label_parts(f)
    return parts is not None and not any(_TECHNICAL.search(p.split(": ", 1)[-1]) for p in parts)


def _payload_bytes(facts: list[dict]) -> int:
    keep = ("concept", "start", "end", "value", "currency", "dims", "full_label")
    body = [{k: f.get(k) for k in keep} for f in facts]
    return len(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def analyse(raw: dict, raw0: dict) -> dict:
    # K0 : la regle amendee rejouee sur le gel de R35-0.
    k0_rows = {s: covered(r) for s, r in raw0["symbols"].items() if r.get("facts")}
    k0_uncovered = sorted(s for s in raw0["symbols"] if not k0_rows.get(s, False))
    k0_pass = (sum(k0_rows.values()) == K0_EXPECTED["covered"]
               and k0_uncovered == K0_EXPECTED["uncovered"])

    rows: dict[str, dict] = {}
    member_labels: dict[tuple[str, str, str], set[str]] = {}
    readable = total_served = 0
    for sym, row in raw["symbols"].items():
        if row.get("_error") and not row.get("facts"):
            rows[sym] = {"error": row["_error"], "covered": False, "covered_r35_0": False}
            continue
        facts = served(row)
        total_served += len(facts)
        readable += sum(1 for f in facts if label_readable(f))
        for f in facts:
            parts = label_parts(f)
            if parts is None:
                continue
            for (axis, member), part in zip(f["dims"].items(), parts):
                member_labels.setdefault((sym, axis, member), set()).add(part)
        by_year: dict[str, list[dict]] = {}
        for f in facts:
            by_year.setdefault(f["end"], []).append(f)
        r35_0 = r0.analyse({"read_at": raw["read_at"], "symbols": {sym: row}})["rows"][sym]["covered"]
        rows[sym] = {
            "form": row.get("form"),
            "period_of_report": row.get("period_of_report"),
            "covered": covered(row),
            "covered_r35_0": r35_0,
            "served_facts": len(facts),
            "crossed_served": sum(1 for f in facts if len(f["dims"]) >= 2),
            "bytes": _payload_bytes(facts),
            "worst_year_bytes": max((_payload_bytes(v) for v in by_year.values()), default=0),
            "reconciling": any(CONSOLIDATION_AXIS in f["dims"]
                               or any(_ELIMINATION.search(str(m)) for m in f["dims"].values())
                               for f in facts),
            "currencies": sorted({str(f.get("currency")) for f in facts}),
            "error": row.get("_error"),
        }

    # K3 au pire titre des DEUX gels (l'ancien n'a pas de libelle complet : borne basse).
    sizes = {s: r["bytes"] for s, r in rows.items() if "bytes" in r}
    for s, r in raw0["symbols"].items():
        if r.get("facts"):
            sizes[f"{s} (R35-0)"] = _payload_bytes(served(r))
    worst = max(sizes.items(), key=lambda kv: kv[1])
    worst_year = max((r.get("worst_year_bytes", 0) for r in rows.values()), default=0)
    unstable = sorted(f"{s} {a}={m}" for (s, a, m), v in member_labels.items() if len(v) >= 2)
    n_cov = sum(1 for r in rows.values() if r["covered"])
    return {
        "read_at": raw["read_at"],
        "rows": rows,
        "K0_r35_0_covered": f"{sum(k0_rows.values())}/{len(raw0['symbols'])}",
        "K0_r35_0_uncovered": k0_uncovered,
        "K0_pass": k0_pass,
        "K1_covered": f"{n_cov}/{len(rows)}",
        "K1_pass": n_cov >= K1_MIN,
        "K1_uncovered": sorted(s for s, r in rows.items() if not r["covered"]),
        "K2_crossed_only": sorted(s for s, r in rows.items() if r["covered"] and not r["covered_r35_0"]),
        "K3_worst": {"symbol": worst[0], "bytes": worst[1]},
        "K3_one_block": worst[1] < K3_MAX_BYTES,
        "K3_worst_year_bytes": worst_year,
        "K4_readable": f"{readable}/{total_served}",
        "K4_pass": bool(total_served) and readable / total_served >= K4_MIN_SHARE,
        "K5_unstable": f"{len(unstable)}/{len(member_labels)}",
        "K5_unstable_members": unstable,
        "K5_pass": bool(member_labels) and len(unstable) / len(member_labels) <= K5_MAX_SHARE,
        "K6_reconciling": sorted(s for s, r in rows.items() if r.get("reconciling")),
        "K7_several_currencies": sorted(s for s, r in rows.items() if len(r.get("currencies", [])) > 1),
    }


SUMMARY = ("K0_r35_0_covered", "K0_r35_0_uncovered", "K0_pass", "K1_covered", "K1_pass", "K1_uncovered",
           "K2_crossed_only", "K3_worst", "K3_one_block", "K3_worst_year_bytes", "K4_readable", "K4_pass",
           "K5_unstable", "K5_pass", "K6_reconciling", "K7_several_currencies")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    if args.fetch:
        if not r0._identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        raw = fetch()
        if all(r.get("_error") and not r.get("facts") for r in raw["symbols"].values()):
            sys.stdout.write("SEC muette sur tout le panel : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for path in (RAW, r0.RAW):
        if not path.exists():
            sys.stdout.write("gel absent : " + str(path) + "\n")
            return 3
    res = analyse(json.loads(RAW.read_text(encoding="utf-8")), json.loads(r0.RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for k in SUMMARY:
        sys.stdout.write(f"{k}: {json.dumps(res[k], ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
