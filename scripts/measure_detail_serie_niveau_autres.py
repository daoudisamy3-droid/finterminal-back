"""Phase 0 — R89-5 : ce que la vue détaillée des autres séries macro (emploi,
liquidité, stress, incertitude, profits) et de la courbe zone euro peut servir.

Protocole : `docs/phase0/detail-serie-niveau-autres.md`, écrit et poussé avant
toute lecture (C0 à C6, commit `4dee6116`).

    python -m scripts.measure_detail_serie_niveau_autres --fetch   # relit les sources
    python -m scripts.measure_detail_serie_niveau_autres           # rejoue le gel

Sources, sans clé : l'export public `fredgraph.csv`, `alfredgraph.csv` pour
les millésimes (doctrine, R61-0), et l'API SDMX de la BCE en CSV. C6 les
recoupe contre les valeurs servies par le MCP avant de s'y fier.

Les calculs communs (lecture CSV FRED, fréquence, rangs, variations, épisodes,
taille) sont ceux de R89-4, importés et non recopiés.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import csv
import io
import json
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from scripts.measure_detail_serie_niveau import (
    MERGE_GAP,
    MIN_YEARS,
    PERCENTILE_GAP,
    SIZE_LIMIT,
    Rows,
    candidate_payload,
    changes_in_points,
    episodes_below_zero,
    monthly_last,
    months_back,
    native_frequency,
    parse_csv,
    percentile_rank,
    weekly_last,
)

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "detail-serie-niveau-autres-gel.json"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"
ALFRED_URL = "https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={0},{0}&vintage_date={1},{2}"
ECB_URL = "https://data-api.ecb.europa.eu/service/data/YC/B.U2.EUR.4F.{}.SV_C_YM.SR_{}?format=csvdata"
GROUPS_READ = ("liquidity", "cycle", "stress", "profits", "uncertainty", "uncertainty_topics")
TREND_RANK = 90.0
TREND_YEARS = 8
REVISION_RATIO = 0.25
OLD_VINTAGE = "2025-12-30"
REVISED = ("PAYEMS", "ICSA", "CCSA", "JTSJOL", "JTSQUR", "INDPRO", "TCU", "NEWORDER",
           "UMCSENT", "CP", "CPATAX")
EU_VARIANTS = {"aaa": "G_N_A", "all_ratings": "G_N_C"}
EU_TENORS = ("3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "15Y", "20Y", "30Y")
EU_SPREADS = {"10Y_2Y": ("10Y", "2Y"), "10Y_3M": ("10Y", "3M")}
ECB_TOLERANCE = 1e-9

#: C6 — transcrit du MCP le 2026-12-30 vers 04:25 UTC.
MCP_FRED = {
    # `macro_us_series("NONFARM_PAYROLLS", limit=12)`, realtime_start 2026-12-04.
    "PAYEMS": {
        "2026-11-01": 159209, "2026-10-01": 159215, "2026-09-01": 159071,
        "2026-08-01": 159068, "2026-07-01": 158882, "2026-06-01": 158892,
        "2026-05-01": 158861, "2026-04-01": 158798, "2026-03-01": 158650,
        "2026-02-01": 158436, "2026-01-01": 158592, "2025-12-01": 158432,
    },
    # `macro_us_series("VIX", limit=20)`.
    "VIXCLS": {
        "2026-12-28": 15.43, "2026-12-24": 14.82, "2026-12-23": 15.68, "2026-12-22": 17.35,
        "2026-12-21": 17.0, "2026-12-18": 17.39, "2026-12-17": 20.38, "2026-12-16": 23.77,
        "2026-12-15": 25.4, "2026-12-14": 24.61, "2026-12-11": 23.25, "2026-12-10": 26.23,
        "2026-12-09": 20.73, "2026-12-08": 21.83, "2026-12-07": 23.26, "2026-12-04": 21.67,
        "2026-12-03": 18.46, "2026-12-02": 18.21, "2026-12-01": 19.08, "2026-11-30": 21.85,
    },
}
#: `macro_eu_curve()` : as_of 2026-12-28, onze maturités par variante ; 10 ans
#: aux dates `1m_ago` et `1y_ago`.
MCP_EU = {
    "aaa": {
        "2026-12-28": {
            "3M": 2.8323496413, "6M": 2.9026866187, "1Y": 2.9767137289, "2Y": 3.0049943381,
            "3Y": 3.0008292032, "5Y": 3.0419182321, "7Y": 3.1399990647, "10Y": 3.3094149421,
            "15Y": 3.5333880419, "20Y": 3.6587397, "30Y": 3.6958963056,
        },
        "2026-11-27": {"10Y": 3.3050886662},
        "2025-12-24": {"10Y": 2.9640520365},
    },
    "all_ratings": {
        "2026-12-28": {
            "3M": 2.899117458, "6M": 2.9782809707, "1Y": 3.0728680058, "2Y": 3.1663521553,
            "3Y": 3.2450630298, "5Y": 3.4380283011, "7Y": 3.6444604854, "10Y": 3.9183687734,
            "15Y": 4.2394344849, "20Y": 4.4152939505, "30Y": 4.4887830163,
        },
        "2026-11-27": {"10Y": 3.9107061887},
        "2025-12-24": {"10Y": 3.3428161721},
    },
}


# --- calculs purs (testés dans tests/test_measure_detail_serie_niveau_autres.py)


def rank_to_date(rows: Rows, day: date) -> float | None:
    """Rang centile de la valeur à `day` (ou avant) dans l'historique jusqu'à cette date."""
    upto = [v for d, v in rows if d <= day]
    return percentile_rank(upto, upto[-1]) if upto else None


def trend_year_ends(rows: Rows, last_year: int, years: int = 10) -> list[list[Any]]:
    """C2b : [année, rang à la fin d'année] des `years` dernières fins d'année complètes."""
    out = []
    for y in range(last_year - years + 1, last_year + 1):
        r = rank_to_date(rows, date(y, 12, 31))
        if r is not None:
            out.append([y, r])
    return out


def changes_in_percent(rows: Rows) -> dict[str, Any] | None:
    """Variation en % sur les horizons de R89-4 ; `None` si une valeur est <= 0 (C1)."""
    if min(v for _, v in rows) <= 0:
        return None
    from scripts.measure_detail_serie_niveau import CHANGES_MONTHS, value_at_or_before

    last_day, last = rows[-1]
    out: dict[str, Any] = {}
    for name, months in CHANGES_MONTHS.items():
        then = value_at_or_before(rows, months_back(last_day, months))
        out[name] = None if then is None else [then[0].isoformat(), round((last / then[1] - 1) * 100, 4)]
    return out


def parse_alfred(text: str) -> tuple[list[str], dict[str, list[float | None]]]:
    """En-tête et {date: [valeur par colonne]} ; une cellule vide ou « . » est `None`."""
    reader = csv.reader(io.StringIO(text))
    header = next(reader)
    rows: dict[str, list[float | None]] = {}
    for line in reader:
        if not line:
            continue
        rows[line[0]] = [None if c.strip() in ("", ".") else float(c) for c in line[1:]]
    return header, rows


def revision_stats(old: dict[str, float], new: Rows, year: str = "2025") -> dict[str, Any]:
    """C3 : révisions des observations datées de `year`, rapportées à la variation
    médiane d'une période à la suivante (millésime récent, 2015 à `year`)."""
    new_by = {d.isoformat(): v for d, v in new}
    common = sorted(d for d in old if d.startswith(year) and d in new_by)
    revs = [abs(new_by[d] - old[d]) for d in common]
    span = [v for d, v in new if "2015" <= d.isoformat()[:4] <= year]
    steps = [abs(b - a) for a, b in zip(span, span[1:])]
    med_step = statistics.median(steps) if steps else None
    med_rev = statistics.median(revs) if revs else None
    return {
        "common": len(common),
        "changed": sum(r > 1e-9 for r in revs),
        "median_abs_revision": None if med_rev is None else round(med_rev, 4),
        "max_abs_revision": [round(max(revs), 4), common[revs.index(max(revs))]] if revs else None,
        "median_abs_step": None if med_step is None else round(med_step, 4),
        "ratio": None if not med_step or med_rev is None else round(med_rev / med_step, 4),
    }


def parse_ecb(text: str) -> Rows:
    reader = csv.DictReader(io.StringIO(text))
    out = []
    for row in reader:
        raw = (row.get("OBS_VALUE") or "").strip()
        if raw:
            out.append((date.fromisoformat(row["TIME_PERIOD"]), float(raw)))
    return sorted(out)


def spread_rows(long: Rows, short: Rows) -> Rows:
    """Écart aux seules dates communes, six décimales comme `euro_curve._spreads`."""
    by = dict(short)
    return [(d, round(v - by[d], 6)) for d, v in long if d in by]


# --- lecture -------------------------------------------------------------------


def _get(url: str) -> tuple[str, float]:
    from curl_cffi import requests

    started = time.perf_counter()
    response = requests.get(url, impersonate="chrome124", timeout=90)
    seconds = round(time.perf_counter() - started, 2)
    if response.status_code != 200:
        raise ValueError(f"{url} : HTTP {response.status_code}")
    return response.text, seconds


def read_fred(series_id: str) -> tuple[Rows, int, float]:
    text, seconds = _get(FRED_URL.format(series_id))
    rows, missing = parse_csv(text)
    if not rows:
        raise ValueError(f"{series_id} : aucune valeur")
    return rows, missing, seconds


def level_profile(rows: Rows, missing: int, seconds: float, meta: dict[str, Any],
                  rate_like: bool, spread: bool) -> dict[str, Any]:
    values = [v for _, v in rows]
    last_day, last = rows[-1]
    gap, native = native_frequency(rows)
    ten = [v for d, v in rows if d > months_back(last_day, 120)]
    low = min(rows, key=lambda r: r[1])
    high = max(rows, key=lambda r: r[1])
    pct = None if rate_like else changes_in_percent(rows)
    trend = None if rate_like else trend_year_ends(rows, last_day.year - 1)
    naive = episodes_below_zero(rows, 0) if spread else []
    merged = episodes_below_zero(rows, MERGE_GAP) if spread else []
    blocks = {
        "changes_unit": changes_in_points(rows),
        "changes_pct": pct,
        "extremes": {"max": [high[0].isoformat(), high[1]], "min": [low[0].isoformat(), low[1]]},
        "percentile": {"full": percentile_rank(values, last), "last_10y": percentile_rank(ten, last)},
        "episodes_below_zero": [e for e in merged if e[2] >= 20],
    }
    sampled = weekly_last(rows) if native == "daily" else rows
    return {
        "first": rows[0][0].isoformat(),
        "last": last_day.isoformat(),
        "values": len(rows),
        "missing": missing,
        "years": round((last_day - rows[0][0]).days / 365.25, 2),
        "median_gap_days": gap,
        "native": native,
        "read_seconds": seconds,
        "last_value": last,
        "min": [low[0].isoformat(), low[1]],
        "max": [high[0].isoformat(), high[1]],
        "non_positive_values": sum(v <= 0 for v in values),
        "below_zero_values": sum(v < 0 for v in values),
        "percentile_full": blocks["percentile"]["full"],
        "percentile_10y": blocks["percentile"]["last_10y"],
        "changes_unit": blocks["changes_unit"],
        "changes_pct": pct,
        "trend_year_ends": trend,
        "episodes_naive_count": len(naive),
        "episodes_merged": merged,
        "size_native_or_weekly": candidate_payload(
            {**meta, "frequency": native}, sampled, blocks,
            "weekly_last" if native == "daily" else "native"),
        "size_monthly": candidate_payload({**meta, "frequency": native}, monthly_last(rows),
                                          blocks, "monthly_last"),
    }


def fetch() -> dict[str, Any]:
    from app.services.macro_extended import GROUPS, spec_for

    series: dict[str, Any] = {}
    raw: dict[str, Rows] = {}
    for group in GROUPS_READ:
        for key in GROUPS[group]:
            spec = spec_for(key)
            rows, missing, seconds = read_fred(spec.series_id)
            raw[spec.series_id] = rows
            meta = {"key": key, "series_id": spec.series_id, "unit": spec.unit}
            series[key] = {
                "series_id": spec.series_id, "group": group,
                "registry_frequency": spec.frequency, "rate_like": spec.rate_like,
                "unit": spec.unit,
                **level_profile(rows, missing, seconds, meta, spec.rate_like, False),
            }
            time.sleep(0.4)

    c6: dict[str, Any] = {}
    for sid, served in MCP_FRED.items():
        by = {d.isoformat(): v for d, v in raw[sid]}
        c6[sid] = {"compared": len(served),
                   "differ": [[d, v, by.get(d)] for d, v in served.items() if by.get(d) != v]}

    revisions: dict[str, Any] = {}
    today = datetime.now(timezone.utc).date().isoformat()
    for sid in REVISED:
        try:
            text, _ = _get(ALFRED_URL.format(sid, OLD_VINTAGE, today))
            header, rows = parse_alfred(text)
        except Exception as error:  # millésime illisible : C3 non mesuré pour cette série
            revisions[sid] = {"error": f"{type(error).__name__}: {error}"[:200]}
            continue
        if len(header) != 3:
            revisions[sid] = {"error": f"colonnes rendues {header}"}
            continue
        old = {d: v[0] for d, v in rows.items() if v[0] is not None}
        new = sorted((date.fromisoformat(d), v[1]) for d, v in rows.items() if v[1] is not None)
        revisions[sid] = {"header": header, **revision_stats(old, new)}
        time.sleep(0.6)

    eu: dict[str, dict[str, Rows]] = {v: {} for v in EU_VARIANTS}
    eu_series: dict[str, Any] = {}
    for variant, instrument in EU_VARIANTS.items():
        for tenor in EU_TENORS:
            text, seconds = _get(ECB_URL.format(instrument, tenor))
            rows = parse_ecb(text)
            if not rows:
                raise ValueError(f"BCE {instrument} {tenor} : aucune valeur")
            eu[variant][tenor] = rows
            meta = {"key": f"EU_{variant}_{tenor}", "series_id": f"YC.{instrument}.SR_{tenor}",
                    "unit": "percent_per_annum"}
            eu_series[f"{variant}:{tenor}"] = level_profile(rows, 0, seconds, meta, True, False)
            time.sleep(0.3)
    eu_spreads: dict[str, Any] = {}
    for variant in EU_VARIANTS:
        for name, (long_t, short_t) in EU_SPREADS.items():
            rows = spread_rows(eu[variant][long_t], eu[variant][short_t])
            meta = {"key": f"EU_{variant}_{name}", "series_id": name, "unit": "percentage_points"}
            eu_spreads[f"{variant}:{name}"] = level_profile(rows, 0, 0.0, meta, True, True)
    eu_c6 = {}
    for variant, by_date in MCP_EU.items():
        diffs, compared = [], 0
        for day, tenors in by_date.items():
            for tenor, served in tenors.items():
                got = dict(eu[variant][tenor]).get(date.fromisoformat(day))
                compared += 1
                if got is None or abs(got - served) > ECB_TOLERANCE:
                    diffs.append([day, tenor, served, got])
        eu_c6[variant] = {"compared": compared, "differ": diffs}

    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "series": series,
        "revisions": revisions,
        "eu_series": eu_series,
        "eu_spreads": eu_spreads,
        "c6": {"fred": c6, "ecb": eu_c6},
    }


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    lines.append(f"C6 FRED: {frozen['c6']['fred']}")
    lines.append(f"C6 BCE: {frozen['c6']['ecb']}")
    s = frozen["series"]
    for key, e in s.items():
        lines.append(
            f"{key} ({e['series_id']}, {e['group']}, {e['unit']}, rate_like={e['rate_like']}): "
            f"{e['first']} -> {e['last']}, {e['values']} valeurs, {e['missing']} sans valeur, "
            f"ecart median {e['median_gap_days']} j = {e['native']} (registre {e['registry_frequency']}) ; "
            f"min {e['min']} max {e['max']} ; rang {e['percentile_full']} / 10 ans {e['percentile_10y']} ; "
            f"fins d'annee {e['trend_year_ends']} ; taille {e['size_native_or_weekly']} "
            f"(mois {e['size_monthly']}) ; lecture {e['read_seconds']} s"
        )
    mismatch = [k for k, e in s.items() if e["native"] != e["registry_frequency"]]
    lines.append(f"C0: frequence lue != registre : {mismatch or '-'}")
    epu = s.get("POLICY_UNCERTAINTY_DAILY")
    if epu:
        lines.append(f"C0: incertitude quotidienne ecart median {epu['median_gap_days']}, "
                     f"sans valeur {epu['missing']}")
    levels = {k: e for k, e in s.items() if not e["rate_like"]}
    non_pos = [k for k, e in levels.items() if e["min"][1] <= 0]
    lines.append(f"C1: {len(levels)} series non rate_like, {len(non_pos)} a <= 0 (pas de %) : {non_pos}")
    rate_zero = [k for k, e in s.items() if e["rate_like"] and e["min"][1] <= 0]
    lines.append(f"C1: rate_like a <= 0 : {rate_zero}")
    long_ = {k: e for k, e in s.items() if e["years"] >= MIN_YEARS}
    wide = [k for k, e in long_.items() if abs(e["percentile_full"] - e["percentile_10y"]) > PERCENTILE_GAP]
    lines.append(f"C2a: {len(wide)} sur {len(long_)} series de {MIN_YEARS} ans et plus au-dela de "
                 f"{PERCENTILE_GAP} pts : {wide} (seuil un tiers : {len(long_) / 3:.1f})")
    trend = [k for k, e in levels.items()
             if sum(r >= TREND_RANK for _, r in e["trend_year_ends"] or []) >= TREND_YEARS]
    lines.append(f"C2b: {len(trend)} serie(s) de tendance (>= {TREND_YEARS} fins d'annee sur 10 "
                 f"au {TREND_RANK}e centile) : {trend}")
    for sid, r in frozen["revisions"].items():
        lines.append(f"C3 {sid}: {r}")
    flagged = [sid for sid, r in frozen["revisions"].items()
               if r.get("ratio") is not None and r["ratio"] >= REVISION_RATIO]
    lines.append(f"C3: rapport >= {REVISION_RATIO} : {flagged}")
    eu = frozen["eu_series"]
    for key, e in eu.items():
        lines.append(f"EU {key}: {e['first']} -> {e['last']}, {e['values']} valeurs, {e['native']}, "
                     f"min {e['min']} max {e['max']}, sous zero {e['below_zero_values']}, "
                     f"rang {e['percentile_full']} / 10 ans {e['percentile_10y']}, taille {e['size_native_or_weekly']}")
    eu_zero = [k for k, e in eu.items() if e["min"][1] <= 0]
    lines.append(f"C1 EU: {len(eu_zero)} sur {len(eu)} maturites passees a <= 0")
    eu_wide = [k for k, e in eu.items() if e["years"] >= MIN_YEARS
               and abs(e["percentile_full"] - e["percentile_10y"]) > PERCENTILE_GAP]
    lines.append(f"C2a EU: {len(eu_wide)} sur {sum(e['years'] >= MIN_YEARS for e in eu.values())} : {eu_wide}")
    for key, e in frozen["eu_spreads"].items():
        lines.append(f"C4 {key}: naif {e['episodes_naive_count']}, fusionne {len(e['episodes_merged'])} ; "
                     f"episodes de 20 seances et plus {[x for x in e['episodes_merged'] if x[2] >= 20]} ; "
                     f"taille {e['size_native_or_weekly']}")
    allsize = {**{k: e["size_native_or_weekly"] for k, e in s.items()},
               **{f"EU {k}": e["size_native_or_weekly"] for k, e in eu.items()},
               **{f"EU {k}": e["size_native_or_weekly"] for k, e in frozen["eu_spreads"].items()}}
    heaviest = max(allsize.items(), key=lambda kv: kv[1])
    lines.append(f"C5: plus lourd {heaviest[0]} {heaviest[1]} o (plafond {SIZE_LIMIT})")
    reads = [e["read_seconds"] for e in list(s.values()) + list(eu.values())]
    lines.append(f"C5: lecture la plus longue {max(reads)} s")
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
