"""R11-0b — le rendement quotidien des titres fédéraux à 9-10 ans est-il le même
instrument que le taux servi, et assez frais ?

Le protocole est fixé dans `docs/phase0/taux-sans-risque-euro.md` §6, commité
et poussé seul (`9fa91a8`) AVANT que ce script existe. Ce script ne décide rien
que le §6.3 ne dise.

- A, la série servie : `IRLTLT01DEM156N` sur `fredgraph.csv`, lue comme en
  R11-0 (mêmes fonctions, importées).
- B, le Bund zéro-coupon : par le VRAI `BundesbankClient`, pour M6 seulement.
- C, la candidate : `BBSIS` `D.I.UMU.RD.EUR.S1311.B.A604.R0910.R.A.A._Z._Z.A`,
  par le même chemin que B dans le client (en-tête, déballage, parseur).

Usage : `python -m scripts.measure_taux_sans_risque_euro_c [--today AAAA-MM-JJ]`
Écrit `docs/phase0/taux-sans-risque-euro-c.json`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from datetime import date
from typing import Any

import httpx

from app.config import BUNDESBANK_BASE_URL
from app.services.bundesbank import BundesbankClient
from app.services.ecb import EcbClient
from scripts.measure_taux_sans_risque_euro import (
    B_START,
    C1_MEDIAN_BP,
    C1_P95_BP,
    ROOT,
    SERIES_A,
    _bp,
    _out,
    fetch_bund,
    fetch_fred_csv,
    m2_same_instrument,
    m3_staleness,
)

RESULT_FILE = ROOT / "docs" / "phase0" / "taux-sans-risque-euro-c.json"

#: §6.1 — la candidate, repérée par son titre Bundesbank.
C_FLOW = "BBSIS"
C_KEY = "D.I.UMU.RD.EUR.S1311.B.A604.R0910.R.A.A._Z._Z.A"
#: §6.2 — bornée par dates, depuis 1990 (piège 3 du module : jamais par compte).
C_START = date(1990, 1, 1)
#: §6.3 — fraîcheur maximale de la dernière séance de C.
C_MAX_AGE_DAYS = 7


async def fetch_c(start: date, end: date) -> list[tuple[date, float]] | None:
    """C par le chemin du client : `Accept` JSON, `_unwrap`, `_parse_history`."""
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(60.0, connect=10.0),
        headers={"Accept": "application/json"},
    ) as client:
        resp = await client.get(
            f"{BUNDESBANK_BASE_URL}/{C_FLOW}/{C_KEY}",
            params={"startPeriod": start.isoformat(), "endPeriod": end.isoformat()},
        )
    if resp.status_code >= 400:
        _out(f"Bundesbank C : HTTP {resp.status_code}")
        return None
    return EcbClient._parse_history(BundesbankClient._unwrap(resp.json())) or None


def m6_b_vs_c(
    b: list[tuple[date, float]], c: list[tuple[date, float]]
) -> dict[str, Any]:
    c_by_day = dict(c)
    gaps = [(d, v - c_by_day[d]) for d, v in b if d in c_by_day]
    return {
        "common_sessions": len(gaps),
        "mean_signed_bp": _bp(statistics.fmean(g for _, g in gaps)),
        "median_abs_bp": round(statistics.median(abs(g) * 100.0 for _, g in gaps), 2),
        "last_session": gaps[-1][0].isoformat(),
        "last_b_minus_c_bp": _bp(gaps[-1][1]),
    }


def verdict(m2c: dict[str, Any], age_days: int) -> dict[str, Any]:
    c1 = m2c["median_abs_bp"] <= C1_MEDIAN_BP and m2c["p95_abs_bp"] <= C1_P95_BP
    fresh = age_days <= C_MAX_AGE_DAYS
    ok = c1 and fresh
    return {
        "c1_median_abs_bp_max": C1_MEDIAN_BP,
        "c1_p95_abs_bp_max": C1_P95_BP,
        "c1_passes": c1,
        "max_age_days": C_MAX_AGE_DAYS,
        "fresh": fresh,
        "c_passes": ok,
        "decision": "c_replaces_a_in_r11_1b" if ok else "keep_a_open_arbitrage",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--today", default=None)
    args = parser.parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()

    _out(f"lecture FRED {SERIES_A} (fredgraph.csv)")
    a, a_sha = fetch_fred_csv(SERIES_A)
    _out(f"lecture Bundesbank C {C_START} -> {today}")
    c = asyncio.run(fetch_c(C_START, today))
    if not c:
        _out("Bundesbank muette sur C : aucune mesure ecrite")
        return 3
    _out(f"lecture Bundesbank B {B_START} -> {today}")
    b = asyncio.run(fetch_bund(B_START, today))
    if not b:
        _out("Bundesbank muette sur B : aucune mesure ecrite")
        return 3

    m2c = m2_same_instrument(a, c)
    by_month: dict[tuple[int, int], int] = {}
    for d, _ in c:
        by_month[(d.year, d.month)] = by_month.get((d.year, d.month), 0) + 1
    a_months = {(d.year, d.month) for d, _ in a}
    m2c["min_c_sessions_per_month"] = min(
        n for k, n in by_month.items() if k in a_months
    )
    c_last_d, c_last_v = c[-1]
    age = (today - c_last_d).days
    m3c = m3_staleness(a, c)
    m6 = m6_b_vs_c(b, c)
    v = verdict(m2c, age)

    result = {
        "measured_on": today.isoformat(),
        "protocol": "docs/phase0/taux-sans-risque-euro.md#6",
        "protocol_commit": "9fa91a8",
        "series_a": {"id": SERIES_A, "observations": len(a), "csv_sha256": a_sha,
                     "first": a[0][0].isoformat(), "last": a[-1][0].isoformat(),
                     "last_value_percent": a[-1][1]},
        "series_c": {"flow": C_FLOW, "key": C_KEY, "sessions": len(c),
                     "first": c[0][0].isoformat(), "last": c_last_d.isoformat(),
                     "last_value_percent": c_last_v},
        "m5_c_age_days": age,
        "m2c_same_instrument": m2c,
        "m3c_staleness_cost": m3c,
        "m6_b_minus_c": m6,
        "verdict": v,
    }
    RESULT_FILE.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _out(f"M5 age {age} j ; M2c median {m2c['median_abs_bp']} pb "
         f"p95 {m2c['p95_abs_bp']} pb sur {m2c['months']} mois ; "
         f"M3c median {m3c['median_abs_bp']} pb ; M6 {m6['mean_signed_bp']} pb ; "
         f"C passe {v['c_passes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
