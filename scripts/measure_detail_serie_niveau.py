"""Phase 0 — R89-4 : ce que la vue détaillée d'un taux, d'un taux réel ou d'un
écart de crédit peut servir.

Protocole : `docs/phase0/detail-serie-niveau.md`, écrit et poussé avant toute
lecture (C0 à C7, commit `ac33cac3`).

    python -m scripts.measure_detail_serie_niveau --fetch   # relit FRED
    python -m scripts.measure_detail_serie_niveau           # rejoue le gel

Source : l'export public `fredgraph.csv`, sans clé (le poste n'a pas
`FRED_API_KEY`), lu par `curl_cffi` comme le prescrit la doctrine ; C7 le
recoupe contre les valeurs servies par le MCP avant de s'y fier.

Le gel `docs/phase0/detail-serie-niveau-gel.json` porte, par série, ce qui ne
se rejoue pas sans les séries quotidiennes entières (trop lourdes à commiter) :
profondeur, fréquence lue sur les dates, extrêmes, rangs, épisodes, tailles.
Les décisions (C1 à C6) sont reprises du gel par `report`.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "detail-serie-niveau-gel.json"
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"
GROUPS_READ = ("rates", "real_rates", "credit")
MERGE_GAP = 20
MIN_EPISODE = 20
PERCENTILE_GAP = 25.0
MIN_YEARS = 20
MONTHLY_TOLERANCE = 0.02
MONTHLY_SHARE = 0.99
SIZE_LIMIT = 102_400
ICE_NOTE_FIRST = "2023-09-18"
#: Séries mensuelles longues de C4 : mensuelle -> quotidienne du panel.
LONG_MONTHLY = {"GS10": "TREASURY_10Y", "AAA": "MOODYS_AAA", "BAA": "MOODYS_BAA"}
CHANGES_MONTHS = {"1m": 1, "3m": 3, "1y": 12, "5y": 60, "10y": 120}

#: C7 — transcrit du MCP `macro_us_series` (limit 20), 2026-12-30 vers
#: 02:20 UTC. `None` : la date est servie avec la valeur « . » (jour férié).
MCP_SERVED = {
    "DGS10": {
        "2026-12-28": 5.04, "2026-12-25": None, "2026-12-24": 5.04, "2026-12-23": 5.03,
        "2026-12-22": 5.02, "2026-12-21": 5.02, "2026-12-18": 4.98, "2026-12-17": 4.99,
        "2026-12-16": 4.9, "2026-12-15": 4.84, "2026-12-14": 4.86, "2026-12-11": 4.88,
        "2026-12-10": 4.93, "2026-12-09": 4.92, "2026-12-08": 5.01, "2026-12-07": 5.01,
        "2026-12-04": 5.01, "2026-12-03": 5.08, "2026-12-02": 5.07, "2026-12-01": 5.06,
    },
    "BAA10Y": {
        "2026-12-24": 1.57, "2026-12-23": 1.58, "2026-12-22": 1.58, "2026-12-21": 1.56,
        "2026-12-18": 1.57, "2026-12-17": 1.59, "2026-12-16": 1.65, "2026-12-15": 1.65,
        "2026-12-14": 1.62, "2026-12-11": 1.6, "2026-12-10": 1.56, "2026-12-09": 1.57,
        "2026-12-08": 1.55, "2026-12-07": 1.56, "2026-12-04": 1.56, "2026-12-03": 1.52,
        "2026-12-02": 1.55, "2026-12-01": 1.56, "2026-11-30": 1.58, "2026-11-27": 1.56,
    },
}

Rows = list[tuple[date, float]]


# --- calculs purs (testés dans tests/test_measure_detail_serie_niveau.py) -----


def parse_csv(text: str) -> tuple[Rows, int]:
    """(date, valeur) des lignes valuées, et le nombre de dates sans valeur."""
    rows: Rows = []
    missing = 0
    for line in text.splitlines()[1:]:
        day, _, raw = line.partition(",")
        raw = raw.strip()
        if raw in ("", "."):
            missing += 1
            continue
        rows.append((date.fromisoformat(day.strip()), float(raw)))
    return rows, missing


def native_frequency(rows: Rows) -> tuple[float, str]:
    """Écart médian en jours entre deux valeurs, et la fréquence qu'il désigne."""
    gaps = [(b[0] - a[0]).days for a, b in zip(rows, rows[1:])]
    median = float(statistics.median(gaps))
    if median <= 3:
        label = "daily"
    elif median <= 8:
        label = "weekly"
    elif 28 <= median <= 31:
        label = "monthly"
    elif 89 <= median <= 92:
        label = "quarterly"
    else:
        label = "other"
    return median, label


def percentile_rank(values: list[float], value: float) -> float:
    """Part des valeurs inférieures ou égales, en points de centile (0-100)."""
    return round(100.0 * sum(v <= value for v in values) / len(values), 2)


def value_at_or_before(rows: Rows, day: date) -> tuple[date, float] | None:
    best = None
    for d, v in rows:
        if d > day:
            break
        best = (d, v)
    return best


def months_back(day: date, months: int) -> date:
    y, m = divmod(day.year * 12 + day.month - 1 - months, 12)
    m += 1
    for dd in (day.day, 30, 29, 28):
        try:
            return date(y, m, dd)
        except ValueError:
            continue
    raise ValueError(day)


def changes_in_points(rows: Rows) -> dict[str, Any]:
    """Variation en points sur chaque horizon ; `None` si l'histoire est trop courte."""
    last_day, last = rows[-1]
    out: dict[str, Any] = {}
    for name, months in CHANGES_MONTHS.items():
        then = value_at_or_before(rows, months_back(last_day, months))
        out[name] = None if then is None else [then[0].isoformat(), round(last - then[1], 4)]
    return out


def episodes_below_zero(rows: Rows, merge_gap: int = 0) -> list[list[Any]]:
    """[début, fin, séances sous zéro] ; deux suites séparées par au plus
    `merge_gap` séances au-dessus de zéro n'en font qu'une (0 = compte naïf)."""
    runs: list[list[Any]] = []
    start = None
    for i, (_, v) in enumerate(rows):
        if v < 0 and start is None:
            start = i
        if v >= 0 and start is not None:
            runs.append([start, i - 1])
            start = None
    if start is not None:
        runs.append([start, len(rows) - 1])
    merged: list[list[int]] = []
    for a, b in runs:
        if merged and a - merged[-1][1] - 1 <= merge_gap:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [
        [rows[a][0].isoformat(), rows[b][0].isoformat(), sum(1 for _, v in rows[a:b + 1] if v < 0)]
        for a, b in merged
    ]


def recession_starts(usrec: Rows) -> list[str]:
    """Mois où l'indicateur NBER passe de 0 à 1."""
    return [b[0].isoformat()[:7] for a, b in zip(usrec, usrec[1:]) if a[1] == 0 and b[1] == 1]


def next_recession(start: str, starts: list[str]) -> list[Any] | None:
    """Premier début de récession STRICTEMENT après le mois de l'épisode, délai en mois."""
    month = start[:7]
    for s in starts:
        if s > month:
            lag = (int(s[:4]) * 12 + int(s[5:7])) - (int(month[:4]) * 12 + int(month[5:7]))
            return [s, lag]
    return None


def monthly_mean(rows: Rows) -> dict[str, float]:
    sums: dict[str, list[float]] = {}
    for d, v in rows:
        sums.setdefault(d.isoformat()[:7], []).append(v)
    return {m: sum(v) / len(v) for m, v in sums.items()}


def compare_monthly(daily: Rows, monthly: Rows) -> dict[str, Any]:
    """C4 : moyenne des séances contre la série mensuelle, mois communs entiers.

    Le dernier mois quotidien peut être incomplet : il est écarté.
    """
    means = monthly_mean(daily)
    last_month = daily[-1][0].isoformat()[:7]
    gaps = sorted(
        ((abs(means[d.isoformat()[:7]] - v), d.isoformat()[:7]) for d, v in monthly
         if d.isoformat()[:7] in means and d.isoformat()[:7] != last_month),
        reverse=True,
    )
    within = sum(g <= MONTHLY_TOLERANCE + 1e-9 for g, _ in gaps)
    return {
        "common_months": len(gaps),
        "within_share": round(within / len(gaps), 4) if gaps else None,
        "worst": [round(gaps[0][0], 4), gaps[0][1]] if gaps else None,
        "monthly_first": monthly[0][0].isoformat()[:7],
        "daily_first": daily[0][0].isoformat(),
        "months_before_daily": sum(1 for d, _ in monthly if d < daily[0][0].replace(day=1)),
    }


def approximate_real_rate(gs10: Rows, cpi: Rows, tips10: Rows) -> dict[str, Any]:
    """C5 : GS10 moins le glissement annuel des prix, contre la moyenne de DFII10."""
    cpi_by = {d.isoformat()[:7]: v for d, v in cpi}
    approx = {}
    for d, v in gs10:
        m = d.isoformat()[:7]
        prev = f"{int(m[:4]) - 1:04d}{m[4:]}"
        if m in cpi_by and prev in cpi_by:
            approx[m] = v - (cpi_by[m] / cpi_by[prev] - 1) * 100
    tips = monthly_mean(tips10)
    tips.pop(tips10[-1][0].isoformat()[:7], None)
    common = sorted(set(approx) & set(tips))
    gaps = [abs(approx[m] - tips[m]) for m in common]
    signed = [approx[m] - tips[m] for m in common]
    return {
        "common_months": len(common),
        "first_common": common[0] if common else None,
        "median_abs_gap": round(statistics.median(gaps), 4) if gaps else None,
        "p90_abs_gap": round(sorted(gaps)[int(0.9 * len(gaps))], 4) if gaps else None,
        "median_signed_gap": round(statistics.median(signed), 4) if signed else None,
        "approx_first": min(approx) if approx else None,
    }


def weekly_last(rows: Rows) -> Rows:
    """Dernière valeur de chaque semaine ISO."""
    out: dict[tuple[int, int], tuple[date, float]] = {}
    for d, v in rows:
        out[d.isocalendar()[:2]] = (d, v)
    return list(out.values())


def monthly_last(rows: Rows) -> Rows:
    out: dict[str, tuple[date, float]] = {}
    for d, v in rows:
        out[d.isoformat()[:7]] = (d, v)
    return list(out.values())


def candidate_payload(meta: dict[str, Any], points: Rows, blocks: dict[str, Any],
                      sampling: str) -> int:
    """Octets de la réponse candidate de C6, JSON compact comme Starlette."""
    body = {
        "source": "fred",
        "data": {
            **meta,
            "sampling": sampling,
            "points": [[d.isoformat(), v] for d, v in points],
            **blocks,
        },
    }
    return len(json.dumps(body, separators=(",", ":"), ensure_ascii=False))


# --- lecture -------------------------------------------------------------------


def read(series_id: str) -> tuple[Rows, int, float]:
    from curl_cffi import requests

    started = time.perf_counter()
    response = requests.get(URL.format(series_id), impersonate="chrome124", timeout=60)
    seconds = time.perf_counter() - started
    if response.status_code != 200:
        raise ValueError(f"{series_id} : HTTP {response.status_code}")
    rows, missing = parse_csv(response.text)
    if not rows:
        raise ValueError(f"{series_id} : aucune valeur")
    return rows, missing, round(seconds, 2)


def measure_series(key: str, spec: Any, rows: Rows, missing: int, seconds: float,
                   starts: list[str], long_monthly: Rows | None) -> dict[str, Any]:
    from app.services.macro_extended import SPREAD_SERIES

    values = [v for _, v in rows]
    last_day, last = rows[-1]
    gap, native = native_frequency(rows)
    years = (last_day - rows[0][0]).days / 365.25
    ten = [v for d, v in rows if d > months_back(last_day, 120)]
    low = min(rows, key=lambda r: r[1])
    high = max(rows, key=lambda r: r[1])
    spread = key in SPREAD_SERIES
    naive = episodes_below_zero(rows, 0) if spread else []
    merged = episodes_below_zero(rows, MERGE_GAP) if spread else []
    followed = [
        [e[0], e[1], e[2], next_recession(e[0], starts)] for e in merged if e[2] >= MIN_EPISODE
    ]
    meta = {
        "key": key, "series_id": spec.series_id, "unit": spec.unit,
        "frequency": native, "first_date": rows[0][0].isoformat(),
        "last_date": last_day.isoformat(),
    }
    blocks = {
        "changes_pts": changes_in_points(rows),
        "extremes": {"max": [high[0].isoformat(), high[1]], "min": [low[0].isoformat(), low[1]]},
        "percentile": {"full": percentile_rank(values, last), "last_10y": percentile_rank(ten, last)},
        "episodes_below_zero": followed,
    }
    if long_monthly is not None:
        blocks["monthly_long"] = [
            [d.isoformat()[:7], v] for d, v in long_monthly if d < rows[0][0].replace(day=1)
        ]
    sampled = weekly_last(rows) if native == "daily" else rows
    return {
        "series_id": spec.series_id,
        "group": spec.group,
        "registry_frequency": spec.frequency,
        "spread": spread,
        "first": rows[0][0].isoformat(),
        "last": last_day.isoformat(),
        "values": len(rows),
        "missing": missing,
        "years": round(years, 2),
        "median_gap_days": gap,
        "native": native,
        "read_seconds": seconds,
        "last_value": last,
        "min": [low[0].isoformat(), low[1]],
        "max": [high[0].isoformat(), high[1]],
        "below_zero_values": sum(v <= 0 for v in values),
        "percentile_full": blocks["percentile"]["full"],
        "percentile_10y": blocks["percentile"]["last_10y"],
        "changes_pts": blocks["changes_pts"],
        "episodes_naive_count": len(naive),
        "episodes_merged": merged,
        "episodes_followed": followed,
        "size_native_or_weekly": candidate_payload(
            meta, sampled, blocks, "weekly_last" if native == "daily" else "native"),
        "size_monthly": candidate_payload(meta, monthly_last(rows), blocks, "monthly_last"),
        "size_daily": candidate_payload(meta, rows, blocks, "native"),
    }


def fetch() -> dict[str, Any]:
    from app.services.macro_extended import GROUPS, spec_for

    usrec, _, _ = read("USREC")
    starts = recession_starts(usrec)
    extra: dict[str, Rows] = {}
    for sid in ("GS10", "AAA", "BAA", "CPIAUCSL"):
        extra[sid] = read(sid)[0]
        time.sleep(0.5)
    long_for = {v: k for k, v in LONG_MONTHLY.items()}
    series: dict[str, Any] = {}
    daily: dict[str, Rows] = {}
    for group in GROUPS_READ:
        for key in GROUPS[group]:
            spec = spec_for(key)
            rows, missing, seconds = read(spec.series_id)
            daily[key] = rows
            series[key] = measure_series(
                key, spec, rows, missing, seconds, starts,
                extra[long_for[key]] if key in long_for else None,
            )
            time.sleep(0.5)
    mcp = {}
    for sid, served in MCP_SERVED.items():
        rows = {d.isoformat(): v for d, v in daily[
            "TREASURY_10Y" if sid == "DGS10" else "BAA_SPREAD_10Y"]}
        mcp[sid] = {
            "compared": sum(1 for d, v in served.items() if v is not None),
            "differ": [[d, v, rows.get(d)] for d, v in served.items()
                       if v is not None and rows.get(d) != v],
            "holiday_absent_in_csv": [d for d, v in served.items() if v is None and d not in rows],
        }
    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "recession_starts": starts,
        "series": series,
        "c4": {
            m: compare_monthly(daily[k], extra[m]) for m, k in LONG_MONTHLY.items()
        },
        "c5": approximate_real_rate(extra["GS10"], extra["CPIAUCSL"], daily["TIPS_10Y"]),
        "c7": mcp,
    }


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    s = frozen["series"]
    for key, e in s.items():
        lines.append(
            f"{key} ({e['series_id']}): {e['first']} -> {e['last']}, {e['values']} valeurs, "
            f"{e['missing']} sans valeur, ecart median {e['median_gap_days']} j = {e['native']} "
            f"(registre {e['registry_frequency']}) ; min {e['min']} max {e['max']} ; "
            f"rang {e['percentile_full']} / 10 ans {e['percentile_10y']} ; "
            f"tailles semaine-ou-natif {e['size_native_or_weekly']} mois {e['size_monthly']} "
            f"quotidien {e['size_daily']} ; lecture {e['read_seconds']} s"
        )
    mismatch = [k for k, e in s.items() if e["native"] != e["registry_frequency"]]
    ice = {k: e["first"] for k, e in s.items() if e["series_id"].startswith("BAML")}
    lines.append(f"C0: frequence lue != registre : {mismatch or '-'}")
    lines.append(f"C0: ICE premieres dates {ice} (note servie {ICE_NOTE_FIRST})")
    at_zero = [k for k, e in s.items() if e["min"][1] <= 0]
    under_half = [k for k, e in s.items() if e["min"][1] < 0.5]
    lines.append(f"C1: {len(at_zero)} serie(s) a <= 0 : {at_zero}")
    lines.append(f"C1: {len(under_half)} serie(s) sous 0,5 : {under_half}")
    long_ = {k: e for k, e in s.items() if e["years"] >= MIN_YEARS}
    wide = [k for k, e in long_.items() if abs(e["percentile_full"] - e["percentile_10y"]) > PERCENTILE_GAP]
    lines.append(
        f"C2: {len(wide)} sur {len(long_)} series de {MIN_YEARS} ans et plus au-dela de "
        f"{PERCENTILE_GAP} pts : {wide} (seuil un tiers : {len(long_) / 3:.1f})"
    )
    for key, e in s.items():
        if e["spread"] and (e["episodes_naive_count"] or e["episodes_merged"]):
            lines.append(
                f"C3 {key}: naif {e['episodes_naive_count']}, fusionne {len(e['episodes_merged'])} ; "
                f"episodes de {MIN_EPISODE} seances et plus, recession suivante : {e['episodes_followed']}"
            )
    lines.append(f"C3: debuts de recession NBER {frozen['recession_starts']}")
    for m, c in frozen["c4"].items():
        lines.append(f"C4 {m}: {c}")
    lines.append(f"C5: {frozen['c5']}")
    heaviest = max(s.items(), key=lambda kv: kv[1]["size_native_or_weekly"])
    lines.append(
        f"C6: plus lourd {heaviest[0]} {heaviest[1]['size_native_or_weekly']} o "
        f"(plafond {SIZE_LIMIT}), au mois {heaviest[1]['size_monthly']} o, "
        f"quotidien {heaviest[1]['size_daily']} o"
    )
    lines.append(f"C6: lecture la plus longue {max(e['read_seconds'] for e in s.values())} s")
    lines.append(f"C7: {frozen['c7']}")
    return lines


def main() -> int:
    if "--fetch" in sys.argv:
        try:
            frozen = fetch()
        except Exception as error:  # source muette : rien n'est écrit
            sys.stderr.write(f"source muette ({type(error).__name__}: {error})\n".encode(
                "ascii", "replace").decode())
            return 3
        FROZEN.write_text(json.dumps(frozen, separators=(",", ":"), ensure_ascii=False) + "\n",
                          encoding="utf-8")
    if not FROZEN.exists():
        sys.stderr.write("gel absent\n")
        return 3
    lines = report(json.loads(FROZEN.read_text(encoding="utf-8")))
    sys.stdout.write("\n".join(lines).encode("ascii", "replace").decode() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
