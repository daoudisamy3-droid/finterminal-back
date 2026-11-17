"""Phase 0 de R32 — servir les indicateurs techniques.

Protocole : `docs/phase0/indicateurs-techniques.md` (§0 à §4 commités avant la
lecture, `3549cdf`). Relit les séries figées
`docs/phase0/indicateurs-techniques-gel.json`, recopiées des payloads
`ticker_ohlcv(period="3y")` du MCP FinTerminal : aucun réseau, aucune base,
rejouable au bit près.

    python -m scripts.measure_indicateurs_techniques [--json <f>]
    python -m scripts.measure_indicateurs_techniques --freeze <payload> ... --read-at <iso>

Sort en 3 sans rien écrire si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "indicateurs-techniques-gel.json"
OUT = DOCS / "indicateurs-techniques.json"

#: Protocole §1.
PANEL = ("RIO", "AIXA.DE", "EOG", "NVO", "CRWD", "TTAN")
#: Dividendes servis par `ticker_dividends_splits` dans la fenêtre des trois
#: ans (lus le 2026-11-17, recopiés de la réponse en ligne) : recoupés à la
#: colonne `Dividends` des lignes de `ticker_ohlcv`.
DIVIDENDS_TOOL: dict[str, dict[str, float]] = {
    "RIO": {
        "2024-03-07": 2.58, "2024-08-16": 1.77, "2025-03-07": 2.25,
        "2025-08-15": 1.48, "2026-03-06": 2.54, "2026-08-14": 2.11,
    },
    "AIXA.DE": {"2024-05-16": 0.4, "2025-05-16": 0.15, "2026-05-14": 0.15},
    "EOG": {
        "2023-12-14": 1.5, "2024-01-16": 0.91, "2024-04-15": 0.91,
        "2024-07-17": 0.91, "2024-10-17": 0.91, "2025-01-17": 0.975,
        "2025-04-16": 0.975, "2025-07-17": 0.975, "2025-10-17": 1.02,
        "2026-01-16": 1.02, "2026-04-16": 1.02, "2026-07-17": 1.02,
        "2026-10-16": 1.02,
    },
    "NVO": {
        "2024-03-22": 0.93, "2024-08-16": 0.513, "2025-03-31": 1.099,
        "2025-08-18": 0.584, "2026-03-30": 1.275, "2026-08-17": 0.579,
    },
    "CRWD": {},
    "TTAN": {},
}
#: Protocole §3 : fenêtres du front (`TIMEFRAME_DAYS` de `PricesChart.jsx`).
FRONT_WINDOWS = {"1M": 30, "3M": 90, "1A": 365}
REF_SHORT_DAYS = 730
INDICATORS = (
    "sma_50", "sma_200", "bb_upper", "bb_lower", "rsi_14",
    "macd", "macd_signal", "macd_hist", "atr_14",
)
RSI_MAX_POINTS = 1.0
REL_MAX = 0.01
MACD_MAX_OF_CLOSE = 0.001
C1_MIN_TITLES = 4
C4_MIN_TITLES = 2
C5_SESSIONS = 252
C5_MAX_BYTES = 102_400


def _compact(obj: Any) -> int:
    """Taille au format SERVI (JSON compact), cf. la doctrine."""
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


# --- Algorithmes du front, portés à l'identique (technicalIndicators.js) -----

def front_sma(closes: list[float], n: int) -> float | None:
    return sum(closes[-n:]) / n if len(closes) >= n else None


def front_bollinger(closes: list[float], n: int = 20, k: float = 2.0):
    if len(closes) < n:
        return None, None
    s = closes[-n:]
    mean = sum(s) / n
    std = math.sqrt(sum((x - mean) ** 2 for x in s) / n)
    return mean + k * std, mean - k * std


def front_rsi(closes: list[float], n: int = 14) -> float | None:
    if len(closes) < n + 1:
        return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        ch = closes[i] - closes[i - 1]
        if ch > 0:
            gains += ch
        else:
            losses -= ch
    ag, al = gains / n, losses / n
    out = None
    for i in range(n + 1, len(closes)):
        ch = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + (ch if ch > 0 else 0)) / n
        al = (al * (n - 1) + (-ch if ch < 0 else 0)) / n
        rs = 100 if al == 0 else ag / al  # le défaut : RSI 99,0099 et non 100
        out = 100 - 100 / (1 + rs)
    return out


def _front_ema(values: list[float], n: int) -> list[float]:
    k = 2 / (n + 1)
    out = [values[0]]  # amorce sur la PREMIÈRE valeur
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def front_macd(closes: list[float]):
    if len(closes) < 26:
        return None, None, None
    fast, slow = _front_ema(closes, 12), _front_ema(closes, 26)
    line = [f - s for f, s in zip(fast, slow)]
    sig = _front_ema(line, 9)
    return line[-1], sig[-1], line[-1] - sig[-1]


def _true_ranges(rows: list[dict]) -> list[float]:
    return [
        max(
            rows[i]["h"] - rows[i]["l"],
            abs(rows[i]["h"] - rows[i - 1]["c"]),
            abs(rows[i]["l"] - rows[i - 1]["c"]),
        )
        for i in range(1, len(rows))
    ]


def front_atr(rows: list[dict], n: int = 14) -> float | None:
    if len(rows) < n + 1:
        return None
    trs = _true_ranges(rows)
    atr = sum(trs[:n]) / n
    for tr in trs[n:]:
        atr = (atr * (n - 1) + tr) / n
    return atr


# --- Définitions de référence (§2, ChartSchool) ------------------------------

def ref_ema(values: list[float], n: int) -> list[float | None]:
    if len(values) < n:
        return [None] * len(values)
    k = 2 / (n + 1)
    out: list[float | None] = [None] * (n - 1)
    out.append(sum(values[:n]) / n)  # amorce = moyenne simple
    for v in values[n:]:
        out.append((v - out[-1]) * k + out[-1])
    return out


def ref_macd(closes: list[float]):
    fast, slow = ref_ema(closes, 12), ref_ema(closes, 26)
    line = [f - s for f, s in zip(fast, slow) if f is not None and s is not None]
    sig = ref_ema(line, 9)
    if not line or sig[-1] is None:
        return None, None, None
    return line[-1], sig[-1], line[-1] - sig[-1]


def ref_rsi(closes: list[float], n: int = 14) -> float | None:
    if len(closes) < n + 1:
        return None
    ch = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    ag = sum(max(c, 0) for c in ch[:n]) / n
    al = sum(max(-c, 0) for c in ch[:n]) / n
    for c in ch[n:]:
        ag = (ag * (n - 1) + max(c, 0)) / n
        al = (al * (n - 1) + max(-c, 0)) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def compute(rows: list[dict], flavour: str) -> dict[str, float | None]:
    closes = [r["c"] for r in rows]
    up, lo = front_bollinger(closes)
    macd = front_macd(closes) if flavour == "front" else ref_macd(closes)
    rsi = front_rsi(closes) if flavour == "front" else ref_rsi(closes)
    return {
        "sma_50": front_sma(closes, 50), "sma_200": front_sma(closes, 200),
        "bb_upper": up, "bb_lower": lo, "rsi_14": rsi,
        "macd": macd[0], "macd_signal": macd[1], "macd_hist": macd[2],
        "atr_14": front_atr(rows),
    }


def significant(name: str, a: float | None, b: float | None, close: float) -> bool:
    if a is None or b is None:
        return (a is None) != (b is None)
    if name == "rsi_14":
        return abs(a - b) > RSI_MAX_POINTS
    if name.startswith("macd"):
        return abs(a - b) > MACD_MAX_OF_CLOSE * close
    return abs(a - b) > REL_MAX * abs(b)


def gap(name: str, a: float | None, b: float | None, close: float) -> float | None:
    """Écart dans l'unité du critère : points de RSI, % de la clôture, % relatif."""
    if a is None or b is None:
        return None
    if name == "rsi_14":
        return round(a - b, 4)
    if name.startswith("macd"):
        return round(100 * (a - b) / close, 4)
    return round(100 * (a - b) / b, 4) if b else None


def compare(x: dict, y: dict, close: float) -> dict[str, Any]:
    return {
        n: {
            "a": None if x[n] is None else round(x[n], 4),
            "b": None if y[n] is None else round(y[n], 4),
            "gap": gap(n, x[n], y[n], close),
            "significant": significant(n, x[n], y[n], close),
        }
        for n in INDICATORS
    }


def since(rows: list[dict], days: int) -> list[dict]:
    cutoff = (date.fromisoformat(rows[-1]["date"]) - timedelta(days=days)).isoformat()
    return [r for r in rows if r["date"] >= cutoff]


def price_only(rows: list[dict]) -> list[dict]:
    """Clôture de PRIX reconstruite de la série rendement total (§3, C4)."""
    out: list[dict] = [dict(r) for r in rows]
    f = 1.0
    for i in range(len(rows) - 1, -1, -1):
        for key in ("o", "h", "l", "c"):
            out[i][key] = rows[i][key] / f
        d = rows[i]["div"]
        if d and i > 0:
            raw_prev = rows[i - 1]["c"] / f + d
            f = rows[i - 1]["c"] / raw_prev
    return out


def measure_title(sym: str, entry: dict) -> dict[str, Any]:
    rows = entry["rows"]
    close = rows[-1]["c"]
    full_front, full_ref = compute(rows, "front"), compute(rows, "ref")
    c1 = {
        w: {"sessions": len(since(rows, d)),
            "cmp": compare(compute(since(rows, d), "front"), full_front, close)}
        for w, d in FRONT_WINDOWS.items()
    }
    short = since(rows, REF_SHORT_DAYS)
    c2 = {"sessions": len(short), "cmp": compare(compute(short, "ref"), full_ref, close)}
    c3 = compare(full_front, full_ref, close)
    raw = price_only(rows)
    adj_v, raw_v = compute(rows, "ref"), compute(raw, "ref")
    c4 = {
        n: {"adjusted": None if adj_v[n] is None else round(adj_v[n], 4),
            "price": None if raw_v[n] is None else round(raw_v[n], 4),
            "gap_pct": gap(n, adj_v[n], raw_v[n], close),
            "significant": significant(n, adj_v[n], raw_v[n], close)}
        for n in ("sma_50", "sma_200", "bb_upper", "bb_lower")
    }
    side = lambda v: None if v is None else ("above" if close > v else "below")  # noqa: E731
    c4_side = {"adjusted": side(adj_v["sma_200"]), "price": side(raw_v["sma_200"])}
    first_raw_over_adj = round(raw[0]["c"] / rows[0]["c"], 6)
    # C5 : dernières valeurs, et séries d'un an en lignes (forme la plus lourde)
    last = {n: None if full_ref[n] is None else round(full_ref[n], 4) for n in INDICATORS}
    series = []
    for j in range(len(rows) - C5_SESSIONS, len(rows)):
        v = compute(rows[: j + 1], "ref")
        series.append({"date": rows[j]["date"],
                       **{n: None if v[n] is None else round(v[n], 4) for n in INDICATORS}})
    return {
        "sessions": len(rows), "first": rows[0]["date"], "last": rows[-1]["date"],
        "c1": c1, "c2": c2, "c3": c3, "c4": c4, "c4_side_vs_sma200": c4_side,
        "c4_first_price_over_adjusted": first_raw_over_adj,
        "c5_last_bytes": _compact(last), "c5_series_bytes": _compact(series),
        "dividends_rows_vs_tool": entry["dividends_rows"] == DIVIDENDS_TOOL[sym],
    }


def synthetic_rsi() -> dict[str, Any]:
    closes = [100.0 + i for i in range(30)]  # que des hausses
    return {"front": round(front_rsi(closes), 4), "ref": ref_rsi(closes)}


def run(gel: dict) -> dict[str, Any]:
    titles = {s: measure_title(s, gel["titles"][s]) for s in PANEL}
    c1_titles = [s for s in PANEL if any(
        v["significant"] for w in titles[s]["c1"].values() for v in w["cmp"].values())]
    c2_bad = [(s, n) for s in PANEL for n, v in titles[s]["c2"]["cmp"].items()
              if v["significant"]]
    c3 = {n: [s for s in PANEL if titles[s]["c3"][n]["significant"]] for n in INDICATORS}
    c4_titles = [s for s in PANEL if any(v["significant"] for v in titles[s]["c4"].values())]
    c4_side_flip = [s for s in PANEL if titles[s]["c4_side_vs_sma200"]["adjusted"]
                    != titles[s]["c4_side_vs_sma200"]["price"]]
    c5_max = max(t["c5_series_bytes"] for t in titles.values())
    c1_ok, c2_ok = len(c1_titles) >= C1_MIN_TITLES, not c2_bad
    decision = "C" if not c2_ok else ("A" if c1_ok else "B")
    return {
        "read_at": gel["read_at"],
        "summary": {
            "c1_titles_with_window_gap": c1_titles, "c1_defect_found": c1_ok,
            "c2_significant": c2_bad, "c2_pass": c2_ok,
            "c3_titles_by_indicator": c3, "c3_synthetic_rsi": synthetic_rsi(),
            "c4_titles_with_gap": c4_titles,
            "c4_close_basis_required": len(c4_titles) >= C4_MIN_TITLES,
            "c4_side_flip_vs_sma200": c4_side_flip,
            "c5_max_series_bytes": c5_max, "c5_pass": c5_max <= C5_MAX_BYTES,
            "decision": decision,
        },
        "titles": titles,
    }


def freeze(paths: list[str], read_at: str) -> dict[str, Any]:
    titles: dict[str, Any] = {}
    for p in paths:
        raw_text = Path(p).read_text(encoding="utf-8")
        env = json.loads(raw_text)
        body = env["body"]
        sym = body["symbol"]
        partial_last = (body.get("partial_candles") or {}).get("last")
        rows, dropped_null, divs = [], 0, {}
        for r in body["data"]:
            d = r["Date"][:10]
            if r.get("Dividends"):
                divs[d] = r["Dividends"]
            if r["Close"] is None:
                dropped_null += 1
                continue
            rows.append({"date": d, "o": r["Open"], "h": r["High"], "l": r["Low"],
                         "c": r["Close"], "div": r.get("Dividends") or 0})
        dropped_partial = None
        if partial_last and rows and rows[-1]["date"] == str(partial_last.get("date", ""))[:10]:
            dropped_partial = rows.pop()["date"]
        titles[sym] = {
            "http_status": env["http_status"], "source": body["source"],
            "served_chars": len(raw_text), "rows_served": len(body["data"]),
            "dropped_null_close": dropped_null, "dropped_partial": dropped_partial,
            "partial_candles_last": partial_last,
            "adjustment_rule_default": (body.get("adjustment_rule") or {}).get("default"),
            "dividends_rows": divs, "rows": rows,
        }
    missing = [s for s in PANEL if s not in titles]
    if missing:
        raise SystemExit(f"gel incomplet : {missing}")
    return {"read_at": read_at, "tool": "ticker_ohlcv(period=3y, timeframe=1day)",
            "titles": titles}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(OUT))
    ap.add_argument("--freeze", nargs="+")
    ap.add_argument("--read-at")
    a = ap.parse_args(argv)
    if a.freeze:
        gel = freeze(a.freeze, a.read_at or "")
        FROZEN.write_text(json.dumps(gel, ensure_ascii=False, separators=(",", ":")),
                          encoding="utf-8")
        sys.stdout.write(f"gel ecrit : {len(gel['titles'])} titres\n")
        return 0
    if not FROZEN.exists():
        sys.stdout.write("gel absent : rien d'ecrit\n")
        return 3
    res = run(json.loads(FROZEN.read_text(encoding="utf-8")))
    Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n",
                            encoding="utf-8")
    sys.stdout.write(json.dumps(res["summary"], ensure_ascii=True, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
