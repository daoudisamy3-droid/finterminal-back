"""Phase 0 de D22 — les onze secteurs Yahoo, lus en même temps ou l'un après l'autre.

Protocole : `docs/phase0/secteurs-lecture-simultanee.md` (§0 à §3 commités
avant la lecture, `56dcad1`).

    python -m scripts.measure_secteurs_simultanes --fetch        # poste : 20 manches à chaud
    python -m scripts.measure_secteurs_simultanes --fetch-cold   # poste : 20 manches à froid (§2 bis)
    python -m scripts.measure_secteurs_simultanes                # relit les gels, C1 à C3 bis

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
FROZEN_COLD = DOCS / "secteurs-lecture-simultanee-froid-gel.json"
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


def _order() -> list[tuple[int, str]]:
    """Protocole §1 : le mode `k` du cycle `c` est `MODES[(k + c) % 4]`."""
    names = list(MODES)
    return [(c, names[(k + c) % len(names)])
            for c in range(ROUNDS_PER_MODE) for k in range(len(names))]


async def _round(yfsvc: Any, svc: Any, counter: _Count401, cycle: int, mode: str) -> dict[str, Any]:
    """Une manche (§1) : les onze séries comme la route, puis les onze secteurs."""
    from app.routes.discovery import _etf_series
    from app.services import sector_performance, yahoo_discovery

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    t0 = time.monotonic()
    series = await asyncio.gather(
        *(_etf_series(yfsvc, s) for s in sector_performance.PANEL)
    )
    t1 = time.monotonic()
    counter.n = 0
    per_sector = await _sectors(svc, tuple(yahoo_discovery.SECTOR_KEYS), MODES[mode])
    t2 = time.monotonic()
    return {
        "cycle": cycle,
        "mode": mode,
        "started_at": started,
        "series_served": sum(1 for s in series if "rows" in s),
        "series_s": round(t1 - t0, 2),
        "sectors_s": round(t2 - t1, 2),
        "log_401": counter.n,
        "sectors": per_sector,
    }


async def _session(plan: list[tuple[int, str]]) -> list[dict[str, Any]]:
    """Les manches de `plan` dans CE processus, sur deux services construits une fois."""
    from app.cache import Cache
    from app.services.yahoo_discovery import YahooDiscoveryService
    from app.services.yfinance_service import YFinanceService

    cache = Cache()  # jamais connecté : chaque lecture va chez Yahoo
    yfsvc = YFinanceService(cache=cache)
    svc = YahooDiscoveryService(cache=cache)
    counter = _Count401()
    logging.getLogger("yfinance").addHandler(counter)
    rounds: list[dict[str, Any]] = []
    try:
        for i, (cycle, mode) in enumerate(plan):
            r = await _round(yfsvc, svc, counter, cycle, mode)
            rounds.append(r)
            ok = sum(1 for v in r["sectors"].values() if v["outcome"] == "ok")
            sys.stderr.write(f"{cycle} {mode}: {ok}/11 {r['series_s'] + r['sectors_s']:.1f}s\n")
            if i < len(plan) - 1:
                await asyncio.sleep(PAUSE_S)
    finally:
        logging.getLogger("yfinance").removeHandler(counter)
        await yfsvc.close()
        await svc.close()
    return rounds


def _header() -> dict[str, Any]:
    import yfinance

    from app.services import yahoo_discovery

    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "yfinance": yfinance.__version__,
        "sector_keys": list(yahoo_discovery.SECTOR_KEYS),
    }


def fetch() -> dict[str, Any]:
    """§1 : vingt manches à chaud, dans un seul processus."""
    rounds = asyncio.run(_session(_order()))
    return {**_header(), "rounds": rounds}


#: Marque la ligne de résultat d'une manche à froid sur la sortie standard :
#: la configuration de l'application y écrit aussi.
_MARK = "MANCHE "


def fetch_cold() -> dict[str, Any]:
    """§2 bis : vingt manches à froid, chacune dans un processus Python neuf."""
    import subprocess

    rounds: list[dict[str, Any]] = []
    plan = _order()
    for i, (cycle, mode) in enumerate(plan):
        proc = subprocess.run(
            [sys.executable, "-m", "scripts.measure_secteurs_simultanes",
             "--one-round", mode, "--cycle", str(cycle)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=120,
        )
        line = next((ln for ln in proc.stdout.splitlines() if ln.startswith(_MARK)), None)
        if line is None:
            # Une manche qui n'a rien rendu est nommée, pas comptée comme lue.
            rounds.append({"cycle": cycle, "mode": mode, "process_failed": True,
                           "returncode": proc.returncode,
                           "stderr_tail": proc.stderr[-300:]})
        else:
            rounds.append(json.loads(line[len(_MARK):]))
        sys.stderr.write(f"froid {cycle} {mode}: rc={proc.returncode}\n")
        if i < len(plan) - 1:
            time.sleep(PAUSE_S)
    return {**_header(), "cold": True, "rounds": rounds}


# --- Mesure (relit le gel, aucun réseau) --------------------------------------


def _per_mode(gel: dict[str, Any]) -> dict[str, Any]:
    n_keys = len(gel["sector_keys"])
    per_mode: dict[str, Any] = {}
    for mode in MODES:
        rs = [r for r in gel["rounds"] if r["mode"] == mode]
        # Un processus qui n'a rien rendu compte 0 secteur lu, pas une absence.
        ok = [0 if r.get("process_failed")
              else sum(1 for v in r["sectors"].values() if v["outcome"] == "ok")
              for r in rs]
        totals = [r["series_s"] + r["sectors_s"] for r in rs if not r.get("process_failed")]
        per_mode[mode] = {
            "rounds": len(rs),
            "ok_per_round": ok,
            "full_rounds": sum(1 for n in ok if n == n_keys),
            "refused_total": sum(n_keys - n for n in ok),
            "process_failed": sum(1 for r in rs if r.get("process_failed")),
            "log_401_total": sum(r.get("log_401", 0) for r in rs),
            "refused_keys": sorted({k for r in rs for k, v in (r.get("sectors") or {}).items()
                                    if v["outcome"] != "ok"}),
            "errors": sorted({v.get("error") for r in rs
                              for v in (r.get("sectors") or {}).values() if v.get("error")}),
            "total_s_median": round(statistics.median(totals), 2) if totals else None,
            "total_s_worst": round(max(totals), 2) if totals else None,
        }
    return per_mode


def _holds(m: dict[str, Any]) -> bool:
    return m["rounds"] == ROUNDS_PER_MODE and m["full_rounds"] == ROUNDS_PER_MODE


def _fast(m: dict[str, Any]) -> bool:
    return (m["total_s_median"] is not None
            and m["total_s_median"] <= C3_MEDIAN_MAX_S
            and m["total_s_worst"] < C3_WORST_BELOW_S)


def measure(gel: dict[str, Any], cold: dict[str, Any] | None = None) -> dict[str, Any]:
    hot = _per_mode(gel)
    c1 = any(n < len(gel["sector_keys"]) for n in hot["simultane"]["ok_per_round"])
    c2 = _holds(hot["sequentiel"])
    chosen = None
    if c1 and c2:
        chosen = next((m for m in C3_ORDER if _holds(hot[m]) and _fast(hot[m])), None)
    out: dict[str, Any] = {
        "read_at": gel["read_at"],
        "yfinance": gel["yfinance"],
        "modes": hot,
        "c1": {"verdict": "passe" if c1 else "non_reproduit"},
        "c2": {"verdict": "passe" if c2 else "echoue"},
        "c3": {"chosen": chosen,
               "verdict": "passe" if chosen else ("sans_objet" if not (c1 and c2) else "echoue")},
    }
    if cold is None:
        return out
    # §2 bis : C3 bis remplace C3 pour le choix.
    cm = _per_mode(cold)
    c1b = any(n < len(cold["sector_keys"]) for n in cm["simultane"]["ok_per_round"])
    c2b = _holds(cm["sequentiel"])
    chosen_b = next(
        (m for m in C3_ORDER if _holds(cm[m]) and _holds(hot[m]) and _fast(cm[m])), None
    )
    out.update({
        "cold_read_at": cold["read_at"],
        "cold_modes": cm,
        "c1_bis": {"verdict": "passe" if c1b else "non_reproduit"},
        "c2_bis": {"verdict": "passe" if c2b else "echoue"},
        "c3_bis": {"chosen": chosen_b, "verdict": "passe" if chosen_b else "echoue"},
    })
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--fetch-cold", action="store_true")
    ap.add_argument("--one-round", choices=list(MODES))
    ap.add_argument("--cycle", type=int, default=0)
    ap.add_argument("--json", default=str(OUT))
    a = ap.parse_args(argv)
    if a.one_round:
        (r,) = asyncio.run(_session([(a.cycle, a.one_round)]))
        # ASCII : la console du poste est en cp1252 (doctrine).
        sys.stdout.write(_MARK + json.dumps(r) + "\n")
        return 0
    if a.fetch or a.fetch_cold:
        gel = fetch_cold() if a.fetch_cold else fetch()
        target = FROZEN_COLD if a.fetch_cold else FROZEN
        target.write_text(
            json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        sys.stdout.write(f"gel ecrit : {len(gel['rounds'])} manches\n")
        return 0
    if not FROZEN.exists():
        sys.stderr.write("gel absent : rien a mesurer\n")
        return 3
    cold = json.loads(FROZEN_COLD.read_text(encoding="utf-8")) if FROZEN_COLD.exists() else None
    res = measure(json.loads(FROZEN.read_text(encoding="utf-8")), cold)
    Path(a.json).write_text(
        json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    for label, key in (("chaud", "modes"), ("froid", "cold_modes")):
        for mode, m in (res.get(key) or {}).items():
            sys.stdout.write(
                f"{label} {mode}: {m['ok_per_round']} mediane {m['total_s_median']}s "
                f"pire {m['total_s_worst']}s 401={m['log_401_total']}\n"
            )
    for c in ("c1", "c2", "c3", "c1_bis", "c2_bis", "c3_bis"):
        if c in res:
            sys.stdout.write(f"{c}: {res[c]['verdict']}\n")
    final = res.get("c3_bis", res["c3"])["chosen"]
    sys.stdout.write(f"lecture choisie : {final}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
