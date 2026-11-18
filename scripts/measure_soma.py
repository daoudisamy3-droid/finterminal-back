"""Phase 0 — R59-0 : le portefeuille de titres de la Fed (SOMA) se sert-il à la requête ?

Protocole : `docs/phase0/soma.md`, poussé avant toute lecture de valeur
(`dc17909`). Lit le résumé hebdomadaire du SOMA et le détail Trésor ligne à
ligne de la dernière date, et tranche la forme de R59-1.

    python -m scripts.measure_soma            # relit le gel
    python -m scripts.measure_soma --freeze   # relit la NY Fed

`--freeze` appelle E1, E2 puis E3 trois fois chacun (latence), garde la
dernière réponse et écrit `docs/phase0/soma-gel.json`. Le calcul ne lit que
le gel. Sortie : `docs/phase0/soma.json`.
Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "soma-gel.json"
OUT = ROOT / "docs" / "phase0" / "soma.json"

BASE = "https://markets.newyorkfed.org/api/soma"
E1 = BASE + "/summary.json"
E2 = BASE + "/asofdates/latest.json"
E3 = BASE + "/tsy/get/asof/{}.json"
TRIALS = 3

POSTES = ["bills", "notesbonds", "frn", "tips", "tipsInflationCompensation", "agencies", "mbs", "cmbs", "total"]
H1 = ["bills", "notesbonds", "frn", "tips", "agencies", "mbs", "cmbs"]
H2 = [*H1, "tipsInflationCompensation"]
# `securityType` de E3 → poste du résumé (§2).
TYPES = {"Bills": "bills", "NotesBonds": "notesbonds", "FRNs": "frn", "TIPS": "tips"}
# Tranches d'échéance en années, bornes hautes incluses (§3, C8).
BUCKETS = [("le_1y", 0.0, 1.0), ("1y_2y", 1.0, 2.0), ("2y_5y", 2.0, 5.0), ("5y_10y", 5.0, 10.0), ("gt_10y", 10.0, None)]

LATENCY_MAX_S = 2.0          # C1
MIN_DATES = 520              # C2
REGULAR_MIN = 0.98           # C3
FRESH_MAX_DAYS = 10          # C4
IDENTITY_TOL = 1e-5          # C5 : 0,001 % du total
IDENTITY_MIN = 0.98          # C5
DETAIL_TOL = 1e-4            # C6 : 0,01 % du poste
NON_NUMERIC_MAX = 0.02       # C7
SIZE_MAX_BYTES = 30_000      # C8
HISTORY_WEEKS = 104          # C8 : deux ans d'historique du total


# --------------------------------------------------------------------- gel
def _get(client: Any, url: str, lat: list[float], st: list[int]) -> Any:
    import httpx

    body: Any = None
    for _ in range(TRIALS):
        t0 = time.perf_counter()
        try:
            r = client.get(url)
        except httpx.HTTPError as exc:
            sys.stdout.write(f"source muette sur {url} : {type(exc).__name__}\n")
            return None
        lat.append(round(time.perf_counter() - t0, 3))
        st.append(r.status_code)
        if r.status_code == 200:
            body = r.json()
            size = len(r.content)
    if body is not None:
        body = {"_bytes": size, "body": body}
    return body


def freeze() -> int:
    import httpx

    latency: dict[str, list[float]] = {"E1": [], "E2": [], "E3": []}
    status: dict[str, list[int]] = {"E1": [], "E2": [], "E3": []}
    with httpx.Client(timeout=60.0, headers={"Accept": "application/json"}) as client:
        e1 = _get(client, E1, latency["E1"], status["E1"])
        e2 = _get(client, E2, latency["E2"], status["E2"])
        if e1 is None or e2 is None:
            sys.stdout.write(f"source muette : {status}\n")
            return 3
        as_of = e2["body"]["soma"]["asOfDates"][0]
        e3 = _get(client, E3.format(as_of), latency["E3"], status["E3"])
        if e3 is None:
            sys.stdout.write(f"source muette sur E3 : {status['E3']}\n")
            return 3
    holdings = [
        {k: h.get(k) for k in ("cusip", "maturityDate", "parValue", "securityType", "inflationCompensation")}
        for h in e3["body"]["soma"]["holdings"]
    ]
    payload = {
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "NY Fed, markets.newyorkfed.org/api/soma/ (summary, asofdates/latest, tsy/get/asof)",
        "latency_s": latency,
        "http_status": status,
        "bytes_raw": {"E1": e1["_bytes"], "E2": e2["_bytes"], "E3": e3["_bytes"]},
        "latest_as_of": as_of,
        "summary": e1["body"]["soma"]["summary"],
        "tsy_holdings": holdings,
    }
    FROZEN.write_text(json.dumps(payload, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel ecrit : {len(payload['summary'])} dates, {len(holdings)} lignes Tresor\n")
    return 0


# ------------------------------------------------------------------ mesure
def _num(v: Any) -> float | None:
    """Valeur servie → float, ou None si vide ou non numérique (jamais 0)."""
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(",", ""))
        except ValueError:
            return None
    return None


def _bucket(as_of: date, maturity: date) -> str:
    years = (maturity - as_of).days / 365.25
    for name, lo, hi in BUCKETS:
        if years > lo and (hi is None or years <= hi):
            return name
    return BUCKETS[0][0]  # échéance le jour même : comptée dans l'année


def _year_ago(dates: list[str], d: str) -> str | None:
    """La dernière date publiée au plus tard 364 jours avant `d`."""
    limit = date.fromisoformat(d).toordinal() - 364
    older = [x for x in dates if date.fromisoformat(x).toordinal() <= limit]
    return older[-1] if older else None


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    read_day = date.fromisoformat(frozen["read_at"][:10])
    rows = sorted(frozen["summary"], key=lambda r: r["asOfDate"])
    dates = [r["asOfDate"] for r in rows]
    by_date = {r["asOfDate"]: {p: _num(r.get(p)) for p in POSTES} for r in rows}
    missing_keys = sorted({p for p in POSTES if any(p not in r for r in rows)})

    # C7 : valeurs non numériques ou vides, par poste.
    nn_by = {p: sum(by_date[d][p] is None for d in dates) for p in POSTES}
    first_numeric = {p: next((d for d in dates if by_date[d][p] is not None), None) for p in POSTES}
    nn_total, values_total = sum(nn_by.values()), len(dates) * len(POSTES)

    # C3 : régularité.
    gaps = [(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(dates, dates[1:])]
    regular = sum(6 <= g <= 8 for g in gaps) / len(gaps) if gaps else None

    # C5 : identité du résumé, deux hypothèses fixées d'avance. Un poste vide
    # n'est PAS compté 0 : la date sort de l'hypothèse et le décompte le dit.
    identity: dict[str, Any] = {}
    for name, parts in {"H1": H1, "H2": H2}.items():
        rel, skipped = [], 0
        for d in dates:
            v = by_date[d]
            if v["total"] is None or any(v[p] is None for p in parts):
                skipped += 1
                continue
            rel.append((v["total"] - sum(v[p] for p in parts)) / v["total"])
        held = sum(abs(x) <= IDENTITY_TOL for x in rel)
        # Le §3 dit « sur ≥ 98 % des dates » : le critère se lit sur TOUTES
        # les dates, une date sautée compte comme non tenue.
        identity[name] = {
            "dates_checked": len(rel),
            "dates_skipped_empty_field": skipped,
            "share_within_tol": round(held / len(dates), 4) if dates else None,
            "share_within_tol_among_checked": round(held / len(rel), 4) if rel else None,
            "max_abs_rel_diff": max((abs(x) for x in rel), default=None),
        }

    # Hors protocole (§5.1) : C5 et C7 tombent sur des postes VIDES. Un vide
    # vaut-il « aucune détention » ? Lu ainsi pour ce contrôle seulement —
    # jamais servi en 0 — H1 tient-il sur toutes les dates ?
    empty_as_none = 0
    for row in rows:
        tot = _num(row.get("total"))
        if tot is None:
            continue
        parts = [0.0 if str(row.get(p, "")).strip() == "" else _num(row.get(p)) for p in H1]
        if any(v is None for v in parts):
            continue
        empty_as_none += abs((tot - sum(parts)) / tot) <= IDENTITY_TOL
    last_empty = {p: max((d for d in dates if by_date[d][p] is None), default=None) for p in POSTES}
    after = [d for d in dates if d > max((x for x in last_empty.values() if x), default="")]
    identity_off_protocol = {
        "H1_empty_read_as_no_holding": {"dates": len(dates), "within_tol": empty_as_none},
        "last_empty_by_field": last_empty,
        "dates_after_last_empty": len(after),
        "first_date_after_last_empty": after[0] if after else None,
        "non_numeric_after_last_empty": sum(by_date[d][p] is None for d in after for p in POSTES),
    }

    # C6 : le détail Trésor de la dernière date contre le résumé du même jour.
    as_of = frozen["latest_as_of"]
    hold = frozen["tsy_holdings"]
    sums: dict[str, float] = {t: 0.0 for t in TYPES}
    hold_nn = 0
    unknown_types = sorted({h["securityType"] for h in hold if h["securityType"] not in TYPES})
    for h in hold:
        v = _num(h["parValue"])
        if v is None:
            hold_nn += 1
            continue
        if h["securityType"] in TYPES:
            sums[h["securityType"]] += v
    detail: dict[str, Any] = {}
    for t, poste in TYPES.items():
        ref = by_date.get(as_of, {}).get(poste)
        detail[t] = {
            "detail_sum": sums[t],
            "summary": ref,
            "rel_diff": ((sums[t] - ref) / ref) if ref else None,
        }
    c6 = (
        as_of in by_date
        and not unknown_types
        and hold_nn == 0
        and all(x["rel_diff"] is not None and abs(x["rel_diff"]) <= DETAIL_TOL for x in detail.values())
    )

    # Profil d'échéances (nominal, Trésor).
    d_as_of = date.fromisoformat(as_of)
    profile = {b[0]: 0.0 for b in BUCKETS}
    for h in hold:
        v = _num(h["parValue"])
        if v is not None:
            profile[_bucket(d_as_of, date.fromisoformat(h["maturityDate"]))] += v
    tsy_par = sum(profile.values())

    # C8 : le bloc type, au format servi.
    last = dates[-1]
    prev = dates[-2] if len(dates) > 1 else None
    ya = _year_ago(dates, last)
    block: dict[str, Any] = {"as_of": last, "unit": "usd", "holdings": {}, "history_total": [], "maturity_profile": {}}
    for p in POSTES:
        v = by_date[last][p]
        pv = by_date[prev][p] if prev else None
        yv = by_date[ya][p] if ya else None
        block["holdings"][p] = {
            "value": v,
            "change_1w": (v - pv) if v is not None and pv is not None else None,
            "change_1y": (v - yv) if v is not None and yv is not None else None,
        }
    block["history_total"] = [[d, by_date[d]["total"]] for d in dates[-HISTORY_WEEKS:]]
    block["maturity_profile"] = {
        "as_of": as_of,
        "buckets": {k: {"par": v, "share": round(v / tsy_par, 4) if tsy_par else None} for k, v in profile.items()},
    }
    block["year_ago_date"] = ya
    size = len(json.dumps(block, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    lat_med = {e: statistics.median(v) for e, v in frozen["latency_s"].items()}
    age = (read_day - date.fromisoformat(last)).days
    totals = [(d, by_date[d]["total"]) for d in dates if by_date[d]["total"] is not None]
    c = {
        "C1_on_request": all(all(s == 200 for s in v) and len(v) == TRIALS for v in frozen["http_status"].values())
        and max(lat_med.values()) <= LATENCY_MAX_S,
        "C2_depth": len(dates) >= MIN_DATES,
        "C3_regular": regular is not None and regular >= REGULAR_MIN,
        "C4_fresh": age <= FRESH_MAX_DAYS,
        "C5_identity": any((v["share_within_tol"] or 0) >= IDENTITY_MIN for v in identity.values()),
        "C6_detail": c6,
        "C7_values": values_total > 0 and nn_total / values_total <= NON_NUMERIC_MAX,
        "C8_size": size <= SIZE_MAX_BYTES,
    }
    gate = all(c[k] for k in ("C1_on_request", "C2_depth", "C3_regular", "C4_fresh", "C7_values", "C8_size"))
    if gate:
        decision = "R59-1_on_request_route"
    elif not (c["C2_depth"] and c["C4_fresh"] and c["C7_values"]):
        decision = "R59_blocked_on_source"
    elif not c["C1_on_request"]:
        decision = "R59-1_rebuilt_dataset_with_cron"
    else:
        decision = "undecided_see_criteria"
    weekdays: dict[str, int] = {}
    for d in dates:
        k = date.fromisoformat(d).strftime("%A")
        weekdays[k] = weekdays.get(k, 0) + 1
    return {
        "read_at": frozen["read_at"],
        "latest_as_of": as_of,
        "summary_dates": len(dates),
        "first_date": dates[0],
        "last_date": last,
        "missing_keys": missing_keys,
        "latency_median_s": lat_med,
        "bytes_raw": frozen["bytes_raw"],
        "regular_share": round(regular, 4) if regular is not None else None,
        "gaps_outside_6_8": sorted({g for g in gaps if not 6 <= g <= 8}),
        "freshness_days": age,
        "non_numeric": {"count": nn_total, "values": values_total, "by_field": nn_by, "first_numeric": first_numeric},
        "identity_summary": identity,
        "identity_retained": max(identity, key=lambda n: identity[n]["share_within_tol"] or 0) if c["C5_identity"] else None,
        "identity_off_protocol": identity_off_protocol,
        "detail_vs_summary": detail,
        "detail_rows": len(hold),
        "detail_non_numeric": hold_nn,
        "detail_unknown_types": unknown_types,
        "maturity_profile": block["maturity_profile"],
        "block_bytes_compact": size,
        "descriptive": {
            "weekdays": weekdays,
            "total_last": totals[-1] if totals else None,
            "total_max": max(totals, key=lambda x: x[1]) if totals else None,
            "total_min": min(totals, key=lambda x: x[1]) if totals else None,
            "year_ago_date": ya,
            "holdings_last": block["holdings"],
        },
        "criteria": c,
        "decision": decision,
    }


def main(argv: list[str]) -> int:
    if "--freeze" in argv:
        code = freeze()
        if code:
            return code
    if not FROZEN.exists():
        sys.stdout.write("gel absent : lancer avec --freeze\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
