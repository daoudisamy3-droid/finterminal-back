"""R11-0 — le taux sans risque euro : le point servi est-il frais, et le Bund
quotidien est-il le même instrument ?

Le protocole est fixé dans `docs/phase0/taux-sans-risque-euro.md` §0 à §4,
commité et poussé seul (`b0aed0b`) AVANT que ce script existe. Ce script ne
décide rien que le critère C1 ne dise.

- A, la série servie : `IRLTLT01DEM156N` sur `fredgraph.csv` (le poste n'a pas
  `FRED_API_KEY`), lue par `curl_cffi` comme au lot 6b-2.
- B, la candidate : le Bund 10 ans quotidien, lu par le VRAI
  `BundesbankClient` de l'application, borné par dates.
- Le panel de couverture est relu dans le gel MCP
  `docs/phase0/taux-sans-risque-euro-brut.json`.

Usage : `python -m scripts.measure_taux_sans_risque_euro [--today AAAA-MM-JJ]`
Écrit `docs/phase0/taux-sans-risque-euro.json`.
"""

from __future__ import annotations

import argparse
import asyncio
import calendar
import csv
import hashlib
import io
import json
import statistics
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.cache import Cache  # noqa: E402
from app.services.bundesbank import BundesbankClient  # noqa: E402

RAW_FILE = ROOT / "docs" / "phase0" / "taux-sans-risque-euro-brut.json"
RESULT_FILE = ROOT / "docs" / "phase0" / "taux-sans-risque-euro.json"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"

#: §1 — la série servie AU MOMENT DE LA MESURE (2026-11-16). Lue dans le module
#: jusqu'à R11-1b, qui l'a remplacée : figée ici pour que la sonde rejoue A.
SERIES_A = "IRLTLT01DEM156N"
#: §1 — la candidate depuis sa première séance.
B_START = date(1997, 8, 1)
#: §2 M3 — fenêtre et décalage, écrits avant la lecture.
M3_START = date(2000, 1, 1)
M3_LAG_MONTHS = 2
M3_LARGE_BP = 25.0
#: §3 C1 — seuils en points de base.
C1_MEDIAN_BP = 5.0
C1_P95_BP = 15.0


def _out(text: str) -> None:
    # ASCII seul sur la sortie standard : la console du poste est en cp1252.
    sys.stdout.write(text.encode("ascii", "replace").decode() + "\n")
    sys.stdout.flush()


def fetch_fred_csv(series_id: str) -> tuple[list[tuple[date, float]], str]:
    """Observations et empreinte SHA-256 du CSV ; « . » = absence, sautée."""
    from curl_cffi import requests as cr

    resp = cr.get(FRED_CSV.format(series_id), impersonate="chrome124", timeout=60)
    resp.raise_for_status()
    raw = resp.content
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8"))))
    if not rows or rows[0][-1] != series_id:
        raise RuntimeError(f"{series_id} : en-tete inattendu {rows[:1]}")
    out = [
        (date.fromisoformat(r[0]), float(r[1]))
        for r in rows[1:]
        if r[1] not in ("", ".")
    ]
    if not out:
        raise RuntimeError(f"{series_id} : aucune observation")
    return out, hashlib.sha256(raw).hexdigest()


async def fetch_bund(start: date, end: date) -> list[tuple[date, float]] | None:
    client = BundesbankClient(cache=Cache())  # Cache sans connect() : no-op
    try:
        return await client.get_bund_10y_history(start, end)
    finally:
        await client.close()


def _month_key(d: date) -> tuple[int, int]:
    return (d.year, d.month)


def _shift_month(key: tuple[int, int], months: int) -> tuple[int, int]:
    y, m = key
    idx = y * 12 + (m - 1) - months
    return (idx // 12, idx % 12 + 1)


def _quantile(values: list[float], q: float) -> float:
    """Quantile par interpolation linéaire (méthode « inclusive »)."""
    s = sorted(values)
    pos = (len(s) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _bp(x: float) -> float:
    return round(x * 100.0, 2)


def m1_age(a: list[tuple[date, float]], today: date) -> dict[str, Any]:
    last_d, last_v = a[-1]
    month_end = date(last_d.year, last_d.month,
                     calendar.monthrange(last_d.year, last_d.month)[1])
    return {
        "last_observation_date": last_d.isoformat(),
        "last_value_percent": last_v,
        "age_days_from_observation_date": (today - last_d).days,
        "age_days_from_month_end": (today - month_end).days,
    }


def m2_same_instrument(
    a: list[tuple[date, float]], b: list[tuple[date, float]]
) -> dict[str, Any]:
    by_month: dict[tuple[int, int], list[float]] = {}
    for d, v in b:
        by_month.setdefault(_month_key(d), []).append(v)
    gaps: list[tuple[str, float, int]] = []
    for d, v in a:
        sessions = by_month.get(_month_key(d))
        if not sessions:
            continue
        gaps.append((d.isoformat()[:7], statistics.fmean(sessions) - v, len(sessions)))
    abs_bp = [abs(g) * 100.0 for _, g, _ in gaps]
    worst = max(gaps, key=lambda t: abs(t[1]))
    recent = gaps[-24:]
    return {
        "months": len(gaps),
        "first_month": gaps[0][0],
        "last_month": gaps[-1][0],
        "mean_signed_bp": _bp(statistics.fmean(g for _, g, _ in gaps)),
        "median_abs_bp": round(statistics.median(abs_bp), 2),
        "p95_abs_bp": round(_quantile(abs_bp, 0.95), 2),
        "max_abs_bp": round(max(abs_bp), 2),
        "max_abs_month": worst[0],
        "last_24_months": [
            {"month": m, "b_minus_a_bp": _bp(g), "b_sessions": n} for m, g, n in recent
        ],
    }


def m3_staleness(
    a: list[tuple[date, float]], b: list[tuple[date, float]]
) -> dict[str, Any]:
    a_by_month = {_month_key(d): v for d, v in a}
    rows: list[tuple[date, float]] = []
    skipped = 0
    for d, v in b:
        if d < M3_START:
            continue
        served = a_by_month.get(_shift_month(_month_key(d), M3_LAG_MONTHS))
        if served is None:
            skipped += 1
            continue
        rows.append((d, served - v))
    abs_bp = [abs(g) * 100.0 for _, g in rows]
    worst = max(rows, key=lambda t: abs(t[1]))
    return {
        "lag_months": M3_LAG_MONTHS,
        "sessions": len(rows),
        "sessions_without_served_month": skipped,
        "first_session": rows[0][0].isoformat(),
        "last_session": rows[-1][0].isoformat(),
        "median_abs_bp": round(statistics.median(abs_bp), 2),
        "p95_abs_bp": round(_quantile(abs_bp, 0.95), 2),
        "max_abs_bp": round(max(abs_bp), 2),
        "max_abs_session": worst[0].isoformat(),
        "share_above_bp": M3_LARGE_BP,
        "share_above": round(sum(x > M3_LARGE_BP for x in abs_bp) / len(abs_bp), 4),
    }


def verdict(m2: dict[str, Any]) -> dict[str, Any]:
    ok = m2["median_abs_bp"] <= C1_MEDIAN_BP and m2["p95_abs_bp"] <= C1_P95_BP
    return {
        "c1_median_abs_bp_max": C1_MEDIAN_BP,
        "c1_p95_abs_bp_max": C1_P95_BP,
        "c1_passes": ok,
        "decision": "b_replaces_a" if ok else "keep_a_fix_label_and_open_arbitrage",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--today", default=None)
    args = parser.parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()

    raw = json.loads(RAW_FILE.read_text(encoding="utf-8"))
    _out(f"lecture FRED {SERIES_A} (fredgraph.csv)")
    a, a_sha = fetch_fred_csv(SERIES_A)
    _out(f"lecture Bundesbank {B_START} -> {today}")
    b = asyncio.run(fetch_bund(B_START, today))
    if not b:
        _out("Bundesbank muette : aucune mesure ecrite")
        return 3

    m1 = m1_age(a, today)
    m2 = m2_same_instrument(a, b)
    m3 = m3_staleness(a, b)
    v = verdict(m2)

    served_panel = [
        p["risk_free_rate"]["value_percent"] for p in raw["panel"] if p["risk_free_rate"]
    ]
    b_last_d, b_last_v = b[-1]
    result = {
        "measured_on": today.isoformat(),
        "protocol": "docs/phase0/taux-sans-risque-euro.md",
        "protocol_commit": "b0aed0b",
        "series_a": {"id": SERIES_A, "observations": len(a), "csv_sha256": a_sha,
                     "first": a[0][0].isoformat(), "last": a[-1][0].isoformat()},
        "series_b": {"flow": "BBSIS", "sessions": len(b),
                     "first": b[0][0].isoformat(), "last": b_last_d.isoformat(),
                     "last_value_percent": b_last_v},
        "m1_age": m1,
        "m2_same_instrument": m2,
        "m3_staleness_cost": m3,
        "today_gap": {
            "served_percent": served_panel[0] if served_panel else None,
            "bund_last_percent": b_last_v,
            "served_minus_bund_bp": (
                _bp(served_panel[0] - b_last_v) if served_panel else None
            ),
        },
        "panel": {
            "eur_filers_served": sum(1 for p in raw["panel"] if p["http_status"] == 200),
            "eur_filers_with_wacc": sum(
                1 for p in raw["panel"] if p.get("wacc_status") == "computed"
            ),
            "out_of_coverage": [
                p["symbol"] for p in raw["panel"] if p["http_status"] == 404
            ],
        },
        "verdict": v,
    }
    RESULT_FILE.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _out(f"M1 age {m1['age_days_from_observation_date']} j ; "
         f"M2 median {m2['median_abs_bp']} pb p95 {m2['p95_abs_bp']} pb "
         f"sur {m2['months']} mois ; M3 median {m3['median_abs_bp']} pb "
         f"p95 {m3['p95_abs_bp']} pb ; C1 {v['c1_passes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
