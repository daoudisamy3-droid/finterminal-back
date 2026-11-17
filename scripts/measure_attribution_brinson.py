"""Phase 0 — R51-0 : peut-on recomposer ISDW secteur par secteur ?

Protocole : `docs/phase0/attribution-brinson.md`, poussé avant toute lecture
(`d1bd955`). Brinson exige un rendement par secteur DU BENCHMARK, qu'ISDW.L ne
publie pas : on l'emprunte à une famille d'indices sectoriels publics, et on
mesure le résidu entre ISDW réel et ISDW recomposé (poids figés × substituts).

    python -m scripts.measure_attribution_brinson            # relit le gel
    python -m scripts.measure_attribution_brinson --freeze   # relit Yahoo

`--freeze` lit les clôtures ajustées quotidiennes, convertit les cotations en
GBp au `GBPUSD=X` du jour, garde la dernière clôture de chaque semaine
(vendredi) et écrit `docs/phase0/attribution-brinson-gel.json`. Le calcul ne
lit que le gel. Sortie : `docs/phase0/attribution-brinson.json`.
Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "attribution-brinson-gel.json"
OUT = ROOT / "docs" / "phase0" / "attribution-brinson.json"

BENCHMARK = "ISDW.L"
FX = "GBPUSD=X"
#: Les deux familles du §2, clé = secteur Yahoo de `sector_weightings`.
FAMILIES: dict[str, dict[str, str]] = {
    "P1_msci_world_xtrackers": {
        "basic_materials": "XDWM.L",
        "communication_services": "XWTS.L",
        "consumer_cyclical": "XDWC.L",
        "consumer_defensive": "XDWS.L",
        "energy": "XDWE.L",
        "financial_services": "XDWF.L",
        "healthcare": "XDWH.L",
        "industrials": "XDWI.L",
        "realestate": "IWDP.L",
        "technology": "XDWT.L",
        "utilities": "XDWU.L",
    },
    "P2_sp500_select_sector": {
        "basic_materials": "XLB",
        "communication_services": "XLC",
        "consumer_cyclical": "XLY",
        "consumer_defensive": "XLP",
        "energy": "XLE",
        "financial_services": "XLF",
        "healthcare": "XLV",
        "industrials": "XLI",
        "realestate": "XLRE",
        "technology": "XLK",
        "utilities": "XLU",
    },
}
WEEKS = 104
COVERAGE_MIN = 0.95          # C1
TE_MAX_PCT = 3.0             # C2, C3
DRIFT_MAX_PT = 2.0           # C4
PORTFOLIO_FIRST_FLOW = "2026-03-03"


# --------------------------------------------------------------------- gel
def freeze() -> int:
    import pandas as pd
    import yfinance as yf

    symbols = sorted({BENCHMARK, *(s for f in FAMILIES.values() for s in f.values())})
    fx = yf.Ticker(FX).history(period="3y", auto_adjust=True)["Close"]
    if fx.empty:
        sys.stdout.write("source muette sur GBPUSD=X\n")
        return 3
    fx.index = fx.index.tz_localize(None).normalize()
    weekly: dict[str, dict[str, float]] = {}
    currencies: dict[str, str | None] = {}
    for s in symbols:
        t = yf.Ticker(s)
        close = t.history(period="3y", auto_adjust=True)["Close"]
        if close.empty:
            sys.stdout.write(f"source muette sur {s}\n")
            return 3
        close.index = close.index.tz_localize(None).normalize()
        cur = t.fast_info.get("currency")
        currencies[s] = cur
        if cur in ("GBp", "GBX"):
            rate = fx.reindex(close.index).ffill()
            close = close / 100.0 * rate
        elif cur != "USD":
            sys.stdout.write(f"devise inattendue {s} {cur}\n")
            return 3
        w = close.dropna().resample("W-FRI").last().dropna()
        weekly[s] = {d.strftime("%Y-%m-%d"): round(float(v), 6) for d, v in w.items()}
    weights = {str(k): float(v) for k, v in dict(yf.Ticker(BENCHMARK).funds_data.sector_weightings).items()}
    payload = {
        "read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "yfinance (clôtures ajustées, auto_adjust=True ; poids funds_data.sector_weightings)",
        "fx": FX,
        "currencies": currencies,
        "benchmark_sector_weights": weights,
        "weekly_close_usd": weekly,
    }
    FROZEN.write_text(json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel ecrit : {len(weekly)} series\n")
    return 0


# ------------------------------------------------------------------ mesure
def _returns(closes: dict[str, float], weeks: list[str]) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for prev, cur in zip(weeks, weeks[1:]):
        a, b = closes.get(prev), closes.get(cur)
        out[cur] = (b / a - 1.0) if (a and b) else None
    return out


def _std(xs: list[float]) -> float:
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _te_pct(res: list[float]) -> float:
    return _std(res) * math.sqrt(52) * 100


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    weekly = frozen["weekly_close_usd"]
    weights = frozen["benchmark_sector_weights"]
    bench = weekly[BENCHMARK]
    # Dernière semaine complète commune à ISDW : la semaine du gel est en cours.
    read_day = frozen["read_at"][:10]
    bench_weeks = sorted(d for d in bench if d < read_day)
    weeks = bench_weeks[-(WEEKS + 1):]
    r_b = _returns(bench, weeks)
    out: dict[str, Any] = {
        "window": {"first_close": weeks[0], "last_close": weeks[-1], "weekly_returns": len(weeks) - 1},
        "weights_sum": sum(weights.values()),
        "families": {},
    }
    for fam, table in FAMILIES.items():
        rets = {sec: _returns(weekly.get(sym, {}), weeks) for sec, sym in table.items()}
        coverage = {
            table[sec]: sum(v is not None for v in r.values()) / (len(weeks) - 1)
            for sec, r in rets.items()
        }
        rows: list[tuple[str, float, float, float]] = []
        dropped = 0
        for w in weeks[1:]:
            vals = [rets[sec][w] for sec in table]
            if r_b[w] is None or any(v is None for v in vals):
                dropped += 1
                continue
            r_hat = sum(weights.get(sec, 0.0) * rets[sec][w] for sec in table)
            rows.append((w, r_b[w], r_hat, r_b[w] - r_hat))
        res = [r[3] for r in rows]
        half = len(rows) // 2
        first, second = res[:half], res[half:]
        last52 = res[-52:]
        pf = [r[3] for r in rows if r[0] > PORTFOLIO_FIRST_FLOW]
        rb = [r[1] for r in rows]
        rh = [r[2] for r in rows]
        mb, mh = sum(rb) / len(rb), sum(rh) / len(rh)
        cov = sum((x - mb) * (y - mh) for x, y in zip(rb, rh)) / (len(rb) - 1)
        corr = cov / (_std(rb) * _std(rh))
        beta = cov / _std(rh) ** 2
        cum_b = math.prod(1 + x for x in rb[-52:]) - 1
        cum_h = math.prod(1 + x for x in rh[-52:]) - 1
        te = _te_pct(res)
        te1, te2 = _te_pct(first), _te_pct(second)
        drift = sum(last52) * 100
        c = {
            "C1_coverage": min(coverage.values()) >= COVERAGE_MIN,
            "C2_te_104w": te <= TE_MAX_PCT,
            "C3_te_each_half": te1 <= TE_MAX_PCT and te2 <= TE_MAX_PCT,
            "C4_drift_52w": abs(drift) <= DRIFT_MAX_PT,
        }
        out["families"][fam] = {
            "coverage_min": round(min(coverage.values()), 4),
            "coverage": {k: round(v, 4) for k, v in coverage.items()},
            "weeks_used": len(rows),
            "weeks_dropped": dropped,
            "te_annualized_pct": round(te, 3),
            "te_first_half_pct": round(te1, 3),
            "te_second_half_pct": round(te2, 3),
            "residual_sum_last52_pt": round(drift, 3),
            "isdw_return_last52_pct": round(cum_b * 100, 3),
            "reconstructed_return_last52_pct": round(cum_h * 100, 3),
            "residual_sum_portfolio_window_pt": round(sum(pf) * 100, 3),
            "portfolio_window_weeks": len(pf),
            "correlation": round(corr, 4),
            "beta_isdw_on_reconstructed": round(beta, 4),
            "criteria": c,
            "passes": all(c.values()),
        }
    passing = [f for f, v in out["families"].items() if v["passes"]]
    out["decision"] = (
        min(passing, key=lambda f: out["families"][f]["te_annualized_pct"]) if passing
        else "none_passes_no_brinson_effect_served"
    )
    return out


def main(argv: list[str]) -> int:
    if "--freeze" in argv:
        code = freeze()
        if code:
            return code
    if not FROZEN.exists():
        sys.stdout.write("gel absent : lancer avec --freeze\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
