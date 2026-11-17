"""Phase 0 de R33-1 - fuseau et premiere seance des titres US.

Protocole : `docs/phase0/metadonnees-cotation.md` §« R33-1 » (ecrit avant la
lecture).

    python -m scripts.measure_metadonnees_cotation_us --fetch   # lit Yahoo, fige le brut
    python -m scripts.measure_metadonnees_cotation_us           # relit le gel, rend C1-C3

Le gel porte, par titre, les cles de `Ticker(s).info`, celles de
`history_metadata` et la date de la premiere bougie quotidienne de
`history(period="max")`. Sortie 3 sans rien ecrire si Yahoo ne repond sur
aucun titre ; sortie 3 aussi si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "metadonnees-cotation-us-brut.json"
OUT = ROOT / "metadonnees-cotation-us.json"

# US : les trois du gel R33-0, le reste du portefeuille et de la watchlist
# cotes aux US, plus deux temoins (une classe a tiret, un ADR ancien).
PANEL_US = ["RIO", "EOG", "NVO", "CRWD", "VOXR", "TMDX", "ARDX", "RS", "AAPL", "BRK-B"]
# Hors US : les deux du gel, plus Sydney, ou minuit local tombe la VEILLE en
# UTC - le cas ou une date lue en UTC glisserait d'un jour.
PANEL_HORS_US = ["AIXA.DE", "6525.T", "BHP.AX"]
INFO_KEYS = ["exchange", "fullExchangeName", "exchangeTimezoneName", "firstTradeDateMilliseconds", "quoteType"]
META_KEYS = ["exchangeName", "fullExchangeName", "exchangeTimezoneName", "firstTradeDate"]


def fetch() -> dict:
    import yfinance as yf

    rows: dict[str, dict] = {}
    for sym in PANEL_US + PANEL_HORS_US:
        row: dict = {}
        try:
            t = yf.Ticker(sym)
            info = t.info or {}
            row["info"] = {k: info.get(k) for k in INFO_KEYS}
            hist = t.history(period="max", interval="1d", auto_adjust=False)
            row["first_bar"] = hist.index[0].date().isoformat() if len(hist) else None
            meta = t.history_metadata or {}
            row["history_metadata"] = {k: meta.get(k) for k in META_KEYS}
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            row["_error"] = f"{type(exc).__name__}: {exc}"
        rows[sym] = row
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def local_date(ms: int | None, tz_name: str | None) -> str | None:
    """Date de la premiere seance DANS le fuseau de la place, jamais en UTC."""
    if ms is None or tz_name is None:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=ZoneInfo(tz_name)).date().isoformat()


def utc_date(ms: int | None) -> str | None:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def analyse(raw: dict) -> dict:
    out: dict = {"read_at": raw["read_at"], "rows": {}}
    for sym, row in raw["symbols"].items():
        info = row.get("info") or {}
        meta = row.get("history_metadata") or {}
        tz = info.get("exchangeTimezoneName")
        ms = info.get("firstTradeDateMilliseconds")
        meta_ms = meta.get("firstTradeDate")
        out["rows"][sym] = {
            "us": sym in PANEL_US,
            "error": row.get("_error"),
            "timezone": tz,
            "timezone_meta": meta.get("exchangeTimezoneName"),
            "first_trade_local": local_date(ms, tz),
            "first_trade_utc": utc_date(ms),
            "first_trade_meta_local": local_date(meta_ms * 1000 if meta_ms is not None else None, tz),
            "first_bar": row.get("first_bar"),
        }
    rows = out["rows"]
    us = [r for r in rows.values() if r["us"]]
    out["C1_us_both_fields"] = f"{sum(1 for r in us if r['timezone'] and r['first_trade_local'])}/{len(us)}"
    out["C2_local_equals_first_bar"] = (
        f"{sum(1 for r in rows.values() if r['first_trade_local'] and r['first_trade_local'] == r['first_bar'])}"
        f"/{sum(1 for r in rows.values() if r['first_trade_local'])}"
    )
    out["C2_mismatches"] = {
        s: [r["first_trade_local"], r["first_bar"]]
        for s, r in rows.items()
        if r["first_trade_local"] and r["first_trade_local"] != r["first_bar"]
    }
    out["C3_utc_differs_from_local"] = sorted(
        s for s, r in rows.items() if r["first_trade_utc"] and r["first_trade_utc"] != r["first_trade_local"]
    )
    out["info_equals_history_metadata"] = (
        f"{sum(1 for r in rows.values() if r['first_trade_local'] and r['first_trade_local'] == r['first_trade_meta_local'] and r['timezone'] == r['timezone_meta'])}"
        f"/{len(rows)}"
    )
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    if args.fetch:
        raw = fetch()
        if all("_error" in r for r in raw["symbols"].values()):
            sys.stdout.write("Yahoo muet sur tout le panel : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if not RAW.exists():
        sys.stdout.write("gel absent : " + str(RAW) + "\n")
        return 3
    res = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for k in ("C1_us_both_fields", "C2_local_equals_first_bar", "C2_mismatches",
              "C3_utc_differs_from_local", "info_equals_history_metadata"):
        sys.stdout.write(f"{k}: {res[k]}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
