"""Lot 10c-0 — inflation et liquidité : quelles séries, et quel passé pour le percentile.

Le protocole est fixé dans `docs/phase0/regime-inflation-liquidite.md` §0,
commité seul (`e43640b`) AVANT que ce script existe. Ce script ne décide rien
que la règle §0.3 ne dise : il lit, compte les épisodes, applique la règle, et
SEULEMENT ENSUITE lit les positions actuelles.

FRED sans clé : le poste n'a pas `FRED_API_KEY`, les séries sont lues sur
`fredgraph.csv`, l'export public de la même base (recoupé au MCP
`macro_us_series`, cf. le document).

Usage : `python -m scripts.measure_regime_inflation_liquidite`
Écrit `docs/phase0/regime-inflation-liquidite.json`.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.macro_extended import (  # noqa: E402
    EXTENDED_SERIES,
    NET_LIQUIDITY_MIN_START,
    compute_net_liquidity,
)
from app.services.multpl import describe_position  # noqa: E402

RESULT_FILE = ROOT / "docs" / "phase0" / "regime-inflation-liquidite.json"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"

#: §0.3 — seuil d'épisodes, écrit avant de compter.
MIN_EPISODES = 10

#: §0.1 — (axe, clé, identifiant FRED, fréquence). `NET_LIQUIDITY` est
#: composée de trois séries par `compute_net_liquidity`.
SERIES: tuple[tuple[str, str, str, str], ...] = (
    ("inflation", "CPI", "CPIAUCSL", "monthly"),
    ("inflation", "CORE_CPI", "CPILFESL", "monthly"),
    ("inflation", "PCE", "PCEPI", "monthly"),
    ("inflation", "BREAKEVEN_5Y", "T5YIE", "daily"),
    ("inflation", "BREAKEVEN_10Y", "T10YIE", "daily"),
    ("inflation", "FORWARD_INFLATION_5Y5Y", "T5YIFR", "daily"),
    ("liquidity", "NET_LIQUIDITY", "WALCL-WDTGAL-RRPONTSYD", "weekly"),
    ("liquidity", "FED_BALANCE_SHEET", "WALCL", "weekly"),
    ("liquidity", "RESERVES", "WRESBAL", "weekly"),
    ("liquidity", "M2", "M2SL", "monthly"),
)

#: Clés de `CORE_SERIES` sans `SeriesSpec` : niveaux d'indice ou de stock.
CORE_NOT_RATE_LIKE = {"CPI", "CORE_CPI", "PCE", "M2", "NET_LIQUIDITY"}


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


def rate_like(key: str) -> bool:
    """§0.1 : la transformation se lit dans le registre, jamais au cas par cas."""
    if key in CORE_NOT_RATE_LIKE:
        return False
    return EXTENDED_SERIES[key].rate_like


def _minus_12_months(d: date) -> date:
    return d.replace(year=d.year - 1)


def annual_change(
    obs: list[tuple[date, float]], frequency: str
) -> list[tuple[date, float]]:
    """Variation annuelle en %, la date d'il y a un an exacte ou rien."""
    by = dict(obs)
    out: list[tuple[date, float]] = []
    for d, v in obs:
        if frequency == "monthly":
            prev_d = _minus_12_months(d)
        elif frequency == "weekly":
            prev_d = d - timedelta(days=364)
        else:
            raise ValueError(frequency)
        prev = by.get(prev_d)
        if prev is None or prev == 0:
            continue
        out.append((d, round(100.0 * (v / prev - 1.0), 6)))
    return out


def episodes(values: list[float], median: float) -> int:
    """Franchissements montants de la médiane (§0.3).

    Un point égal à la médiane ne change pas le côté : on compte un passage
    strictement au-dessus depuis le dernier côté strict, qui était en dessous.
    """
    side = 0
    count = 0
    for v in values:
        s = 1 if v > median else (-1 if v < median else 0)
        if s == 0:
            continue
        if s == 1 and side == -1:
            count += 1
        side = s
    return count


def _points(series: list[tuple[date, float]]) -> list[dict[str, Any]]:
    return [{"date": d.isoformat(), "value": v} for d, v in series]


def read_all() -> tuple[dict[str, list[tuple[date, float]]], dict[str, Any]]:
    """Séries brutes (avant transformation) par clé, et leur provenance."""
    raw: dict[str, list[tuple[date, float]]] = {}
    prov: dict[str, Any] = {}
    cache: dict[str, list[tuple[date, float]]] = {}

    def get(sid: str) -> list[tuple[date, float]]:
        if sid not in cache:
            obs, sha = fetch_fred_csv(sid)
            cache[sid] = obs
            prov[sid] = {
                "sha256": sha,
                "first": obs[0][0].isoformat(),
                "last": obs[-1][0].isoformat(),
                "n": len(obs),
            }
            _out(f"  {sid}: {len(obs)} obs {obs[0][0]} -> {obs[-1][0]}")
        return cache[sid]

    for _axis, key, sid, _freq in SERIES:
        if key == "NET_LIQUIDITY":
            pts, skipped = compute_net_liquidity(
                [(d, v) for d, v in get("WALCL") if d >= NET_LIQUIDITY_MIN_START],
                [(d, v) for d, v in get("WDTGAL") if d >= NET_LIQUIDITY_MIN_START],
                [(d, v) for d, v in get("RRPONTSYD") if d >= NET_LIQUIDITY_MIN_START],
            )
            raw[key] = [(date.fromisoformat(p["date"]), p["value"]) for p in pts]
            prov["NET_LIQUIDITY"] = {"skipped_wednesdays": len(skipped)}
        else:
            raw[key] = get(sid)
    return raw, prov


def transform(raw: dict[str, list[tuple[date, float]]]) -> dict[str, list[tuple[date, float]]]:
    out = {}
    for _axis, key, _sid, freq in SERIES:
        out[key] = raw[key] if rate_like(key) else annual_change(raw[key], freq)
    return out


def depth(raw, tr) -> dict[str, Any]:
    res = {}
    for axis, key, sid, freq in SERIES:
        t = tr[key]
        res[key] = {
            "axis": axis,
            "fred_id": sid,
            "frequency": freq,
            "rate_like": rate_like(key),
            "quantity": "level" if rate_like(key) else "annual_change_pct",
            "raw_first": raw[key][0][0].isoformat(),
            "raw_n": len(raw[key]),
            "first": t[0][0].isoformat(),
            "last": t[-1][0].isoformat(),
            "n": len(t),
            "years": round((t[-1][0] - t[0][0]).days / 365.25, 2),
        }
    return res


def common_starts(tr) -> dict[str, date]:
    starts: dict[str, date] = {}
    for axis, key, _sid, _freq in SERIES:
        first = tr[key][0][0]
        starts[axis] = max(starts.get(axis, first), first)
    return starts


def base_values(tr, key: str, base: str, starts: dict[str, date], axis: str):
    if base == "H":
        return tr[key]
    return [(d, v) for d, v in tr[key] if d >= starts[axis]]


def count_episodes(tr, starts) -> dict[str, Any]:
    """Épisodes sous H et sous C. N'utilise QUE la médiane de la base."""
    res = {}
    for axis, key, _sid, _freq in SERIES:
        row = {}
        for base in ("H", "C"):
            vals = [v for _d, v in base_values(tr, key, base, starts, axis)]
            med = describe_position(
                [{"date": "", "value": v} for v in vals], None
            )["median"]
            row[base] = {
                "n": len(vals),
                "median": round(med, 4),
                "episodes": episodes(vals, med),
            }
        res[key] = row
    return res


def decide(eps) -> dict[str, Any]:
    """Règle §0.3, appliquée telle qu'écrite."""
    out = {}
    for axis in ("inflation", "liquidity"):
        keys = [k for a, k, _s, _f in SERIES if a == axis]
        min_c = min(eps[k]["C"]["episodes"] for k in keys)
        base = "C" if min_c >= MIN_EPISODES else "H"
        out[axis] = {
            "base": base,
            "min_episodes_on_C": min_c,
            "shared_base": base == "C",
            "few_episodes": [
                k for k in keys if eps[k][base]["episodes"] < MIN_EPISODES
            ],
        }
    return out


def positions(tr, starts, decision) -> dict[str, Any]:
    """§0.4 étape 4 — lu APRÈS la décision, jamais avant."""
    res = {}
    for axis, key, _sid, _freq in SERIES:
        last_d, last_v = tr[key][-1]
        row = {"date": last_d.isoformat(), "value": round(last_v, 4)}
        for base in ("H", "C"):
            pos = describe_position(
                _points(base_values(tr, key, base, starts, axis)), last_v
            )
            row[base] = {
                "percentile": pos["percentile"],
                "n": pos["n"],
                "first_date": pos["first_date"],
            }
        row["retained_base"] = decision[axis]["base"]
        res[key] = row
    return res


def main() -> int:
    _out("lecture FRED (fredgraph.csv)")
    raw, prov = read_all()
    tr = transform(raw)
    dep = depth(raw, tr)
    starts = common_starts(tr)
    eps = count_episodes(tr, starts)
    decision = decide(eps)
    for axis, d in decision.items():
        _out(f"decision {axis}: base {d['base']} (min episodes sur C = {d['min_episodes_on_C']})")
    pos = positions(tr, starts, decision)
    result = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "protocol_commit": "e43640b",
        "min_episodes": MIN_EPISODES,
        "provenance": prov,
        "depth": dep,
        "common_window_start": {a: d.isoformat() for a, d in starts.items()},
        "episodes": eps,
        "decision": decision,
        "positions": pos,
    }
    RESULT_FILE.write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    for key, p in pos.items():
        _out(
            f"  {key}: {p['value']} au {p['date']} | H {p['H']['percentile']} "
            f"(n {p['H']['n']}) | C {p['C']['percentile']} (n {p['C']['n']})"
        )
    _out(f"ecrit {RESULT_FILE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
