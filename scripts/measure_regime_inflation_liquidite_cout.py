"""Lot 10c-1b — le coût de lecture des deux axes : à la requête ou au rafraîchissement.

Protocole et règle : `docs/phase0/regime-inflation-liquidite.md` §3, commités
(`6ad7a04`) AVANT que ce script existe.

Le poste n'a pas `FRED_API_KEY` : FRED se lit sur `fredgraph.csv` (la même
base, recoupée au §1.1). L'entrée de cache de `FredClient` est reconstruite au
format de `series/observations` pour en mesurer la taille et la relecture.
Les deux bornes à froid de production (MCP) sont relues dans
`docs/phase0/regime-inflation-liquidite-cout-mcp.json`, figées à la main.

Usage : `python -m scripts.measure_regime_inflation_liquidite_cout`
Écrit `docs/phase0/regime-inflation-liquidite-cout.json`.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.macro_extended import (  # noqa: E402
    NET_LIQUIDITY_MIN_START,
    compute_net_liquidity,
)
from app.services.macro_inflation_liquidity import SERIES, describe_axes  # noqa: E402

RESULT_FILE = ROOT / "docs" / "phase0" / "regime-inflation-liquidite-cout.json"
MCP_FILE = ROOT / "docs" / "phase0" / "regime-inflation-liquidite-cout-mcp.json"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"

#: §3.1 — les onze identifiants distincts.
IDS = (
    "CPIAUCSL", "CPILFESL", "PCEPI", "T5YIE", "T10YIE", "T5YIFR",
    "WALCL", "WRESBAL", "M2SL", "WDTGAL", "RRPONTSYD",
)

#: §3.3 — la règle, fixée avant la mesure.
MAX_COLD_S = 10.0
MAX_WARM_S = 0.3
MAX_ENTRY_BYTES = 1_000_000
REPEATS = 20


def _out(text: str) -> None:
    # ASCII seul sur la sortie standard : la console du poste est en cp1252.
    sys.stdout.write(text.encode("ascii", "replace").decode() + "\n")
    sys.stdout.flush()


def fetch(series_id: str) -> tuple[str, bytes, float]:
    from curl_cffi import requests as cr

    t0 = time.perf_counter()
    resp = cr.get(FRED_CSV.format(series_id), impersonate="chrome124", timeout=60)
    resp.raise_for_status()
    return series_id, resp.content, time.perf_counter() - t0


def parse(raw: bytes) -> list[tuple[str, str]]:
    lines = raw.decode("utf-8").splitlines()[1:]
    return [tuple(line.split(",", 1)) for line in lines if line]  # type: ignore[misc]


def as_fred_payload(rows: list[tuple[str, str]], today: str) -> dict[str, Any]:
    """L'entrée que `FredClient._get` cache : le JSON de `series/observations`
    (tri décroissant, comme `sort_order=desc`)."""
    obs = [
        {"realtime_start": today, "realtime_end": today, "date": d, "value": v}
        for d, v in reversed(rows)
    ]
    return {
        "realtime_start": today, "realtime_end": today,
        "observation_start": "1600-01-01", "observation_end": "9999-12-31",
        "units": "lin", "output_type": 1, "file_type": "json",
        "order_by": "observation_date", "sort_order": "desc",
        "count": len(obs), "offset": 0, "limit": 100000,
        "observations": obs,
    }


def history(payload: dict[str, Any]) -> list[tuple[date, float]]:
    """Ce que fait `FredClient._parse_history` : « . » sauté, tri croissant."""
    out = [
        (date.fromisoformat(o["date"]), float(o["value"]))
        for o in payload["observations"]
        if o["value"] not in ("", ".")
    ]
    out.sort(key=lambda x: x[0])
    return out


def warm_pass(entries: dict[str, str]) -> float:
    """Une requête servie depuis le cache : relecture JSON, parse, calcul."""
    t0 = time.perf_counter()
    h = {sid: history(json.loads(txt)) for sid, txt in entries.items()}
    raw: dict[str, list[tuple[date, float]]] = {}
    for key, (_axis, sid, _freq) in SERIES.items():
        if key == "NET_LIQUIDITY":
            parts = [
                [(d, v) for d, v in h[s] if d >= NET_LIQUIDITY_MIN_START]
                for s in ("WALCL", "WDTGAL", "RRPONTSYD")
            ]
            pts, _skipped = compute_net_liquidity(*parts)
            raw[key] = [(date.fromisoformat(p["date"]), p["value"]) for p in pts]
        else:
            raw[key] = h[sid]
    describe_axes(raw)
    return time.perf_counter() - t0


def main() -> int:
    today = datetime.now(timezone.utc).date().isoformat()

    _out("froid, en serie")
    seq: dict[str, Any] = {}
    t0 = time.perf_counter()
    for sid in IDS:
        _sid, raw, dt = fetch(sid)
        seq[sid] = {"seconds": round(dt, 3), "csv_bytes": len(raw)}
        _out(f"  {sid}: {dt:.2f} s, {len(raw)} o")
    seq_total = time.perf_counter() - t0

    _out("froid, en parallele (11)")
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(IDS)) as ex:
        par = list(ex.map(fetch, IDS))
    par_total = time.perf_counter() - t0
    _out(f"  total {par_total:.2f} s")

    entries: dict[str, str] = {}
    sizes: dict[str, Any] = {}
    for sid, raw, _dt in par:
        rows = parse(raw)
        txt = json.dumps(as_fred_payload(rows, today), default=str)
        entries[sid] = txt
        sizes[sid] = {"observations": len(rows), "cache_entry_bytes": len(txt.encode())}

    warm_pass(entries)  # premier passage : imports et caches de Python
    warm = [warm_pass(entries) for _ in range(REPEATS)]
    warm_median = statistics.median(warm)
    _out(f"chaud : mediane {warm_median * 1000:.1f} ms sur {REPEATS}")

    mcp = json.loads(MCP_FILE.read_text(encoding="utf-8"))
    mcp_max = max(p["upper_bound_seconds"] for p in mcp["probes"])
    largest = max(s["cache_entry_bytes"] for s in sizes.values())
    checks = {
        "cold_le_10s": max(par_total, mcp_max) <= MAX_COLD_S,
        "warm_le_0_3s": warm_median <= MAX_WARM_S,
        "entry_le_1mb": largest <= MAX_ENTRY_BYTES,
    }
    verdict = "request_time" if all(checks.values()) else "refresh"

    result = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "protocol_commit": "6ad7a04",
        "rule": {
            "max_cold_s": MAX_COLD_S,
            "max_warm_s": MAX_WARM_S,
            "max_entry_bytes": MAX_ENTRY_BYTES,
        },
        "cold_sequential": {"total_seconds": round(seq_total, 3), "series": seq},
        "cold_parallel_total_seconds": round(par_total, 3),
        "cold_mcp_upper_bound_seconds": mcp_max,
        "cache_entries": sizes,
        "largest_cache_entry_bytes": largest,
        "cache_entries_total_bytes": sum(s["cache_entry_bytes"] for s in sizes.values()),
        "warm_seconds": {
            "median": round(warm_median, 4),
            "max": round(max(warm), 4),
            "repeats": REPEATS,
        },
        "checks": checks,
        "verdict": verdict,
    }
    RESULT_FILE.write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    _out(f"plus grosse entree {largest} o ; verdict {verdict} {checks}")
    _out(f"ecrit {RESULT_FILE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
