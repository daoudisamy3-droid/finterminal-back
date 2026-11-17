"""Phase 0 de R37-0 — pairs « consultés aussi » (Yahoo recommendationsbysymbol).

Protocole : `docs/phase0/pairs-alternatifs.md` (commité avant ce script). Deux temps :

    python -m scripts.measure_pairs_alternatifs --fetch   # réseau Yahoo, fige
    python -m scripts.measure_pairs_alternatifs           # relit le figé

`--fetch` sort en 3 sans rien écrire si une lecture du panel ne répond pas en
200 : un refus réseau ne doit jamais se lire « Yahoo n'a pas de recommandation ».
Sans gel, la mesure sort en 3 aussi. Le témoin `/peers` est déjà figé, par le
MCP (`pairs-alternatifs-peers.json`).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
PEERS = DOCS / "pairs-alternatifs-peers.json"
FROZEN = DOCS / "pairs-alternatifs-brut.json"
OUT = DOCS / "pairs-alternatifs.json"

#: Protocole §1.
PANEL = [
    "EOG", "TMDX", "TTAN", "RIO", "AIXA.DE", "NVO", "CRWD", "VOXR", "NAVN",
    "6525.T", "RS", "MPWR", "KEX", "ARDX", "AAPL", "XOM", "ASML.AS", "NOVO-B.CO",
]
UNKNOWN = "ZZQXJWV.XX"
RECO_URL = "https://query2.finance.yahoo.com/v6/finance/recommendationsbysymbol/{}"
CHART_URL = "https://query2.finance.yahoo.com/v8/finance/chart/{}"
PAUSE_S = 0.5
#: Protocole §3.
C2_MIN = 14
C3_MIN_SHARE = 0.90
C4_MIN_MEDIAN = 0.40
C5_MAX_BYTES = 2_000
C5_MAX_MEDIAN_S = 1.5
C6_MIN = 15


# ------------------------------------------------------------------ lecture des réponses


def recommended(body: Any) -> list[str] | None:
    """Symboles recommandés dans l'ordre servi ; `None` si la forme n'est pas celle attendue."""
    try:
        res = body["finance"]["result"][0]
        rows = res["recommendedSymbols"]
    except (KeyError, IndexError, TypeError):
        return None
    if not isinstance(rows, list) or not all(isinstance(r, dict) and "symbol" in r for r in rows):
        return None
    return [r["symbol"] for r in rows]


def well_formed(symbol: str, read: dict[str, Any]) -> bool:
    """C1 : 200, `result[0].symbol` égal au symbole demandé, lignes `{symbol, score}`."""
    if read.get("status") != 200:
        return False
    body = read.get("body")
    syms = recommended(body)
    if syms is None:
        return False
    res = body["finance"]["result"][0]
    return res.get("symbol") == symbol and all("score" in r for r in res["recommendedSymbols"])


def suffix(symbol: str) -> str:
    return symbol.rsplit(".", 1)[1] if "." in symbol else ""


def _compact(body: Any) -> int:
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


# ------------------------------------------------------------------ mesure


def measure(frozen: dict[str, Any], peers: dict[str, Any]) -> dict[str, Any]:
    first, second = frozen["first"], frozen["second"]
    types = frozen["types"]
    per: dict[str, Any] = {}
    for s in PANEL:
        a = recommended(first[s].get("body")) or []
        b = recommended(second[s].get("body")) or []
        p = set(peers[s]["symbols"])
        absent = [r for r in a if r not in p]
        equities = [r for r in a if types.get(r) == "EQUITY"]
        per[s] = {
            "recommended": a,
            "types": [types.get(r) for r in a],
            "well_formed": well_formed(s, first[s]),
            "not_in_peers_share": round(len(absent) / len(a), 3) if a else None,
            "same_set_second_read": set(a) == set(b),
            "other_place": sum(1 for r in a if suffix(r) != suffix(s)),
            "peers_count": len(p),
            "equities": len(equities),
            "bytes": _compact(first[s].get("body")),
        }

    covered = [s for s in PANEL if per[s]["recommended"]]
    distinct = sorted({r for s in PANEL for r in per[s]["recommended"]})
    by_type: dict[str, int] = {}
    for r in distinct:
        t = types.get(r) or "null"
        by_type[t] = by_type.get(t, 0) + 1
    non_equity = sorted(r for r in distinct if types.get(r) != "EQUITY")
    c3_share = round(by_type.get("EQUITY", 0) / len(distinct), 3) if distinct else None
    # Un titre sans `/peers` compte 100 % (protocole §3, C4) ; un titre sans
    # recommandation n'entre pas dans la médiane : il n'apporte rien à comparer.
    apport = [per[s]["not_in_peers_share"] for s in covered]
    c4_median = round(statistics.median(apport), 3) if apport else None
    latencies = [r["elapsed_s"] for r in list(first.values()) + list(second.values())]
    lat_median = round(statistics.median(latencies), 3)
    max_bytes = max(per[s]["bytes"] for s in PANEL)
    stable = sum(1 for s in PANEL if per[s]["same_set_second_read"])
    counts = [len(per[s]["recommended"]) for s in PANEL]
    unknown = frozen["unknown"]
    empty_known = [first[s] for s in PANEL if not per[s]["recommended"]]
    c7 = (unknown["status"] != 200) or (recommended(unknown.get("body")) is None)
    non_us = ["AIXA.DE", "6525.T", "ASML.AS", "NOVO-B.CO", "RIO", "NVO"]
    gain = [s for s in non_us if per[s]["equities"] >= 3 and per[s]["peers_count"] < 3]
    return {
        "per_symbol": per,
        "C1": all(per[s]["well_formed"] for s in PANEL),
        "covered": len(covered), "C2": len(covered) >= C2_MIN,
        "distinct_recommended": len(distinct), "by_type": by_type, "non_equity": non_equity,
        "C3_share": c3_share, "C3": c3_share is not None and c3_share >= C3_MIN_SHARE,
        "C4_median": c4_median, "C4": c4_median is not None and c4_median >= C4_MIN_MEDIAN,
        "max_bytes_compact": max_bytes, "latency_median_s": lat_median,
        "C5": max_bytes <= C5_MAX_BYTES and lat_median <= C5_MAX_MEDIAN_S,
        "stable": stable, "C6": stable >= C6_MIN,
        "unknown": {"status": unknown["status"], "body": unknown.get("body")},
        "empty_known_examples": [e.get("body") for e in empty_known[:2]],
        "C7": c7,
        "count_min": min(counts), "count_max": max(counts),
        "other_place_total": sum(per[s]["other_place"] for s in PANEL),
        "recommended_total": sum(counts),
        "non_us_gain": gain,
    }


# ------------------------------------------------------------------ réseau


def _get(session: Any, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    start = time.perf_counter()
    resp = session.get(url, params=params, timeout=30)
    elapsed = round(time.perf_counter() - start, 3)
    try:
        body = resp.json()
    except ValueError:
        body = None
    return {"status": resp.status_code, "elapsed_s": elapsed, "body": body}


def _read_panel(session: Any) -> dict[str, Any] | None:
    out = {}
    for s in PANEL:
        r = _get(session, RECO_URL.format(s))
        if r["status"] != 200:
            sys.stdout.write(f"Yahoo en {r['status']} sur {s} : rien n'est ecrit\n")
            return None
        out[s] = r
        time.sleep(PAUSE_S)
    return out


def instrument_type(body: Any) -> str | None:
    try:
        return body["chart"]["result"][0]["meta"].get("instrumentType")
    except (KeyError, IndexError, TypeError):
        return None


def fetch() -> tuple[int, dict[str, Any] | None]:
    from curl_cffi import requests

    session = requests.Session(impersonate="chrome124")
    try:
        first = _read_panel(session)
        if first is None:
            return 3, None
        distinct = sorted({r for v in first.values() for r in (recommended(v["body"]) or [])})
        types: dict[str, str | None] = {}
        for r in distinct:
            types[r] = instrument_type(_get(session, CHART_URL.format(r), {"range": "1d"})["body"])
            time.sleep(PAUSE_S)
        unknown = _get(session, RECO_URL.format(UNKNOWN))
        time.sleep(PAUSE_S)
        second = _read_panel(session)
        if second is None:
            return 3, None
    except Exception as exc:  # noqa: BLE001 — tout échec réseau sort en 3, nommé
        sys.stdout.write(f"Yahoo injoignable : {type(exc).__name__}\n")
        return 3, None
    read_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return 0, {"read_at": read_at, "url": RECO_URL, "panel": PANEL,
               "first": first, "types": types, "unknown": unknown, "second": second}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit Yahoo et fige")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        code, frozen = fetch()
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("pas de gel : lancer --fetch depuis le poste\n")
        return 3
    peers = json.loads(PEERS.read_text(encoding="utf-8"))["peers"]
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")), peers)
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(" | ".join(f"{c} {result[c]}" for c in ("C1", "C2", "C3", "C4", "C5", "C6", "C7")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
