"""Phase 0 de D22 — les onze secteurs Yahoo, lus en même temps ou l'un après l'autre.

Protocole : `docs/phase0/secteurs-lecture-simultanee.md` (§0 à §3 commités
avant la lecture, `56dcad1`).

    python -m scripts.measure_secteurs_simultanes --fetch   # poste : lit Yahoo, écrit le gel
    python -m scripts.measure_secteurs_simultanes           # relit le gel, applique C1 à C3

Sans `--fetch`, aucun réseau. Gel absent : sortie 3, rien d'écrit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "secteurs-lecture-simultanee-gel.json"
OUT = DOCS / "secteurs-lecture-simultanee.json"

#: Protocole §1 : `None` = sans borne (la route d'aujourd'hui).
MODES: dict[str, int | None] = {
    "simultane": None,
    "borne3": 3,
    "borne2": 2,
    "sequentiel": 1,
}
ROUNDS_PER_MODE = 5
PAUSE_S = 3.0
#: Protocole §2, C3 : dans cet ordre, la première qui tient.
C3_ORDER = ("borne3", "borne2", "sequentiel")
C3_MEDIAN_MAX_S = 15.0
C3_WORST_BELOW_S = 20.0


# --- Lecture (poste seulement) ------------------------------------------------


class _Count401(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.n = 0

    def emit(self, record: logging.LogRecord) -> None:
        if "401" in record.getMessage():
            self.n += 1


def _one_sector(svc: Any, key: str) -> dict[str, Any]:
    try:
        out = svc._fetch_sector_sync(key)
    except Exception as e:  # noqa: BLE001 — c'est ce qu'on compte
        return {"outcome": "exception", "error": f"{type(e).__name__}: {str(e)[:200]}"}
    return {"outcome": "ok" if out is not None else "none"}


async def _sectors(svc: Any, keys: tuple[str, ...], bound: int | None) -> dict[str, Any]:
    if bound is None:
        got = await asyncio.gather(
            *(asyncio.to_thread(_one_sector, svc, k) for k in keys)
        )
        return dict(zip(keys, got))
    sem = asyncio.Semaphore(bound)

    async def one(k: str) -> dict[str, Any]:
        async with sem:
            return await asyncio.to_thread(_one_sector, svc, k)

    got = await asyncio.gather(*(one(k) for k in keys))
    return dict(zip(keys, got))


async def fetch() -> dict[str, Any]:
    from app.cache import Cache
    from app.routes.discovery import _etf_series
    from app.services import sector_performance, yahoo_discovery
    from app.services.yahoo_discovery import YahooDiscoveryService
    from app.services.yfinance_service import YFinanceService

    cache = Cache()  # jamais connecté : chaque lecture va chez Yahoo
    yfsvc = YFinanceService(cache=cache)
    svc = YahooDiscoveryService(cache=cache)
    counter = _Count401()
    logging.getLogger("yfinance").addHandler(counter)
    keys = tuple(yahoo_discovery.SECTOR_KEYS)
    names = list(MODES)
    rounds: list[dict[str, Any]] = []
    try:
        for cycle in range(ROUNDS_PER_MODE):
            for k in range(len(names)):
                mode = names[(k + cycle) % len(names)]
                t0 = time.monotonic()
                series = await asyncio.gather(
                    *(_etf_series(yfsvc, s) for s in sector_performance.PANEL)
                )
                t1 = time.monotonic()
                counter.n = 0
                per_sector = await _sectors(svc, keys, MODES[mode])
                t2 = time.monotonic()
                rounds.append({
                    "cycle": cycle,
                    "mode": mode,
                    "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "series_served": sum(1 for s in series if "rows" in s),
                    "series_s": round(t1 - t0, 2),
                    "sectors_s": round(t2 - t1, 2),
                    "log_401": counter.n,
                    "sectors": per_sector,
                })
                sys.stdout.write(
                    f"{cycle} {mode}: "
                    f"{sum(1 for v in per_sector.values() if v['outcome'] == 'ok')}/11 "
                    f"{t2 - t0:.1f}s\n"
                )
                await asyncio.sleep(PAUSE_S)
    finally:
        logging.getLogger("yfinance").removeHandler(counter)
        await yfsvc.close()
        await svc.close()
    import yfinance

    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "yfinance": yfinance.__version__,
        "sector_keys": list(keys),
        "rounds": rounds,
    }


# --- Mesure (relit le gel, aucun réseau) --------------------------------------


def measure(gel: dict[str, Any]) -> dict[str, Any]:
    n_keys = len(gel["sector_keys"])
    per_mode: dict[str, Any] = {}
    for mode in MODES:
        rs = [r for r in gel["rounds"] if r["mode"] == mode]
        ok = [sum(1 for v in r["sectors"].values() if v["outcome"] == "ok") for r in rs]
        totals = [r["series_s"] + r["sectors_s"] for r in rs]
        per_mode[mode] = {
            "rounds": len(rs),
            "ok_per_round": ok,
            "full_rounds": sum(1 for n in ok if n == n_keys),
            "refused_total": sum(n_keys - n for n in ok),
            "log_401_total": sum(r["log_401"] for r in rs),
            "errors": sorted({v.get("error") for r in rs for v in r["sectors"].values()
                              if v.get("error")}),
            "sectors_s": [r["sectors_s"] for r in rs],
            "total_s_median": round(statistics.median(totals), 2) if totals else None,
            "total_s_worst": round(max(totals), 2) if totals else None,
        }
    sim = per_mode["simultane"]
    c1 = any(n < n_keys for n in sim["ok_per_round"])
    seq = per_mode["sequentiel"]
    c2 = seq["rounds"] == ROUNDS_PER_MODE and seq["full_rounds"] == ROUNDS_PER_MODE
    chosen = None
    if c1 and c2:
        for mode in C3_ORDER:
            m = per_mode[mode]
            if (m["rounds"] == ROUNDS_PER_MODE
                    and m["full_rounds"] == ROUNDS_PER_MODE
                    and m["total_s_median"] <= C3_MEDIAN_MAX_S
                    and m["total_s_worst"] < C3_WORST_BELOW_S):
                chosen = mode
                break
    return {
        "read_at": gel["read_at"],
        "yfinance": gel["yfinance"],
        "modes": per_mode,
        "c1": {"verdict": "passe" if c1 else "non_reproduit"},
        "c2": {"verdict": "passe" if c2 else "echoue"},
        "c3": {"chosen": chosen,
               "verdict": "passe" if chosen else ("sans_objet" if not (c1 and c2) else "echoue")},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--json", default=str(OUT))
    a = ap.parse_args(argv)
    if a.fetch:
        gel = asyncio.run(fetch())
        FROZEN.write_text(
            json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        sys.stdout.write(f"gel ecrit : {len(gel['rounds'])} manches\n")
        return 0
    if not FROZEN.exists():
        sys.stderr.write("gel absent : rien a mesurer\n")
        return 3
    res = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    Path(a.json).write_text(
        json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    for mode, m in res["modes"].items():
        sys.stdout.write(
            f"{mode}: {m['ok_per_round']} mediane {m['total_s_median']}s "
            f"pire {m['total_s_worst']}s 401={m['log_401_total']}\n"
        )
    for c in ("c1", "c2", "c3"):
        sys.stdout.write(f"{c}: {res[c]['verdict']}\n")
    sys.stdout.write(f"lecture choisie : {res['c3']['chosen']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
