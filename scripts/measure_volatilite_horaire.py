"""Phase 0 de R48-0 — le profil de volatilité intrajournalier (saisonnalité horaire).

Protocole : `docs/phase0/volatilite-horaire.md` (commité et poussé avant toute
lecture, `f8b337f`). Deux temps :

    python -m scripts.measure_volatilite_horaire --freeze <réponse MCP>...  # fige
    python -m scripts.measure_volatilite_horaire                            # relit le figé

Les barres viennent de `ticker_ohlcv(symbol, period="5mo", timeframe="1hour")`
par le MCP FinTerminal (l'API de production n'est pas joignable d'un script),
chaque réponse enregistrée sur disque par le client puis réduite ici. Sans gel,
la mesure sort en 3.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "volatilite-horaire-brut.json"
OUT = DOCS / "volatilite-horaire.json"

#: Protocole §1.
PANEL = ["MPWR", "AAPL", "RIO.L", "BHP.AX", "6525.T", "AIXA.DE", "EOG", "CRWD", "NVO", "TMDX"]
#: Protocole §2 et §3.
MIN_OBS_BUCKET = 40
MIN_OBS_HALF = 20
C1_MIN_SESSIONS = 60
C1_MIN_BUCKETS = 5
MIN_SYMBOLS = 8
C2_MIN_RHO = 0.6
C3_MAX_P = 0.01
C5_MAX_BYTES = 2048
C6_TIE = 0.05


def _compact(body: Any) -> int:
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


# ------------------------------------------------------------------ gel


def _partial_last(partial: Any) -> str | None:
    """Horodatage de la barre nommée en cours par `partial_candles.last`, ou None."""
    last = (partial or {}).get("last") if isinstance(partial, dict) else None
    if isinstance(last, dict):
        for key in ("Datetime", "datetime", "timestamp", "date"):
            if last.get(key):
                return str(last[key])
    return None


def slim(raw: dict[str, Any]) -> dict[str, Any]:
    body = raw["body"]
    rows = body.get("data") or []
    return {
        "http_status": raw.get("http_status"),
        "source": body.get("source"),
        "served_bytes": _compact(body),
        "partial_candles": body.get("partial_candles"),
        "rows": [[r["Datetime"], r["Open"], r["Close"]] for r in rows],
    }


def freeze(paths: list[Path]) -> dict[str, Any]:
    reads: dict[str, Any] = {}
    for p in paths:
        raw = json.loads(p.read_text(encoding="utf-8"))
        reads[raw["body"]["symbol"]] = slim(raw)
    missing = [s for s in PANEL if s not in reads]
    if missing:
        raise SystemExit(f"gel incomplet, manque : {missing}")
    return {
        "read_on": "2026-11-17",
        "tool": 'ticker_ohlcv(symbol, period="5mo", timeframe="1hour")',
        "fields": ["Datetime", "Open", "Close"],
        "reads": {s: reads[s] for s in PANEL},
    }


# ------------------------------------------------------------------ mesure


def bar_returns(rows: list[list[Any]], partial_ts: str | None) -> dict[str, Any]:
    """Rendements par barre (§2) : clôture sur clôture dans la séance, clôture sur
    ouverture pour la première barre ; le saut de nuit à part."""
    bars = []
    dropped_partial = 0
    for ts, o, c in rows:
        if partial_ts is not None and ts == partial_ts:
            dropped_partial += 1
            continue
        if o is None or c is None or o <= 0 or c <= 0:
            continue
        dt = datetime.fromisoformat(ts)
        bars.append((dt, float(o), float(c)))
    out: list[tuple[str, str, float]] = []  # (séance locale, case HH:MM, r)
    gaps: list[float] = []
    first_abs: list[float] = []
    utc_buckets: set[str] = set()
    prev_day = prev_close = None
    for dt, o, c in bars:
        day = dt.date().isoformat()
        bucket = dt.strftime("%H:%M")
        utc_buckets.add(dt.astimezone(timezone.utc).strftime("%H:%M"))
        if day != prev_day:
            r = math.log(c / o)
            if prev_close is not None:
                gaps.append(abs(math.log(o / prev_close)))
                first_abs.append(abs(r))
        else:
            r = math.log(c / prev_close)
        out.append((day, bucket, r))
        prev_day, prev_close = day, c
    return {"bars": out, "gaps": gaps, "first_abs": first_abs,
            "utc_buckets": len(utc_buckets), "dropped_partial": dropped_partial}


def profile(bars: list[tuple[str, str, float]], stat: str, min_obs: int) -> dict[str, tuple[int, float]]:
    by: dict[str, list[float]] = {}
    for _, b, r in bars:
        by.setdefault(b, []).append(r)
    out = {}
    for b, rs in by.items():
        if len(rs) < min_obs:
            continue
        if stat == "A":
            v = statistics.fmean(abs(x) for x in rs)
        elif stat == "B":
            v = math.sqrt(statistics.fmean(x * x for x in rs))
        else:  # moyenne signée (C4)
            v = statistics.fmean(rs)
        out[b] = (len(rs), v)
    return out


def halves(bars: list[tuple[str, str, float]]) -> tuple[list, list]:
    days = sorted({d for d, _, _ in bars})
    cut = days[len(days) // 2] if days else None
    first = [x for x in bars if x[0] < cut]
    second = [x for x in bars if x[0] >= cut]
    return first, second


def split_rho(bars: list[tuple[str, str, float]], stat: str) -> tuple[float | None, bool | None, int]:
    from scipy.stats import spearmanr

    h1, h2 = halves(bars)
    p1, p2 = profile(h1, stat, MIN_OBS_HALF), profile(h2, stat, MIN_OBS_HALF)
    common = sorted(set(p1) & set(p2))
    if len(common) < 3:
        return None, None, len(common)
    a = [p1[b][1] for b in common]
    c = [p2[b][1] for b in common]
    rho = float(spearmanr(a, c).statistic)
    top1 = max(common, key=lambda b: p1[b][1])
    top2 = sorted(common, key=lambda b: p2[b][1], reverse=True)[:2]
    return round(rho, 4), top1 in top2, len(common)


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    from scipy.stats import kruskal

    per: dict[str, Any] = {}
    for s in PANEL:
        read = frozen["reads"][s]
        br = bar_returns(read["rows"], _partial_last(read["partial_candles"]))
        bars = br["bars"]
        sessions = len({d for d, _, _ in bars})
        prof_a = profile(bars, "A", MIN_OBS_BUCKET)
        prof_b = profile(bars, "B", MIN_OBS_BUCKET)
        kept = sorted(prof_a)
        groups = [[abs(r) for _, b, r in bars if b == k] for k in kept]
        p_kw = float(kruskal(*groups).pvalue) if len(groups) >= 2 else None
        vals = [prof_a[k][1] for k in kept]
        top = max(kept, key=lambda k: prof_a[k][1]) if kept else None
        rho_a, top_a, n_a = split_rho(bars, "A")
        rho_b, top_b, n_b = split_rho(bars, "B")
        rho_s, _, _ = split_rho(bars, "S")
        all_buckets = sorted({b for _, b, _ in bars})
        # Bloc servi au §3 C5, statistique A (la plus lourde des deux à l'égal).
        block = {
            "first_session": min(d for d, _, _ in bars) if bars else None,
            "last_session": max(d for d, _, _ in bars) if bars else None,
            "sessions": sessions,
            "buckets": [{"start": k, "n": prof_a[k][0], "mean_abs_return": round(prof_a[k][1], 6)} for k in kept],
        }
        gap_ratio = (
            round(statistics.median(g / f for g, f in zip(br["gaps"], br["first_abs"]) if f > 0), 3)
            if br["gaps"] else None
        )
        per[s] = {
            "http_status": read["http_status"], "source": read["source"], "served_bytes": read["served_bytes"],
            "bars": len(bars), "dropped_partial": br["dropped_partial"], "sessions": sessions,
            "buckets_local": len(all_buckets), "buckets_utc": br["utc_buckets"],
            "buckets_kept": len(kept), "buckets_dropped": [b for b in all_buckets if b not in kept],
            "C1": sessions >= C1_MIN_SESSIONS and len(kept) >= C1_MIN_BUCKETS,
            "profile_A_pct": {k: round(prof_a[k][1] * 100, 4) for k in kept},
            "profile_n": {k: prof_a[k][0] for k in kept},
            "profile_B_pct": {k: round(prof_b[k][1] * 100, 4) for k in sorted(prof_b)},
            "top_bucket": top,
            "top_over_median": round(max(vals) / statistics.median(vals), 3) if vals else None,
            "kruskal_p": p_kw,
            "rho_A": rho_a, "rho_B": rho_b, "rho_signed": rho_s,
            "common_buckets": n_a,
            "top_first_half_in_top2_second_A": top_a, "top_first_half_in_top2_second_B": top_b,
            "gap_over_first_bar_median": gap_ratio,
            "block_bytes": _compact(block),
        }

    def count(key: str, pred) -> int:
        return sum(1 for s in PANEL if pred(per[s][key]))

    med_a = statistics.median(per[s]["rho_A"] for s in PANEL if per[s]["rho_A"] is not None)
    med_b = statistics.median(per[s]["rho_B"] for s in PANEL if per[s]["rho_B"] is not None)
    stat = "B" if med_b - med_a > C6_TIE else "A"
    rho_key = f"rho_{stat}"
    c1 = count("C1", bool)
    c2 = count(rho_key, lambda v: v is not None and v >= C2_MIN_RHO)
    c3 = count("kruskal_p", lambda v: v is not None and v < C3_MAX_P)
    c4 = count("rho_signed", lambda v: v is not None and v >= C2_MIN_RHO)
    max_block = max(per[s]["block_bytes"] for s in PANEL)
    return {
        "per_symbol": per,
        "C1_count": c1, "C1": c1 >= MIN_SYMBOLS,
        "C6_median_rho_A": round(med_a, 4), "C6_median_rho_B": round(med_b, 4), "C6_stat": stat,
        "C2_count": c2, "C2": c2 >= MIN_SYMBOLS,
        "C3_count": c3, "C3": c3 >= MIN_SYMBOLS,
        "C4_signed_count": c4, "C4_direction_holds": c4 >= MIN_SYMBOLS,
        "C5_max_block_bytes": max_block, "C5": max_block <= C5_MAX_BYTES,
        "signed_rho_median": round(statistics.median(per[s]["rho_signed"] for s in PANEL if per[s]["rho_signed"] is not None), 4),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", type=Path, nargs="+", help="réponses MCP enregistrées par le client")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.freeze:
        FROZEN.write_text(json.dumps(freeze(args.freeze), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("pas de gel : relire le panel par le MCP puis --freeze\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(" | ".join(f"{c} {result[c]}" for c in ("C1", "C2", "C3", "C4_direction_holds", "C5", "C6_stat")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
