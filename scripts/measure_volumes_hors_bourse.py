"""Phase 0 de R41-0 — volumes échangés hors bourse (FINRA `otcMarket/weeklySummary`).

Protocole : `docs/phase0/volumes-hors-bourse.md` (commité avant ce script). Deux temps :

    python -m scripts.measure_volumes_hors_bourse --fetch   # réseau FINRA, fige
    python -m scripts.measure_volumes_hors_bourse           # relit le figé

`--fetch` sort en 3 sans rien écrire si une lecture du panel ne répond pas en
200 (ou 204) : un refus réseau ne doit jamais se lire « aucun volume hors
bourse ». Sans gel, la mesure sort en 3 aussi. Le dénominateur Yahoo est figé
par le MCP (`volumes-hors-bourse-yahoo.json`).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
YAHOO = DOCS / "volumes-hors-bourse-yahoo.json"
FROZEN = DOCS / "volumes-hors-bourse-brut.json"
OUT = DOCS / "volumes-hors-bourse.json"

#: Protocole §1.
PANEL = [
    "EOG", "TMDX", "TTAN", "RIO", "NVO", "CRWD", "VOXR", "NAVN",
    "RS", "MPWR", "KEX", "ARDX", "AAPL", "XOM",
]
UNKNOWN = "ZZQXJWV"
URL = "https://api.finra.org/data/group/otcMarket/name/weeklySummary"
WINDOW = ("2026-05-04", "2026-11-17")
LIMIT = 5000
PAUSE_S = 0.5
#: Protocole §3.
C2_MIN = 12
C3_TOL = 0.005
C3_MIN_SHARE = 0.95
C5_MAX_T1 = 21
C5_MAX_OTHER = 35
C7_MAX_MEDIAN_S = 2.0
C7_MAX_TOTALS_BYTES = 20_000

TOTALS = ("ATS_W_SMBL", "OTC_W_SMBL")


def _compact(body: Any) -> int:
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _d(s: str) -> date:
    return date.fromisoformat(s)


# ------------------------------------------------------------------ mesure


def by_week(read: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """`weekStartDate` -> {'ATS': ligne, 'OTC': ligne, 'ATS_FIRMS': [somme, n], 'OTC_FIRMS': [somme, n]}."""
    out: dict[str, dict[str, Any]] = {}
    for r in read["totals"]:
        w = out.setdefault(r["weekStartDate"], {"ATS": None, "OTC": None, "ATS_FIRMS": None, "OTC_FIRMS": None})
        w[r["summaryTypeCode"].split("_", 1)[0]] = r
    for wk, kinds in read["firm_sums"].items():
        w = out.setdefault(wk, {"ATS": None, "OTC": None, "ATS_FIRMS": None, "OTC_FIRMS": None})
        for kind, acc in kinds.items():
            w[f"{kind}_FIRMS"] = acc
    return out


#: Champs gardés d'une ligne totale ; le détail par participant se réduit à sa
#: somme et à son compte par semaine (C3) — le gel entier pesait 9 Mo.
KEPT = (
    "weekStartDate", "summaryTypeCode", "tierIdentifier", "tierDescription",
    "totalWeeklyShareQuantity", "totalWeeklyTradeCount", "totalNotionalSum",
    "initialPublishedDate", "lastUpdateDate", "lastReportedDate",
)


def slim(read: dict[str, Any]) -> dict[str, Any]:
    """Lecture brute -> lignes totales entières + sommes par participant, taille brute notée."""
    rows = read["body"] or []
    firms: dict[str, dict[str, list[float]]] = {}
    for r in rows:
        code = r["summaryTypeCode"]
        if code.endswith("_FIRM"):
            kind = code.split("_", 1)[0]
            acc = firms.setdefault(r["weekStartDate"], {}).setdefault(kind, [0.0, 0])
            acc[0] += r["totalWeeklyShareQuantity"]
            acc[1] += 1
    return {
        "status": read["status"], "elapsed_s": read["elapsed_s"], "record_total": read["record_total"],
        "raw_rows": len(rows), "raw_bytes": _compact(rows),
        # C7 porte sur les lignes totales ENTIÈRES, telles que FINRA les rend.
        "totals_bytes": _compact([r for r in rows if r["summaryTypeCode"] in TOTALS]),
        "totals": [{k: r.get(k) for k in KEPT} for r in rows if r["summaryTypeCode"] in TOTALS],
        "firm_sums": firms,
    }


def measure(frozen: dict[str, Any], yahoo: dict[str, dict[str, int]]) -> dict[str, Any]:
    reads = frozen["reads"]
    per: dict[str, Any] = {}
    additive: list[bool] = []
    coherent: list[bool] = []
    revised = total_lines = 0
    otc_firm_ratio: list[float] = []
    latest_week_panel = max(
        (r["weekStartDate"] for s in PANEL for r in reads[s]["totals"] if r["summaryTypeCode"] == "ATS_W_SMBL"),
        default=None,
    )
    for s in PANEL:
        weeks = by_week(reads[s])
        ats_share: list[float] = []
        otc_share: list[float] = []
        n_firms: list[int] = []
        for wk, w in sorted(weeks.items()):
            ats, otc = w["ATS"], w["OTC"]
            if ats is not None and w["ATS_FIRMS"]:
                firm_sum, n = w["ATS_FIRMS"]
                tot = ats["totalWeeklyShareQuantity"]
                additive.append(tot > 0 and abs(firm_sum - tot) / tot <= C3_TOL)
                n_firms.append(n)
            if otc is not None and w["OTC_FIRMS"] and otc["totalWeeklyShareQuantity"]:
                otc_firm_ratio.append(w["OTC_FIRMS"][0] / otc["totalWeeklyShareQuantity"])
            for line in (ats, otc):
                if line is not None:
                    total_lines += 1
                    revised += line["lastUpdateDate"] > line["initialPublishedDate"]
            cons = yahoo.get(s, {}).get(wk)
            if cons and (ats is not None or otc is not None):
                num = (ats["totalWeeklyShareQuantity"] if ats else 0) + (otc["totalWeeklyShareQuantity"] if otc else 0)
                coherent.append(num <= cons)
                if ats:
                    ats_share.append(ats["totalWeeklyShareQuantity"] / cons)
                if otc:
                    otc_share.append(otc["totalWeeklyShareQuantity"] / cons)
        ats_weeks = [wk for wk, w in weeks.items() if w["ATS"] is not None]
        last = max(ats_weeks) if ats_weeks else None
        last_line = weeks[last]["ATS"] if last else None
        lag = (_d(last_line["initialPublishedDate"]) - (_d(last) + timedelta(days=4))).days if last_line else None
        tier = last_line["tierIdentifier"] if last_line else None
        per[s] = {
            "status": reads[s]["status"],
            "elapsed_s": reads[s]["elapsed_s"],
            "record_total": reads[s]["record_total"],
            "rows": reads[s]["raw_rows"],
            "weeks": len(weeks),
            "ats_weeks": len(ats_weeks),
            "latest_ats_week": last,
            "tier": tier,
            "tier_description": last_line["tierDescription"] if last_line else None,
            "publication_lag_days": lag,
            "lag_ok": lag is not None and lag <= (C5_MAX_T1 if tier == "T1" else C5_MAX_OTHER),
            "ats_share_median": round(statistics.median(ats_share), 4) if ats_share else None,
            "otc_share_median": round(statistics.median(otc_share), 4) if otc_share else None,
            "ats_firms_median": statistics.median(n_firms) if n_firms else None,
            "raw_bytes": reads[s]["raw_bytes"],
            "totals_bytes": reads[s]["totals_bytes"],
        }

    covered = [s for s in PANEL if per[s]["latest_ats_week"] == latest_week_panel]
    # Relevé hors critère (§5) : la dernière semaine publiée dépend du PALIER, que
    # C2 tel qu'écrit ne distingue pas. Couverture rapportée à son propre palier.
    tier_latest: dict[str, str] = {}
    for s in PANEL:
        t, wk = per[s]["tier"], per[s]["latest_ats_week"]
        if t and wk and wk > tier_latest.get(t, ""):
            tier_latest[t] = wk
    covered_own_tier = [s for s in PANEL if per[s]["tier"] and per[s]["latest_ats_week"] == tier_latest[per[s]["tier"]]]
    lat = statistics.median(per[s]["elapsed_s"] for s in PANEL)
    max_totals = max(per[s]["totals_bytes"] for s in PANEL)
    c3_share = round(sum(additive) / len(additive), 4) if additive else None
    unknown = frozen["unknown"]
    ats_all = [per[s]["ats_share_median"] for s in PANEL if per[s]["ats_share_median"] is not None]
    otc_all = [per[s]["otc_share_median"] for s in PANEL if per[s]["otc_share_median"] is not None]
    return {
        "per_symbol": per,
        "C1": all(per[s]["status"] in (200, 204) for s in PANEL)
        and all((per[s]["record_total"] or 0) <= LIMIT for s in PANEL),
        "latest_week_panel": latest_week_panel,
        "covered_latest": len(covered), "not_covered_latest": [s for s in PANEL if s not in covered],
        "C2": len(covered) >= C2_MIN,
        "latest_week_by_tier": tier_latest, "covered_latest_own_tier": len(covered_own_tier),
        "additive_weeks": len(additive), "C3_share": c3_share,
        "C3": c3_share is not None and c3_share >= C3_MIN_SHARE,
        "coherent_weeks": len(coherent), "incoherent_weeks": len(coherent) - sum(coherent),
        "C4": bool(coherent) and all(coherent),
        "C5": all(per[s]["lag_ok"] for s in PANEL if per[s]["latest_ats_week"]),
        "lags": sorted({per[s]["publication_lag_days"] for s in PANEL if per[s]["publication_lag_days"] is not None}),
        "revised_lines": revised, "total_lines": total_lines,
        "C6_share": round(revised / total_lines, 4) if total_lines else None,
        "latency_median_s": round(lat, 3),
        "max_raw_bytes": max(per[s]["raw_bytes"] for s in PANEL),
        "max_totals_bytes": max_totals,
        "C7": lat <= C7_MAX_MEDIAN_S and max_totals <= C7_MAX_TOTALS_BYTES,
        "unknown": {"status": unknown["status"], "body": unknown["body"]},
        "C8_distinguishable": unknown["status"] not in (200, 204) or bool(unknown["body"]),
        "panel_ats_share_median": round(statistics.median(ats_all), 4) if ats_all else None,
        "panel_otc_share_median": round(statistics.median(otc_all), 4) if otc_all else None,
        "otc_firms_over_total": (
            [round(min(otc_firm_ratio), 4), round(statistics.median(otc_firm_ratio), 4), round(max(otc_firm_ratio), 4)]
            if otc_firm_ratio else None
        ),
    }


# ------------------------------------------------------------------ réseau


def _post(client: Any, symbol: str) -> dict[str, Any]:
    payload = {
        "limit": LIMIT,
        "compareFilters": [{"compareType": "EQUAL", "fieldName": "issueSymbolIdentifier", "fieldValue": symbol}],
        "dateRangeFilters": [{"fieldName": "weekStartDate", "startDate": WINDOW[0], "endDate": WINDOW[1]}],
    }
    start = time.perf_counter()
    resp = client.post(URL, json=payload, headers={"Accept": "application/json"})
    elapsed = round(time.perf_counter() - start, 3)
    body: Any = None
    if resp.content:
        try:
            body = resp.json()
        except ValueError:
            body = resp.text[:500]
    total = resp.headers.get("record-total")
    return {"status": resp.status_code, "elapsed_s": elapsed,
            "record_total": int(total) if total and total.isdigit() else None, "body": body}


def fetch() -> tuple[int, dict[str, Any] | None]:
    import httpx

    reads: dict[str, Any] = {}
    try:
        with httpx.Client(timeout=40.0) as client:
            for s in PANEL:
                r = _post(client, s)
                if r["status"] not in (200, 204):
                    sys.stdout.write(f"FINRA en {r['status']} sur {s} : rien n'est ecrit\n")
                    return 3, None
                reads[s] = slim(r)
                time.sleep(PAUSE_S)
            unknown = _post(client, UNKNOWN)
    except Exception as exc:  # noqa: BLE001 — tout échec réseau sort en 3, nommé
        sys.stdout.write(f"FINRA injoignable : {type(exc).__name__}\n")
        return 3, None
    read_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return 0, {"read_at": read_at, "url": URL, "window": WINDOW, "panel": PANEL,
               "reads": reads, "unknown": unknown}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit FINRA et fige")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        code, frozen = fetch()
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("pas de gel : lancer --fetch depuis le poste\n")
        return 3
    if not YAHOO.exists():
        sys.stdout.write("pas de denominateur Yahoo fige\n")
        return 3
    yahoo = json.loads(YAHOO.read_text(encoding="utf-8"))["weekly_volume"]
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")), yahoo)
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(" | ".join(f"{c} {result[c]}" for c in ("C1", "C2", "C3", "C4", "C5", "C7")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
