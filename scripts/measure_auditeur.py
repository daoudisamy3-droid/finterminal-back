"""Phase 0 de R12 — l'auditeur et l'attestation du contrôle interne.

Protocole : `docs/phase0/auditeur.md` (commité avant toute lecture d'un dépôt).
Deux temps :

    python -m scripts.measure_auditeur --fetch      # réseau SEC, fige
    python -m scripts.measure_auditeur [--json <f>]  # relit le figé

`--fetch` exige `SEC_EDGAR_USER_AGENT` (politique SEC) et sort en 3 sans rien
écrire si la variable manque ou si le premier rapport ne se lit pas : un refus
réseau ne doit jamais se lire « aucun auditeur ». La mesure, elle, ne touche ni
réseau ni base et se rejoue au bit près sur le fichier figé.

La sonde ne passe PAS par `AuditorInfo` d'edgartools : il change trois absences
en valeurs (attestation non déposée → `False`, identifiant → `0`, lieu → `""`)
et ne garde que le premier fait (protocole §0). Elle lit les faits tels que
déposés, puis rejoue ce qu'`AuditorInfo` en aurait fait (A2).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "auditeur-brut.json"
OUT = DOCS / "auditeur.json"

#: Protocole §1 — CIK de la table (R7-0) et CIK déclarant (`cik-cinq-familles.md`).
TABLE_CIK = {
    "RIO": 863064, "EOG": 821189, "TMDX": 1756262, "TTAN": 1638826, "RS": 861884,
    "MPWR": 1280452, "KEX": 56047, "ARDX": 1437402,
    "XOM": 2115436, "CLBK": 2115119, "DMRC": 2119322,
}
DECLARING_CIK = {"XOM": 34088, "CLBK": 1723596, "DMRC": 1438231}
PANEL = tuple(TABLE_CIK)
ANNUAL_FORMS = ("10-K", "20-F", "40-F")
REPORTS_PER_CIK = 3
FILED_BY = "2026-11-16"
#: Protocole §0 — les quatre éléments `dei` d'`AuditorInfo`.
NAME, LOCATION, FIRM_ID, ICFR = (
    "AuditorName", "AuditorLocation", "AuditorFirmId", "IcfrAuditorAttestationFlag")
ELEMENTS = (NAME, LOCATION, FIRM_ID, ICFR)
#: Protocole §4.
C1_REQUIRED = (NAME, FIRM_ID, ICFR)
C1_MIN_COVERED = 10
C5_MEDIAN_S = 10.0
#: `app.services.edgar.OWNERSHIP_HARD_TIMEOUT_SECONDS`, recopié pour ne pas
#: charger l'application (et son `.env`) en relecture ; un test les compare.
C5_MAX_S = 18.0


def served_bytes(obj: Any) -> int:
    """Octets au format servi : JSON compact, UTF-8."""
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]


def _local(element_id: str) -> str:
    """`dei:AuditorName` ou `dei_AuditorName` → `AuditorName` ; sinon ``""``."""
    for sep in (":", "_"):
        prefix, _, local = element_id.partition(sep)
        if prefix == "dei" and local:
            return local
    return ""


def ciks_of(symbol: str) -> list[dict[str, Any]]:
    """Les CIK lus pour un émetteur (protocole §1) : la table, puis le déclarant."""
    out = [{"cik": TABLE_CIK[symbol], "role": "table"}]
    if symbol in DECLARING_CIK:
        out.append({"cik": DECLARING_CIK[symbol], "role": "declaring"})
    return out


# ------------------------------------------------------------------ lecture


def select_reports(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Les trois annuels d'origine les plus récents, et le compte des `/A`."""
    rows = [r for r in rows if r["filing_date"] <= FILED_BY]
    originals = sorted((r for r in rows if r["form"] in ANNUAL_FORMS),
                       key=lambda r: r["filing_date"], reverse=True)
    amended = sum(r["form"].endswith("/A") and r["form"][:-2] in ANNUAL_FORMS for r in rows)
    return originals[:REPORTS_PER_CIK], amended


def read_facts(filing: Any) -> dict[str, Any]:
    """Les faits des quatre éléments, tels que déposés (protocole §2)."""
    start = time.monotonic()
    xbrl = filing.xbrl()
    seconds = round(time.monotonic() - start, 2)
    if xbrl is None:
        return {"xbrl": None, "seconds": seconds}
    periods = xbrl.context_period_map
    facts = []
    for f in xbrl.parser.facts.values():
        local = _local(f.element_id)
        if local in ELEMENTS:
            facts.append({"element": local, "value": f.value, "context": f.context_ref,
                          "period": periods.get(f.context_ref)})
    return {"xbrl": True, "seconds": seconds, "facts": facts}


def _list_filings(cik: int) -> list[dict[str, Any]]:
    from edgar import Company

    filings = Company(cik).get_filings(form=[*ANNUAL_FORMS, *(f + "/A" for f in ANNUAL_FORMS)])
    rows = []
    for i in range(len(filings)):
        f = filings[i]
        rows.append({"form": f.form, "filing_date": str(f.filing_date),
                     "accession": f.accession_no, "period": str(getattr(f, "period_of_report", None)),
                     "_filing": f})
    return rows


def fetch(agent: str) -> tuple[int, dict[str, Any] | None]:
    from edgar import set_identity

    set_identity(agent)
    # Contrôle : la liste d'EOG et son dernier 10-K doivent se lire. Sans lui,
    # un refus de la SEC se figerait en « rapports en erreur » au lieu d'un
    # refus franc.
    try:
        rows, _ = select_reports(_list_filings(TABLE_CIK["EOG"]))
        read_facts(rows[0]["_filing"])
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write(f"controle SEC en echec : {_error(exc)}\n")
        return 3, None
    issuers = {}
    for s in PANEL:
        per_cik = []
        for c in ciks_of(s):
            rec: dict[str, Any] = dict(c)
            try:
                reports, amended = select_reports(_list_filings(c["cik"]))
            except Exception as exc:  # noqa: BLE001 — nommée dans le figé
                rec["error"] = _error(exc)
                per_cik.append(rec)
                continue
            rec["amended_not_read"] = amended
            rec["reports"] = []
            for r in reports:
                out = {k: r[k] for k in ("form", "filing_date", "accession", "period")}
                try:
                    out.update(read_facts(r["_filing"]))
                except Exception as exc:  # noqa: BLE001
                    out["error"] = _error(exc)
                rec["reports"].append(out)
                sys.stdout.write(f"{s} {c['cik']} {r['form']} {r['filing_date']}\n")
            per_cik.append(rec)
        issuers[s] = per_cik
    from importlib.metadata import version

    return 0, {"edgartools": version("edgartools"), "filed_by": FILED_BY, "issuers": issuers}


# ------------------------------------------------------------------- mesure


def values(report: dict[str, Any], element: str) -> list[str]:
    """Valeurs distinctes non vides d'un élément, dans l'ordre de dépôt."""
    out: list[str] = []
    for f in report.get("facts") or []:
        v = (f["value"] or "").strip()
        if f["element"] == element and v and v not in out:
            out.append(v)
    return out


def auditor_info_replay(report: dict[str, Any]) -> dict[str, Any] | None:
    """Ce qu'`extract_auditor_info` (5.49.0) aurait rendu : premier fait, défauts."""
    first = {}
    for f in report.get("facts") or []:
        first.setdefault(f["element"], f["value"])
    name = first.get(NAME)
    if not name:
        return None
    try:
        firm_id = int(first[FIRM_ID]) if first.get(FIRM_ID) else 0
    except (ValueError, TypeError):
        firm_id = 0
    icfr = first.get(ICFR)
    return {"name": name, "location": first.get(LOCATION) or "", "firm_id": firm_id,
            "icfr_attestation": icfr.lower() == "true" if icfr else False}


def fabricated(report: dict[str, Any]) -> list[str]:
    """A2 — les champs qu'`AuditorInfo` aurait remplis sans fait déposé."""
    info = auditor_info_replay(report)
    if info is None:
        return []
    out = []
    if not values(report, ICFR):
        out.append("icfr_attestation=False")
    fid = values(report, FIRM_ID)
    if not fid or not fid[0].isdigit():
        out.append("firm_id=0")
    if not values(report, LOCATION):
        out.append('location=""')
    return out


def _readable(rec: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in rec.get("reports") or [] if r.get("xbrl") and "error" not in r]


def source_cik(per_cik: list[dict[str, Any]]) -> dict[str, Any] | None:
    """C3 — le CIK lu : celui de la table s'il porte un annuel, sinon le déclarant."""
    for rec in per_cik:
        if rec.get("reports"):
            return rec
    return None


def measure_issuer(per_cik: list[dict[str, Any]]) -> dict[str, Any]:
    src = source_cik(per_cik)
    out: dict[str, Any] = {
        "ciks": [{"cik": r["cik"], "role": r["role"], "annual_reports": len(r.get("reports") or []),
                  "amended_not_read": r.get("amended_not_read"), "error": r.get("error")}
                 for r in per_cik],
        "cik_read": None if src is None else {"cik": src["cik"], "role": src["role"]},
    }
    if src is None:
        out["latest"] = None
        return out
    reports = src["reports"]
    readable = _readable(src)
    out["reports"] = [{
        "form": r["form"], "filing_date": r["filing_date"], "accession": r["accession"],
        "status": "error" if "error" in r else ("no_xbrl" if not r.get("xbrl") else "read"),
        "error": r.get("error"), "seconds": r.get("seconds"),
        "present": {e: bool(values(r, e)) for e in ELEMENTS} if r in readable else None,
        "values": {e: values(r, e) for e in ELEMENTS} if r in readable else None,
        "fabricated_by_auditor_info": fabricated(r) if r in readable else None,
        "block_bytes": served_bytes({e: values(r, e) for e in ELEMENTS}) if r in readable else None,
    } for r in reports]
    latest = out["reports"][0]
    out["latest"] = latest
    names = [tuple(values(r, NAME)) for r in readable]
    firms = [tuple(values(r, FIRM_ID)) for r in readable]
    locs = [tuple(values(r, LOCATION)) for r in readable]
    out["stability"] = {
        "name_changes": len(set(names)) > 1,
        "firm_id_changes": len(set(firms)) > 1,
        "location_changes": len(set(locs)) > 1,
        "same_firm_spelling_varies": len(set(firms)) == 1 and len(set(names)) > 1,
    }
    out["plural"] = [{"filing_date": r["filing_date"], "elements": [e for e in ELEMENTS
                                                                   if len(values(r, e)) > 1]}
                     for r in readable if any(len(values(r, e)) > 1 for e in ELEMENTS)]
    return out


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    per = {s: measure_issuer(frozen["issuers"][s]) for s in PANEL}
    latest = {s: per[s]["latest"] for s in PANEL}
    covered = {e: [s for s in PANEL if latest[s] and (latest[s]["present"] or {}).get(e)]
               for e in ELEMENTS}
    all_reports = [r for s in PANEL for r in per[s].get("reports") or []]
    secs = [r["seconds"] for r in all_reports if r.get("seconds") is not None]
    fabricated_reports = [{"symbol": s, "filing_date": r["filing_date"],
                           "fields": r["fabricated_by_auditor_info"]}
                          for s in PANEL for r in per[s].get("reports") or []
                          if r.get("fabricated_by_auditor_info")]
    seconds = ({"n": len(secs), "median": statistics.median(secs), "max": max(secs)}
               if secs else None)
    return {
        "edgartools": frozen.get("edgartools"),
        "filed_by": frozen.get("filed_by"),
        "issuers": per,
        "panel": {
            "latest_covered": {e: len(covered[e]) for e in ELEMENTS},
            "latest_missing": {e: [s for s in PANEL if s not in covered[e]] for e in ELEMENTS},
            "reports_read": sum(r["status"] == "read" for r in all_reports),
            "reports_error": sum(r["status"] == "error" for r in all_reports),
            "reports_no_xbrl": sum(r["status"] == "no_xbrl" for r in all_reports),
            "fabricated": fabricated_reports,
            "seconds": seconds,
            "block_bytes_max": max((r["block_bytes"] for r in all_reports
                                    if r.get("block_bytes") is not None), default=None),
        },
        "verdict": {
            "C1_passes": all(len(covered[e]) >= C1_MIN_COVERED for e in C1_REQUIRED),
            "C2_auditor_info_fabricates": bool(fabricated_reports),
            "C3_declaring_cik_used": [s for s in PANEL
                                      if (per[s]["cik_read"] or {}).get("role") == "declaring"],
            "C4_list_needed": [s for s in PANEL if per[s].get("plural")],
            "C5_synchronous": (seconds is not None and seconds["median"] <= C5_MEDIAN_S
                               and seconds["max"] <= C5_MAX_S),
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        from dotenv import load_dotenv

        load_dotenv()
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        code, frozen = fetch(agent)
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        sys.stdout.write(f"fige : {len(frozen['issuers'])} emetteurs\n")
    if not FROZEN.exists():
        sys.stdout.write("aucun fichier fige : lancer d'abord --fetch\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v, p = result["verdict"], result["panel"]
    sys.stdout.write(
        f"C1 {v['C1_passes']} {p['latest_covered']} | C2 {v['C2_auditor_info_fabricates']} | "
        f"C3 {v['C3_declaring_cik_used']} | C4 {v['C4_list_needed']} | C5 {v['C5_synchronous']} "
        f"{p['seconds']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
