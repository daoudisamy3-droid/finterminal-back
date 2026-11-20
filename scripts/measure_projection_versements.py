"""Phase 0 de R50 — la fourchette autour du simulateur : quelle loi, quelle σ.

Protocole : `docs/phase0/projection-versements.md` (commité et poussé avant le
calcul, `77cfed8`). Relit les clôtures figées
`docs/phase0/projection-versements-brut.json` : aucun réseau, aucune base,
rejouable au bit près.

    python -m scripts.measure_projection_versements [--json <f>]
    python -m scripts.measure_projection_versements --freeze <réponse MCP>...

`--freeze` réécrit les clôtures figées à partir des réponses brutes de
`ticker_ohlcv` (`1day`, `3y`) enregistrées par le client MCP, en ne gardant que
la date locale et la clôture.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "projection-versements-brut.json"
OUT = DOCS / "projection-versements.json"

#: Protocole §1 : `portfolio_eur.weights` de `portfolio_risk`, as_of 2026-11-19,
#: AIXA et AIXA.DE regroupées (0,10030654849191926 + 0,10017026584353647).
WEIGHTS = {
    "RIO": 0.11566747499306013,
    "AIXA.DE": 0.20047681433545573,
    "EOG": 0.16196259320831294,
    "TMDX": 0.2681059810428318,
    "TTAN": 0.2537871364203394,
}
EUR_LINES = {"AIXA.DE"}
FX = "EURUSD=X"
SERVED_SIGMA_PCT = 29.57914642193458
WINDOW = ("2024-12-13", "2026-11-18")
START_VALUE_EUR = 319.0
#: Protocole §2.
MONTHS = 36
CONTRIBUTION_EUR = 150.0
RATES_PCT = (0.0, 7.0, 20.0)
DRAWS = 100_000
SEED = 20261120
BLOCK = 21
#: Protocole §3.
ROLLING = 126
DIRICHLET_DRAWS = 10_000
#: Critères.
C0_MAX_GAP_PT = 1.0
C1_MAX_REL = 0.05
C1_MAX_PROB_PT = 3.0
C2_MAX_REL = 0.20


# --------------------------------------------------------------------- gel


def freeze(paths: list[str]) -> dict[str, Any]:
    series: dict[str, Any] = {}
    for path in paths:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        body = raw["body"]
        series[body["symbol"]] = {
            "source": body["source"],
            "adjustment_rule": body["adjustment_rule"]["default"],
            "partial_last": (body.get("partial_candles") or {}).get("last"),
            "closes": [[row["Date"][:10], row["Close"]] for row in body["data"]],
        }
    return {
        "read_at": "2026-11-20T08:05Z",
        "tool": "ticker_ohlcv(symbol, period='3y', timeframe='1day')",
        "series": series,
    }


# --------------------------------------------------------------------- série


def portfolio_returns(frozen: dict[str, Any], weights: dict[str, float],
                      start: str | None, end: str | None) -> tuple[list[str], np.ndarray]:
    """Dates de fin et rendements quotidiens du portefeuille en euros (§1)."""
    dates, eur = line_returns(frozen, list(weights), start, end)
    total = sum(weights.values())
    return dates, sum((w / total) * eur[s] for s, w in weights.items())


def line_returns(frozen: dict[str, Any], names: list[str],
                 start: str | None, end: str | None) -> tuple[list[str], dict[str, np.ndarray]]:
    """Rendements quotidiens en euros de chaque ligne, sur les dates communes à `names`."""
    series = frozen["series"]
    closes = {s: dict(map(tuple, series[s]["closes"])) for s in [*names, FX]}
    # Une bougie nommée en cours n'est pas une clôture.
    for s in closes:
        last = series[s]["partial_last"]
        if last:
            closes[s].pop(last["date"][:10], None)
    dates = sorted(set.intersection(*(set(c) for c in closes.values())))
    dates = [d for d in dates if (start is None or d >= start) and (end is None or d <= end)]
    if start is not None:
        # La fenêtre servie commence au premier RENDEMENT : il faut la veille.
        prior = [d for d in sorted(set.intersection(*(set(c) for c in closes.values()))) if d < start]
        dates = prior[-1:] + dates
    eur = {}
    for s in names:
        px = np.array([closes[s][d] for d in dates], dtype=float)
        if s not in EUR_LINES:
            px = px / np.array([closes[FX][d] for d in dates], dtype=float)
        eur[s] = px[1:] / px[:-1] - 1.0
    return dates[1:], eur


def sigma_pct(r: np.ndarray) -> float:
    return float(np.std(r, ddof=1) * math.sqrt(252) * 100)


# --------------------------------------------------------------------- lois


def simulate(monthly_factors: np.ndarray, rate_pct: float) -> dict[str, float]:
    """Valeur à 36 mois, versement en fin de mois, depuis des facteurs mensuels."""
    value = np.full(monthly_factors.shape[0], START_VALUE_EUR)
    for m in range(MONTHS):
        value = value * monthly_factors[:, m] + CONTRIBUTION_EUR
    paid = START_VALUE_EUR + MONTHS * CONTRIBUTION_EUR
    p10, p50, p90 = np.percentile(value, [10, 50, 90])
    return {
        "rate_pct": rate_pct,
        "p10_eur": round(float(p10), 2),
        "p50_eur": round(float(p50), 2),
        "p90_eur": round(float(p90), 2),
        "mean_eur": round(float(value.mean()), 2),
        "below_paid_in_pct": round(float((value < paid).mean() * 100), 2),
    }


def normal_factors(sigma_ann_pct: float, rate_pct: float, rng: np.random.Generator) -> np.ndarray:
    s = sigma_ann_pct / 100 / math.sqrt(12)
    mu = math.log1p(rate_pct / 100) / 12 - s * s / 2
    return np.exp(rng.normal(mu, s, size=(DRAWS, MONTHS)))


def block_factors(r: np.ndarray) -> np.ndarray:
    growth = np.cumprod(np.concatenate([[1.0], 1.0 + r]))
    return growth[BLOCK:] / growth[:-BLOCK]


def replay_factors(blocks: np.ndarray, rate_pct: float, rng: np.random.Generator) -> np.ndarray:
    target = math.exp(math.log1p(rate_pct / 100) / 12)
    scaled = blocks * (target / blocks.mean())
    return scaled[rng.integers(0, len(scaled), size=(DRAWS, MONTHS))]


def goal_simulator_fv(rate_pct: float) -> float:
    """Le chiffre unique du simulateur actuel, mêmes paramètres (convention effective)."""
    from app.services.goal_simulator import _fv, monthly_rate
    # Convention d'Excel : l'argent versé est négatif, la valeur future positive.
    return round(_fv(monthly_rate(rate_pct, "effective"), MONTHS, -CONTRIBUTION_EUR,
                     -START_VALUE_EUR, 0), 2)


# --------------------------------------------------------------------- mesure


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    dates, r = portfolio_returns(frozen, WEIGHTS, *WINDOW)
    sigma = sigma_pct(r)
    c0_gap = sigma - SERVED_SIGMA_PCT
    out: dict[str, Any] = {
        "window": {"first_return": dates[0], "last_return": dates[-1], "returns": len(r)},
        "c0": {"sigma_pct": round(sigma, 4), "served_sigma_pct": round(SERVED_SIGMA_PCT, 4),
               "gap_pt": round(c0_gap, 4), "passes": abs(c0_gap) <= C0_MAX_GAP_PT},
    }
    # Forme de la série : ce que la normale ignore.
    z = (r - r.mean()) / r.std(ddof=1)
    blocks = block_factors(r)
    log_blocks = np.log(blocks)
    out["shape"] = {
        "daily_skew": round(float((z ** 3).mean()), 4),
        "daily_excess_kurtosis": round(float((z ** 4).mean() - 3), 4),
        "blocks": len(blocks),
        "block_log_sd_pct": round(float(log_blocks.std(ddof=1) * 100), 4),
        "normal_monthly_sd_pct": round(sigma / math.sqrt(12), 4),
        "block_log_skew": round(float((((log_blocks - log_blocks.mean()) / log_blocks.std(ddof=1)) ** 3).mean()), 4),
    }

    laws = []
    c1_ok = True
    for rate in RATES_PCT:
        n = simulate(normal_factors(sigma, rate, np.random.default_rng(SEED)), rate)
        rp = simulate(replay_factors(blocks, rate, np.random.default_rng(SEED)), rate)
        gaps = {k: round(rp[k] / n[k] - 1, 4) for k in ("p10_eur", "p50_eur", "p90_eur")}
        gap_prob = round(rp["below_paid_in_pct"] - n["below_paid_in_pct"], 2)
        ok = all(abs(g) <= C1_MAX_REL for g in gaps.values()) and abs(gap_prob) <= C1_MAX_PROB_PT
        c1_ok &= ok
        laws.append({"rate_pct": rate, "goal_simulator_fv_eur": goal_simulator_fv(rate),
                     "normal": n, "replay": rp, "replay_vs_normal": gaps,
                     "below_paid_in_gap_pt": gap_prob, "within_c1": ok})
    out["laws"] = laws
    out["c1"] = {"equivalent": c1_ok, "retained": "normal" if c1_ok else "replay"}

    # S1 : σ glissante.
    rolling = [sigma_pct(r[i - ROLLING:i]) for i in range(ROLLING, len(r) + 1)]
    half = len(r) // 2
    lo, hi = min(rolling), max(rolling)
    out["s1"] = {
        "window_sessions": ROLLING,
        "windows": len(rolling),
        "min_pct": round(lo, 2), "min_ends": dates[ROLLING - 1 + rolling.index(lo)],
        "max_pct": round(hi, 2), "max_ends": dates[ROLLING - 1 + rolling.index(hi)],
        "last_pct": round(rolling[-1], 2),
        "first_half_pct": round(sigma_pct(r[:half]), 2),
        "second_half_pct": round(sigma_pct(r[half:]), 2),
        "min_rel": round(lo / sigma - 1, 4), "max_rel": round(hi / sigma - 1, 4),
    }
    out["c2"] = {"stable": max(abs(lo / sigma - 1), abs(hi / sigma - 1)) <= C2_MAX_REL}

    # S1b : témoin sur 3 ans, sans TTAN.
    w4 = {k: v for k, v in WEIGHTS.items() if k != "TTAN"}
    d4, r4 = portfolio_returns(frozen, w4, None, WINDOW[1])
    roll4 = [sigma_pct(r4[i - ROLLING:i]) for i in range(ROLLING, len(r4) + 1)]
    out["s1b"] = {"first_return": d4[0], "returns": len(r4), "sigma_pct": round(sigma_pct(r4), 2),
                  "rolling_min_pct": round(min(roll4), 2), "rolling_max_pct": round(max(roll4), 2)}

    # S2 : σ selon les poids, même fenêtre.
    names = list(WEIGHTS)
    per_line = line_returns(frozen, names, *WINDOW)[1]
    mat = np.column_stack([per_line[s] for s in names])

    def sig(w: np.ndarray) -> float:
        return sigma_pct(mat @ (w / w.sum()))

    leave_one_out = {s: round(sig(np.array([0.0 if k == s else WEIGHTS[k] for k in names])), 2)
                     for s in names}
    rng = np.random.default_rng(SEED)
    dirichlet = [sig(w) for w in rng.dirichlet(np.ones(len(names)), size=DIRICHLET_DRAWS)]
    out["s2"] = {
        "current_pct": round(sig(np.array([WEIGHTS[k] for k in names])), 2),
        "equal_weights_pct": round(sig(np.ones(len(names))), 2),
        "without": leave_one_out,
        "line_sigma_pct": {s: round(sigma_pct(per_line[s]), 2) for s in names},
        "dirichlet": {k: round(float(v), 2) for k, v in
                      zip(("p5_pct", "p50_pct", "p95_pct"), np.percentile(dirichlet, [5, 50, 95]))},
    }

    # S3 : la fourchette à 7 % aux σ extrêmes de S1.
    out["s3"] = {
        label: simulate(normal_factors(s, 7.0, np.random.default_rng(SEED)), 7.0) | {"sigma_pct": round(s, 2)}
        for label, s in (("sigma_min", lo), ("sigma_window", sigma), ("sigma_max", hi))
    }
    return out


def _out(text: str) -> None:
    sys.stdout.write(text.encode("ascii", "replace").decode("ascii") + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", nargs="*")
    parser.add_argument("--json", default=str(OUT))
    args = parser.parse_args(argv)
    if args.freeze is not None:
        FROZEN.write_text(json.dumps(freeze(args.freeze), ensure_ascii=False, separators=(",", ":")),
                          encoding="utf-8")
        _out(f"fige : {FROZEN.name}")
        return 0
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    Path(args.json).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    _out(json.dumps(result, indent=1))
    return 0 if result["c0"]["passes"] else 2


if __name__ == "__main__":
    sys.exit(main())
