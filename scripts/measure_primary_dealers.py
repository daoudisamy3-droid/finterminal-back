"""Phase 0 — R55-0 : les positions des primary dealers se servent-elles à la requête ?

Protocole : `docs/phase0/primary-dealers.md`, poussé avant toute lecture de
valeur (`cff327f`). Lit les positions nettes hebdomadaires de la NY Fed
(formulaire FR 2004, rupture `SBN2024`) et tranche la forme de R55-1.

    python -m scripts.measure_primary_dealers            # relit le gel
    python -m scripts.measure_primary_dealers --freeze   # relit la NY Fed

`--freeze` appelle `/api/pd/get/{keyid}.json` trois fois par identifiant
(latence), garde la dernière réponse et écrit
`docs/phase0/primary-dealers-gel.json`. Le calcul ne lit que le gel.
Sortie : `docs/phase0/primary-dealers.json`.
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
FROZEN = ROOT / "docs" / "phase0" / "primary-dealers-gel.json"
OUT = ROOT / "docs" / "phase0" / "primary-dealers.json"

BASE = "https://markets.newyorkfed.org/api/pd/get/{}.json"
SERIES_BREAK = "SBN2024"
BREAK_START = "2024-07-03"
TOTAL = "PDPOSGST-TOT"
BILLS = "PDPOSGS-B"
COUPONS = [
    "PDPOSGSC-L2", "PDPOSGSC-G2L3", "PDPOSGSC-G3L6", "PDPOSGSC-G6L7",
    "PDPOSGSC-G7L11", "PDPOSGSC-G11L21", "PDPOSGSC-G21",
]
FRN = "PDPOSGS-BFRN"
TIPS = ["PDPOSTIPS-L2", "PDPOSTIPS-G2", "PDPOSTIPS-G6L11", "PDPOSTIPS-G11"]
OTHER_TOTALS = ["PDPOSFGS-TOT", "PDPOSMBS-TOT", "PDPOSCS-TOT", "PDPOSSMGO-TOT", "PDPOSABS-TOT"]
KEYIDS = [TOTAL, BILLS, *COUPONS, FRN, *TIPS, *OTHER_TOTALS]
TRIALS = 3

LATENCY_MAX_S = 2.0          # C1
MIN_OBS = 100                # C2
REGULAR_MIN = 0.98           # C3
FRESH_MAX_DAYS = 14          # C4
IDENTITY_TOL_M = 2.0         # C5
IDENTITY_MIN = 0.98          # C5
NON_NUMERIC_MAX = 0.02       # C6
SIZE_MAX_BYTES = 30_000      # C7


# --------------------------------------------------------------------- gel
def freeze() -> int:
    import httpx

    series: dict[str, dict[str, Any]] = {}
    latency: dict[str, list[float]] = {}
    status: dict[str, list[int]] = {}
    with httpx.Client(timeout=30.0, headers={"Accept": "application/json"}) as client:
        for k in KEYIDS:
            latency[k], status[k] = [], []
            body: Any = None
            for _ in range(TRIALS):
                t0 = time.perf_counter()
                try:
                    r = client.get(BASE.format(k))
                except httpx.HTTPError as exc:
                    sys.stdout.write(f"source muette sur {k} : {type(exc).__name__}\n")
                    return 3
                latency[k].append(round(time.perf_counter() - t0, 3))
                status[k].append(r.status_code)
                if r.status_code == 200:
                    body = r.json()
            if body is None:
                sys.stdout.write(f"source muette sur {k} : {status[k]}\n")
                return 3
            series[k] = compact(body["pd"]["timeseries"])
    payload = {
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "NY Fed, markets.newyorkfed.org/api/pd/get/{keyid}.json (FR 2004)",
        "latency_s": latency,
        "http_status": status,
        "series": series,
    }
    FROZEN.write_text(json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel ecrit : {len(series)} series\n")
    return 0


# ------------------------------------------------------------------ mesure
def _num(v: Any) -> float | None:
    """Valeur servie → float, ou None si elle n'est pas un nombre (jamais 0)."""
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(",", ""))
        except ValueError:
            return None
    return None


def compact(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Réponse brute → la rupture retenue seule, valeur telle que servie.

    La NY Fed rend sous le même identifiant les semaines antérieures à la
    rupture (depuis 2013-04-03 pour le total Trésor : 1,2 Mo de gel pour
    19 séries). Elles sont comptées, pas gardées : le §2 ne raboute pas.
    """
    kept = {r["asofdate"]: r.get("value") for r in rows if r.get("asofdate", "") >= BREAK_START}
    before = sorted(r["asofdate"] for r in rows if r.get("asofdate") and r["asofdate"] < BREAK_START)
    return {
        "outside_break": len(before),
        "first_outside_break": before[0] if before else None,
        "rows": dict(sorted(kept.items())),
    }


def _levels(s: dict[str, Any]) -> tuple[dict[str, float | None], int]:
    """Observations de la rupture retenue, par date ; et le nombre hors rupture."""
    return {d: _num(v) for d, v in s["rows"].items()}, s["outside_break"]


def _percentile(values: list[float], x: float) -> float:
    return round(100.0 * sum(v <= x for v in values) / len(values), 1)


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    read_day = date.fromisoformat(frozen["read_at"][:10])
    levels: dict[str, dict[str, float | None]] = {}
    outside: dict[str, int] = {}
    for k in KEYIDS:
        levels[k], outside[k] = _levels(frozen["series"][k])

    per: dict[str, Any] = {}
    obs_total = non_numeric = 0
    for k in KEYIDS:
        dates = list(levels[k])
        gaps = [(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(dates, dates[1:])]
        nn = sum(v is None for v in levels[k].values())
        obs_total += len(dates)
        non_numeric += nn
        per[k] = {
            "observations": len(dates),
            "outside_break": outside[k],
            "first_outside_break": frozen["series"][k]["first_outside_break"],
            "first": dates[0] if dates else None,
            "last": dates[-1] if dates else None,
            "regular_share": round(sum(g == 7 for g in gaps) / len(gaps), 4) if gaps else None,
            "gaps_not_7": sorted({g for g in gaps if g != 7}),
            "non_numeric": nn,
            "latency_median_s": statistics.median(frozen["latency_s"][k]),
            "http_status": frozen["http_status"][k],
        }

    # C5 : identité du Trésor, deux hypothèses fixées d'avance.
    common = sorted(set(levels[TOTAL]).intersection(*(levels[k] for k in [BILLS, *COUPONS, FRN])))
    hyp = {"Ha_bills_coupons": [BILLS, *COUPONS], "Hb_bills_coupons_frn": [BILLS, *COUPONS, FRN]}
    identity: dict[str, Any] = {}
    for name, parts in hyp.items():
        diffs = []
        for d in common:
            vals = [levels[k][d] for k in parts]
            tot = levels[TOTAL][d]
            if tot is None or any(v is None for v in vals):
                continue
            diffs.append(tot - sum(vals))
        held = sum(abs(x) <= IDENTITY_TOL_M for x in diffs)
        identity[name] = {
            "weeks": len(diffs),
            "share_within_tol": round(held / len(diffs), 4) if diffs else None,
            "max_abs_diff_m": round(max((abs(x) for x in diffs), default=0.0), 3),
            "median_diff_m": round(statistics.median(diffs), 3) if diffs else None,
        }

    # Hors protocole (§5) : Ha et Hb tombent ; le libellé « hors TIPS » du
    # total est-il faux ? Descriptif, n'entre dans aucun critère.
    hc = [BILLS, *COUPONS, FRN, *TIPS]
    hc_diffs = [
        levels[TOTAL][d] - sum(levels[k][d] for k in hc)
        for d in common
        if levels[TOTAL][d] is not None and all(levels[k].get(d) is not None for k in hc)
    ]
    identity_off_protocol = {
        "Hc_bills_coupons_frn_tips": {
            "weeks": len(hc_diffs),
            "exact_weeks": sum(x == 0 for x in hc_diffs),
            "max_abs_diff_m": max((abs(x) for x in hc_diffs), default=None),
        }
    }

    # C7 : le bloc type, au format servi.
    block: dict[str, Any] = {"as_of": None, "series": {}, "history": {}}
    for k in KEYIDS:
        pts = [(d, v) for d, v in levels[k].items() if v is not None]
        if not pts:
            continue
        d_last, v_last = pts[-1]
        prev = levels[k].get(pts[-2][0]) if len(pts) > 1 else None
        block["as_of"] = max(block["as_of"] or d_last, d_last)
        block["series"][k] = {
            "net_musd": v_last,
            "change_1w_musd": (v_last - prev) if prev is not None else None,
            "percentile_in_break": _percentile([v for _, v in pts], v_last),
        }
    block["history"][TOTAL] = [[d, v] for d, v in levels[TOTAL].items()]
    block["window"] = {"series_break": SERIES_BREAK, "from": BREAK_START}
    size = len(json.dumps(block, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    lat_med = max(p["latency_median_s"] for p in per.values())
    last_dates = [p["last"] for p in per.values() if p["last"]]
    age = (read_day - date.fromisoformat(min(last_dates))).days if last_dates else None
    tot_vals = [(d, v) for d, v in levels[TOTAL].items() if v is not None]
    best_identity = max(
        (n for n in identity if identity[n]["share_within_tol"] is not None),
        key=lambda n: identity[n]["share_within_tol"],
        default=None,
    )
    c = {
        "C1_on_request": all(all(s == 200 for s in p["http_status"]) for p in per.values()) and lat_med <= LATENCY_MAX_S,
        "C2_depth": min(p["observations"] for p in per.values()) >= MIN_OBS,
        "C3_regular": min(p["regular_share"] or 0 for p in per.values()) >= REGULAR_MIN,
        "C4_fresh": age is not None and age <= FRESH_MAX_DAYS,
        "C5_identity": any((v["share_within_tol"] or 0) >= IDENTITY_MIN for v in identity.values()),
        "C6_values": obs_total > 0 and non_numeric / obs_total <= NON_NUMERIC_MAX,
        "C7_size": size <= SIZE_MAX_BYTES,
    }
    gate = all(c[k] for k in ("C1_on_request", "C2_depth", "C3_regular", "C4_fresh", "C6_values", "C7_size"))
    if gate:
        decision = "R55-1_on_request_route"
    elif not (c["C2_depth"] and c["C4_fresh"] and c["C6_values"]):
        decision = "R55_blocked_on_source"
    elif not c["C1_on_request"]:
        decision = "R55-1_rebuilt_dataset_with_cron"
    else:
        decision = "undecided_see_criteria"
    weekdays = sorted({date.fromisoformat(d).strftime("%A") for d in levels[TOTAL]})
    return {
        "read_at": frozen["read_at"],
        "series_break": SERIES_BREAK,
        "per_series": per,
        "identity_treasury": identity,
        "identity_retained": best_identity if c["C5_identity"] else None,
        "identity_off_protocol": identity_off_protocol,
        "latency_worst_median_s": lat_med,
        "freshness_days": age,
        "non_numeric": {"count": non_numeric, "observations": obs_total},
        "block_bytes_compact": size,
        "descriptive": {
            "weekdays": weekdays,
            "treasury_total_last": tot_vals[-1] if tot_vals else None,
            "treasury_total_max": max(tot_vals, key=lambda x: x[1]) if tot_vals else None,
            "treasury_total_min": min(tot_vals, key=lambda x: x[1]) if tot_vals else None,
            "treasury_total_last_percentile": block["series"].get(TOTAL, {}).get("percentile_in_break"),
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
