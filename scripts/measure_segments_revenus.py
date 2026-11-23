"""Phase 0 de R35 - chiffre d'affaires par segment et par zone.

Protocole : `docs/phase0/segments-revenus.md` (ecrit et pousse avant la sonde,
`c96695f`).

    python -m scripts.measure_segments_revenus --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_segments_revenus           # relit le gel, rend C1-C8

Le gel porte, par titre, le dernier depot annuel (10-K, 20-F ou 40-F, sans
amendement) et TOUS ses faits de chiffre d'affaires, avec toutes leurs
dimensions : le tri se fait a l'analyse, donc se rejoue.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose (la SEC refuse un client sans contact declare), ou si aucun titre
n'a repondu ; sortie 3 aussi si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "segments-revenus-brut.json"
OUT = ROOT / "segments-revenus.json"

PANEL = ["EOG", "TMDX", "TTAM", "RS", "MPWR", "KEX", "ARDX", "CRWD", "RIO", "NVO", "VOXR", "AAPL", "XOM"]
IFRS_WATCH = ["RIO", "NVO"]
FORMS = ["10-K", "20-F", "40-F"]

REVENUE_CONCEPTS = {
    "us-gaap:Revenues",
    "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
    "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax",
    "us-gaap:SalesRevenueNet",
    "us-gaap:RevenuesNetOfInterestExpense",
    "ifrs-full:Revenue",
    "ifrs-full:RevenueFromContractsWithCustomers",
}

# Le seul dictionnaire de la mesure, recopie du protocole §3.
AXIS_CLASS = {
    "us-gaap:StatementBusinessSegmentsAxis": "segment",
    "ifrs-full:SegmentsAxis": "segment",
    "srt:StatementGeographicalAxis": "zone",
    "ifrs-full:GeographicalAreasAxis": "zone",
    "srt:ProductOrServiceAxis": "produit",
    "ifrs-full:ProductsAndServicesAxis": "produit",
}
STANDARD = {"segment", "zone"}

C1_MIN = 9
C2_ADDITIVE_TOL = 0.01
C2_MIN_SHARE = 0.80
C3_MAX = 2
C5_MIN = 9
C6_MAX_BYTES = 50_000
C7_MIN_SHARE = 0.90


def _qname(raw: str) -> str:
    """`us-gaap_Revenues` -> `us-gaap:Revenues` ; un nom deja qualifie passe."""
    return raw if ":" in raw else raw.replace("_", ":", 1)


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


def _fetch_one(sym: str) -> dict:
    from edgar import Company

    filing = Company(sym).get_filings(form=FORMS, amendments=False).latest()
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
        concept = _qname(str(f.get("concept", "")))
        if concept not in REVENUE_CONCEPTS or f.get("period_type") != "duration":
            continue
        dims = {_qname(k[4:]): v for k, v in f.items() if k.startswith("dim_")}
        label = f.get("dimension_member_label") if len(dims) == 1 else None
        member = next(iter(dims.values())) if len(dims) == 1 else None
        row["facts"].append({
            "concept": concept,
            "start": str(f.get("period_start")),
            "end": str(f.get("period_end")),
            "value": f.get("numeric_value"),
            "currency": f.get("currency"),
            "dims": dims,
            # Libelle de l'instance, `None` quand edgartools n'a rendu que le nom technique.
            "member_label": label if label and label != member else None,
        })
    return row


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair (releve a R34-1a,
    # le 2026-11-23) : il n'a rien a faire sur la sortie d'une sonde.
    logging.getLogger("edgar").setLevel(logging.WARNING)
    from edgar import set_identity

    set_identity(_identity())
    rows: dict[str, dict] = {}
    for sym in PANEL:
        try:
            rows[sym] = _fetch_one(sym)
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rows[sym] = {"_error": f"{type(exc).__name__}: {exc}"}
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def _days(f: dict) -> int | None:
    try:
        return (date.fromisoformat(f["end"]) - date.fromisoformat(f["start"])).days
    except (KeyError, TypeError, ValueError):
        return None


def _annual(f: dict) -> bool:
    d = _days(f)
    return d is not None and 330 <= d <= 400


def _distinct(facts: list[dict]) -> list[dict]:
    """Un fait par (concept, periode, dimensions, valeur).

    edgartools rend un fait une fois par tableau ou il parait (gel du
    2026-11-23 : RS, un seul segment rendu deux fois, passait couvert ; KEX
    sortait non additif a +100 %). Le gel garde tout, le doublon se retire ici.
    """
    seen: set = set()
    out: list[dict] = []
    for f in facts:
        key = (f.get("concept"), f.get("start"), f.get("end"), f.get("value"),
               tuple(sorted(f.get("dims", {}).items())))
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def analyse(raw: dict) -> dict:
    rows: dict[str, dict] = {}
    pairs: list[dict] = []
    for sym, row in raw["symbols"].items():
        if row.get("_error") and not row.get("facts"):
            rows[sym] = {"error": row["_error"], "covered": False}
            continue
        fy_end = row.get("period_of_report")
        facts = _distinct([f for f in row.get("facts", []) if _annual(f) and f.get("value") is not None])
        current = [f for f in facts if f["end"] == fy_end]
        single = [f for f in current if len(f["dims"]) == 1]
        by_class: dict[str, set[str]] = {}
        for f in single:
            axis = next(iter(f["dims"]))
            by_class.setdefault(AXIS_CLASS.get(axis, "propre"), set()).add(axis)
        standard_members = [f for f in single if AXIS_CLASS.get(next(iter(f["dims"]))) in STANDARD]
        covered = len(standard_members) >= 2

        # C2 : par axe standard, somme des membres contre le fait consolide.
        for axis in sorted({next(iter(f["dims"])) for f in standard_members}):
            members = [f for f in standard_members if next(iter(f["dims"])) == axis]
            for concept in sorted({f["concept"] for f in members}):
                part = [f for f in members if f["concept"] == concept]
                total = [f for f in current if not f["dims"] and f["concept"] == concept]
                if len(part) < 2 or not total:
                    pairs.append({"symbol": sym, "axis": axis, "concept": concept,
                                  "members": len(part), "total": None, "gap": None, "additive": None})
                    continue
                s = sum(f["value"] for f in part)
                t = total[0]["value"]
                gap = (s - t) / t if t else None
                pairs.append({"symbol": sym, "axis": axis, "concept": concept, "members": len(part),
                              "total": t, "sum": s, "gap": round(gap, 6) if gap is not None else None,
                              "additive": gap is not None and abs(gap) <= C2_ADDITIVE_TOL})

        std_all = [f for f in facts if len(f["dims"]) == 1 and AXIS_CLASS.get(next(iter(f["dims"]))) in STANDARD]
        labelled = [f for f in std_all if f.get("member_label")]
        rows[sym] = {
            "form": row.get("form"),
            "period_of_report": fy_end,
            "covered": covered,
            "axes_current": {k: sorted(v) for k, v in sorted(by_class.items())},
            "only_own_axis": bool(by_class) and not (set(by_class) & STANDARD) and "propre" in by_class,
            "crossed_facts": sum(1 for f in facts if len(f["dims"]) >= 2),
            # Protocole C4 : le SEUL decoupage segment ou zone est croise. Un fait a
            # une dimension sur un axe propre (XOM, `ConsolidationItemsAxis`) n'est
            # pas un decoupage standard : il ne doit pas masquer le croise.
            "crossed_only": not covered and any(
                len(f["dims"]) >= 2 and any(AXIS_CLASS.get(a) in STANDARD for a in f["dims"])
                for f in current),
            "years_split": len({f["end"] for f in std_all}),
            "bytes_standard": len(json.dumps(std_all, separators=(",", ":"), ensure_ascii=False).encode("utf-8")),
            "members_standard": len(std_all),
            "members_labelled": len(labelled),
            "error": row.get("_error"),
        }

    judged = [p for p in pairs if p["additive"] is not None]
    additive = sum(1 for p in judged if p["additive"])
    labelled = sum(r.get("members_labelled", 0) for r in rows.values())
    standard = sum(r.get("members_standard", 0) for r in rows.values())
    covered = sum(1 for r in rows.values() if r["covered"])
    own_only = sorted(s for s, r in rows.items() if r.get("only_own_axis"))
    three_years = sum(1 for r in rows.values() if r.get("years_split", 0) >= 3)
    worst = max(rows.items(), key=lambda kv: kv[1].get("bytes_standard", 0))
    return {
        "read_at": raw["read_at"],
        "rows": rows,
        "C2_pairs": pairs,
        "C1_covered": f"{covered}/{len(rows)}",
        "C1_pass": covered >= C1_MIN,
        "C2_additive": f"{additive}/{len(judged)}",
        "C2_serve_sums": bool(judged) and additive / len(judged) >= C2_MIN_SHARE,
        "C3_only_own_axis": own_only,
        "C3_serve_own_axes": len(own_only) > C3_MAX,
        "C4_crossed_only": sorted(s for s, r in rows.items() if r.get("crossed_only")),
        "C5_three_years": f"{three_years}/{len(rows)}",
        "C5_one_filing_enough": three_years >= C5_MIN,
        "C6_worst": {"symbol": worst[0], "bytes": worst[1].get("bytes_standard", 0)},
        "C6_one_block": worst[1].get("bytes_standard", 0) < C6_MAX_BYTES,
        "C7_labelled": f"{labelled}/{standard}",
        "C7_pass": bool(standard) and labelled / standard >= C7_MIN_SHARE,
        "C8_ifrs": {s: {"covered": rows[s]["covered"], "axes": rows[s].get("axes_current")}
                    for s in IFRS_WATCH if s in rows},
    }


SUMMARY = ("C1_covered", "C1_pass", "C2_additive", "C2_serve_sums", "C3_only_own_axis",
           "C3_serve_own_axes", "C4_crossed_only", "C5_three_years", "C5_one_filing_enough",
           "C6_worst", "C6_one_block", "C7_labelled", "C7_pass", "C8_ifrs")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    if args.fetch:
        if not _identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        raw = fetch()
        if all(r.get("_error") and not r.get("facts") for r in raw["symbols"].values()):
            sys.stdout.write("SEC muette sur tout le panel : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if not RAW.exists():
        sys.stdout.write("gel absent : " + str(RAW) + "\n")
        return 3
    res = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for k in SUMMARY:
        sys.stdout.write(f"{k}: {json.dumps(res[k], ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
