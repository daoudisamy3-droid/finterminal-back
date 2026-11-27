"""Phase 0 de D53 : les sept indices Cboe sur les clotures quotidiennes.

Criteres ecrits avant la mesure : `docs/phase0/vix-clotures.md`.

    python -m scripts.measure_vix_clotures --fetch   # fige le gel (reseau)
    python -m scripts.measure_vix_clotures           # relit le gel : C1-C4, C6

Sortie 3 sans rien ecrire si le fichier VIX ne se lit pas.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import exchange_calendars as xcals
import pandas as pd

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "vix-clotures-brut.json"

HISTORY = "https://cdn.cboe.com/api/global/us_indices/daily_prices/{s}_History.csv"
SYMBOLS = ["VIX", "VIX9D", "VIX3M", "VIX6M", "VVIX", "SKEW", "VIX1D"]
CHECKED = 260
FROZEN = 12
# Temoin C5 : `ticker_ohlcv ^VIX 1mo` (MCP, source yfinance), lu le 2026-11-27 a
# 18:25 UTC, clotures arrondies au centieme.
WITNESS = {"11/20/2026": 35.89, "11/23/2026": 26.62, "11/24/2026": 26.36,
           "11/25/2026": 28.29, "11/26/2026": 26.80}


def fetch() -> int:
    from curl_cffi import requests as cr

    s = cr.Session(impersonate="chrome124")
    now = datetime.now(timezone.utc)
    raw: dict = {"read_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "files": {}}
    started = time.monotonic()
    for symbol in SYMBOLS:
        t0 = time.monotonic()
        try:
            r = s.get(HISTORY.format(s=symbol), timeout=30, allow_redirects=True)
        except Exception as exc:  # noqa: BLE001 - la cause est ecrite dans le gel
            raw["files"][symbol] = {"http_status": None, "error": type(exc).__name__}
            continue
        lines = [ln.strip() for ln in r.text.strip().splitlines() if ln.strip()]
        raw["files"][symbol] = {
            "http_status": r.status_code,
            "seconds": round(time.monotonic() - t0, 2),
            "bytes": len(r.content),
            "last_modified": r.headers.get("last-modified"),
            "header": lines[0] if lines else None,
            "rows": max(len(lines) - 1, 0),
            "checked": lines[1:][-CHECKED:] if r.status_code == 200 else [],
        }
    raw["total_seconds"] = round(time.monotonic() - started, 2)
    vix = raw["files"]["VIX"]
    if vix.get("http_status") != 200 or not vix.get("checked"):
        sys.stdout.write("VIX illisible, rien n'est ecrit\n")
        return 3
    # Le controle C2 se fait sur 260 lignes, le gel n'en garde que les dernieres.
    for symbol, f in raw["files"].items():
        if "checked" in f:
            f["c2"] = _check_rows(f["checked"], f["header"])
            f["tail"] = f.pop("checked")[-FROZEN:]
    RAW.write_text(json.dumps(raw, indent=1), encoding="utf-8")
    return 0


def _check_rows(lines: list[str], header: str) -> dict:
    close = header.split(",").index("CLOSE") if "CLOSE" in header else 1
    dates, bad = [], 0
    for ln in lines:
        parts = ln.split(",")
        try:
            dates.append(datetime.strptime(parts[0], "%m/%d/%Y").date())
            float(parts[close])
        except (ValueError, IndexError):
            bad += 1
    return {"rows": len(lines), "unreadable": bad, "duplicates": len(dates) - len(set(dates)),
            "ascending": dates == sorted(dates)}


def analyse() -> int:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    read_at = pd.Timestamp(raw["read_at"])
    cal = xcals.get_calendar("XCBF")
    closed = [d for d in cal.sessions_in_range(
        (read_at - pd.Timedelta(days=40)).strftime("%Y-%m-%d"), read_at.strftime("%Y-%m-%d"))
        if cal.session_close(d) <= read_at]
    out = sys.stdout.write
    out(f"lu a {raw['read_at']} ; dernieres seances XCBF closes : "
        f"{[str(d.date()) for d in closed[-3:]]} ; total {raw['total_seconds']} s\n")
    for symbol, f in raw["files"].items():
        if f.get("http_status") != 200:
            out(f"{symbol}: HTTP {f.get('http_status')} {f.get('error')}\n")
            continue
        dates = [datetime.strptime(ln.split(",")[0], "%m/%d/%Y").date() for ln in f["tail"]]
        sessions = {d.date() for d in closed}
        out(f"{symbol}: {f['header']} ; {f['rows']} lignes ; {f['bytes']} o ; {f['seconds']} s ; "
            f"c2={f['c2']} ; last_modified={f['last_modified']}\n")
        out(f"   dernieres : {f['tail'][-4:]}\n")
        out(f"   hors seance close : {[str(d) for d in dates if d not in sessions]}\n")
    closes = {ln.split(",")[0]: float(ln.split(",")[4]) for ln in raw["files"]["VIX"]["tail"]}
    gaps = [round(abs(closes[d] - v), 4) for d, v in WITNESS.items()]
    out(f"C5 ecarts au temoin : {gaps}\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        code = fetch()
        if code:
            return code
    return analyse()


if __name__ == "__main__":
    sys.exit(main())
