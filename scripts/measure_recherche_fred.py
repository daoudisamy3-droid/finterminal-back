"""Phase 0 de R27-0 — recherche libre de séries FRED (`fred/series/search`).

Protocole : `docs/phase0/recherche-fred.md` (commité avant ce script). Deux temps :

    python -m scripts.measure_recherche_fred --fetch   # réseau FRED, fige
    python -m scripts.measure_recherche_fred           # relit le figé

`--fetch` lit `FRED_API_KEY` (le `.env` du poste, par `app.config`) et sort en 3
sans rien écrire si la clé manque ou si FRED ne répond pas en 200 : un refus ne
doit jamais se lire « la recherche ne trouve pas ». La clé n'entre jamais dans
le gel — seule l'adresse sans `api_key` est gardée.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "recherche-fred-brut.json"
OUT = DOCS / "recherche-fred.json"

#: Protocole §1 — la série attendue est écrite avant toute lecture.
URL = "https://api.stlouisfed.org/fred/series/search"
PANEL: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("unemployment rate", ("UNRATE",)),
    ("consumer price index", ("CPIAUCSL",)),
    ("10-year treasury constant maturity", ("DGS10",)),
    ("effective federal funds rate", ("DFF", "FEDFUNDS")),
    ("real gross domestic product", ("GDPC1",)),
    ("M2 money stock", ("M2SL",)),
    ("initial jobless claims", ("ICSA",)),
    ("high yield option-adjusted spread", ("BAMLH0A0HYM2",)),
    ("10-year breakeven inflation rate", ("T10YIE",)),
    ("broad trade weighted dollar index", ("DTWEXBGS",)),
    ("WTI crude oil price", ("DCOILWTICO",)),
    ("total assets of the federal reserve", ("WALCL",)),
)
NO_MATCH = "zzqxjwv"
SIZE_QUERY = "unemployment rate"
SIZE_LIMIT = 100
LIMIT = 20
ORDERS = ("search_rank", "popularity")
PAUSE_S = 0.6
#: Protocole §3.
TOP = 5
C2_MIN_HITS = 10
C4_MAX_BYTES = 25_000
C7_MAX_SECONDS = 3.0
MCP_CAP_BYTES = 204_800
HEAD = ("count", "limit", "offset", "order_by")
ROW = ("id", "title", "frequency", "units", "observation_start", "observation_end", "popularity", "last_updated")


def compact(value: Any) -> int:
    """Octets du JSON compact, tel que Starlette le sert."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _filled(value: Any) -> bool:
    # `null ≠ 0` : un 0 est une mesure (popularité nulle), une chaîne vide est une absence.
    return value is not None and value != ""


def _rows(call: dict[str, Any]) -> list[dict[str, Any]]:
    body = call.get("body")
    rows = body.get("seriess") if isinstance(body, dict) else None
    return rows if isinstance(rows, list) else []


def _call(frozen: dict[str, Any], query: str, order: str, limit: int) -> dict[str, Any] | None:
    for c in frozen["calls"]:
        if (c["query"], c["order_by"], c["limit"]) == (query, order, limit):
            return c
    return None


def _well_formed(call: dict[str, Any] | None) -> bool:
    if call is None or call.get("status") != 200 or not isinstance(call.get("body"), dict):
        return False
    body = call["body"]
    return all(k in body for k in HEAD) and all(all(k in r for k in ROW) for r in _rows(call))


def _old(end: Any, today: date, years: int = 2) -> bool | None:
    try:
        d = date.fromisoformat(str(end))
    except ValueError:
        return None
    return (today - d).days > 365 * years


# ------------------------------------------------------------------ mesure


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    calls = frozen["calls"]
    queries = [q for q, _ in PANEL]
    expected = dict(PANEL)

    hits: dict[str, list[dict[str, Any]]] = {o: [] for o in ORDERS}
    for o in ORDERS:
        for q in queries:
            c = _call(frozen, q, o, LIMIT)
            ids = [r.get("id") for r in _rows(c)[:TOP]] if c else []
            hits[o].append({"query": q, "top": ids, "hit": any(e in ids for e in expected[q])})
    n_hit = {o: sum(h["hit"] for h in hits[o]) for o in ORDERS}
    # C3 : l'ordre qui retrouve le plus de séries ; à égalité, le défaut de FRED.
    chosen = max(ORDERS, key=lambda o: (n_hit[o], o == ORDERS[0]))

    c1 = bool(calls) and all(_well_formed(c) for c in calls)

    pages = [_call(frozen, q, chosen, LIMIT) for q in queries] + [_call(frozen, NO_MATCH, ORDERS[0], LIMIT)]
    sizes = [compact(_rows(c)) for c in pages if c is not None]
    worst = max(sizes) if sizes else None

    empty = _call(frozen, NO_MATCH, ORDERS[0], LIMIT)
    c5 = bool(empty) and empty.get("status") == 200 and isinstance(empty.get("body"), dict) \
        and empty["body"].get("count") == 0 and _rows(empty) == []

    rows20 = [r for q in queries for r in _rows(_call(frozen, q, chosen, LIMIT) or {})]
    complete = sum(1 for r in rows20 if _filled(r.get("observation_end")) and _filled(r.get("last_updated")))

    times = [c["elapsed_s"] for c in calls if isinstance(c.get("elapsed_s"), (int, float))]
    median_s = round(statistics.median(times), 3) if times else None

    read_day = datetime.fromisoformat(frozen["read_at"].replace("Z", "+00:00")).date()
    stale = [_old(r.get("observation_end"), read_day) for r in rows20]
    known = [s for s in stale if s is not None]

    big = _call(frozen, SIZE_QUERY, ORDERS[0], SIZE_LIMIT)
    big_rows = _rows(big) if big else []
    big_bytes = compact(big_rows) if big_rows else None
    per_row = big_bytes / len(big_rows) if big_rows else None
    pops = [r["popularity"] for r in rows20 if isinstance(r.get("popularity"), (int, float))]

    return {
        "calls": len(calls),
        "C1": c1,
        "relevance_hits": n_hit, "relevance": hits,
        "C2": max(n_hit.values()) >= C2_MIN_HITS,
        "C3_order": chosen,
        "C4_worst_bytes": worst, "C4": worst is not None and worst <= C4_MAX_BYTES,
        "C5": bool(c5),
        "C6_share": round(complete / len(rows20), 3) if rows20 else None,
        "C6": bool(rows20) and complete == len(rows20),
        "C7_median_s": median_s, "C7": median_s is not None and median_s <= C7_MAX_SECONDS,
        "stale_rows_share": round(sum(known) / len(known), 3) if known else None,
        "bytes_at_100": big_bytes, "rows_at_100": len(big_rows),
        "limit_within_mcp_cap": int(MCP_CAP_BYTES // per_row) if per_row else None,
        "popularity_min": min(pops) if pops else None, "popularity_max": max(pops) if pops else None,
    }


# ------------------------------------------------------------------ réseau


def plan() -> list[tuple[str, str, int]]:
    out = [(q, o, LIMIT) for q, _ in PANEL for o in ORDERS]
    out.append((NO_MATCH, ORDERS[0], LIMIT))
    out.append((SIZE_QUERY, ORDERS[0], SIZE_LIMIT))
    return out


def fetch(key: str | None) -> tuple[int, dict[str, Any] | None]:
    if not key:
        sys.stdout.write("FRED_API_KEY absente : rien n'est ecrit\n")
        return 3, None
    from curl_cffi import requests

    session = requests.Session(impersonate="chrome124")
    done: list[dict[str, Any]] = []
    for n, (query, order, limit) in enumerate(plan()):
        params = {"search_text": query, "order_by": order, "limit": limit, "file_type": "json"}
        if n:
            time.sleep(PAUSE_S)
        started = time.perf_counter()
        try:
            resp = session.get(URL, params={**params, "api_key": key}, timeout=60)
        except Exception as exc:  # noqa: BLE001 — tout échec réseau sort en 3, nommé
            sys.stdout.write(f"FRED injoignable : {type(exc).__name__}\n")
            return 3, None
        elapsed = round(time.perf_counter() - started, 3)
        if resp.status_code != 200:
            sys.stdout.write(f"FRED en {resp.status_code} sur « {query} » : rien n'est ecrit\n")
            return 3, None
        done.append({
            "query": query, "order_by": order, "limit": limit, "status": resp.status_code,
            "elapsed_s": elapsed, "url": f"{URL}?{'&'.join(f'{k}={v}' for k, v in params.items())}",
            "body": resp.json(),
        })
    read_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return 0, {"read_at": read_at, "endpoint": URL, "calls": done}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit FRED et fige")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        from app import config  # charge `.env` : la clé n'est lue que d'ici

        code, frozen = fetch(config.FRED_API_KEY)
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("pas de gel : lancer --fetch depuis le poste (FRED_API_KEY dans .env)\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(" | ".join(f"{c} {result[c]}" for c in ("C1", "C2", "C4", "C5", "C6", "C7")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
